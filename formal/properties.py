"""Check the mathematical rules independently of Solidity and the native ledger."""

from itertools import product

import z3


def check(label, expected, *constraints):
    solver = z3.Solver()
    solver.set(timeout=10_000)
    solver.add(*constraints)
    actual = solver.check()
    if actual != expected:
        detail = solver.reason_unknown() if actual == z3.unknown else str(actual)
        if actual == z3.sat:
            detail += f" {solver.model()}"
        raise RuntimeError(f"{label} expected {expected}, found {detail}")
    print(f"{actual!s:5}  {label}")


def quorum():
    # Partition one fixed roster by membership in the two voting sets.
    left, right, both, neither = z3.Ints("left right both neither")
    total = left + right + both + neither
    roster = z3.And(left >= 0, right >= 0, both >= 0, neither >= 0, total > 0)
    a = 3 * (left + both)
    b = 3 * (right + both)
    check("two distinct strict quorums exist", z3.sat, roster, left > 0, right > 0,
          a > 2 * total, b > 2 * total)
    check("two strict quorums intersect in at most one third", z3.unsat,
          roster, a > 2 * total, b > 2 * total, 3 * both <= total)
    check("control, inclusive boundary admits exactly one third", z3.sat,
          roster, a >= 2 * total, b >= 2 * total, 3 * both == total)

    # Cross-check the fixture independently of the vote-mask Solidity test.
    weights = (3, 3, 3, 3, 3, 2, 1)

    def weight(mask):
        return sum(w for k, w in enumerate(weights) if mask & (1 << k))

    masks = [m for m in range(1 << len(weights)) if 3 * weight(m) > 2 * sum(weights)]
    low = min(weight(a & b) for a, b in product(masks, repeat=2))
    if len(masks) != 19 or low != 9:
        raise RuntimeError("fixture roster changed")
    print(f"exact  {len(masks)} accepted masks, {len(masks)**2} ordered pairs, "
          f"minimum intersection {low}/{sum(weights)}")


def custody():
    # Track each asset and token ID separately. One unit can be an entire NFT.
    # Pending includes proof transit, finality delays and unsettled holder credits.
    escrow, pending, balances, returning, amount = z3.Ints("escrow pending balances returning amount")
    maximum = 2**256 - 1

    def conserved(c, p, b, r):
        return z3.And(c == p + b + r, 0 <= c, c <= maximum, 0 <= p, 0 <= b, 0 <= r)

    state = escrow, pending, balances, returning
    check("empty state violates conservation", z3.unsat, z3.Not(conserved(0, 0, 0, 0)))
    before = z3.And(conserved(*state), amount > 0)
    transitions = {
        "lock": (escrow + amount <= maximum, (1, 1, 0, 0)),
        "settle": (amount <= pending, (0, -1, 1, 0)),
        "send pending": (amount <= balances, (0, 1, -1, 0)),
        "burn": (amount <= balances, (0, 0, -1, 1)),
        "release": (amount <= returning, (-1, 0, 0, -1)),
        "refund expired mint": (amount <= pending, (-1, -1, 0, 0)),
        "refund expired release": (amount <= returning, (0, 1, 0, -1)),
        "rollback": (True, (0, 0, 0, 0)),
    }
    for name, (enabled, delta) in transitions.items():
        after = tuple(x + d * amount for x, d in zip(state, delta, strict=True))
        check(f"{name} is reachable from a conserved state", z3.sat, before, enabled)
        check(f"{name} breaks conservation or bounds", z3.unsat, before, enabled,
              z3.Not(conserved(*after)))
    check("control, mint without pending debit breaks conservation", z3.sat,
          before, amount <= pending, z3.Not(conserved(escrow, pending, balances + amount, returning)))


if __name__ == "__main__":
    print(f"Z3 {z3.get_version_string()}")
    quorum()
    custody()
