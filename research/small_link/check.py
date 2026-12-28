"""Check module code and substitution rejections on a fresh private Prague chain."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.annual_cost_local import artifact
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import Lab
from tools.r19.shs_frames import PRIOR
from . import BRIDGE, HELPERS
from .build import MIB, budget


def test(build):
    out = build / "work/foundry-out"
    pins = json.loads((build / "sizes.json").read_bytes())
    with chain() as rpc:
        lab = Lab(rpc, out)
        addresses = []
        for name in HELPERS:
            code, logs = lab.push(name, "constructor")
            check(not logs and sha256(code).hexdigest() == pins[name]["runtimeSha256"], "wrong module")
            check(not lab.artifacts[name]["storageLayout"]["storage"], "mutable module")
            addresses.append(lab.addresses[name])
            lab.receipts[-1]["runtimeKeccak"] = keccak(code).hex()

        bridge = artifact(out, BRIDGE, BRIDGE)
        # No prefix or fixture needed here. Every code comparison must run
        # before the constructor can read a configuration from d.prefix().
        initial, = decode([PRIOR], bytes(18 * 32))
        rejected = {}
        for index, name in enumerate(HELPERS):
            swapped = addresses.copy()
            swapped[index] = addresses[(index + 1) % len(addresses)]
            data = calldata(bridge, "constructor", bytes(20), bytes(32), initial, *swapped)
            tx = {"from": lab.users[0], "data": data, "gas": hex(16_000_000)}
            reason = hx(keccak(b"BadStart()")[:4])
            rpc("eth_call", tx, "latest", expected_error=reason)
            rejected[name] = dict(error=reason, inputBytes=len(raw(data)), digest=hx(keccak(raw(data))))
    return dict(created=lab.receipts, substituted=rejected)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("build", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    budget(args.output.resolve().parent, MIB)
    result = test(args.build)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
    print("Verified", len(result["created"]), "deployments and", len(result["substituted"]), "substitution refusals.")
