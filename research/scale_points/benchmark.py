"""Matched PageVote and UnitVote receipts on a fresh, local Prague chain.

Omit ROWS for the checked-in six-key sample. The optional larger histories
must be closed, synthetic, native exports. No RPC option or external signer.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import ZERO, check, hx, raw, word
from tools.r19 import scale_roster as roster, scale_vote as original
from tools.r19.daily_cost import chain
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import Lab

from . import economics, measure, rollover, sample

# Action, complete input hash, gas and input bytes in local receipt order.
# These pins compare a reproduction. They confer no authority on a roster.
REFERENCE = {
    6: "036afe92f10c25234506cd4cc3a83acad083bbe41aab83633ba60f85010d6edd",
    1000: "3aed467ea94a7127625913a46b1b340fe0bb820f50f920b38769354487e01a94",
    11781: "7998b134d23ee51eb576465f5bd693b5dcfa013489107d0bb11c8241050a2dc6",
    13796: "ca14749f6e67631198895d46516cd91bdd76283333036f556422d88efeae3d0f",
}


def fixture(rows):
    small, mixes, ballots = sample.load()
    if rows is None:
        return small, mixes, ballots, keccak(b"PageVote.sample.replacement")
    profile = roster.load(rows)
    mixes, _ = roster.validate(profile, rows)
    ballots = {s: roster.read(rows / f"{s+1}.json") for s in original.DUTIES}
    return profile, mixes, ballots, raw(small.entries[0]["keyId"])


def refusals(lab, checks):
    """Local simulations only. Refusals do not enter the paid receipt comparison."""
    def reject(name, error, method, *args):
        data = calldata(lab.artifacts[name], method, *args)
        tx = dict(to=lab.addresses[name], data=data, gas=hex(16_000_000), **{"from": lab.users[2]})
        lab.rpc("eth_call", tx, "latest", expected_error=hx(keccak((error + "()").encode())[:4]))
        checks.append(f"{name}.{method} {error}")

    return reject


def populate(lab, profile, reject):
    name = measure.NAME
    lab.push(roster.NAME, "constructor", profile.network, profile.root, profile.size)
    lab.push(name, "constructor", lab.addresses[roster.NAME])
    first = measure.points(profile.entries[:measure.PAGE])
    reject(name, "BadRoster", "append", 0, first)
    roster.populate(lab, profile)
    reject(name, "Incomplete", "points", 0)
    reject(name, "BadOffset", "append", 1, first)
    reject(name, "BadKey", "append", 0, first[144:288] + first[:144] + first[288:])
    bad = bytearray(first)
    bad[49] ^= 1
    reject(name, "InvalidPoint", "append", 0, bytes(bad))
    if profile.size > measure.PAGE:
        # Reconnect after the first page and verify the authenticated prefix.
        lab.push(name, "append", 0, first, seat=1, preview=2)
        lab.receipts[-1].update(offset=0, keys=measure.PAGE)
        reject(name, "Incomplete", "points", 0)
    measure.bind(lab, profile)
    reject(name, "BadOffset", "append", 0, first)


def compare_votes(lab, profile, mixes, ballots, rows, reject):
    name = measure.NAME
    for epoch in (7, 8):
        roster.prepare(lab, profile, epoch, mixes[epoch])
    original.deploy(lab)
    if rows is None:
        baseline = {s: original.submit(lab, profile, row, mixes[s//8]) for s, row in ballots.items()}
    else:
        baseline = original.verify(lab, profile, rows)

    for slot, row in ballots.items():
        item = raw(row["votes"][0]["encoded"], None)
        reject(name, "Incomplete", "checked", mixes[slot//8], item)

    p = original.packet(profile, ballots[65], mixes[8])
    indices = roster.indices(profile, p.slot, p.seed)
    wrong = indices[2:4] + indices[:2] + indices[4:] if len(indices) > 2 else b"\xff\xff"
    reject(name, "BadCommittee", "verify", p.seed, p.item, p.affine, wrong)
    reject(name, "MissingDuty", "verify", mixes[7], p.item, p.affine, indices)
    reject(name, "BadItem", "verify", p.seed, p.item[:120] + ZERO + p.item[152:], p.affine, indices)
    first = ballots[65]["votes"][0]["counts"].index(1)
    pos = 158 + 2 * first
    twice = p.item[:pos] + b"\0\2" + p.item[pos+2:]
    reject(name, "BadSignature", "verify", p.seed, twice, p.affine, indices)
    reject(name, "Incomplete", "checked", p.seed, twice)
    reject(name, "InvalidPoint", "verify", p.seed, p.item, p.affine[:-1], indices)

    def deliver():
        if rows is None:
            return {s: measure.submit(lab, profile, row, mixes[s//8]) for s, row in ballots.items()}
        return measure.verify(lab, profile, rows)

    check(deliver() == baseline, "different participant counts")
    before = len(lab.receipts)
    measure.bind(lab, profile)
    check(deliver() == baseline and len(lab.receipts) == before, "duplicate delivery")
    reject(name, "AlreadyVerified", "verify", p.seed, p.item, p.affine, indices)
    reject(name, "Incomplete", "checked", mixes[7], p.item)
    reject(name, "Incomplete", "checked", p.seed, twice)
    check(lab.call(name, "checked", p.seed, p.item) == word(p.participants), "lost verified vote")
    return baseline


def fingerprint(receipts):
    """Commit to each action, exact calldata hash and receipt totals without timing or block hashes."""
    rows = [(r["action"], r["calldata"], r["gas"], r["size"]) for r in receipts]
    return sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def run(artifacts, rows=None, *, receipts=False, pinned=False):
    profile, mixes, ballots, replacement = fixture(rows)
    checks = []
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        reject = refusals(lab, checks)
        populate(lab, profile, reject)
        counts = compare_votes(lab, profile, mixes, ballots, rows, reject)
        result = rollover.compare(lab, profile, replacement, reject)
        costs = economics.compare(lab.receipts, full=rows is not None)
        report = dict(size=profile.size, network=hx(profile.network), root=hx(profile.root),
                      ordered=hx(lab.call(measure.NAME, "ordered")), participants=counts,
                      receiptSha256=fingerprint(lab.receipts), rollover=result, costs=costs, refused=checks)
        if pinned:
            check(REFERENCE.get(profile.size) == report["receiptSha256"], "different reference measurements")
        if receipts:
            report["receipts"] = lab.receipts
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("rows", type=Path, nargs="?")
    parser.add_argument("--check", action="store_true", help="require the exact reference receipt digest")
    parser.add_argument("--receipts", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.artifacts, args.rows, receipts=args.receipts, pinned=args.check), indent=2))
