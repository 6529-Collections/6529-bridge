"""Receipt-level differential replay on local chain 31337 only."""

import argparse
import json
import os
import sys
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.day_one import totals
from research.r20_fast64.compare import observed
from research.r20_small64 import run as delivery
from research.r20_turn64.__main__ import save
from tools.r19 import shs_cost as harness
from tools.r19.sepolia import raw

from .build import (
    MODULES,
    NAME,
    ROOT,
    dependencies,
    original,
    profile,
    replace,
    reserve,
    verify,
)


def audit_rows(lab, day, rows):
    """Read the immutable STOP-prefixed weight page for every opened list."""
    layout = lab.artifacts[NAME]["storageLayout"]
    (mapping,) = [x for x in layout["storage"] if x["label"] == "rosters"]
    t = layout["types"][mapping["type"]]["value"]
    fields = {x["label"]: x for x in layout["types"][t]["members"]}
    if "records" not in fields:
        check("weights" in fields, "unknown layout")
        return
    base = int.from_bytes(
        keccak(encode(["uint32", "uint256"], [day, int(mapping["slot"])])), "big"
    )

    def get(k, size):
        f = fields[k]
        word = lab.rpc(
            "eth_getStorageAt",
            lab.addresses[NAME],
            hex(base + int(f["slot"])),
            "latest",
        )
        return ((int(word, 16) >> (8 * f["offset"])) % (1 << (8 * size))).to_bytes(
            size, "big"
        )

    check(int.from_bytes(get("count", 2), "big") == len(rows), "incorrect count")
    page = "0x" + get("records", 20).hex()
    data = raw(lab.rpc("eth_getCode", page, "latest"))
    expected = b"".join(
        r[-1].to_bytes(8, "big") + bytes([int(r[2]) | 2 * int(r[1])]) for r in rows
    )
    check(data == bytes(1) + expected, "different immutable weight page")


def adapt(work, n):
    for mod in ("r20_medium", "r20_turn64"):
        path = work / (mod + ".py")
        code = (ROOT / "research" / mod / "replay.py").read_text(encoding="utf-8")
        code = replace(code, "[-1] == 25", "[-1] == 28")
        if mod == "r20_medium":
            code = replace(code, "            25,", "            28,")
            code = replace(code, "ljust(64,", "ljust(256,")
            code = replace(code, "for i in range(2):", "for i in range(8):")
            code = replace(
                code,
                "        self.account_order(day)\n\n    def install",
                "        self.account_order(day)\n        audit_rows(self.lab,day,self.rows[day])\n\n    def install",
            )
        else:
            code = replace(
                code,
                "from research.r20_medium.replay import Session",
                "from research.r20_medium._v28 import Session",
            )
            code = replace(code, "lab.receipts[4:]", 'lab.receipts[s.base["count"]:]')
            if n == 256:
                code = replace(
                    code,
                    "from .source import CLOCK",
                    "from research.r20_wide_input.source import CLOCK",
                )
                code = replace(code, "meta[2] == 64", "meta[2] == 256")
        path.write_bytes(code.encode())
        name = "research." + mod + "._v28"
        spec = spec_from_file_location(name, path)
        module = module_from_spec(spec)
        module.audit_rows = audit_rows
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def lab(work, rows):
    # 27 selects the V27 deployment order and code-page transport, shared by V28.
    # The receipts below independently require version 28 on each signed claim.
    staged = delivery.delivery(work, 27, rows)

    class Lab(staged):
        interrupted = False

        def push(self, name, method, *args, **kw):
            result = super().push(name, method, *args, **kw)
            if method == "stage" and not self.interrupted:
                self.interrupted = True
                head = self.call(NAME, "latest")
                actor = 3 - kw["seat"]
                self.push(
                    NAME, "stage", *args, refused="AlreadyInstalled()", seat=actor
                )
                self.push(
                    NAME,
                    "install",
                    20746,
                    rows[20746],
                    refused="MissingPage()",
                    seat=actor,
                )
                check(
                    self.call(NAME, "latest") == head
                    and self.call(NAME, "table", 20746) == bytes(192),
                    "interruption changed authority",
                )
            return result

    return Lab


