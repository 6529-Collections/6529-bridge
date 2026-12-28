"""Forward only the named read-only duty selectors. Readiness remains a local check."""
import re


def split(window):
    # Do not require a previously emitted NativeRelay during the first compiler pass.
    src = window[:window.index("/// @notice")].replace('import {NativeRelay} from "../native/NativeRelay.sol";', '')
    src += """
import {IPrefix} from "../native/SignedFrames.sol";
import {SeatBook} from "../../../research/thousand_prefix/SeatBook.sol";

interface IReady is IPrefix {
    function initialSeed(uint64 epoch) external view returns (bytes32);
}

contract DutyView {
    constructor() {}
    error WrongDuty();
    uint64 private constant START = 288;
"""
    for name in ("ids", "idsRange", "activeWeights", "activeWeight", "committeeAt", "proposerAt", "lateVote"):
        body = re.search(r"    function " + name + r"\(.*?\n    }", window, re.S).group()
        start = body[:body.index("{")]
        body2 = body.replace("_ready();", "IReady p = IReady(msg.sender);")
        body2 = body2.replace("book.", "p.book().").replace("network,", "p.network(),").replace("initialSeed(", "p.initialSeed(")
        body2 = body2.replace("NativeRoster.Day storage d = rosters[20746];", "(bytes32 root,,,,) = p.roster(20746);")
        body2 = body2.replace("verifier.voteEvidence", "p.verifier().voteEvidence").replace("d.root, keys, signatures", "root, keys, p.signatures()")
        src += "\n" + body2 + "\n"
        window = window.replace(body, start + "{\n        _duties();\n    }")
    window = window.rstrip()[:-1] + """
    function _duties() private view {
        _ready();
        (bool ok, bytes memory result) = address(dutyView).staticcall(msg.data);
        assembly ("memory-safe") {
            if iszero(ok) { revert(add(result, 32), mload(result)) }
            return(add(result, 32), mload(result))
        }
    }
}
"""
    return src + "}\n", window
