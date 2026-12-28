"""Functional disagreement fixtures. No alternate source signatures are needed."""

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_links import LINK


def _change(values, position, replacement):
    return (*values[:position], replacement, *values[position + 1 :])


def _flip(b):
    return b[:-1] + bytes([b[-1] ^ 1])


def other_weights(app, lab, name):
    # This separate, valid arithmetic statement must not match the registered history.
    other = app / "checks/other_roster/app.wire.hex"
    proof = raw(other.read_text().strip())
    check(
        keccak(proof).hex()
        == "3e727b9bacd89c9683d3e5ec8ea05ab5259d46cc1a708b8ee6f463885dfeffe1",
        "changed other roster",
    )
    values = [5, 2, 2, 3, 2, 1, 15, 15, 0, 61, 59, 55, 8, 13, 13, 12, 15]
    check(
        lab.call(name, "verify", proof, values) == encode(["bool"], [True]),
        "standalone arithmetic disagreed",
    )
    return proof


def checks(app, lab, name, link, proof, nic, packed, payload, target):
    yield "bad-proof", payload(witness=_flip(proof))
    yield "short-proof", payload(witness=proof[:-1])
    yield "no-proof", payload(witness=b"")
    yield "unrelated-valid-proof", payload(witness=other_weights(app, lab, name))
    yield "nic-37", payload(score=37)
    yield "two-raters", payload(raters=2)

    frames = link[6]

    def altered(i, j, value):
        return _change(link, 6, _change(frames, i, _change(frames[i], j, value)))

    for i, j, label in (
        (0, 3, "proposal"),
        (0, 4, "randao"),
        (2, 6, "vote"),
        (8, 6, "carry"),
    ):
        yield label, payload(row=altered(i, j, _flip(frames[i][j])))
    vote = frames[2][6]
    yield "bad-leaf", payload(row=altered(2, 6, _flip(vote[:4]) + vote[4:]))
    yield "wrong-role", payload(row=altered(2, 6, frames[2][3]))
    yield "wrong-duty", payload(row=altered(2, 6, frames[3][6]))
    if packed:
        from research.link_packing.packet import pack, unpack

        packet = pack(encode([LINK], [link]), nic)

        def changed(data):
            return calldata(lab.artifacts[target], "deliver", data, proof, 36, 1)

        yield "short-packet", changed(packet[:-1])
        yield "extra-packet", changed(packet + b"\0")
        yield "bad-header", changed(_flip(packet[:32]) + packet[32:])
        # Require a mutation which changes only NIC, independently of the transport layout.
        for i in range(1, 741):
            p = _flip(packet[: len(packet) - i + 1]) + packet[len(packet) - i + 1 :]
            native, query = unpack(p)
            if native == encode([LINK], [link]) and query != nic:
                yield "bad-nic", changed(p)
                break
        else:
            raise ValueError("missing independent NIC control")
        return

    yield (
        "wrong-prefix",
        payload(row=_change(link, 3, _change(link[3], 1, _flip(link[3][1])))),
    )
    yield (
        "wrong-anchor",
        payload(row=_change(link, 3, _change(link[3], 0, _flip(link[3][0])))),
    )
    yield "middle-root", payload(row=_change(link, 2, _flip(link[2])))
    yield (
        "wrong-endpoint",
        payload(row=_change(link, 0, _change(link[0], 1, _flip(link[0][1])))),
    )
    yield (
        "wrong-participation",
        payload(row=_change(link, 4, _change(link[4], 2, _flip(link[4][2])))),
    )
    yield "bad-finality", payload(row=altered(0, 7, _flip(frames[0][7])))
    yield "bad-nic", payload(nic=_flip(nic))
    yield "bad-slot", payload(row=altered(0, 0, _change(frames[0][0], 2, 313)))
    yield "slot311-present", payload(row=altered(0, 6, vote))
    yield "wrong-voter", payload(row=altered(2, 5, (frames[2][5] + 1) % 6))
    yield "missing-vote", payload(row=altered(2, 6, b""))
    yield "missing-carry", payload(row=altered(8, 6, b""))
    yield "short-window", payload(row=_change(link, 6, frames[:-1]))
    yield (
        "noncanonical",
        calldata(
            lab.artifacts[target],
            "deliver",
            encode([LINK, "bytes"], [link, proof]) + bytes(32),
            nic,
            36,
            1,
        ),
    )
