"""Run deterministic regression controls on private copies of the Solidity sources."""
import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("NativeVotes", "t.signed) * 3 <=", "t.signed) * 3 <", "testNativeQuorumBoundaryAndDuplicateVotes"),
    ("EthereumAccount", "block.timestamp > p.deadline", "block.timestamp >= p.deadline",
     "testExpiryAndPaymentAreExclusive"),
    ("NativeInbox", "if (!SLH.verify(key, digest, proof.signature))",
     "if (proof.signature.length == 0)", "testUnfinalizedOrAlteredDecisionCannotSpend"),
    ("EthereumAccount", "to.codehash != code", "code == 0", "testChangedTargetAndFailureAreRetryable"),
    ("NativeFinality", "if (block.chainid != destination)", "if (block.chainid == destination)",
     "testRealReplayMovesEtherAndToken"),
]


def run(directory, test, should_pass):
    p = subprocess.run(["forge","test","--offline","-j","2","--match-contract","^NativeReplayTest$",
                        "--match-test","^"+test+r"\(","--json"],cwd=directory,
                       capture_output=True,text=True,timeout=300)
    try:
        suites = json.loads(p.stdout)
        rows = [r for suite in suites.values() for k,r in suite["test_results"].items()
                if k.split("(")[0] == test]
    except (ValueError, KeyError, AttributeError) as err:
        raise RuntimeError(f"Build or runner error: {p.stderr[-600:]}") from err
    expected = "Success" if should_pass else "Failure"
    if len(rows) != 1 or rows[0]["status"] != expected or p.returncode != (0 if should_pass else 1):
        raise RuntimeError(f"Expected {expected} for {test}, got {p.returncode}, {rows!s}"[:400])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-only",action="store_true")
    check_only = ap.parse_args().check_only
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        shutil.copy2(ROOT/"foundry.toml",tmp)
        for sub in ("src","fixtures"):
            shutil.copytree(ROOT/sub,tmp/sub)
        (tmp/"test").mkdir()
        for test in ("NativeReplay.t.sol","ReplayToken.sol"):
            shutil.copy2(ROOT/"test"/test,tmp/"test")
        for module,old,new,test in CASES:
            source = tmp/"src"/(module+".sol")
            original = source.read_text(encoding="utf-8")
            if original.count(old) != 1 or old == new:
                raise RuntimeError(f"Stale control in {module}")
            if check_only:
                print("Located",module,test)
                continue
            run(tmp,test,True)
            source.write_text(original.replace(old,new),encoding="utf-8")
            run(tmp,test,False)
            print("Detected",module,test)
            source.write_text(original,encoding="utf-8")


if __name__ == "__main__":
    main()
