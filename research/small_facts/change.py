"""Generate only the reader variant. Never change the original source files."""

from pathlib import Path
from reader.codec import check

OPENING = "research/small_facts/ProofOpening.sol"
READER = "test/r19/state/StateFacts.sol"

REPLACEMENT = """    // Keep the proof library's public error selectors for existing consumers.
    error InvalidProof();
    error WrongBlock();
    error WrongKey();

    ProofOpening private immutable opening;

    function _verified(bytes32 root, bytes memory key, bytes calldata proof)
        private
        view
        returns (bytes calldata)
    {
        (uint256 start, uint256 length) = opening.verify(root, key, proof);
        return proof[start:start + length];
    }

    constructor(IStateBridge bridge_, bytes32 pin, ProofOpening helper) {
        if (address(helper).codehash != keccak256(type(ProofOpening).runtimeCode)) revert WrongBridge();
        opening = helper;"""


def split(sources):
    text = sources[READER]
    changes = (
        ('import {StateProof} from "../../../src/r19/StateProof.sol";',
         'import {ProofOpening} from "../../../research/small_facts/ProofOpening.sol";', 1),
        ("    constructor(IStateBridge bridge_, bytes32 pin) {", REPLACEMENT, 1),
        ("StateProof.verify(", "_verified(", 4),
        ("        pure\n        returns (bytes calldata record)", "        view\n        returns (bytes calldata record)", 1),
    )
    for src, dest, count in changes:
        check(text.count(src) == count, "reader source has changed")
        text = text.replace(src, dest)
    return {**sources, READER: text, OPENING: Path(OPENING).read_text(encoding="utf8")}
