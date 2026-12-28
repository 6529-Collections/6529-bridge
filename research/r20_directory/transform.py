"""Pack the registered committee positions and preserve the V36 verification boundary."""

from pathlib import Path

from reader.codec import check
from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_large.build import ADDRESS, NAME

HERE = Path(__file__).resolve().parent


def roster(text):
    # Preserve the array interface for callers outside Sign. The shuffle,
    # slot bounds, empty slices and memoized permutation are shared.
    signature = "    function committee(Day storage d, bytes32 network, uint64 slot, bytes32 seedMix, bytes memory perm)"
    text = replace(
        text,
        signature,
        signature
        + """
        internal view returns (uint32[] memory indices,bytes memory ordered)
    {
        bytes memory selected;
        (selected,ordered)=packedCommittee(d,network,slot,seedMix,perm);
        indices=new uint32[](selected.length/2);
        for(uint256 i;i<indices.length;++i) {
            indices[i]=(uint32(uint8(selected[2*i]))<<8) | uint8(selected[2*i+1]);
        }
    }

    function packedCommittee(Day storage d, bytes32 network, uint64 slot, bytes32 seedMix, bytes memory perm)""",
    )
    text = replace(
        text,
        "returns (uint32[] memory indices, bytes memory)",
        "returns (bytes memory indices, bytes memory)",
    )
    text = replace(
        text, "return (new uint32[](0),perm);", "return (new bytes(0),perm);"
    )
    text = replace(
        text,
        "        indices = new uint32[](end - start);",
        "        indices = new bytes(2*(end-start));",
    )
    return replace(
        text,
        """        for (uint256 i = start; i < end; ++i) {
            indices[i - start] = (uint32(uint8(perm[2*i]))<<8) | uint8(perm[2*i+1]);
        }""",
        """        if (perm.length!=2*n) revert WrongRoster();
        assembly ("memory-safe") {
            mcopy(add(indices,32),add(add(perm,32),mul(start,2)),mload(indices))
        }""",
    )


def host(text):
    text = replace(
        text,
        "(uint32[] memory indices,bytes memory ordered) = d.committee(",
        "(bytes memory indices,bytes memory ordered) = d.packedCommittee(",
    )
    text = portion(
        text,
        "        bytes[] memory keys = new bytes[](indices.length);",
        "        uint256[4] memory included =",
        """        R20Roster.Day storage source = _source(d);
        if (source.count!=d.count || source.directory!=d.directory) revert BadRoster();
        R20Evidence.Vote memory vote = verifier.directoryVote(
            data,point,network,d.root,source.directory,source.count,indices
        );
""",
    )
    text = replace(
        text,
        "for (uint256 j; j < indices.length; ++j)",
        "for (uint256 j; j < indices.length/2; ++j)",
    )
    return replace(
        text,
        "            uint32 i = indices[j];",
        """            // Read exactly two bytes even in a final partial word.
            uint32 i;
            assembly ("memory-safe") {
                i:=and(mload(add(add(indices,2),mul(2,j))),65535)
            }""",
    )


def evidence(text):
    # Share the original header checks, digest and final signature gate.
    check(
        text.count("_registeredSum(signers);") == 1 and "used += 160;" in text,
        "expected V36 unit fold",
    )
    text = replace(
        text,
        "        uint256 n = committee.length;",
        """        uint256 n = committee.length;
        vote = _voteHeader(v,network,roster,n);
        _arrayVote(v,point,committee,vote,n);
    }

    function _voteHeader(bytes calldata v,bytes32 network,bytes32 roster,uint256 n)
        private pure returns (Vote memory vote)
    {""",
    )
    new = (HERE / "Directory.sol.inc").read_text(encoding="utf-8")
    new = replace(new, "CHECKED_CONTROLLER", ADDRESS[NAME])
    marker = "        bytes memory signers = new bytes(n*160);"
    text = replace(
        text,
        marker,
        """    }

"""
        + new
        + """
    function _arrayVote(bytes calldata v,bytes calldata point,bytes[] calldata committee,Vote memory vote,uint256 n)
        private view
    {
"""
        + marker,
    )
    return replace(
        text,
        "        _registeredSum(signers);",
        """        _verifyVote(v,point,vote,signers);
    }

    function _verifyVote(bytes calldata v,bytes calldata point,Vote memory vote,bytes memory signers) private view {
        _registeredSum(signers);""",
    )
