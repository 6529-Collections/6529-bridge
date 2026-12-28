"""One deterministic chain-31337 preflight. EELS replay must separately measure Amsterdam."""
import json
import os
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.shs_quorum.rehearse import transcript
from tools.r19.daily_cost import chain
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from .build import SIZE, capacity, OUT, WORK
from .replay import install

def fixture_dir():
    root = os.environ.get("BRIDGE_SHS_ARCHIVES")
    check(root and Path(root).is_dir(), "set BRIDGE_SHS_ARCHIVES to the frozen archive directory")
    return Path(root).resolve()


def run():
    closed = fixture_dir()
    capacity()
    check(not (WORK / "calls.jsonl").exists() and not (WORK / "result.json").exists(), "preserve frozen run")
    with chain() as rpc:
        lab = Lab(rpc, OUT)
        name = {2000:"seats-06",4096:"seats-07"}[SIZE]
        case = install(lab, closed / name, closed / f"old-openings-279/{name}.json", SIZE)
        check(len(lab.receipts) == {2000:140,4096:275}[SIZE], "unexpected count")
        result = dict(callsSha256=transcript(lab, WORK), receipts=lab.receipts, addresses=lab.addresses,
                      runtimeSha256={k: sha256(raw(rpc("eth_getCode", addr, "latest"))).hexdigest()
                                     for k, addr in lab.addresses.items()},
                      artifactSha256={k: sha256((OUT / (k + ".sol") / (k + ".json")).read_bytes()).hexdigest()
                                      for k in lab.addresses},
                      roots={k:"0x"+v.hex() for k,v in case.items() if k != "weights"},
                      weights=case["weights"], chain=31337, seats=SIZE, fork="prague")
        print(result["callsSha256"], result["roots"])
        print([(r["action"], r["gas"], r["size"]) for r in lab.receipts if r["action"] != "BlsWindow.openRoster"])
        (WORK / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    capacity()


if __name__ == "__main__":
    run()
