"""Independently import the closed month or year with the pinned native client."""

import argparse
import json
import subprocess
import time
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_history import audit
from tools.r19.compact import leaf
from tools.r19.sepolia import raw

from .archive import prepare, read, save, write
from .build import REVISION, SOURCE, reader


def matches(name, supplied, derived):
    if supplied == derived:
        return True
    # The originating profile adds 0x to the release digest. All other
    # fields must match. Files other than profile.json must be byte-exact.
    check(name == "rows/profile.json", "different " + name)
    old, new = json.loads(supplied), json.loads(derived)
    old["releaseSha256"] = old["releaseSha256"].removeprefix("0x")
    new["releaseSha256"] = new["releaseSha256"].removeprefix("0x")
    check(old == new, "different native profile")
    return False


def compare(source, result):
    counts = {"files": 0, "byteExact": 0}
    for name in ("rows", "openings"):
        for f in sorted((source / name).iterdir()):
            key = name + "/" + f.name
            counts["byteExact"] += matches(key, read(f), read(result / key))
            counts["files"] += 1
    check(counts["files"] > 0, "no projections")
    return counts


def validate(rows, anchor, pin):
    s = json.loads(read(rows / "summary.json"))
    for key in ("head", "height", "finalizedRoot", "finalizedEpoch", "finalizedHeight", "recordSha256"):
        check(s[key] == pin[key], "different native " + key)
    check(s["readPortMatched"] is True and s["reopenedMemoryStoreMatched"] is True, "native restart")
    check(s["network"] == anchor["network"] and s["genesis"] == anchor["genesisRoot"], "different chain")
    check(s["activatedRoot"] == s["scheduleRoot"] == anchor["fullSchedule"], "different schedule")
    check(s["observedRecords"] == pin["height"] // 8 - 3, "final record count")
    check(s["tdhDaysSupplied"] == list(range(20746, 21113)), "missing day inputs")
    return s


def leaves(path, a, summary, expected):
    before = raw(a["genesisRoot"])
    out = bytearray()
    for h in range(1, summary["height"] + 1):
        row = json.loads(read(path / "rows" / f"{h}.json"))
        check(row["height"] == row["slot"] == h and raw(row["parent"]) == before, "parent or height")
        check(row["timeMs"] == a["firstNativeMs"] + h * a["slotMs"], "native time")
        check(row["day"] == 20746 + h // 288 and row["rule"] == min(18, 1 + h // 288), "schedule")
        check(raw(row["raw"]) == read(path / "archive/blocks" / f"{h}.bin"), "signed evidence")
        before = raw(row["root"])
        out.extend(leaf(row))
    check(before == raw(summary["head"]) and sha256(out).hexdigest() == expected, "different history leaves")
    write(path / "leaves.bin", out)


def run(public, validator, work, which):
    public = public.resolve(strict=True)
    validator = validator.resolve(strict=True)
    work = work.resolve()
    roots = (Path(__file__).resolve().parents[2], public, validator)
    check(not any(work.is_relative_to(p) for p in roots), "use a separate work directory")
    work.mkdir(parents=True, exist_ok=False)
    report, anchor, pin = prepare(public, work, which)
    exe = reader(validator, work / "build")
    path = work / which
    rows = path / "rows"
    arc = path / "archive"
    start = time.monotonic()
    with (work / "native.log").open("xb") as log:
        subprocess.run(
            [exe, "--slot-ms", "300000", arc, arc / "PIN-descendant.json", rows],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            check=True,
        )
    elapsed = time.monotonic() - start
    summary = validate(rows, anchor, pin)
    _, leaf_sha, records_sha, _ = audit.PINS[which]
    check(audit.digest(rows / "records.jsonl") == records_sha, "different list of realized records")
    leaves(path, anchor, summary, leaf_sha)
    counts = compare(public / which, path)
    check(audit.inventory(public / which) == report["inventorySha256"], "inputs changed during import")
    outcome = {
        "snapshot": which,
        "validator": REVISION,
        "readerSource": SOURCE,
        "readerBinary": audit.digest(exe),
        "readerSeconds": round(elapsed, 3),
        "history": pin,
        "leavesSha256": leaf_sha,
        "recordsSha256": records_sha,
        "records": summary["observedRecords"],
        "projection": counts,
        "inventorySha256": report["inventorySha256"],
    }
    save(work / "verified.json", outcome)
    print(json.dumps(outcome, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path, help="closed synthetic export including bootstrap inputs")
    parser.add_argument(
        "validator", type=Path, help="local Git checkout containing the pinned reader revision"
    )
    parser.add_argument(
        "work", type=Path, help="fresh private directory outside both checkouts and the input"
    )
    parser.add_argument("which", choices=tuple(audit.PINS))
    args = parser.parse_args()
    run(args.public, args.validator, args.work, args.which)


if __name__ == "__main__":
    main()
