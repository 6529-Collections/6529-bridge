"""V39 bounded-memory implementation of the V38 native ordered list opening."""

from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link.build import replace
from research.r20_fast64.build import portion

HERE = Path(__file__).resolve().parent
PIN = "d29ad227d168de38a7e68ba469fb234ee95a1e531f2fb32cbed3d4c6b746c80f"


def roster(text):
    check(sha256(text.encode()).hexdigest() == PIN, "unexpected V38 roster")
    fold = (HERE / "Fold.sol.inc").read_text(encoding="utf-8")
    text = portion(
        text,
        "        bytes32[] memory hashes = new bytes32[](n);",
        "        if (\n            d.w == 0",
        fold,
    )
    return replace(
        text,
        "uint256(d.count), hashes[0], d.w, d.x, d.f",
        "uint256(d.count), top, d.w, d.x, d.f",
    )
