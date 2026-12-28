"""Widen the packed verifier's exact participation, committee and lookback checks."""

from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_wide.transform import replacements


def proofs(s):
    return replacements(
        s,
        [
            ("uint256 seen;", "uint256[4] seen;"),
            ("uint256[4] prior;", "uint256[4][4] prior;"),
            ("(uint256 bits, uint8 size)", "(uint256[4] memory bits, uint8 size)"),
            ("return (0, 0);", "return (bits, 0);"),
            ("v.length > 40", "v.length > 136"),
            (
                "Range 9..40 above limits size to 1..32.",
                "Range 9..136 limits size to 1..128.",
            ),
            (
                "bits |= uint256(uint8(v[8 + i])) << (8 * i);",
                "bits[i>>5] |= uint256(uint8(v[8 + i])) << (8 * (i&31));",
            ),
        ],
    )


def evidence(s):
    s = replacements(
        s,
        [
            ("uint32 participants;", "uint256 participants;"),
            ("n > 32 || v.length", "n > 128 || v.length"),
            (
                "bytes memory signers;",
                "bytes memory signers = new bytes(n*160);\n        uint256 used;",
            ),
            (
                "signers = bytes.concat(signers, committee[i], bytes32(uint256(count)));",
                """bytes calldata key=committee[i];
            assembly ("memory-safe") {
                let dst := add(add(signers,32),used)
                calldatacopy(dst,key.offset,128)
                mstore(add(dst,128),and(count,65535))
            }
            used += 160;""",
            ),
            ("vote.participants |= uint32(1 << i);", "vote.participants |= 1 << i;"),
            (
                "if (vote.participants == 0) revert BadVote();",
                """if (vote.participants == 0) revert BadVote();
        assembly ("memory-safe") { mstore(signers,used) }""",
            ),
        ],
    )
    return s


def roster(s):
    s = replacements(
        s,
        [
            ("perm = new bytes(n);", "perm = new bytes(n*2);"),
            (
                "perm[i] = bytes1(uint8(i));",
                """perm[2*i] = bytes1(uint8(i>>8));
            perm[2*i+1] = bytes1(uint8(i));""",
            ),
            (
                "(perm[i], perm[j]) = (perm[j], perm[i]);",
                """(perm[2*i], perm[2*j]) = (perm[2*j], perm[2*i]);
            (perm[2*i+1], perm[2*j+1]) = (perm[2*j+1], perm[2*i+1]);""",
            ),
            ("uint8(perm[i]);", "(uint32(uint8(perm[2*i]))<<8) | uint8(perm[2*i+1]);"),
            (
                "uint256 bits) internal view returns (uint256 result)",
                "uint256[4] memory bits) internal view returns (uint256[4] memory result)",
            ),
            (
                "uint256 j;\n        while (i < prior.count",
                """uint256 j;
        if (prior.pairs == current.pairs && prior.count == current.count) return bits;
        while (i < prior.count""",
            ),
            (
                "((bits >> i) & 1) != 0) result |= 1 << j;",
                "has(bits,i)) result[j>>8] |= 1 << (j&255);",
            ),
            (
                "function pick(Day storage d, uint256 mask,",
                """function has(uint256[4] memory mask,uint256 i) internal pure returns(bool) {
        return (mask[i>>8] >> (i&255)) & 1 != 0;
    }
    function allKeys() private pure returns(uint256[4] memory mask) {
        for(uint256 j;j<4;j++) mask[j]=type(uint256).max;
    }
    function pick(Day storage d, uint256[4] memory mask,""",
            ),
            ("if (mask & (1 << i) == 0)", "if (!has(mask,i))"),
            ("uint256 mask, uint64 weight", "uint256[4] memory mask, uint64 weight"),
            ("mask = 0;", "mask = [uint256(0),0,0,0];"),
            ("if (mask == 0)", "if ((mask[0]|mask[1]|mask[2]|mask[3]) == 0)"),
            ("mask = type(uint256).max;", "mask = allKeys();"),
            ("if (mask & (1 << i) != 0 &&", "if (has(mask,i) &&"),
            ("mask &= ~(1 << i);", "mask[i>>8] &= ~(1 << (i&255));"),
        ],
    )
    s = portion(
        s,
        "        perm = new bytes(n*2);",
        "        }\n        for (uint256 i = start; i < end;",
        """
        // Pair swaps use an extra word of padding only during construction.
        // The egress and any resumed chunk use exactly two bytes per index.
        bytes32 domain = keccak256("6529.ChainShuffle.v1");
        perm = new bytes(n*2+32);
        assembly ("memory-safe") {
            mstore(perm,mul(n,2))
            let base := add(perm,32)
            for {let i:=0} lt(i,n) {i:=add(i,1)} {
                let ptr:=add(base,mul(2,i))
                mstore8(ptr,shr(8,i))
                mstore8(add(ptr,1),i)
            }
            let buf:=mload(64)
            mstore(buf,domain)
            mstore(add(buf,32),seed)
            let h:=0
            for {let i:=sub(n,1)} gt(i,0) {i:=sub(i,1)} {
                let m:=sub(sub(n,1),i)
                if iszero(and(m,3)) {
                    mstore(add(buf,64),shr(2,m))
                    h:=keccak256(buf,96)
                }
                let j:=mod(shr(192,h),add(i,1))
                h:=shl(64,h)
                let a:=add(base,mul(2,i))
                let b:=add(base,mul(2,j))
                let tmp:=shr(240,mload(a))
                mcopy(a,b,2)
                mstore8(b,shr(8,tmp))
                mstore8(add(b,1),tmp)
            }
        }
""",
    )
    return s.replace("pick(d, type(uint256).max,", "pick(d, allKeys(),")


