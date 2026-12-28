"""Submit the signed local V29 trial only from an archive with confirmed origin and seal."""

import argparse
import json
import sys
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from reader.codec import check
from research.long_link.build import replace
from research.r20.day_one import report, totals
from research.r20.model import START
from research.r20_fast64.build import portion
from research.r20_turn64.__main__ import save
from tools.r19 import shs_cost as harness
from tools.r19.daily_cost import chain

from . import transport
from .build import NAME, ROOT, artifact, fresh, reserve, source, verify


def adapters(work, n, stops):
    for module in ("r20_medium", "r20_turn64"):
        code = (ROOT / "research" / module / "replay.py").read_text(encoding="utf-8")
        code = replace(code, "[-1] == 25", "[-1] == 29")
        if module == "r20_medium":
            code = replace(code, "            25,", "            29,")
            code = replace(
                code,
                'reply, logs = self.send("advance", data, seat=seat)',
                "reply, logs = transport.submit(self,slot,link,seat)",
            )
        else:
            code = replace(
                code,
                "from research.r20_medium.replay import Session",
                "from research.r20_medium._v29 import Session",
            )
            code = replace(
                code,
                "from .source import CLOCK",
                "from research.r20_large_input.source import CLOCK",
            )
            code = replace(code, 'pins()["bootstrap"]', f'pins({n})["bootstrap"]')
            code = replace(code, "meta[2] == 64", f"meta[2] == {n}")
            code = replace(code, "lab.receipts[4:]", 'lab.receipts[s.base["count"]:]')
            code = replace(
                code,
                'failed("BadRoster()", "install", day, self.rows[day])',
                'failed("BadRoster()", "install", day, meta[0],weights)',
            )
            code = portion(
                code,
                "            entries = self.rows[day]",
                "            self.install(day, 2)",
                """            failed("WrongRoster()", "install", day,meta[0],weights[:-9])
            failed("WrongRoster()", "install", day,meta[0],weights[:-1]+bytes([3]))
""",
            )
            code = replace(
                code,
                'failed("BadRoster()", "install", day, entries)',
                'failed("BadRoster()", "install", day, meta[0],weights)',
            )
            code = replace(
                code,
                'failed("BadSequence()", "advance", evidence(link))',
                'failed("BadSequence()", "advance", self.latest_payload)',
            )
            code = replace(
                code, "len(charges) == 3", "len(charges) == 1+2*len(s.stops)"
            )
            code = replace(
                code, "totals(charges[1:])", "totals(charges[len(s.stops):])"
            )
        path = work / (module + ".py")
        path.write_bytes(code.encode())
        name = "research." + module + "._v29"
        spec = spec_from_file_location(name, path)
        obj = module_from_spec(spec)
        sys.modules[name] = obj
        obj.transport = transport
        spec.loader.exec_module(obj)
    obj.Replay.install = transport.install
    obj.Replay.account_order = transport.account_order
    obj.Replay.stops = stops
    return obj


def cases(folder, build, work, n, stops, offsets, modes, genesis):
    out = build / "lab/work/foundry-out"
    spec = verify(build, n)
    check(
        stops
        and tuple(sorted(set(stops))) == stops
        and stops[0] > 0
        and stops[-1] == 8,
        "frame schedule",
    )
    fresh(work, [folder, build])
    impl = adapters(work, n, stops)
    if genesis:
        profile, initial, pin = source.preflight(folder, n)
        loaded = SimpleNamespace(
            rows={20746: source.ordered(profile["firstRoster"], n)[0]},
            pin=pin,
            initial=initial,
            frames=[],
            paths={},
            final={},
        )
    else:
        check("closed" in source.pins(n), "sealed history required")
        loaded = source.load(folder)
    check(loaded.pin.hex() == spec["bootstrap"], "wrong trial")
    print("frames", len(loaded.frames), "final", len(loaded.final), flush=True)
    details = {"build": spec, "stops": stops, "cases": {}}
    for offset in offsets:
        runs = []
        for mode in modes:
            label = "genesis" if genesis else f"{mode}-{offset}"
            print(label, flush=True)
            case = work / label
            case.mkdir()
            impl.Lab = transport.delivery(case, loaded.rows)
            with patch.object(harness, "artifact", artifact):
                if genesis:
                    with chain(timestamp=START // 1000) as rpc:
                        lab = impl.Lab(rpc, out)
                        trial = impl.Replay(lab, loaded)
                        trial.install(20746, 1)
                        result = report(lab)
                else:
                    result = impl.run(loaded, out, mode == "reuse", offset)
            check(
                all(
                    result["runtime"][k] == "0x" + d["runtime"]
                    for k, d in spec["sizes"].items()
                ),
                "runtime",
            )
            result.update(version=29, profile=label, stops=stops)
            if not genesis:
                check(len(result["history"]) == 23, "claim count")
                expected = sum(
                    1
                    for r in result["receipts"]
                    if r["accepted"] and r["action"] == NAME + ".prepare"
                )
                check(expected == 23 * (len(stops) - 1), "incomplete progression")
            for row in result["receipts"]:
                del row["simulationMs"], row["inclusionMs"]
            digest = save(case / "run.json", result)
            ok = [r for r in result["receipts"] if r["accepted"]]
            details["cases"][label] = {
                "receipts": digest,
                "accepted": totals(ok),
                "peak": max(r["gas"] for r in ok),
                "fees": result["charges"],
                "history": sha256(
                    json.dumps(result.get("history"), sort_keys=True).encode()
                ).hexdigest(),
            }
            print(
                label, digest, totals(ok), "peak", max(r["gas"] for r in ok), flush=True
            )
            runs.append(result)
            reserve(work)
        if len(runs) == 2:
            impl.compare(runs[1], runs[0])
    print("archive", save(work / "summary.json", details), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("n", type=int, choices=(256, 1024))
    cli.add_argument("--stops", nargs="+", type=int, default=[4, 8])
    cli.add_argument("--genesis", action="store_true")
    cli.add_argument("--offset", type=int, choices=(16, 8))
    cli.add_argument("--mode", choices=("reuse", "full"))
    arg = cli.parse_args()
    offsets = [arg.offset or 16] if arg.genesis or arg.offset else [16, 8]
    modes = [arg.mode or "reuse"] if arg.genesis or arg.mode else ["reuse", "full"]
    cases(
        arg.archive.resolve(),
        arg.build.resolve(),
        arg.work.resolve(),
        arg.n,
        tuple(arg.stops),
        offsets,
        modes,
        arg.genesis,
    )
