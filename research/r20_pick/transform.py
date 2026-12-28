"""V35 proposer and eligibility mix-in for the generated V33 tree."""

from research.long_link.build import replace
from research.r20_fast64.build import portion

PICK = """
        bytes memory rows=loadRows(d);
        uint256 n=d.count;
        // orderAt uses the same immutable directory. This range is the exact
        // uint16BE permutation checked by register, after the page addresses.
        bytes memory order;
        if (rosterSlot) {
            address dir=d.directory;
            uint256 begin=3+20*((n+31)/32);
            if (dir.code.length!=begin+2*n) revert WrongRoster();
            order=new bytes(2*n+32);
            assembly ("memory-safe") { extcodecopy(dir,add(order,32),begin,mul(2,n)) }
        }
        bool direct = !rosterSlot && covers(mask,n);
        uint256 winner=n;
        // loadRows already checked the digest and n*9 length. Both memory
        // buffers have one trailing word so even the last read is in bounds.
        assembly ("memory-safe") {
            switch direct
            case 1 {
                for { let i:=0 } lt(i,n) { i:=add(i,1) } {
                    let weight:=shr(192,mload(add(add(rows,32),mul(9,i))))
                    if lt(r,weight) { winner:=i break }
                    r:=sub(r,weight)
                }
            }
            default {
            for { let j:=0 } lt(j,n) { j:=add(j,1) } {
                let i:=j
                if rosterSlot {
                    i:=shr(240,mload(add(add(order,32),mul(2,j))))
                    if iszero(lt(i,n)) { break }
                }
                let word:=mload(add(mask,shl(5,shr(8,i))))
                if and(shr(and(i,255),word),1) {
                    let weight:=shr(192,mload(add(add(rows,32),mul(9,i))))
                    if lt(r,weight) { winner:=i break }
                    r:=sub(r,weight)
                }
            }
            }
        }
        if (winner==n) revert WrongProposer();
        return winner;
    }

    // Bits outside the actual roster do not participate. For a full
    // 256-bit limb shl(width,1) is zero and sub(0,1) selects every bit.
    function covers(uint256[4] memory mask,uint256 n) internal pure returns(bool full) {
        assembly ("memory-safe") {
            full:=1
            for { let i:=0 } lt(i,n) { i:=add(i,256) } {
                let required:=sub(shl(sub(n,i),1),1)
                let word:=mload(add(mask,shr(3,i)))
                if xor(and(word,required),required) { full:=0 break }
            }
        }
    }

    // Both callers supply the roster's authenticated rows. The accumulator
    // covers at most 1024 uint64 weights and is checked before narrowing.
    function sum(bytes memory rows,uint256[4] memory mask,bool activeOnly)
        internal pure returns (uint64)
    {
        uint256 acc;
        assembly ("memory-safe") {
            let base:=add(rows,32)
            let n:=div(mload(rows),9)
            for { let i:=0 } lt(i,n) { i:=add(i,1) } {
                let word:=mload(add(mask,shl(5,shr(8,i))))
                if and(shr(and(i,255),word),1) {
                    let entry:=mload(add(base,mul(9,i)))
                    if or(iszero(activeOnly),and(byte(8,entry),2)) {
                        acc:=add(acc,shr(192,entry))
                    }
                }
            }
        }
        if (acc>type(uint64).max) revert WrongRoster();
        return uint64(acc);
    }

"""


def roster(text):
    text = portion(
        text,
        "        bytes memory rows=loadRows(d);\n        for (uint256 j; j < d.count; ++j) {",
        "    /// Native draw and backup.",
        PICK,
    )
    text = replace(text, "returns (bool backup)", "returns (uint256)")
    text = replace(
        text,
        "idAt(identities,primary) == id) return false;",
        "idAt(identities,primary) == id) return primary;",
    )
    return replace(
        text,
        """        if (idAt(identities,pick(d, mask, b % weight, false)) != id) revert WrongProposer();
        return true;""",
        """        uint256 winner = pick(d, mask, b % weight, false);
        if (idAt(identities,winner) != id) revert WrongProposer();
        return winner;""",
    )


def host(text):
    for before, after in (
        (
            "keys = new bytes[](indices.length);",
            "keys = new bytes[](indices.length);\n        R20Roster.Day storage source = _source(d);",
        ),
        ("_source(d).keyAt(indices[j])", "source.keyAt(indices[j])"),
        (
            "uint32 ruleVersion,uint64 oldestEpoch) external view onLink {",
            "uint32 ruleVersion,uint64 oldestEpoch) external view onLink returns (uint256) {",
        ),
        ("        actors.proposer(", "        return actors.proposer("),
        (
            "        _result(ok,result);\n        bytes[] memory items;",
            "        uint256 winner = abi.decode(_result(ok,result),(uint256));\n        bytes[] memory items;",
        ),
        ("_source(actors).keyOf(id)", "_source(actors).keyAt(winner)"),
        (
            "_initialVoteSet(R20Proofs.Base memory b, R20Roster.Day storage d)",
            "_initialVoteSet(R20Proofs.Base memory b, R20Roster.Day storage d, bytes memory rows)",
        ),
        (
            "_installWindow(Work memory w, R20Roster.Day storage today)",
            "_installWindow(Work memory w, R20Roster.Day storage today, bytes memory rows)",
        ),
        (
            "        _initialVoteSet(w.base,d);\n        _installWindow(w,d);",
            "        bytes memory rows=d.loadRows();\n        _initialVoteSet(w.base,d,rows);\n        _installWindow(w,d,rows);",
        ),
        (
            """        uint64 upper;
        bytes memory rows=d.loadRows();
        for (uint256 j; j < n; ++j) {
            if (R20Roster.has(b.seen,j)) upper += R20Roster.activeAt(rows,j);
        }""",
            "        uint64 upper=R20Roster.sum(rows,b.seen,true);",
        ),
        (
            """        bytes memory rows=today.loadRows();
        for (uint256 i; i < today.count; ++i) {
            if (R20Roster.has(current,i)) w.eligibleWeight += R20Roster.weightAt(rows,i);
        }""",
            "        w.eligibleWeight=R20Roster.covers(current,today.count) ? today.w : R20Roster.sum(rows,current,false);",
        ),
    ):
        text = replace(text, before, after)
    return text
