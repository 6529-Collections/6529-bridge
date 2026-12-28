"""Transparent FRI experiment for a fixed public column. It grants no authority."""

import argparse
from pathlib import Path

from .trace import P, REPLAY, check, h, integer, public_trace

K, RATE, QUERIES = 128, 8, 24
N = K * RATE
ROUNDS = K.bit_length() - 1
OMEGA = pow(7, (P - 1) // N, P)
HALF = (P + 1) // 2
MAGIC = b"6529FRI1"
CONFIG = MAGIC + b"SHA256" + P.to_bytes(8, 'big') + b''.join(
    map(integer, [K, RATE, QUERIES, OMEGA]))
check(pow(OMEGA, N // 2, P) == P - 1, "domain order")


def fft(values, root):
    if len(values) == 1:
        return values
    even = fft(values[::2], root * root % P)
    odd = fft(values[1::2], root * root % P)
    out, x = [0] * len(values), 1
    for i, (a, b) in enumerate(zip(even, odd)):
        out[i], out[i + len(even)] = (a + x * b) % P, (a - x * b) % P
        x = x * root % P
    return out


def extend(trace):
    check(len(trace) == K, "trace size")
    coeff = fft(trace, pow(OMEGA, -RATE, P))
    scale = pow(K, -1, P)
    return fft([c * scale % P for c in coeff] + [0] * (N - K), OMEGA)


def fold(a, b, x, beta):
    return ((a + b) + (a - b) * beta * pow(x, -1, P)) * HALF % P


def leaf(r, i, pair):
    return h(b"L" + integer(r) + integer(i) + pair)


def parent(r, depth, i, left, right):
    return h(b"M" + integer(r) + integer(depth) + integer(i) + left + right)


def tree(r, values):
    count = len(values) // 2
    pairs = [integer(values[i]) + integer(values[i + count]) for i in range(count)]
    layers = [[leaf(r, i, pair) for i, pair in enumerate(pairs)]]
    while len(layers[-1]) > 1:
        prev = layers[-1]
        layers.append([parent(r, len(layers), i // 2, prev[i], prev[i + 1])
                       for i in range(0, len(prev), 2)])
    return pairs, layers


def challenge(state, r, root):
    state = h(b"C" + state + integer(r) + root)
    for nonce in range(256):
        sample = int.from_bytes(h(b"B" + state + integer(nonce))[:8], "big")
        if sample < P:
            return state, sample
    raise ValueError("challenge rejection limit")


def queries(state, final):
    seed = h(b"Q" + state + integer(final))
    seen = set()
    # Opposite points form one pair. Public trace points are checked separately.
    for counter in range(1024):
        i = int.from_bytes(h(b"I" + seed + integer(counter))[:2], "big") % (N // 2)
        if i % RATE:
            seen.add(i)
        if len(seen) == QUERIES:
            return sorted(seen)
    raise ValueError("query rejection limit")


def openings(r, indices):
    n = N >> (r + 1)
    needed = {i % n for i in indices}
    if r == 0:
        needed.update(range(0, n, RATE))
    return sorted(needed)


def _frontier(indices):
    """Missing sibling nodes in canonical bottom-up, left-to-right order."""
    known = set(indices)
    return sorted(i ^ 1 for i in known if (i ^ 1) not in known)


def prove(replay):
    trace, public = public_trace(replay)
    state = h(CONFIG + public)
    values = extend(trace)
    check(tuple(values[::RATE]) == trace, "interpolation")
    trees, roots = [], []
    for r in range(ROUNDS):
        pairs, layers = tree(r, values)
        trees.append((pairs, layers))
        roots.append(layers[-1][0])
        state, beta = challenge(state, r, roots[-1])
        half = len(values) // 2
        values = [fold(values[i], values[i + half], pow(OMEGA, i << r, P), beta)
                  for i in range(half)]
    check(len(values) == RATE and len(set(values)) == 1, "not constant")
    indices = queries(state, values[0])
    wire = bytearray(MAGIC + public + b''.join(roots) + integer(values[0]))
    for r, (pairs, layers) in enumerate(trees):
        positions = openings(r, indices)
        for i in positions:
            wire += pairs[i]
        for layer in layers[:-1]:
            for i in _frontier(positions):
                wire += layer[i]
            positions = sorted({i // 2 for i in positions})
    return bytes(wire)


class Cursor:
    def __init__(self, proof):
        check(type(proof) is bytes and len(proof) <= 65536, "proof size")
        self.proof, self.at = proof, 0

    def take(self, n):
        self.at += n
        check(self.at <= len(self.proof), "short proof")
        return self.proof[self.at - n:self.at]

    def field(self):
        value = int.from_bytes(self.take(8), 'big')
        check(value < P, "noncanonical field")
        return value


def read_layer(cursor, r, indices, root):
    count = N >> (r + 1)
    points, layer = {}, {}
    for i in openings(r, indices):
        a, b = cursor.field(), cursor.field()
        points[i], points[i + count] = a, b
        layer[i] = leaf(r, i, integer(a) + integer(b))
    for depth in range(1, count.bit_length()):
        for i in _frontier(layer):
            layer[i] = cursor.take(32)
        layer = {i // 2: parent(r, depth, i // 2, layer[i], layer[i + 1])
                 for i in layer if not i % 2}
    check(layer == {0: root}, "Merkle root mismatch")
    return points


def verify(replay, proof):
    """Read exactly one multiproof per layer. The verifier never interpolates the trace."""
    trace, public = public_trace(replay)
    cursor = Cursor(proof)
    check(cursor.take(8) == MAGIC and cursor.take(32) == public, "wrong statement")
    state, roots, betas = h(CONFIG + public), [], []
    for r in range(ROUNDS):
        roots.append(cursor.take(32))
        state, beta = challenge(state, r, roots[-1])
        betas.append(beta)
    final = cursor.field()
    indices = queries(state, final)
    layers = [read_layer(cursor, r, indices, roots[r]) for r in range(ROUNDS)]
    check(cursor.at == len(proof), "trailing bytes")
    check(all(layers[0][i * RATE] == t for i, t in enumerate(trace)), "public weight trace")
    for q in indices:
        for r, values in enumerate(layers):
            half = N >> (r + 1)
            i = q % half
            x = pow(OMEGA, i << r, P)
            folded = fold(values[i], values[i + half], x, betas[r])
            expected = layers[r + 1][i] if r + 1 < ROUNDS else final
            check(folded == expected, "fold mismatch")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prove", "verify", "demo"])
    parser.add_argument("proof", type=Path, nargs="?")
    args = parser.parse_args()
    if bool(args.proof) != (args.action != "demo"):
        parser.error("prove and verify take a proof path, demo takes none")
    with REPLAY.open('rb') as f:
        replay = f.read(5_000_001)
    if args.action == "verify":
        with args.proof.open("rb") as f:
            proof = f.read(65537)
    else:
        proof = prove(replay)
    verify(replay, proof)
    if args.action == "prove":
        with args.proof.open("xb") as f:
            f.write(proof)
    print(f"FRI experiment passed. {len(proof)} bytes, SHA-256 {h(proof).hex()}")
    print(f"Public statement {proof[8:40].hex()}")
    print("No signatures, state transitions or bridge calls verified.")


if __name__ == "__main__":
    main()
