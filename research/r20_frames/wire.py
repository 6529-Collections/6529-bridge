"""Canonical bytes for remaining work after an authenticated preparation."""

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_compact.replay import evidence
from tools.r19.compact import POINT
from tools.r19.native_relay import FRAME


def remaining(link, start):
    """Return a projection only after the first part has been verified."""
    if not start:
        return link
    selected, parent, _, current, successor, openings, frames = link
    check(
        0 < start < len(frames) <= 8
        and not current
        and not successor
        and len(openings) in (9, 13),
        "unsupported remaining work",
    )
    return (
        selected,
        parent,
        keccak(evidence(link)),
        [],
        [],
        [openings[8]],
        frames[start:],
    )


def tail(link, at):
    selected, parent, _, _, _, proofs, frames = remaining(link, at)
    digests = [keccak(encode([FRAME], [frame])) for frame in frames]
    return keccak(
        encode(
            [POINT, POINT, "bytes", "bytes32[]"],
            [selected, parent, proofs[0], digests],
        )
    )


def tag(context, stop, memo, link):
    check(0 < stop < len(link[-1]), "no remaining frames")
    return keccak(
        encode(
            ["bytes32", "uint8", "bytes32", "bytes32"],
            [context, stop, keccak(memo), tail(link, stop)],
        )
    )


def require_match(packet, original, offset):
    """Compare canonical bytes against data derived from the signed archive."""
    want = remaining(original, offset)
    check(evidence(packet) == evidence(want), "unexpected remaining frames")
    return original
