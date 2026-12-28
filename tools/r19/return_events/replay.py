"""Run both asset examples in Forge and replay their logs on a validator scratch copy."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BRIDGE = HERE.parents[2]
FIXTURES = BRIDGE / "fixtures/r19"
CAPTURES = FIXTURES / "return-events"
TEST = "test/r19/ReturnEvents.t.sol"


def listed_logs(suites, contract, method, groups, line):
    test = suites[TEST + ":" + contract]["test_results"][method + "()"]
    if test["status"] != "Success":
        raise RuntimeError(test["reason"])
    # The Solidity tests check the count per block. Assign positions before
    # filtering so the admission and token transfers occupy their own indices.
    logs = []
    for i, (block, log) in enumerate(zip(groups, test["logs"], strict=True)):
        if log["address"] in ("0x" + "01" * 20, "0x" + line * 20):
            logs.append(dict(log, blockNumber=block, logIndex=i - groups.index(block)))
    return logs


def capture():
    raw = subprocess.check_output(
        ["forge", "test", "--offline", "-j", "2", "--json", "--match-path", TEST, "-vv"],
        cwd=BRIDGE, stdin=subprocess.DEVNULL,
    )
    suites = json.loads(raw)
    return suites, {
        "logs.json": listed_logs(
            suites, "ReturnEventsTest", "testReturnLogs", [100] * 3 + [101] * 3 + [102] * 2, "03"
        ),
        "escrow.json": listed_logs(
            suites, "EscrowReturnEventsTest", "testEscrowReturnLogs", [99] * 3 + [100, 102, 102], "04"
        ),
    }


def check_receipts(validator, scratch, receipts, captures):
    # ethverify-b depends only on std. Its separate test reads hex lines
    # and checks every field passed on to the node against the pinned chain.
    for name, fixture in (("gateway", "logs.json"), ("escrow", "escrow.json")):
        logs = captures[fixture]
        if receipts[name]["logs"] != logs:
            raise ValueError(f"{name} receipt logs differ from EVM capture")
        path = scratch / name
        path.mkdir()
        heads = receipts[name]["headers"]
        (path / "headers").write_text("\n".join(h["rlp"] for h in heads), encoding="ascii")
        expected = []
        for head in heads:
            n = head["number"]
            (path / f"{n}.txs").write_text("\n".join(head["transactions"]), encoding="ascii")
            (path / f"{n}.receipts").write_text("\n".join(head["receipts"]), encoding="ascii")
            fields = ("number", "timestamp", "hash", "stateRoot", "receiptsRoot")
            expected.append(" ".join(str(head[k]) for k in fields))
            for log in logs:
                if log["blockNumber"] == n:
                    expected.append(" ".join([
                        str(n), str(log["logIndex"]), log["address"], log["data"], *log["topics"]
                    ]))
        (path / "expected").write_text("\n".join(expected), encoding="ascii", newline="\n")
        (path / "heads.json").write_text(json.dumps(heads), encoding="ascii")
    test = validator / "crates/ethverify-b/tests/r19_receipts"
    test.mkdir()
    try:
        shutil.copyfile(HERE / "verify.rs", test / "main.rs")
        run_test(validator, scratch, "ethverify-b", test.name, "verify_evm_receipts")
    finally:
        shutil.rmtree(test)


def run_test(validator, scratch, package, test, method, *options, receipts=False):
    result = subprocess.run(
        ["cargo", "+1.96.0", "test", "--locked", "--offline", "-j", "2",
         "-p", package, *options, "--test", test, "--", "--exact", method, "--nocapture"],
        env=dict(os.environ, R19_SCRATCH=str(scratch), R19_RECEIPTS=str(int(receipts))),
        cwd=validator, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True,
    )
    print(result.stdout, end="")
    result.check_returncode()
    if "1 passed" not in result.stdout:
        raise RuntimeError(f"Validator did not run {method}")


def replay(validator, captures, receipts):
    # Use a new test directory and never replace an existing file.
    test = validator / "crates/chain-node/tests/r19_return_events"
    test.mkdir()
    try:
        sources = [
            HERE / "main.rs",
            HERE / "escrow.rs",
            FIXTURES / "gateway/gateway.rs",
            FIXTURES / "gateway/gateway.json",
            FIXTURES / "escrow/escrow_records.rs",
            FIXTURES / "escrow/records.json",
        ]
        for source in sources:
            shutil.copyfile(source, test / source.name)
        (test / "common").mkdir()
        (test / "common/bridge_world.rs").write_text(
            '#[path = "../../../../chain-exec/tests/common/bridge_world.rs"]\n'
            'mod source;\npub use source::*;\n', encoding="utf-8")
        for name, logs in captures.items():
            (test / name).write_text(json.dumps(logs), encoding="utf-8")
        with tempfile.TemporaryDirectory() as scratch:
            if receipts is not None:
                check_receipts(validator, Path(scratch), receipts, captures)
            run_test(validator, scratch, "chain-node", test.name, "replay_evm_logs",
                     "--features", "chain-tx/test-clock", receipts=receipts is not None)
    finally:
        shutil.rmtree(test)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="disposable public validator source at bd0c606")
    parser.add_argument("--write", action="store_true", help="refresh the reviewed log files")
    parser.add_argument("--receipts", action="store_true", help="use synthetic execution headers and receipt proofs")
    args = parser.parse_args()
    suites, captures = capture()
    if not args.write:
        for name, logs in captures.items():
            if logs != json.loads((CAPTURES / name).read_text(encoding="utf-8")):
                raise SystemExit(f"Fresh EVM capture differs from {name}")
    receipts = None
    if args.receipts:
        sys.path.insert(0, str(BRIDGE))
        from outbox.receipts import verify_capture

        receipts = verify_capture(suites)
        if not receipts:
            raise RuntimeError("No verified receipt chains")
    replay(args.validator.resolve(), captures, receipts)
    if args.write:
        for name, logs in captures.items():
            (CAPTURES / name).write_text(json.dumps(logs, indent=2) + "\n", encoding="utf-8", newline="\n")
