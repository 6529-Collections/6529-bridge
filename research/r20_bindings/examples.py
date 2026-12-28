"""Changed-account and weight controls with the original synthetic keys."""

from dataclasses import replace

from eth_hash.auto import keccak

from reader.codec import u
from research.r20_list import example, parse_list
from research.r20_list.codec import ENTRY


def examples():
    """Return independent illustrative transitions for comparing account and key changes."""
    base = example()
    old = base.previous
    rows = list(ENTRY.iter_unpack(old.entries[4:]))

    def case(items, *, cap=False, previous=old):
        raw = u(len(items), 4) + b"".join(ENTRY.pack(*row) for row in items)
        current = parse_list(base.current.day, raw)
        if cap:
            # This test substitutes a matching authenticated 0c17 CE for its positive control.
            current = parse_list(current.day, raw, current.ce[:-1] + b"\x01")
        label = keccak(
            b"6529.R20.DerivedListOnly.v1" + base.network + previous.root + current.root
        )
        return replace(base, previous=previous, current=current, schedule_root=label)

    account = list(rows)
    # Seat zero joins seat one's account. Its key, weight, first and active fields stay put.
    account[0] = (*rows[0][:2], rows[1][2], *rows[0][3:])
    weight = list(rows)
    weight[0] = (*rows[0][:3], rows[0][3] + 1, *rows[0][4:])
    incoming = list(ENTRY.iter_unpack(base.current.entries[4:]))
    separate = parse_list(
        old.day, u(2, 4) + ENTRY.pack(*rows[1]) + ENTRY.pack(*rows[2])
    )
    return {
        "new-list": case([incoming[i] for i in (0, 1, 3, 4)], previous=separate),
        "same-list": case(rows),
        "changed-account": case(account),
        "changed-weight": case(weight),
        "churn": base,
        "cap-inactive": case(rows, cap=True),
    }
