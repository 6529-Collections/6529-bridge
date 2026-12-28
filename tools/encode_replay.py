"""Convert the public test replay to byte-for-byte Foundry inputs."""
import argparse
import hashlib
import json
from pathlib import Path

from eth_abi import encode

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "replay"
DST = ROOT / "fixtures"
FRAME = "(bytes32[18],bytes32,bytes32,bytes32,bytes32,bytes32,bytes32)"
ACTION = "(uint64,uint32,uint64,uint64,bytes32,bytes32[],bytes32[],bytes,uint64,bytes)"
ANCHOR = "(bytes32,bytes32,bytes32,bytes32,bytes32,bytes32,bytes32,uint64,bytes32,address)"


def raw(s):
    if not s.startswith("0x"):
        raise ValueError("hex prefix")
    return bytes.fromhex(s[2:])


def roster(rows):
    return b"".join(raw(r["keyId"])+raw(r["account"])+r["weight"].to_bytes(8,"big")+
                    bytes([r["first"],r["active"],r["publicKey"] is not None])+
                    (raw(r["publicKey"]) if r["publicKey"] else bytes(32)) for r in rows)


def fixtures():
    replay = json.loads((SRC/"replay.json").read_bytes())
    g = replay["genesis"]
    a = (raw(g["network"]),raw(g["scheduleRoot"]),raw(g["native"]),raw(g["registry"]),
         raw(g["rosterRoot"]),raw(g["stateWords"][12]),raw(g["head"]),g["nativeTime"],
         raw(g["issuer"]),raw(g["adapter"]))
    yield "anchor",encode([ANCHOR,"bytes32"],[a,raw(g["tip"])])
    for e in replay["epochs"]:
        t = e["transition"]
        frame = (list(map(raw,e["stateWords"])),raw(t["native"]),raw(t["registry"]),raw(t["tomorrow"]),
                 raw(e["opening"]),raw(t["outbox"]),raw(t["proposer"]))
        cert = raw(e["certificate"])
        if cert[:196] != b"PNC1"+raw(e["target"]) or len(cert) != 198+7858*int.from_bytes(cert[196:198]):
            raise ValueError("noncanonical certificate")
        name = "epoch"+str(e["epoch"])
        yield name,encode([FRAME,"bytes","bytes","bytes","bytes32"],[
            frame,roster(e["roster"]),cert[198:],raw(e["proposerSignature"]),raw(e["tip"])])
        registry = (SRC/f"registry-{e['epoch']}.bin").read_bytes()
        if hashlib.sha256(registry).digest() != raw(t["registry"]):
            raise ValueError("wrong registry commitment")
        for i,d in enumerate(e["decisions"]):
            if e["count"] != 2 or e["epoch"] != 1:
                raise ValueError("this fixture needs two initial actions")
            proof = (e["epoch"],e["count"],d["nonce"],d["deadline"],raw(d["id"]),
                     list(map(raw,e["paths"][i])),[raw(e["decisions"][1-i]["id"])],
                     registry,d["controlNonce"],raw(d["authorization"]))
            yield "action"+str(i+1),encode([ACTION,"bytes"],[proof,raw(d["payload"])])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write",action="store_true")
    write = ap.parse_args().write
    for name,blob in fixtures():
        dest = DST / ("native-"+name+".abi")
        if write:
            dest.write_bytes(blob)
        if dest.read_bytes() != blob:
            raise SystemExit(f"mismatched {name}")
        print(name,len(blob),hashlib.sha256(blob).hexdigest())
