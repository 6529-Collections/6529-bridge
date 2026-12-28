"""Compare the frozen PageVote and FastVote with identical inputs on one local Prague chain."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from eth_hash.auto import keccak
from pyblst import BlstP2Element

from finality.codec import ZERO, check, hx, raw
from research.scale_points import benchmark as source, economics, measure as pages
from tools.r19 import scale_roster as roster, scale_vote
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import Lab

from . import measure as fast

PAGE_CREATION = "0x7164d3bf7603b961d6545c4cc72c4ebf4d63e4238a182bfed4d9638c29b4e249"

# Each pair commits to the ordered action, calldata hash, gas and input
# length for each verifier, including the three synthetic controls.
REFERENCE = {
    6: ("05fa9906dc689a546df8b752947554977c900a8068007df61a9edeaf0c5a8ec7",
        "5ba75931c6e8faa1fb521d092d75275a396139dea65c1a837134e788f25dea59"),
    1000: ("0e9fb34299d6c0654495b8895f8f9f5722751a69469db1a6258ef823af531ad6",
           "ce35ed7e6fc99ca959be6e4f2e13ffb74103c6aa15eb7e6de5f59a0964d0553c"),
    11781: ("dcaeab4ec43fb251bfb6fa3a400d3f37e84be5134252016f56a3851c961e1808",
            "c9f631aca0c8b60a137dc28048f5c3a484f9d91c7c097b2fccfeefb5f6bf21f6"),
    13796: ("319035f8499283f6ef2e1923af4ac7fdb114fd1b1ef9987ea54b1d0521a01d3d",
            "51d814e74b6ffeabb23e44699c3e49352a98ce9b3228c97fb98ecf18a4b59c6b"),
}


def doubled(rpc, row):
    """Aggregate two copies of a public fixture signature without access to any signer.

    This synthetic control is never treated as a block or written to the native archive.
    Use the library's compressed result and the Prague G2 addition result as affine input.
    """
    vote, = row["votes"]
    sig = BlstP2Element.uncompress(raw(vote["signature"], 96))
    signature = (sig + sig).compress()
    point = raw(vote["uncompressed"], 192)
    g2 = b"".join(bytes(16) + point[p:p+48] for p in (48, 0, 144, 96))
    check(rpc("eth_chainId") == hex(31337), "expected local chain")
    result = raw(rpc("eth_call", dict(to=hx((13).to_bytes(20, "big")), data=hx(g2 + g2)), "latest"), 256)
    check(all(result[i:i+16] == bytes(16) for i in range(0, 256, 64)), "wrong G2 padding")
    affine = b"".join(result[p+16:p+64] for p in (64, 0, 192, 128))
    counts = [2*c for c in vote["counts"]]
    check(set(counts) <= {0, 2} and 2 in counts, "expected unit-count source")
    data = raw(vote["encoded"], None)[:158] + b"".join(c.to_bytes(2, "big") for c in counts) + signature
    return dict(row, votes=[dict(vote, counts=counts, signature=hx(signature),
                                  uncompressed=hx(affine), encoded=hx(data))])


def controls(lab, profile, ballot, mix, reject):
    """Use matching repeated-count inputs, then require rejection of unmatched counts."""
    p = scale_vote.packet(profile, ballot, mix)
    order = roster.indices(profile, p.slot, mix)
    synthetic = doubled(lab.rpc, ballot)
    repeat = scale_vote.packet(profile, synthetic, mix)
    check(p.digest == repeat.digest and p.participants == repeat.participants and p.item != repeat.item,
          "incorrect repeated-count control")
    active = [i for i, c in enumerate(ballot["votes"][0]["counts"]) if c]
    for api in (pages, fast):
        name = api.NAME
        reject(name, "Incomplete", "checked", mix, repeat.item)
        check(api.submit(lab, profile, synthetic, mix) == p.participants, "incorrect repeated count")
        lab.receipts[-1].update(control="doubled")
        reject(name, "AlreadyVerified", "verify", mix, repeat.item, repeat.affine, order)
        # The original signature cannot support a different count vector.
        for i, scalar in ((active[0], 2), (active[-1], 65535)):
            pos = 158 + 2*i
            changed = p.item[:pos] + scalar.to_bytes(2, "big") + p.item[pos+2:]
            check(changed != repeat.item, "expected distinct synthetic item")
            lab.push(name, "verify", mix, changed, p.affine, order, seat=2, refused="BadSignature()")
            lab.receipts[-1].update(control=f"changed-{scalar}")
            check(lab.call(name, "verified", mix, changed) == ZERO, "unverified count was retained")
        reject(name, "Incomplete", "checked", ZERO, p.item)
        reject(name, "BadCommittee", "verify", mix, p.item[:152] + b"\0\0" + p.item[154:], p.affine, order)
        reject(name, "BadCommittee", "verify", mix, repeat.item[:-1] + bytes([repeat.item[-1] ^ 1]),
               repeat.affine, b"\xff\xff" + order[2:])
        check(lab.call(name, "checked", mix, repeat.item) == lab.call(name, "checked", mix, p.item),
              "different participation after repeated-count controls")


def deliver(lab, api, profile, mixes, ballots, rows):
    if rows is None:
        return {s: api.submit(lab, profile, row, mixes[s//8]) for s, row in ballots.items()}
    return api.verify(lab, profile, rows)


def totals(records):
    setup = [r for r in records if not r["action"].endswith(".verify")]
    votes = [r for r in records if r["action"].endswith(".verify") and "control" not in r]
    controls = {r["control"]: r["gas"] for r in records if "control" in r}
    check(all(r["accepted"] for r in [*setup, *votes]) and len(controls) == 3, "different local receipts")
    return dict(setup=economics.summarize(setup), install=economics.summarize(setup[1:]),
                ballots=economics.summarize(votes), after63=economics.summarize(votes[1:]),
                controlGas=controls, receiptSha256=source.fingerprint(records),
                simulationMs=round(sum(r["simulationMs"] for r in votes), 3),
                inclusionMs=round(sum(r["inclusionMs"] for r in votes), 3))


def paired(receipts):
    def select(name):
        return [r for r in receipts if r["action"].startswith(name + ".")]

    original, candidate = select(pages.NAME), select(fast.NAME)
    columns = ("calldata", "size", "seat", "preview", "slot", "control", "participants",
               "digest", "itemHash", "accepted", "refused")
    for a, b in zip(original[1:], candidate[1:], strict=True):
        check(a["action"].split(".")[1] == b["action"].split(".")[1]
              and all(a.get(k) == b.get(k) for k in columns), "different input, sender or result")
        check(max(a["gas"], b["gas"]) <= 16_000_000, "over local gas bound")
    return {pages.NAME: totals(original), fast.NAME: totals(candidate)}


def run(artifacts, rows=None, *, reverse=False, receipts=False, pinned=False):
    profile, mixes, ballots, _ = source.fixture(rows)
    check(all(set(row["votes"][0]["counts"]) <= {0, 1} for row in ballots.values()),
          "expected binary counts in the native trial")
    checks = []
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        roster.deploy(lab, profile)
        for epoch in (7, 8):
            roster.prepare(lab, profile, epoch, mixes[epoch])
        for api in (pages, fast):
            api.deploy(lab, profile)
        reference = lab.artifacts[pages.NAME]
        check(hx(keccak(raw(reference["bytecode"]["object"], None))) == PAGE_CREATION, "different PageVote build")
        check(reference["abi"] == lab.artifacts[fast.NAME]["abi"], "different public interface")
        counts, elapsed = {}, {}
        for api in ((fast, pages) if reverse else (pages, fast)):
            start = perf_counter()
            counts[api.NAME] = deliver(lab, api, profile, mixes, ballots, rows)
            elapsed[api.NAME] = round((perf_counter() - start)*1000, 3)
            before = len(lab.receipts)
            check(deliver(lab, api, profile, mixes, ballots, rows) == counts[api.NAME]
                  and len(lab.receipts) == before, "duplicate native delivery")
        check(counts[pages.NAME] == counts[fast.NAME], "different participant counts")
        controls(lab, profile, ballots[65], mixes[8], source.refusals(lab, checks))
        measurements = paired(lab.receipts)
        if pinned:
            observed = tuple(measurements[api.NAME]["receiptSha256"] for api in (pages, fast))
            check(REFERENCE.get(profile.size) == observed, "different reference measurements")
        peak = max(len(row["votes"][0]["counts"]) for row in ballots.values())
        result = dict(size=profile.size, root=hx(profile.root), reverse=reverse, counts=counts[fast.NAME],
                      wallMs=elapsed, peakSignerBufferBytes={pages.NAME: 160*peak, fast.NAME: 256},
                      checked=measurements, refusals=checks)
        if rows is not None:
            result["gas"] = economics.project(*[
                (m["setup"]["gas"], m["ballots"]["gas"], m["after63"]["gas"])
                for m in measurements.values()
            ])
        if receipts:
            result["receipts"] = lab.receipts
        return result


def timing(trials):
    """Check like-for-like receipts before reporting three-run medians."""
    check([trial["reverse"] for trial in trials] == [False, True, False], "wrong trial order")
    result = {k: v for k, v in trials[0].items() if k not in ("reverse", "wallMs", "checked", "receipts")}
    check(all(t[k] == v for k, v in result.items() for t in trials), "different trial inputs")
    result["measurements"] = {}
    for api in (pages, fast):
        name = api.NAME
        series = [t["checked"][name] for t in trials]
        fields = ("simulationMs", "inclusionMs")
        costs = {k: v for k, v in series[0].items() if k not in fields}
        check(all(s[k] == v for k, v in costs.items() for s in series), "different verifier receipts")
        wall = [t["wallMs"][name] for t in trials]
        durations = {k: median(s[k] for s in series) for k in fields}
        durations["wallMs"] = median(wall)
        result["measurements"][name] = dict(**costs, median=durations, wallSamplesMs=wall)
    if "receipts" in trials[0]:
        result["receipts"] = [t["receipts"] for t in trials]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("rows", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reverse", action="store_true", help="measure FastVote first")
    mode.add_argument("--timing", action="store_true", help="three fresh chains with the second order reversed")
    parser.add_argument("--check", action="store_true", help="require exact reference receipt digests")
    parser.add_argument("--receipts", action="store_true")
    args = parser.parse_args()
    order = [False, True, False] if args.timing else [args.reverse]
    trials = [run(args.artifacts, args.rows, reverse=x, receipts=args.receipts, pinned=args.check) for x in order]
    print(json.dumps(timing(trials) if args.timing else trials[0], indent=2))
