"""Use registered points for unit-count sums on the pinned controller path."""

from pathlib import Path

from reader.codec import check
from research.long_link.build import replace
from research.r20_large.build import ADDRESS, NAME

HERE = Path(__file__).resolve().parent
EVIDENCE = "test/r19/native/R20Evidence.sol"


def evidence(text):
    fold = (HERE / "Fold.sol.inc").read_text(encoding="utf-8")
    fold = replace(fold, "CHECKED_CONTROLLER", ADDRESS[NAME])
    marker = "    function _root("
    text = replace(text, marker, fold + "\n" + marker)
    trim = 'assembly ("memory-safe") { mstore(signers,used) }'
    check(
        text.count("used += 160;") == 1
        and "if (vote.participants == 0) revert BadVote();" in text,
        "missing signer checks",
    )
    return replace(text, trim, trim + "\n        _registeredSum(signers);")
