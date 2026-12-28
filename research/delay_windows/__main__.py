"""Measure two local delivery policies over one or more sealed proofclock prefixes."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .archive import check, load, read
from .measure import compare_receipt, measure, timeline
from .policies import V1, DELAYED


def analyze(history, receipt=None, max_age=51):
    samples = timeline(history)
    v1 = measure(history, V1, samples, max_age)
    delayed = measure(history, DELAYED, samples, max_age)
    seal = history.seal
    overview = dict(seal={k: seal[k] for k in ("height", "actualSlot", "historySha256", "recordList", "nativeEvidence")},
                    thresholds=dict(selectionAgeSlots=max_age, supportAgeSlots=3, durableLagEpochs=3,
                                    durableLagSlots=24, slotSeconds=30),
                    slotEvents=Counter(s["event"] for s in samples.values()), missingBlockSlots=sum(
                        s["block"] is None for s in samples.values()),
                    nativeRecords=len(history.records), policies={})
    per_record = {}
    for name, policy in ((V1, v1), (DELAYED, delayed)):
        overview["policies"][name] = {key:v for key,v in policy.items() if key != "records"}
        for r in policy["records"]:
            per_record.setdefault(r["epoch"], {})[name] = r
    overview["delayedOnly"] = [e for e, pair in per_record.items()
                               if pair[V1]["result"] != "eligible" and pair[DELAYED]["result"] == "eligible"]
    overview["v1Only"] = [e for e, pair in per_record.items()
                          if pair[V1]["result"] == "eligible" and pair[DELAYED]["result"] != "eligible"]
    overview["skippedSelected"] = {e:r["slot"] for e,r in history.records.items() if r["slot"] != 8*e}
    overview["unrealizedBetweenRecords"] = [e for e in range(min(per_record), max(per_record)) if e not in per_record]
    if receipt is not None:
        overview["receipt"] = compare_receipt(history, delayed, receipt)
    return overview, per_record, samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", nargs="+", type=Path, help="Sealed directory with archive, evidence and verified.json")
    parser.add_argument("--receipt", type=Path, help="Optional later-03 receipt bundle covered by all prefixes")
    parser.add_argument("--max-age-slots", type=int, default=51, help="Selection age for both screens, default 51")
    parser.add_argument("--out", required=True, type=Path, help="Fresh, private sibling output directory")
    args = parser.parse_args()
    root = args.out.resolve()
    check(args.max_age_slots >= 0 and not root.exists(), "Use a nonnegative limit and a new output")
    for prefix in args.prefix:
        check(not root.is_relative_to(prefix.resolve()), "Output would change a sealed input")
    receipt = read(args.receipt) if args.receipt else None
    for i, prefix in enumerate(args.prefix, 1):
        overview, rows, samples = analyze(load(prefix), receipt, args.max_age_slots)
        dest = root / f"{i:02d}-slot-{len(samples)}"
        dest.mkdir(parents=True)
        for file, data in (("summary", overview), ("records", rows)):
            (dest/f"{file}.json").write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
        with (dest/"slots.jsonl").open("w", encoding="utf-8") as f:
            for sample in samples.values():
                print(json.dumps(sample, separators=(",",":")), file=f)
        print(json.dumps(dict(slot=len(samples), native=len(rows), eligible={
            name:policy["counts"]["eligible"] for name,policy in overview["policies"].items()})))


if __name__ == "__main__":
    main()
