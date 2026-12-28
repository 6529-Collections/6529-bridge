"""Native vote credit and the single boundary step for two dense profiles."""

from dataclasses import dataclass, replace

from reader.codec import check, num
from tools.r19.compact import justified


@dataclass(frozen=True)
class Finality:
    bits: int
    previous: tuple
    current: tuple
    finalized: tuple
    previous_weight: int
    current_weight: int
    oldest: int

    @classmethod
    def read(cls, body):
        # identity.member removes the four-byte family and schema prefix.
        check(len(body) == 145 and body[0] < 16, "invalid Finality encoding")
        return cls(
            body[0],
            (num(body[1:9]), body[9:41]),
            (num(body[41:49]), body[49:81]),
            (num(body[81:89]), body[89:121]),
            num(body[121:129]),
            num(body[129:137]),
            num(body[137:145]),
        )

    def enter(self, epoch, version, older_root, previous_root, roster):
        """Process epoch t-1 before adding any vote from the T block.

        The E and t-1 checkpoints must both lie in this same verified roster day.
        """
        e = epoch - 1
        check(e >= 2 and e // 36 == (e - 1) // 36 == epoch // 36, "unsupported day")
        last = self.current
        final = self.finalized
        bits = self.bits << 1 & 15
        if justified(self.previous_weight, roster):
            last = (e - 1, older_root)
            bits |= 2
        if justified(self.current_weight, roster):
            last = (e, previous_root)
            bits |= 1
        # NativeFfg.step evaluates all four conditions using the old points.
        for pattern, base, distance in (
            (14, self.previous, 3),
            (6, self.previous, 2),
            (7, self.current, 2),
            (3, self.current, 1),
        ):
            if bits & pattern == pattern and base[0] + distance == e:
                final = base
        floor = epoch - (7 if version >= 3 else 1)
        return Finality(
            bits,
            self.current,
            last,
            final,
            self.current_weight,
            0,
            max(self.oldest, floor),
        )


def weight(mask, rows):
    return sum(r[-1] for j, r in enumerate(rows) if mask >> j & 1 and r[1] and not r[2])


def positions(group, seats=256):
    check(type(seats) is int and seats in (256, 1024), "unsupported roster size")
    bits = 0
    for i in group:
        check(
            type(i) is int and 0 <= i < seats and not bits >> i & 1,
            "duplicate or invalid duty",
        )
        bits |= 1 << i
    check(bits.bit_count() == seats // 8, "wrong committee width")
    return bits


def include(ffg, seen, group, rows, *, previous, source, target, expected):
    """Consume first participation before comparing the vote's source and target."""
    bits = positions(group, len(rows))
    fresh = bits & ~seen
    seen |= bits
    point = ffg.previous if previous else ffg.current
    if target != expected or source != point:
        return ffg, seen
    credit = weight(fresh, rows)
    if previous:
        return replace(ffg, previous_weight=ffg.previous_weight + credit), seen
    return replace(ffg, current_weight=ffg.current_weight + credit), seen
