"""Validate public, non-production b2 scale files before any local EVM run."""

from hashlib import sha256

from eth_hash.auto import keccak

WIDTH = 2389
SIGNATURE = 2264
BATCH = 53
METADATA_SHA256 = "54d2350e5278fe974675c5ad8a4a3e85052c4ce0cf7c243ba5d2db3abea0b224"
PINS = {
    401: "f7c4105462c342fe3aaf6a55201eb263333deee9508bd1dee5f5aa6fb1c08746",
    1000: "34c535b106db4546ca1d08ea6013228e38c5103c05620c4a14036e3d24448a95",
    2000: "ae2403a71f2c22ddd0276e8ac6a6dda39c5916503455982e98ec2a364318ad1e",
    4096: "0cd80e7124b0283255bc29c5c5b92e9ee74670964ca607e208d225c0cfa14c13",
    13796: "58f1cf78686bd30634bc33fd8cd47ca9a72378d9a74bf732a8785e8dbcaeb9e8",
}


def check(condition, why):
    if not condition:
        raise ValueError(why)


def word(x):
    return x.to_bytes(32, "big")


def tag(label, *words):
    return keccak(keccak(("6529." + label + ".v1").encode()) + b"".join(words))


def start(n, j):
    return n * j // 8 + 2 * j


def expected(n):
    """Public scale harness schedule only. It does not represent a live roster."""
    config = tag("ScaleConfig", word(n), word(2))
    grant = tag("ScaleGrant", config)
    seed = tag("ChainCommittees", config, word(1), grant)
    order = list(range(n))
    for m, i in enumerate(range(n - 1, 0, -1)):
        if m % 4 == 0:
            block = tag("ChainShuffle", seed, word(m // 4))
        p = 8 * (m % 4)
        other = int.from_bytes(block[p : p + 8], "big") % (i + 1)
        order[i], order[other] = order[other], order[i]
    for j in range(8):
        slot = 8 + j
        voters = order[n * j // 8 : n * (j + 1) // 8]
        roles = [(1, i) for i in voters] + [(2, order[j]), (3, order[j])]
        for role, index in roles:
            identity = tag("ScaleId", config, word(index))
            leaf = slot - (8 + (j // 4) * 4)
            payload = tag("ScalePayload", identity, word(slot), word(role))
            bound = tag(
                "NativeDuty",
                config,
                grant,
                word(role),
                word(slot),
                identity,
                word(leaf),
                payload,
            )
            prefix = (
                bytes([role])
                + slot.to_bytes(8, "big")
                + index.to_bytes(4, "big")
                + identity
            )
            yield prefix, b"6529SHS1" + bound, leaf


def validate(n, data, observed):
    check(n in PINS and len(data) == WIDTH * (n + 16), "fixture size")
    check(sha256(data).hexdigest() == observed["sha256"] == PINS[n], "fixture pin")
    check(observed["bytesPerEpoch"] == (n + 16) * SIGNATURE, "epoch signature bytes")
    keys = set()
    for i, (prefix, message, leaf) in enumerate(expected(n)):
        p = i * WIDTH
        check(
            data[p : p + 45] == prefix and data[p + 85 : p + 125] == message,
            "fixture duty",
        )
        check(int.from_bytes(data[p + 125 : p + 129], "big") == leaf, "physical leaf")
        keys.add(data[p + 45 : p + 85])
    check(len(keys) == n + 16, "repeated or missing duty key")


def groups(n, data):
    """Never cross a slot. All bytes of every original row are sent once."""
    check(n in PINS and len(data) == WIDTH * (n + 16), "fixture size")
    for j in range(8):
        first, end = start(n, j), start(n, j + 1)
        for index in range(first, end, BATCH):
            after = min(index + BATCH, end)
            yield 8 + j, index - first, data[index * WIDTH : after * WIDTH]
