"""Weighted roster, proposal and certificate checks for the eight-epoch fixture."""

from dataclasses import dataclass

from .codec import (
    ZERO, SIGNATURE, array, blob, check, digest, fields, num, signature, tagged, u, uint, word
)


@dataclass(frozen=True)
class Seat:
    key: bytes
    account: bytes
    public: bytes
    weight: int
    first: bool
    active: bool

    def encode(self):
        return (self.key + self.account + u(self.weight) +
                bytes((self.first, self.active, self.public != ZERO)) + self.public)


def roster(rows, registry, tomorrow=False):
    seats, flags, keys = [], {}, set()
    for row in array(rows, 1, 24):
        fields(row, "keyId account publicKey weight first active")
        key, account = blob(row['keyId']), blob(row['account'])
        public = ZERO if row['publicKey'] is None else blob(row['publicKey'])
        first, active = row['first'], row['active']
        weight = uint(row['weight'])
        check(type(first) is bool and type(active) is bool and not (first and active)
              and flags.setdefault(account, (first, active)) == (first, active), "roster flags")
        check(weight and (not seats or key > seats[-1].key), "roster order or weight")
        check(account in registry.active, "roster account")
        authority = registry.next(account) if tomorrow else registry.active[account]
        check(authority.validators.get(key, ZERO) == public, "roster grant")
        if public != ZERO:
            check(public not in keys, "duplicate validator key")
            keys.add(public)
        seats.append(Seat(key, account, public, weight, first, active))
    total = uint(sum(m.weight for m in seats))
    check(3 * sum(m.weight for m in seats if m.public != ZERO) > 2 * total, "bound coverage")
    return tuple(seats)


def roster_root(seats):
    return digest(b"6529.PQRoster.v1\x00\x01" + u(len(seats), 2) + b''.join(m.encode() for m in seats))


def native_roster_root(seats, day):
    level = [(tagged("6529.ChainRosterLeaf.v1", m.key, m.account, word(m.weight),
                     word(int(m.first)), word(int(m.active))), m.weight) for m in seats]
    while len(level) > 1:
        next_level = []
        for i in range(0, len(level) - 1, 2):
            (left, lw), (right, rw) = level[i:i + 2]
            parent = tagged("6529.MerkleSumNode.v1", left, word(lw), right, word(rw))
            next_level.append((parent, lw + rw))
        level = next_level + (level[-1:] if len(level) % 2 else [])
    top, total = level[0]
    return tagged("6529.ChainRosterRoot.v1", word(day), word(len(seats)), top, word(total),
                  word(sum(m.weight for m in seats if m.active)),
                  word(sum(m.weight for m in seats if m.first)))


def proposer(network, slot, mix, seats):
    draw = num(tagged("6529.ChainProposer.v1", network, word(slot), mix))
    point = draw % sum(m.weight for m in seats)
    for seat in seats:
        if point < seat.weight:
            check(seat.public != ZERO, "unbound proposer")
            return seat
        point -= seat.weight
    raise ValueError("missing proposer")


def verify_certificate(encoded, target, seats):
    cert = blob(encoded, None, limit=198 + len(seats) * (SIGNATURE + 2))
    count = num(cert[196:198])
    check(1 <= count <= len(seats) and len(cert) == 198 + count * (SIGNATURE + 2)
          and cert[:196] == b'PNC1' + target, "certificate framing")
    signed, last, message = 0, -1, digest(target)
    for pos in range(198, len(cert), SIGNATURE + 2):
        i = num(cert[pos:pos + 2])
        check(last < i < len(seats), "certificate signer order")
        signature(seats[i].public, message, cert[pos + 2:pos + 2 + SIGNATURE])
        signed += seats[i].weight
        last = i
    total = sum(s.weight for s in seats)
    check(3 * signed > 2 * total, "insufficient weight")
    return signed, total, count
