"""Run one or more authenticated schedules on separate empty, disposable local chains."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from reader.codec import check
from research.r20.model import START
from research.r20_catchup.build import VERSIONS, previous, verify
from research.r20_large import transport
from research.r20_large_input import source
from research.r20_routine_input.report import schedules
from research.r20_turn64.__main__ import save
from tools.r19 import shs_cost as harness
from tools.r19.daily_cost import chain

from .budget import fresh, space
from .replay import exercise

ROUTINE = tuple(v for v in VERSIONS if v >= 35)
ORACLES = {
    256: "981f3b0c284f0978420050024698ca94ad894150dfd72172f628a4d873c68c26",
    1024: "3d5e39815c2c5a4f9796288ea2349b102a5d664bcb2add58ff9f65fc9cc7be0c",
}


def cases(folder, build, predictions, work, n, modes, version=35, split=False):
    check(version in ROUTINE, "unsupported version")
    spec = verify(build, n, version)
    data = predictions.read_bytes()
    check(sha256(data).hexdigest() == ORACLES[n], "wrong offline oracle")
    expected = json.loads(data)
    check(
        expected["version"] == 35 and expected["pins"] == source.pins(n),
        "unexpected evidence profile",
    )
    check(modes and len(set(modes)) == len(modes), "duplicate schedule")
    stops = (4, 8) if split or (n == 1024 and version == 35) else (8,)
    loaded = source.load(folder)
    check(loaded.pin.hex() == spec["bootstrap"], "wrong bootstrap")
    fresh(work, [folder, build, predictions])
    detail = {"build": spec, "stops": stops, "oracle": ORACLES[n], "cases": {}}
    for name in modes:
        check(name in schedules(), "unknown schedule")
        dest = work / name
        dest.mkdir()
        factory = transport.delivery(dest, loaded.rows)
        with (
            patch.object(harness, "artifact", previous.artifact),
            chain(timestamp=START // 1000) as rpc,
        ):
            lab = factory(rpc, build / "lab/work/foundry-out")
            result, times = exercise(lab, loaded, stops, name, expected, version)
        check(
            all(
                result["runtime"][k] == "0x" + v["runtime"]
                for k, v in spec["sizes"].items()
            ),
            "unexpected runtime",
        )
        digest = save(dest / "run.json", result)
        save(dest / "time.json", times)
        detail["cases"][name] = {
            "receipts": digest,
            **result["costs"],
            "publications": result["publications"],
        }
        print(name, digest, result["costs"]["routine"], flush=True)
        space(work)
    print("archive", save(work / "summary.json", detail), flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("build", type=Path)
    cli.add_argument("predictions", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("seats", type=int, choices=tuple(ORACLES))
    cli.add_argument(
        "--mode",
        nargs="+",
        choices=tuple(schedules()),
        default=["every24", "every48", "idle"],
    )
    cli.add_argument("--version", type=int, choices=ROUTINE, default=35)
    cli.add_argument("--split", action="store_true")
    args = cli.parse_args()
    cases(
        args.archive.resolve(strict=True),
        args.build.resolve(strict=True),
        args.predictions.resolve(strict=True),
        args.work.resolve(),
        args.seats,
        args.mode,
        args.version,
        args.split,
    )


if __name__ == "__main__":
    main()
