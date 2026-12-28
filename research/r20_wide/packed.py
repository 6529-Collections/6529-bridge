"""Optional storage comparison. Every row preserves the uint64 weight and both flags."""

from .transform import portion, replacements

STORE = """
    function store(Day storage d, bytes memory rows) internal {
        if (d.records != address(0) || rows.length == 0 || rows.length%9!=0 || rows.length>MAX_KEYS*9) revert WrongRoster();
        d.count=uint16(rows.length/9);
        bytes memory data=bytes.concat(hex"00",rows);
        address records=address(new WeightPage(data));
        if(records.codehash != keccak256(data)) revert WrongRoster();
        d.records=records;
    }

    function loadRows(Day storage d) internal view returns(bytes memory rows) {
        uint256 size=uint256(d.count)*9;
        address page=d.records;
        if(size==0 || page.code.length != size+1) revert WrongRoster();
        // Leave a full padded word for reading even the last row.
        rows=new bytes(size+32);
        assembly ("memory-safe") {
            extcodecopy(page,add(rows,32),1,size)
            mstore(rows,size)
        }
    }
    function rowAt(bytes memory rows,uint256 i) internal pure returns(uint256 v) {
        if(i>=rows.length/9) revert WrongRoster();
        assembly ("memory-safe") {
            v := shr(184,mload(add(add(rows,32),mul(i,9))))
        }
    }
    function weightAt(bytes memory rows,uint256 i) internal pure returns(uint64) {
        return uint64(rowAt(rows,i)>>8);
    }
    function activeAt(bytes memory rows,uint256 i) internal pure returns(uint64) {
        uint256 v=rowAt(rows,i);
        return v&2!=0 ? uint64(v>>8):0;
    }
"""


def roster(s):
    s = portion(
        s,
        "            d.weights.push(e.weight);",
        "            bytes memory point =",
        """            uint256 encoded=(uint256(e.weight)<<8) | (e.active ? 2 : (e.first ? 1 : 0));
            assembly ("memory-safe") {
                mstore(0,shl(184,encoded))
                mcopy(add(add(rows,32),mul(i,9)),0,9)
            }
""",
    )
    s = replacements(
        s,
        [
            ("        uint64[] weights;\n        bool[] active;", ""),
            ("        bool[] first;", ""),
            (
                "        uint32 borrowedDay;",
                """        uint32 borrowedDay;
        uint16 count;
        address records;""",
            ),
            (
                "bytes[8] memory content;",
                "bytes[8] memory content;\n        bytes memory rows=new bytes(9*n);",
            ),
            (
                "        d.pairs = keccak256(order);",
                "        d.pairs = keccak256(order);\n        store(d,rows);",
            ),
            (
                "        uint256 order;",
                "        uint256 order;\n        bytes memory rows=loadRows(d);",
            ),
            (
                "            uint64 weight = d.weights[i];",
                "            uint64 weight = weightAt(rows,i);",
            ),
            (
                "        bytes32 account = accountAt(",
                "        bytes memory rows=loadRows(d);\n        bytes32 account = accountAt(",
            ),
            (
                "                weight -= d.weights[i];",
                "                weight -= weightAt(rows,i);",
            ),
        ],
    )
    # Both sorted lists use a count bound when read by ID.
    s = s.replace(".weights.length", ".count")
    return (
        s.rstrip()[:-1]
        + STORE
        + """
}
contract WeightPage {
    constructor(bytes memory data) {
        assembly ("memory-safe") { return(add(data,32),mload(data)) }
    }
}
"""
    )


def kernel(s):
    s = portion(
        s,
        "        for (uint256 off; off < rows.length;",
        "        emit Reused(",
        "        d.store(rows);\n",
    )
    s = replacements(
        s,
        [
            (
                "        uint64 active;",
                "        uint64 active;\n        bytes memory rows=d.loadRows();",
            ),
            (
                "if (d.active[i]) active += d.weights[i];",
                "active += R20Roster.activeAt(rows,i);",
            ),
            (
                "        w.eligible = current;",
                "        w.eligible = current;\n        bytes memory rows=today.loadRows();",
            ),
            (
                "w.eligibleWeight += today.weights[i];",
                "w.eligibleWeight += R20Roster.weightAt(rows,i);",
            ),
            (
                "        uint64 upper;",
                "        uint64 upper;\n        bytes memory rows=d.loadRows();",
            ),
            (
                "if (((b.seen >> j) & 1) == 1 && d.active[j]) upper += d.weights[j];",
                "if (((b.seen >> j) & 1) == 1) upper += R20Roster.activeAt(rows,j);",
            ),
        ],
    )
    return s.replace(".weights.length", ".count")
