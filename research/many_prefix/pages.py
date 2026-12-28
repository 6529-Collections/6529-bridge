"""Native weighted pages and ordered affine public-key preimages."""

from finality.codec import h
from reader.codec import check, u
from tools.r19.shs_archive import entries

from .build import groups

PAGE = 128


def opened(row, size):
    groups(size)
    items = row["entries"]
    check(len(items) == size, "different native seat count")
    # Preserve all public-key and point checks, including across decoder batches.
    rows = tuple(e for i in range(0, size, 32) for e in entries(dict(entries=items[i:i + 32])))
    check(all(a[3] < b[3] for a, b in zip(rows, rows[1:])), "wrong native order")
    return rows


def tree(rows, day):
    size = len(rows)
    groups(size)
    check(day in (20746, 20747), "wrong roster size or day")
    active = first = 0
    packed, nodes = bytearray(), []
    previous = None
    for account, a, f, kid, key, point, weight in rows:
        check(not (a and f) and (previous is None or previous < kid), "invalid flags or key order")
        check(len(account) == len(kid) == 32 and len(key) == 48 and len(point) == 96, "wrong public material")
        packed += kid + key + account + u(weight) + bytes([f, a]) + point
        nodes.append((h("ChainRosterLeaf.v1", kid, account, weight, f, a), weight))
        active += a * weight
        first += f * weight
        previous = kid
    levels = [nodes]
    while len(nodes) > 1:
        parents = []
        for i in range(0, len(nodes), 2):
            if i + 1 == len(nodes):
                parents.append(nodes[i])
            else:
                a, b = nodes[i], nodes[i + 1]
                parents.append((h("MerkleSumNode.v1", *a, *b), a[1] + b[1]))
        nodes = parents
        levels.append(nodes)
    digest, total = nodes[0]
    check(0 < total < 2**64, "wrong total weight")
    root = h("ChainRosterRoot.v1", day, size, digest, total, active, first)
    return root, (total, active, first), levels, bytes(packed)


def pages(rows, day, expected):
    size = len(rows)
    root, (_, active, first), levels, packed = tree(rows, day)
    check(root == expected, "unrelated public roster")
    for offset in range(0, size, PAGE):
        k = offset // PAGE
        proof = u(active) + u(first)
        for level in levels[7:-1]:
            digest, weight = level[k ^ 1]
            proof += digest + u(weight)
            k //= 2
        check(len(proof) == 16 + 40 * (len(levels) - 8), "different page depth")
        yield offset, packed[218 * offset:218 * (offset + PAGE)], proof
