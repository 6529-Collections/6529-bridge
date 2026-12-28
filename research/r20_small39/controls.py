"""Reject independently altered readouts without invoking a node or adding a signature."""

import argparse
from copy import deepcopy
from pathlib import Path

from reader.codec import check, parse

from .audit import INDEX, NAMES, audit_run, native_states, verified
from .build import verify


def run(directory, output):
    count = 0
    for name in NAMES:
        profile = verify(output / ("build-" + name), name)
        data = parse(INDEX.read_bytes())[name]["split"]
        folder = output / data["directory"]
        report = parse(verified(folder / "run.json", data["sha256"]))
        _, native = native_states(directory / name, name)
        audit_run(report, native, folder, name, "split", profile)
        pair = next(
            i
            for i, row in enumerate(report["receipts"])
            if row["action"].endswith(".prepare")
        )
        # In these examples the first prepared piece is followed immediately by its completion.
        check(
            report["receipts"][pair + 1]["action"].endswith(".handover"),
            "wrong test pair",
        )
        for section, i, field, value in [
            ("receipts", pair, "sender", report["receipts"][pair + 1]["sender"]),
            ("receipts", -1, "accepted", True),
            ("receipts", 0, "calldata", "0x" + "00" * 32),
            ("receipts", 1, "sha256", "00" * 32),
            ("receipts", 4, "gas", 0),
            ("frontiers", -1, "support", report["frontiers"][-1]["root"]),
            ("frontiers", -1, "tally", [200, 300, 300, 0]),
            ("frontiers", 0, "published", 264),
            ("publications", -1, "commitment", report["publications"][0]["commitment"]),
            ("transitions", 19, "mode", "install"),
        ]:
            changed = deepcopy(report)
            check(changed[section][i][field] != value, "no change")
            changed[section][i][field] = value
            try:
                audit_run(changed, native, folder, name, "split", profile)
            except ValueError:
                count += 1
                continue
            raise AssertionError(f"accepted altered {section}.{field}")
    print("readout controls", count)


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("archive", type=Path)
    cmd.add_argument("output", type=Path)
    args = cmd.parse_args()
    run(args.archive, args.output)
