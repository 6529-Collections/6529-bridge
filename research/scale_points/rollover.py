"""Synthetic day-20747 weight changes with a fixed key order or one new ID."""

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import ZERO, check, h, hx, raw, word
from tools.r19 import population, scale_roster

from . import measure

NAME = "WeightRoll"
DAY = scale_roster.DAY + 1
ROW = population.ROW


def weighted(packed):
    """Extend the active weighted reference tree to the local UnitRoster bound."""
    size, rest = divmod(len(packed), ROW)
    check(not rest and 0 < size <= scale_roster.LIMIT, "wrong weighted count")
    nodes, prefix, previous = [], [0], None
    for pos in range(0, len(packed), ROW):
        key, owner, weight, flags = population.entry(packed[pos:pos+ROW])
        check(previous is None or previous < key, "wrong key order")
        check(flags == 2 and weight > 0, "wrong active row")
        nodes.append((h("ChainRosterLeaf.v1", key, owner, weight, 0, 1), weight))
        previous = key
        prefix.append(prefix[-1] + weight)
    check(prefix[-1] < 2**64, "weight overflow")
    levels = [nodes]
    while len(nodes) > 1:
        next_level = []
        for i in range(0, len(nodes), 2):
            left = nodes[i]
            if i + 1 == len(nodes):
                next_level.append(left)
            else:
                right = nodes[i+1]
                next_level.append((h("MerkleSumNode.v1", *left, *right), left[1] + right[1]))
        nodes = next_level
        levels.append(nodes)
    top, total = nodes[0]
    header = DAY, size, top, total, total, 0
    preimage = keccak(b"6529.ChainRosterRoot.v1") + word(DAY) + word(size) + top + word(total) * 2 + ZERO
    view = population.Roster(keccak(preimage), header, preimage, packed, prefix, levels)
    if size <= population.MAX_KEYS:
        check(view == population.roster(DAY, packed), "different reference weighted tree")
    return view


def changed(profile, replacement=None):
    """Change every weight. Optionally substitute one distinct ID and restore sorted order."""
    rows = []
    for i in range(profile.size):
        row = profile.packed[i*ROW:(i+1)*ROW]
        check(row[64:] == (1).to_bytes(8, "big") + b"\x02", "expected active unit weights")
        rows.append(row[:64] + (2 + i % 7).to_bytes(8, "big") + row[72:])
    if replacement is not None:
        check(len(replacement) == 32 and all(r[:32] != replacement for r in rows), "expected a new key")
        rows[-1] = replacement + rows[-1][32:]
        rows.sort()
    return weighted(b"".join(rows))


def segments(view):
    if view.size <= population.CHUNK:
        yield 0, view.packed, b""
    else:
        yield from view.segments()


def scan(lab, view, reuse, *, changed_key=False, reject=None):
    """Record successful metadata receipts. The changed-key control stops at the last call."""
    check(not changed_key or (reuse and reject is not None), "missing changed-key checks")
    digest = ZERO
    for start, rows, path in segments(view):
        end = start + len(rows) // ROW
        done = end == view.size
        args = view.root, reuse, start, rows, path
        if done and changed_key:
            reject(NAME, "ChangedOrder", "append", *args)
            check(lab.call(NAME, "reusable", view.root) == word(0), "incorrect changed-key reuse")
            reject(NAME, "Unavailable", "points", view.root, 0)
            return
        seat = 1 + (start // population.CHUNK) % 2
        answer, logs = lab.push(NAME, "append", *args, seat=seat, preview=3-seat)
        lab.receipts[-1].update(offset=start, keys=end-start, reuse=reuse, changedKey=changed_key)
        if reuse:
            digest = measure.order((view.row(i)[:32] for i in range(start, end)), digest)
        status = decode(["bytes32", "bytes32", "uint64", "uint32"], lab.call(NAME, "progress", view.root, reuse))
        check(answer == word(int(done)) and not logs and status == (view.row(end-1)[:32], digest, view.prefix[end], end),
              "different segment progress")
        check(lab.call(NAME, "reusable", view.root) == word(int(done and reuse)), "incorrect readiness")


def compare(lab, profile, replacement, reject):
    """Measure equal openings and check every source and reused coordinate byte."""
    original = measure.order(raw(e["keyId"]) for e in profile.entries)
    valid, replaced = changed(profile), changed(profile, replacement)
    check(valid.root != replaced.root and valid.header[3:] == replaced.header[3:], "different control totals")
    lab.push(NAME, "constructor", lab.addresses[measure.NAME])
    check(lab.call(NAME, "originalOrder") == original and lab.call(NAME, "size") == word(profile.size),
          "different source point commitment")
    reject(NAME, "Unavailable", "points", valid.root, 0)
    start, rows, path = next(segments(valid))
    reject(NAME, "BadProof", "append", replaced.root, True, start, rows, path)
    reject(NAME, "BadProof", "append", valid.root, True, start, rows, path + ZERO)
    reject(NAME, "BadRoster", "append", valid.root, True, start, rows[:-1] + b"\1", path)
    scan(lab, valid, False)
    reject(NAME, "Unavailable", "points", valid.root, 0)
    scan(lab, valid, True)
    scan(lab, replaced, True, changed_key=True, reject=reject)
    for page, pos in enumerate(range(0, profile.size, measure.PAGE)):
        expected = b"".join(raw(e["uncompressed"], 96) for e in profile.entries[pos:pos+measure.PAGE])
        before, = decode(["bytes"], lab.call(measure.NAME, "points", page))
        after, = decode(["bytes"], lab.call(NAME, "points", valid.root, page))
        check(before == expected == after, "different reused public points")
    end_page = (profile.size + measure.PAGE - 1) // measure.PAGE
    reject(measure.NAME, "BadOffset", "points", end_page)
    reject(NAME, "BadOffset", "points", valid.root, end_page)
    return dict(day=DAY, metadataRoot=hx(valid.root), changedRoot=hx(replaced.root),
                weight=valid.header[3], pointsMatched=profile.size, changedKeyRefused=True)
