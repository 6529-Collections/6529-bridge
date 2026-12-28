"""Rebuild three SDK claims and the direct 2531 -> 2741 link from a closed synthetic replay."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from tools.r19 import compact_walk, delay_pair, delayed
from tools.r19.compact import read
from tools.r19.sepolia import raw

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "handover"
PIN = "d2c4283a5201a54015a028b83ae69b40cab75caf2b3f3ac48833020d24e6de4a"
HISTORY = "281acaf5e6231dc449551a692a6eaf8a37d2a171a55ef3c0b1ea15a07f9e6f7e"
TIMELINE = "8ff3c90dafc3225504c0f847e87464e0f5c649501f0dde47d86c5c0da10adec0"
WALLET = "0x7a108fa28e2ed10e39fbee919b8a36d829026ebd"


def digest(data):
    return sha256(data).hexdigest()


def claim(builder, observed, wallets, report):
    q = report["query"]
    epoch, day = q["epoch"], q["day"]
    sample = read(observed / "samples" / f"{epoch}.json")
    check(
        q["status"] == "verified"
        and q["wallet"] == WALLET
        and builder.records[epoch]["root"] == q["root"]
        and delay_pair.record(builder, epoch) == raw(sample["record"])
        and digest(json.dumps(sample, sort_keys=True, separators=(",", ":")).encode()) == q["snapshotSha256"],
        "different observation",
    )
    data = (wallets / f"{day}.json").read_bytes()
    check(digest(data) == q["daySha256"], "different day file")
    [leaf] = [x for x in json.loads(data)["openings"] if x["wallet"] == WALLET]
    check(all(q[k] == v for k, v in leaf["standing"].items()), "different wallet standing")
    sample["leaf"] = {k: leaf[k] for k in ("standing", "index", "siblings")}
    return (json.dumps(sample, sort_keys=True, indent=2) + "\n").encode("ascii")


def inputs(prefix, openings, observed, wallets):
    pin = (prefix / "archive" / "PIN-descendant.json").read_bytes()
    check(digest(pin) == PIN and json.loads(pin)["historySha256"] == "0x" + HISTORY, "different branch")
    builder = delayed.Builder(prefix / "evidence", openings)
    meta, _, _ = compact_walk.index_export(builder)
    check(meta["historySha256"] == HISTORY and meta["slot"] == 3201 and meta["height"] == 2804, "different replay")
    timeline = (observed / "timeline.jsonl").read_bytes()
    check(digest(timeline) == TIMELINE, "different observer history")
    rows = [json.loads(line) for line in timeline.splitlines()]
    selected = [r for r in rows if r["event"] == "accepted" and r["epoch"] in (354, 362, 391)]
    check([r["transaction"]["end"] for r in selected] == [2477, 2531, 2741], "missing checkpoint")

    # The observed route took additional steps. Reconstruct the exact first
    # two fixture calls and bind the last step to 2531 instead of 2711.
    pair = delay_pair.parse(delay_pair.fixture(362).read_bytes(), 362)
    check(builder.payload(0, 354, set()) == delay_pair.predecessor(), "different authorization")
    check(builder.payload(2477, 362, {20746}) == pair[2], "different handover")
    result = {f"{r['epoch']}.json": claim(builder, observed, wallets, r) for r in selected}
    result["391.abi"] = builder.payload(2531, 391, {20746, 20747})
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("prefix", "openings", "observed", "wallets"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--output", type=Path, help="Write to a new directory. Otherwise compare the saved files.")
    args = cli.parse_args()
    files = inputs(args.prefix, args.openings, args.observed, args.wallets)
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        if args.output:
            with (args.output / name).open("xb") as f:
                f.write(data)
        else:
            check((FIXTURES / name).read_bytes() == data, f"different fixture {name}")
        print(name, len(data), digest(data))


if __name__ == "__main__":
    main()
