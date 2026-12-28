"""Derive the active and pending key registry from pinned accounts and signed grants."""

from dataclasses import dataclass, field, replace

from .codec import ZERO, SIGNATURE, array, blob, check, digest, fields, signature, u


@dataclass(frozen=True)
class Keys:
    root: bytes
    previous: bytes
    sequence: int = 0
    control: bytes = ZERO
    validators: dict = field(default_factory=dict)

    def encode(self):
        return (self.root + self.control + self.previous + u(self.sequence) + u(len(self.validators))
                + b''.join(key + self.validators[key] for key in sorted(self.validators)))


class Registry:
    def __init__(self, network, activation, anchors, grants):
        self.network = network
        self.activation = activation
        self.day = activation - 1
        self.used = set()
        self.active = {}
        self.pending = {}
        self.nonces = {}
        seen = set()
        for record in array(anchors, 1, 24):
            fields(record, 'account root statement')
            user, root, statement = (blob(record[k]) for k in ('account', 'root', 'statement'))
            check(ZERO not in (user, root, statement) and user not in self.active
                  and statement not in seen and root not in self.used, "invalid account anchor")
            seen.add(statement)
            self.active[user] = Keys(root, statement)
            self.nonces[user] = 0
            self.used.add(root)
        for grant in array(grants, 1, 64):
            self.apply(grant)
        self.advance()

    def next(self, user):
        check(user in self.active, "unknown account")
        return self.pending.get(user, self.active[user])

    def advance(self):
        self.active.update(self.pending)
        self.pending.clear()
        self.day += 1

    def apply(self, grant):
        # Only grants of validator or control keys are needed for this isolated replay.
        data = blob(grant, 182 + 2 * SIGNATURE)
        body = data[:182]
        user, seat, key = body[42:74], body[118:150], body[150:182]
        old = self.next(user)
        kind = body[9]
        check(kind in (2, 4) and (kind == 2) == (seat != ZERO), "unsupported grant")
        check(key != ZERO and key not in self.used, "reused grant key")
        check(body[:118] == b'6529PQ01\x01' + bytes([kind]) + self.network + user +
              old.previous + u(old.sequence + 1) + u(self.day + 1, 4), "authority link")
        head = digest(b"6529.PQAuthority.v1" + body)
        signature(old.root, head, data[182:182 + SIGNATURE])
        signature(key, digest(b"6529.PQPossession.v1" + body), data[182 + SIGNATURE:])
        new = replace(old, previous=head, sequence=old.sequence + 1)
        if kind == 2:
            new = replace(new, validators=old.validators | {seat: key})
            check(len(new.validators) <= 64, "validator key cap")
        else:
            new = replace(new, control=key)
        self.pending[user] = new
        self.used.add(key)

    def authorize(self, user, decision, op):
        key = self.active[user]
        nonce = self.nonces[user] + 1
        check(blob(decision['controlHead']) == key.previous
              and u(decision['controlNonce']) == u(nonce)
              and u(decision['controlDay'], 4) == u(self.day, 4), "control request")
        request = digest(b"6529.PQControl.SLH-DSA-SHA2-128s.v1" + self.network + user
                         + u(self.day, 4) + key.previous + u(nonce) + op)
        check(request == blob(decision['controlDigest']), "control digest")
        signature(key.control, request, blob(decision['authorization'], SIGNATURE))
        self.nonces[user] = nonce

    def preimage(self):
        data = bytearray(b"6529.PQAuthorityState.SLH-DSA-SHA2-128s.v1")
        data += self.network + u(self.activation, 4) + u(self.day, 4) + u(len(self.active))
        for account, keys in sorted(self.active.items()):
            data += account + u(self.nonces[account]) + keys.encode()
            data += b'\x01' + self.pending[account].encode() if account in self.pending else b'\x00'
        return bytes(data + u(len(self.used)) + b''.join(sorted(self.used)))

    def commitment(self):
        return digest(self.preimage())
