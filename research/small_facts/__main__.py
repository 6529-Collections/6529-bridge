"""Create three independent deployment artifacts and compare the baseline bytes."""

import argparse
from hashlib import sha256
import json

from reader.codec import check
from research.windows_job import bound_windows_job
from .build import BASE, ORIGINAL, LIMIT, compile_local, guard, length, read
from .change import READER, split

PINS = {"StateFacts": "495fd79bac13d30bbd210441f281e9a1568073f55a1e88dc916cfcd8a50c9b85",
        "QuorumRead": "98797e83d34af9fd619664fbcc3b430f39053c78706cf9637a9d3cad98ca883b"}


def api(contract):
    return sorted(json.dumps(r, sort_keys=True) for r in contract["abi"] if r["type"] != "constructor")


def build(name):
    check(name.isalnum(), "choose a fresh output label")
    sources = read()
    prior = compile_local(sources, 200)
    small = compile_local(sources)
    variant = split(sources)
    proposed = compile_local(variant, 200)
    for n in ("StateFacts", "QuorumRead"):
        blob = (ORIGINAL / f"{n}.sol" / f"{n}.json").read_bytes()
        check(sha256(blob).hexdigest() == PINS[n], "different reference artifact")
        old = json.loads(blob)
        for k in ("bytecode", "deployedBytecode"):
            check(old[k]["object"] == prior[n][k]["object"], "different baseline bytecode")
        check(api(proposed[n]) == api(prior[n]) == api(old), "different public API")
    check(proposed["QuorumRead"] == prior["QuorumRead"], "changed NIC consumer")
    out = BASE / name
    out.mkdir(parents=True)
    (out / "StateFacts.sol").write_text(variant[READER], encoding="utf8", newline="\n")
    stats = dict(original=length(prior["StateFacts"]), runs1=length(small["StateFacts"]),
                 source_sha={k: sha256(v.encode()).hexdigest() for k, v in variant.items()}, artifacts={})
    for n in ("ProofOpening", "StateFacts", "QuorumRead"):
        contract = proposed[n]
        check(0 < length(contract) <= LIMIT and any(r["type"] == "constructor" for r in contract["abi"]),
              "runtime or deployment ABI out of range")
        directory = out / "out" / (n+".sol")
        directory.mkdir(parents=True)
        data = json.dumps(contract, sort_keys=True, separators=(",", ":")).encode()
        (directory / (n+".json")).write_bytes(data)
        stats["artifacts"][n] = dict(runtime=length(contract), sha256=sha256(data).hexdigest())
    (out / "measurements.json").write_text(json.dumps(stats, indent=2), encoding="utf8")
    guard()
    print(stats["artifacts"])


if __name__ == "__main__":
    bound_windows_job()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    build(parser.parse_args().label)
