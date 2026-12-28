    // Count first inclusion by roster index. A nonzero multiplicity
    // contributes exactly one bit, including inactive or zero-weight rows.
    function tally(bytes memory indices,uint256 participants,bytes memory rows,uint256[4] memory included)
        internal pure returns(uint64)
    {
        uint256 n = rows.length / 9;
        if (n==0 || n>1024 || rows.length!=9*n || indices.length>256 ||
            indices.length%2!=0 || participants>>(indices.length/2)!=0) revert WrongRoster();
        uint256 active;
        assembly ("memory-safe") {
            let offset:=0
            for {} participants {} {
                if and(participants,1) {
                    // Each read ends with the selected two-byte BE index.
                    let i:=and(mload(add(add(indices,2),offset)),0xffff)
                    if iszero(lt(i,n)) { active:=not(0) break }
                    let p:=add(included,shl(5,shr(8,i)))
                    let m:=mload(p)
                    let bit:=shl(and(i,255),1)
                    if iszero(and(m,bit)) {
                        mstore(p,or(m,bit))
                        // loadRows supplies a complete trailing word of padding.
                        let row:=mload(add(add(rows,32),mul(9,i)))
                        if and(byte(8,row),2) {active:=add(active,shr(192,row))}
                    }
                }
                offset:=add(offset,2)
                participants:=shr(1,participants)
            }
        }
        // At most 128 uint64 values enter the wide accumulator.
        if (active>type(uint64).max) revert WrongRoster();
        return uint64(active);
    }
