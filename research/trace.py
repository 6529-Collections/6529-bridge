"""Extract the public weight column. Signature bytes are hashed, never verified."""

from hashlib import sha256
import json
from pathlib import Path

REPLAY = Path(__file__).resolve().parents[1] / "replay" / "replay.json"
ANCHOR = bytes.fromhex("69ed0da0e057a0ede889e8272e99bf98e30bf440298eedd3ba9bea78992870c7")
TIP = bytes.fromhex("c79604d522d35cf6f1ffcc12111455613be1530a6417f9d37628d79ba2b5e0ed")
P = 2**64 - 2**32 + 1


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def h(data):
    return sha256(data).digest()


def integer(n):
    check(type(n) is int and 0 <= n < P, "noncanonical integer")
    return n.to_bytes(8, "big")


def decode(text, size):
    check(type(text) is str and len(text) == 2 + 2 * size and text.startswith('0x'), "hex size")
    result = bytes.fromhex(text[2:])
    check(result.hex() == text[2:], "canonical hex")
    return result


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate field")
    return obj


def rows(epoch):
    seats = epoch['roster']
    check(type(seats) is list and len(seats) == 12, "seat count")
    wire = bytearray(b'6529.PQRoster.v1\x00\x01\x00\x0c')
    last, weights, public = b'', [], set()
    for seat in seats:
        check(type(seat) is dict and seat.keys() ==
              set("account keyId publicKey first active weight".split()), "seat shape")
        key = decode(seat['keyId'], 32)
        account = decode(seat['account'], 32)
        pk = decode(seat['publicKey'], 32)
        first, active = seat['first'], seat['active']
        check(type(first) is bool and type(active) is bool and not (first and active), "flags")
        weight = integer(seat['weight'])
        check(key > last and pk not in public and any(pk) and any(weight), "invalid row")
        wire += key + account + weight + bytes([first, active, 1]) + pk
        last = key
        weights.append(seat['weight'])
        public.add(pk)
    return weights, h(wire)


def public_trace(data):
    """Use all eight fixture targets. Other replay sections are outside this experiment."""
    check(type(data) is bytes and len(data) <= 5_000_000, "replay size")
    try:
        d = json.loads(data.decode("utf8"), object_pairs_hook=unique)
        check(d['format'] == '6529.native.replay.v1' and
              decode(d['genesis']['tip'], 32) == ANCHOR, "fixture anchor")
        check(type(d['epochs']) is list and len(d['epochs']) == 8, "epoch count")
        previous = ANCHOR
        statement = bytearray(b"6529.research.weight.v1" + ANCHOR)
        trace = []
        for n, epoch in enumerate(d['epochs'], 1):
            weights, root = rows(epoch)
            target = decode(epoch['target'], 192)
            tip = decode(epoch['tip'], 32)
            check(target[:16] == b'6529.PQVote.v1\0\x01' and
                  target[80:120] == integer(n) + root and
                  target[120:160] == integer(n - 1) + previous and
                  integer(epoch['epoch']) == integer(n) and h(target) == tip, "target link")
            previous = tip
            text = epoch['certificate']
            check(type(text) is str and 2 <= len(text) <= 2 + 94494 * 2, "certificate bound")
            cert = decode(text, (len(text) - 2) // 2)
            count = int.from_bytes(cert[196:198], "big")
            check(cert[:196] == b'PNC1' + target and 1 <= count <= 12 and
                  len(cert) == 198 + 7858 * count, "certificate framing")
            indices = [int.from_bytes(cert[i:i+2], "big") for i in range(198, len(cert), 7858)]
            check(indices == sorted(set(indices)) and indices[-1] < 12, "signer order")
            accum = 0
            for i, weight in enumerate(weights):
                if i in indices:
                    accum += weight
                trace.append(accum)
            trace.extend([accum] * 4)
            total = sum(weights)
            check(integer(epoch['signedWeight']) == integer(accum) and
                  integer(epoch['totalWeight']) == integer(total), "weight mismatch")
            statement += integer(n) + root + tip + h(cert) + integer(accum) + integer(total)
        check(previous == TIP, "fixture tip")
        return tuple(trace), h(statement + b''.join(map(integer, trace)))
    except (IndexError, KeyError, TypeError, RecursionError) as exc:
        raise ValueError("malformed replay") from exc
