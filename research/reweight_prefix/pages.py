"""Exact native weighted pages with the full immutable old membership."""

from eth_abi import decode

from reader.codec import check, u
from research.many_prefix import pages as large
from research.thousand_prefix import pages as small
from research.thousand_prefix.window import ZERO
from tools.r19.compact import hx


def _codec(n):
    return small if n == 1000 else large


def stable(old, new):
    check(len(old) == len(new) and len(old) in (1000, 2000, 4096), "different electorate")
    for before, after in zip(old, new, strict=True):
        check(before[:-1] == after[:-1] and before[1] is True and before[2] is False
              and before[-1] > 0 and after[-1] > 0, "changed native membership")


def weight_pages(old, new, root):
    stable(old, new)
    for offset, _, proof in _codec(len(new)).pages(new, 20747, root):
        page = b"".join(u(row[-1]) for row in new[offset:offset + 128])
        yield offset, page, proof


def flip(data, i):
    return data[:i] + bytes([data[i] ^ 1]) + data[i+1:]


def old_controls(win, old, root):
    offset, page, proof = next(_codec(len(old)).pages(old, 20746, root))
    for i, error in ((0, "BadSeat()"), (80, "BadProof()"), (120, "BadSeat()"), (121, "BadSeat()")):
        win.refuse(error, "openRoster", 20746, offset, flip(page, i), proof)


def _controls(win, old, new, root, weights, proof):
    check(win.read("authorized", 20747) == root, "unauthorized successor")
    codec = _codec(len(new))
    _, full, _ = next(codec.pages(new, 20747, root))
    win.refuse("BadPage()", "openRoster", 20747, 0, full, proof)
    win.refuse("BadPage()", "openRoster", 20747, 0, weights[:-1], proof)
    win.refuse("BadPage()", "openRoster", 20747, 128, weights, proof)
    win.refuse("BadProof()", "openRoster", 20747, 0, b"".join(u(r[-1]) for r in old[:128]), proof)
    win.refuse("BadProof()", "openRoster", 20747, 0, flip(weights, 6), proof)
    for i in (7, 15, 16, len(proof) - 1):
        win.refuse("BadProof()", "openRoster", 20747, 0, weights, flip(proof, i))
    # A different last account changes another page's membership. Its native
    # proof for the identical first weights cannot open to the authorized root.
    other = list(new)
    other[-1] = (flip(new[-1][0], 0), *new[-1][1:])
    wrong_root = codec.tree(other, 20747)[0]
    _, _, wrong_proof = next(codec.pages(other, 20747, wrong_root))
    check(wrong_root != root and wrong_proof != proof, "unchanged other list")
    win.refuse("BadProof()", "openRoster", 20747, 0, weights, wrong_proof)
    check(win.lab.call("SeatBook", "progress", 20747) == ZERO, "premature page")


def update(win, old, new, root):
    expected, totals, _, _ = _codec(len(new)).tree(new, 20747)
    check(root == expected, "unrelated native successor")
    for j, (offset, weights, proof) in enumerate(weight_pages(old, new, root)):
        if not j:
            _controls(win, old, new, root, weights, proof)
        events = win.post("openRoster", 20747, offset, weights, proof, seat=2 - j % 2)
        if not j:
            win.refuse("BadPage()", "openRoster", 20747, offset, weights, proof)
        next_pos = offset + len(weights) // 8
        check(int.from_bytes(win.lab.call("SeatBook", "progress", 20747), "big") == next_pos, "wrong next row")
        actual = decode(["bytes32", "uint256", "uint64", "uint64", "uint64"], win.read("roster", 20747))
        if next_pos < len(new):
            check(not events and actual == (ZERO, 0, 0, 0, 0), "early close")
            win.refuse("NotReady()", "activeWeights", 20747)
        else:
            check(actual == (root, len(new), *totals) and events == [("opened", 20747, hx(root), *totals)],
                  "wrong native successor or weighted totals")
