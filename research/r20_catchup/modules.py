"""Fit V31 deployment into the original budget. Keep V30 available for comparison."""

from reader.codec import check
from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_large.build import ADDRESS

INTERFACE = """
interface IVerifierStep {
    function verify(bytes calldata evidence) external returns(bytes memory);
}

"""

HISTORY = """
    function history(FinalizedState calldata a, FinalizedState calldata e, StateFields calldata fields, bytes calldata path)
        external pure returns (bool)
    {
        return NativeHistory.verify(a, e, fields, path);
    }

"""

FORWARD = """    // Each ABI entry point has a fixed selector on the pinned registry.
    function _dispatch() private returns(bytes memory) {
        (bool ok,bytes memory out) = REGISTRY.delegatecall(msg.data);
        return _result(ok,out);
    }

    function handover(bytes calldata) external {
        if (_dispatch().length != 0) revert BadSequence();
    }

    function advance(bytes calldata) public returns (FinalizedState memory) {
        return abi.decode(_dispatch(),(FinalizedState));
    }

    function catchUp(bytes calldata, bytes calldata) external returns (FinalizedState memory) {
        return abi.decode(_dispatch(),(FinalizedState));
    }

    function publishFix(StateFields calldata, bytes calldata) external returns (FinalizedState memory) {
        return abi.decode(_dispatch(),(FinalizedState));
    }

"""


def move(host):
    """Move publication to Registry and the pure history check to Tables."""
    start = "    function _authorize("
    stop = "    constructor(bytes32 expected"
    authorize = host[host.index(start) : host.index(stop)]
    host = portion(host, start, stop, "")
    stage = "    event Handover("
    finish = "    function _finish(bytes calldata evidence)"
    verify = "    function verify(bytes calldata evidence)"
    methods = host[host.index(stage) : host.index(verify)]
    host = portion(host, finish, verify, FORWARD)
    methods = replace(
        methods,
        "this.verify(evidence)",
        "IVerifierStep(address(this)).verify(evidence)",
    )
    methods = replace(methods, "public virtual returns", "external returns")
    check(methods.count("external returns") == 3, "unexpected finalizers")
    methods = methods.replace("external returns", "external inHost returns")
    methods = replace(
        methods,
        "bytes calldata evidence) external {",
        "bytes calldata evidence) external inHost {",
    )
    check(methods.count("NativeHistory.verify(") == 2, "direct history checks")
    methods = methods.replace(
        "NativeHistory.verify(", "Tables(" + ADDRESS["Tables"] + ").history("
    )
    host = replace(
        host,
        "contract Tables is Format {",
        INTERFACE + "contract Tables is Format {" + HISTORY,
    )
    host = replace(
        host,
        "contract Registry is Format {",
        "contract Registry is Format {\n" + authorize + methods,
    )
    host = replace(host, "            30\n", "            31\n")
    return replace(
        host, "uint32(30),accepted.blockRoot", "uint32(31),accepted.blockRoot"
    )
