"""Mount a PageVote on the local unit roster and compare its native vote results.

The caller must authenticate the roster, epoch seeds, included votes and finality.
For the measured Prague experiment run research.scale_points.benchmark.
"""

from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import ZERO, check, hx, number, raw, word
from tools.r19 import scale_roster as roster, scale_vote as original

NAME = "PageVote"
PAGE = 200


def order(ids, initial=ZERO):
    """Key order only, independent of weight, account, day or transport chunking."""
    value = initial
    for key in ids:
        check(len(key) == 32, "wrong key ID size")
        value = keccak(value + key)
    return value


def points(entries):
    return b"".join(raw(e["pubkey"], 48) + raw(e["uncompressed"], 96) for e in entries)


def bind(lab, profile):
    """Resume a factory-created or standalone PageVote already registered with this Lab."""
    check(lab.call(roster.NAME, "complete") == word(1), "incomplete unit roster")
    for method, expected in (
        ("roster", raw(lab.addresses[roster.NAME], 20).rjust(32, b"\0")),
        ("network", profile.network),
        ("root", profile.root),
        ("size", word(profile.size)),
    ):
        check(lab.call(NAME, method) == expected, "different page " + method)
    offset = number(lab.call(NAME, "next"))
    check(offset == profile.size or (offset < profile.size and offset % PAGE == 0), "wrong page position")
    digest = order(raw(e["keyId"]) for e in profile.entries[:offset])
    check(lab.call(NAME, "ordered") == digest, "different cached key order")
    for start in range(offset, profile.size, PAGE):
        batch = profile.entries[start:start + PAGE]
        seat = 1 + (start // PAGE) % 2
        answer, logs = lab.push(NAME, "append", start, points(batch), seat=seat, preview=3-seat)
        lab.receipts[-1].update(offset=start, keys=len(batch))
        digest = order((raw(e["keyId"]) for e in batch), digest)
        check(not answer and not logs and lab.call(NAME, "ordered") == digest
              and lab.call(NAME, "next") == word(start + len(batch)), "different page result")
    return lab.addresses[NAME]


def deploy(lab, profile):
    """Standalone convenience. A factory-pinned integration should call bind instead."""
    lab.push(NAME, "constructor", lab.addresses[roster.NAME])
    return bind(lab, profile)


def submit(lab, profile, row, seed_mix):
    """Only a complete ballot returns a result. A second delivery uses checked()."""
    ballot = original.packet(profile, row, seed_mix)
    seed, item = ballot.seed, ballot.item
    expected = word(ballot.participants)
    if lab.call(NAME, "verified", seed, item) == word(0):
        indices = roster.indices(profile, ballot.slot, seed)
        seat = 1 + ballot.slot % 2
        answer, logs = lab.push(NAME, "verify", seed, item, ballot.affine, indices, seat=seat, preview=3-seat)
        check(answer == expected and len(logs) == 1, "different aggregate result")
        event, = logs
        check(event["address"] == lab.addresses[NAME]
              and event["topics"] == [original.VERIFIED, hx(seed), hx(keccak(item)), hx(ballot.digest)]
              and event["data"] == hx(answer), "different verified event")
        lab.receipts[-1].update(slot=ballot.slot, participants=ballot.participants,
                                digest=hx(ballot.digest), itemHash=hx(keccak(item)), itemBytes=len(item))
    check(lab.call(NAME, "checked", seed, item) == expected, "different cached vote")
    return ballot.participants


def verify(lab, profile, rows):
    """Drop-in equivalent of scale_vote.verify for the nine observed scale ballots."""
    def read(height):
        if isinstance(rows, (Path, str)):
            return roster.read(Path(rows) / f"{height}.json")
        return rows[height]

    counts = {}
    duty = read(63)
    for slot in original.DUTIES:
        row = read(slot + 1)
        check(duty["slot"] == slot and row["slot"] == slot + 1, "expected consecutive slots")
        missing = [i for i, count in enumerate(row["votes"][0]["counts"]) if count == 0]
        check(missing == ([0] if slot == 65 else []), "different native omission")
        counts[slot] = submit(lab, profile, row, raw(duty["seedMix"]))
        duty = row
    check(sum(counts[s] for s in range(64, 72)) == profile.size - 1, "wrong distinct epoch coverage")
    return counts