def kernel(s):
    s = replacements(
        s,
        [
            ("uint256 seen;", "uint256[4] seen;"),
            ("uint256 eligible;", "uint256[4] eligible;"),
            ("uint256 included =", "uint256[4] memory included ="),
            ("uint256 bit = uint256(1) << i;", "uint256 bit = uint256(1) << (i&255);"),
            ("if ((included & bit)", "if ((included[i>>8] & bit)"),
            ("included |= bit;", "included[i>>8] |= bit;"),
            ("uint256 current;", "uint256[4] memory current;"),
            ("uint256 prior;", "uint256[4] memory prior;"),
            ("uint256 bits = b.prior[i];", "uint256[4] memory bits = b.prior[i];"),
            ("bits >> d.count != 0", "!_valid(bits,d.count)"),
            (
                "if (_day(e * 8) == currentDay) current |= bits;\n            else prior |= bits;",
                """uint256[4] memory dest = _day(e*8)==currentDay ? current : prior;
            for (uint256 k;k<4;k++) dest[k] |= bits[k];""",
            ),
            (
                "if (prior != 0) {\n            current |= _source(rosters[currentDay - 1]).translate(_source(today), prior);",
                """if ((prior[0]|prior[1]|prior[2]|prior[3]) != 0) {
            uint256[4] memory converted = _source(rosters[currentDay - 1]).translate(_source(today), prior);
            for (uint256 k;k<4;k++) current[k] |= converted[k];""",
            ),
            ("if ((current >> i) & 1 == 1)", "if (R20Roster.has(current,i))"),
            ("b.seen >> n != 0", "!_valid(b.seen,n)"),
            ("if (((b.seen >> j) & 1) == 1)", "if (R20Roster.has(b.seen,j))"),
            (
                "bytes32 id,uint256 eligible,uint64",
                "bytes32 id,uint256[4] memory eligible,uint64",
            ),
            ("w.seen = 0;", "w.seen = [uint256(0),0,0,0];"),
            (
                "    function _initialVoteSet(",
                """    function _valid(uint256[4] memory mask,uint256 n) private pure returns(bool) {
        if(n==0 || n>1024) return false;
        for(uint256 i;i<4;i++) {
            if(n<=256*i) {if(mask[i]!=0) return false;}
            else if ((mask[i]>>(n-256*i))!=0) return false;
        }
        return true;
    }

    function _initialVoteSet(""",
            ),
        ],
    )
    # Tentative progress cannot bind overlap tags until the last frame is checked.
    return replace(s, "} else observed[e] = tag;", "}")