def reference_digest(result):
    keys = (
        "action",
        "seat",
        "preview",
        "refused",
        "accepted",
        "size",
        "calldata",
        "gas",
    )
    rows = [[r[k] for k in keys] for r in result["receipts"]]
    data = [rows, result["runtime"], result["history"], result["eligibility"]]
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def verify_receipts(result, loaded, n, route, reference):
    check(len(result["history"]) == len(result["eligibility"]) == 23, "receipt count")
    for r in result["history"]:
        s = r["slot"]
        check(
            r["observed"] == observed(loaded.frames[s - 1], loaded.frames[s + 15], 28),
            "wrong observation",
        )
    rows = result["receipts"]
    staged = [r for r in rows if r["action"] == NAME + ".stage" and r["accepted"]]
    check(
        len(staged) == n // 32 and {r["seat"] for r in staged} == {1, 2},
        "unexpected page set or senders",
    )
    if n == 64:
        delivery.load(reference / "summary.json", delivery.PIN)
        prior = parse((reference / (route + "-26.json")).read_bytes())
        check(
            reference_digest(prior)
            == parse((Path(__file__).with_name("v26.json")).read_bytes())[route],
            "wrong V26 baseline",
        )
        live = rows[len(MODULES) + 1 + len(staged) + 2 :]
        for a, b in zip(prior["receipts"][4:], live, strict=True):
            check(
                all(
                    a[k] == b[k]
                    for k in (
                        "action",
                        "seat",
                        "preview",
                        "refused",
                        "accepted",
                        "size",
                        "calldata",
                    )
                ),
                "changed V26 call",
            )
        for a, b in zip(prior["history"], result["history"], strict=True):
            check(dict(a, observed=b["observed"]) == b, "changed native claim")
        check(
            prior["eligibility"] == result["eligibility"],
            "different duty or participation",
        )
    for r in rows:
        del r["simulationMs"], r["inclusionMs"]
    ok = [r for r in rows if r["accepted"]]
    calls = [r for r in ok if r["action"] == NAME + ".advance"]
    check(
        all(r["gas"] <= 16000000 and r["size"] <= 125000 for r in rows),
        "resource envelope",
    )
    return {
        "accepted": totals(ok),
        "rejected": totals([r for r in rows if not r["accepted"]]),
        "deployments": totals(rows[: len(MODULES) + 1]),
        "pages": totals(staged),
        "charges": result["charges"],
        "peak": max(r["gas"] for r in ok),
        "peakUpdate": max(r["gas"] for r in calls),
        "handovers": [[r["action"], r["gas"], r["size"]] for r in ok[-6:]],
        "history": sha256(
            json.dumps(result["history"], sort_keys=True).encode()
        ).hexdigest(),
    }


def run(archive, build, work, reference, n, offsets):
    dependencies()
    work = work.resolve()
    check(
        not any(
            work.is_relative_to(p.resolve()) for p in (ROOT, archive, build, reference)
        ),
        "separate scratch required",
    )
    work.mkdir()
    reserve(work)
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    out = build / "lab/work/foundry-out"
    spec = verify(build, n)
    if n == 64:
        source = original
    else:
        from research.r20_wide_input import source

        expected = parse(Path(__file__).with_name("origin.json").read_bytes())
        pinned = source.pins(n)
        check(
            all(
                expected[k] == pinned[k]
                for k in ("profile", "closed", "blocks", "bootstrap")
            )
            and expected["anchor"] == pinned["anchorRoot"],
            "unrecognized sealed archive",
        )
    loaded = source.load(archive)
    check(
        loaded.pin.hex() == profile(n)
        and all(len(v) == n for v in loaded.rows.values()),
        "wrong source",
    )
    script = adapt(work, n)
    print("loaded", len(loaded.frames), len(loaded.final), flush=True)
    details = {"build": spec, "plans": loaded.plans, "cases": {}}
    for offset in offsets:
        runs = []
        for reuse in (True, False):
            label = ("reuse" if reuse else "full") + "-" + str(offset)
            print(label, flush=True)
            case = work / label
            case.mkdir()
            script.Lab = lab(case, loaded.rows)
            with patch.object(harness, "artifact", delivery.artifact):
                result = script.run(loaded, out, reuse, offset)
            check(
                all(
                    result["runtime"][k] == "0x" + row["runtime"]
                    for k, row in spec["sizes"].items()
                ),
                "runtime mismatch",
            )
            stats = verify_receipts(result, loaded, n, label, reference)
            result.update(version=28, profile=label)
            save(case / "run.json", result)
            runs.append(result)
            details["cases"][label] = stats
            print(label, stats["accepted"], stats["peakUpdate"], flush=True)
            reserve(work)
        script.compare(runs[1], runs[0])
    digest = save(work / "summary.json", details)
    print("summary", digest, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("reference", type=Path)
    cli.add_argument("n", choices=(64, 256), type=int)
    cli.add_argument("--offset", choices=(8, 16), type=int)
    arg = cli.parse_args()
    run(
        arg.archive,
        arg.build,
        arg.work,
        arg.reference,
        arg.n,
        [arg.offset] if arg.offset else (16, 8),
    )
