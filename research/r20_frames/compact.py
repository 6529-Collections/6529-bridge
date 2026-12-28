"""Generate the isolated remaining-frame controller from the V33 template."""

from research.long_link.build import replace


def host(text):
    """Check a complete link at preparation and carry an authenticated remainder.

    A first call submits all frames so Checks.begin can examine range and next
    roster. A continuation carries both points, original input digest, terminal
    opening and all frames from its offset. No caller supplies trusted state.
    """
    text = replace(text, "            33\n", "            34\n")
    text = replace(
        text, "uint32(33),accepted.blockRoot", "uint32(34),accepted.blockRoot"
    )
    text = replace(
        text,
        "    function process(Link[] calldata links,",
        """    // Each remaining frame binds the signed bytes, state and vote evidence.
    function _tail(Link calldata link, uint8 base, uint8 at)
        private pure returns (bytes32)
    {
        uint256 first = at - base;
        bytes32[] memory frames = new bytes32[](link.suffix.length - first);
        for (uint256 i; i < frames.length; ++i) {
            frames[i] = keccak256(abi.encode(link.suffix[first+i]));
        }
        return keccak256(abi.encode(
            link.selected, link.parent, link.proofs[base == 0 ? 8 : 0], frames
        ));
    }

    function process(Link[] calldata links,""",
    )
    for old, new in (
        (
            "start>=stop || stop>8 || stop>links[0].suffix.length",
            "start>=stop || stop>8",
        ),
        (
            "Link calldata link=links[0];",
            """Link calldata link=links[0];
        uint8 base = start;
        uint256 end = base + link.suffix.length;
        if (stop > end || end > 8) revert BadSequence();
        if (base != 0 && (link.ancestry.length != 32 || link.proofs.length != 1 ||
            link.current.length != 0 || link.successor.length != 0)) revert BadSequence();""",
        ),
        (
            "d.rowsHash,keccak256(abi.encode(links))",
            "d.rowsHash,base == 0 ? keccak256(abi.encode(links)) : bytes32(link.ancestry)",
        ),
        (
            "abi.encode(scope,start,keccak256(memo))",
            "abi.encode(scope,start,keccak256(memo),_tail(link,base,start))",
        ),
        ("if(stop<link.suffix.length && progress", "if(stop<end && progress"),
        ("if(stop==link.suffix.length) return state;", "if(stop==end) return state;"),
        (
            "abi.encode(scope,stop,keccak256(state))",
            "abi.encode(scope,stop,keccak256(state),_tail(link,base,stop))",
        ),
        (
            "if (start==0 || start>stop || stop>link.suffix.length",
            """// Checks.begin accepts 9 or 13 openings. One opening can only
        // continue a matching preparation under the current frontier.
        uint8 base = link.proofs.length == 1 ? start : 0;
        if (start==0 || start>stop || stop>base+link.suffix.length""",
        ),
        (
            "w=_signed(w,link.suffix[i],w.slot+1,day);",
            "w=_signed(w,link.suffix[i-base],w.slot+1,day);",
        ),
        (
            "if(stop<link.suffix.length) return abi.encode(w);",
            "if(stop<base+link.suffix.length) return abi.encode(w);",
        ),
        (
            "openings.realized(w.tip,link.proofs[8],w.base.ffg);",
            "openings.realized(w.tip,link.proofs[base == 0 ? 8 : 0],w.base.ffg);",
        ),
    ):
        text = replace(text, old, new)
    return text
