"""Emit one independently verified, historical Sepolia snapshot for the offline SDK."""

import argparse
import json
from pathlib import Path

from . import LATEST_KECCAK, NETWORK, ROOT, SNAPSHOT_SHA256, replay, validator


def emit(directory, checkpoint, report=None, export_validator=False):
    raw = None
    if report is not None:
        with report.open("rb") as source:
            raw = source.read(validator.LIMIT + 1)
    files = replay(checkpoint, validator_report=raw, export_validator=export_validator)
    directory.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        with (directory / name).open("xb") as output:
            output.write(data)
    digest = "0x" + SNAPSHOT_SHA256
    sdk = [
        "freshness",
        str(directory / "bundle.json"),
        NETWORK,
        ROOT,
        "232",
        str(directory / "policy.json"),
        "finalized",
        str(directory / "observation.json"),
        str(directory / "snapshot.json"),
        digest,
    ]
    summary = {
        "snapshotSha256": digest,
        "latestKeccak": LATEST_KECCAK,
        "sdkArgs": sdk,
        "validatorCompared": report is not None,
    }
    if export_validator:
        summary["validatorArgs"] = validator.arguments(
            directory / "validator-proof.json"
        )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkpoint", required=True, help="independent beacon root at slot 11845632"
    )
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument(
        "--validator-report",
        type=Path,
        help="compare a verified-sepolia-storage-v1 reply",
    )
    parser.add_argument(
        "--export-validator",
        action="store_true",
        help="also prepare a local storage read",
    )
    args = parser.parse_args()
    try:
        result = emit(
            args.out, args.checkpoint, args.validator_report, args.export_validator
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
