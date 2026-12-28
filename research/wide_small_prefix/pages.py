"""Exactly 32 native seats per opening, except for the final 16 of 2000."""

from eth_abi import decode

from reader.codec import check, u
from research.reweight_prefix.pages import stable
from research.many_prefix.pages import tree
from research.thousand_prefix.window import ZERO
from tools.r19.compact import hx

PAGE = 32


def pages(rows, day, expected):
    SIZE = len(rows)
    root, (_, active, first), levels, packed = tree(rows, day)
    check(root == expected, "unrelated public roster")
    for offset in range(0, SIZE, PAGE):
        k = offset // PAGE
        proof = u(active) + u(first)
        for level in levels[5:-1]:
            if (k ^ 1) < len(level):
                digest, weight = level[k ^ 1]
                proof += digest + u(weight)
            k //= 2
        check(len(proof) == (296 if SIZE == 4096 else 216 if offset == 1984 else 256), "different page depth")
        yield offset, packed[218 * offset:218 * (offset + PAGE)], proof


def weight_pages(old, new, root):
    stable(old, new)
    for offset, _, proof in pages(new, 20747, root):
        page = b"".join(u(row[-1]) for row in new[offset:offset + 32])
        yield offset, page, proof


def flip(data, i):
    return data[:i] + bytes([data[i] ^ 1]) + data[i+1:]


def old_controls(win, old, root):
    offset, page, proof = next(pages(old, 20746, root))
    for i, error in ((0, "BadSeat()"), (80, "BadProof()"), (120, "BadSeat()"), (121, "BadSeat()")):
        win.refuse(error, "openRoster", 20746, offset, flip(page, i), proof)


def _controls(win, old, new, root, weights, proof):
    check(win.read("authorized", 20747) == root, "unauthorized successor")
    _, full, _ = next(pages(new, 20747, root))
    win.refuse("BadPage()", "openRoster", 20747, 0, full, proof)
    win.refuse("BadPage()", "openRoster", 20747, 0, weights[:-1], proof)
    win.refuse("BadPage()", "openRoster", 20747, 32, weights, proof)
    win.refuse("BadProof()", "openRoster", 20747, 0, b"".join(u(r[-1]) for r in old[:32]), proof)
    win.refuse("BadProof()", "openRoster", 20747, 0, flip(weights, 6), proof)
    for i in (7, 15, 16, len(proof) - 1):
        win.refuse("BadProof()", "openRoster", 20747, 0, weights, flip(proof, i))
    # A different last account changes another page's membership. Its native
    # proof for the identical first weights cannot open to the authorized root.
    other = list(new)
    other[-1] = (flip(new[-1][0], 0), *new[-1][1:])
    wrong_root = tree(other, 20747)[0]
    _, _, wrong_proof = next(pages(other, 20747, wrong_root))
    check(wrong_root != root and wrong_proof != proof, "unchanged other list")
    win.refuse("BadProof()", "openRoster", 20747, 0, weights, wrong_proof)
    check(win.lab.call("SeatBook", "progress", 20747) == ZERO, "premature page")


def update(win, old, new, root):
    expected, totals, _, _ = tree(new, 20747)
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
