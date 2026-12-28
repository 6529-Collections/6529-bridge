"""Compare stable contract interfaces, storage and compiler output to reviewed files."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"work"/"foundry-out"
SNAP = ROOT/"test"/"snapshots"
BUDGETS = {"NativeInbox": 13312, "EthereumAccount": 6144,
           "AssetVault": 12000, "CheckpointBridge": 16384, "DecisionExecutor": 4096,
           "Asset20": 4096, "Asset721": 6144, "Asset1155": 6144}
R19_BUDGETS = {
    "BridgeAdmissions": 10240, "ConsumptionRegister": 4096,
    "Escrow": 17408, "Gateway": 11264, "GatewayToken": 3072,
    "NetworkAccount": 5120, "WaveResult": 4096,
    "IdentityReader": 6144, "Eligibility": 3072, "WalletTdhReader": 8192,
}


def snapshot(name, budget):
    unit = "AssetTokens" if name in ("Asset20","Asset721","Asset1155") else name
    if name == "GatewayToken":
        unit = "Gateway"
    artifact = json.loads((OUT/f"{unit}.sol"/f"{name}.json").read_bytes())
    layout = artifact["storageLayout"]
    types = layout["types"]

    def field(x):
        kind = types[x["type"]]
        return [x["label"],x["slot"],x["offset"],kind["label"],kind["numberOfBytes"]]

    members = {kind["label"]: list(map(field,kind["members"]))
               for kind in (types or {}).values() if "members" in kind}
    result = {"storage":list(map(field,layout["storage"])), "structs":members, "abi":artifact["abi"]}
    for key in ("bytecode","deployedBytecode"):
        data = bytes.fromhex(artifact[key]["object"][2:])
        ceiling = budget if key == "deployedBytecode" else 49152
        if not 0 < len(data) <= ceiling:
            raise ValueError(f"{name} {key} has {len(data)} bytes, budget {ceiling}")
        result[key] = {"bytes":len(data), "sha256":hashlib.sha256(data).hexdigest()}
    return json.dumps(result,sort_keys=True,indent=2)+"\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write",action="store_true",help="regenerate locally for review")
    write = ap.parse_args().write
    if write:
        SNAP.mkdir(exist_ok=True)
    for contract, limit in (BUDGETS | R19_BUDGETS).items():
        content = snapshot(contract,limit)
        dest = SNAP/f"{contract}.json"
        if write:
            dest.write_text(content,encoding="utf-8",newline="\n")
        if dest.read_text(encoding="utf-8") != content:
            raise SystemExit(f"Review the changed build for {contract}")
        print(contract,json.loads(content)["deployedBytecode"]["bytes"],"/",limit)
