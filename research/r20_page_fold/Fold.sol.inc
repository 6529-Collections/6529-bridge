        bytes32 leafDomain = keccak256("6529.ChainRosterLeaf.v1");
        bytes32 nodeDomain = keccak256("6529.MerkleSumNode.v1");
        uint256 bad = uint32(WrongRoster.selector);
        uint256 width = (n+31)/32;
        if (width > 32 || directory.code.length != 3+20*width+2*n) revert WrongRoster();

        // Reuse one page, one preimage and two 32-entry (hash, sum) levels.
        bytes memory scratch = new bytes(5120+192+2048+2048);
        bytes32 top;
        uint256 weight;
        uint256 active;
        uint256 first;
        assembly ("memory-safe") {
            // Match the checked uint64 sums in the reference implementation.
            function overflow() {
                mstore(0,0x4e487b71)
                mstore(32,0x11)
                revert(28,36)
            }
            function fold(base,len,tmp,domain) {
                mstore(tmp,domain)
                for {} gt(len,1) {} {
                    let read := base
                    let end := add(base,mul(len,64))
                    let dst := base
                    for {} lt(add(read,64),end) {read:=add(read,128)} {
                        // Preserve both hashes and uint64 sums before overwriting.
                        mcopy(add(tmp,32),read,128)
                        mstore(dst,keccak256(tmp,160))
                        mstore(add(dst,32),add(mload(add(tmp,64)),mload(add(tmp,128))))
                        dst:=add(dst,64)
                    }
                    if lt(read,end) {mcopy(dst,read,64)}
                    len:=shr(1,add(len,1))
                }
            }

            let page := add(scratch,32)
            let tmp := add(page,5120)
            let leaves := add(tmp,192)
            let peaks := add(leaves,2048)
            let next := rows.offset
            for {let k:=0} lt(k,width) {k:=add(k,1)} {
                let count := sub(n,mul(k,32))
                if gt(count,32) {count:=32}
                extcodecopy(directory,0,add(3,mul(k,20)),20)
                let addr := shr(96,mload(0))
                let size := mul(count,160)
                if iszero(eq(extcodesize(addr),add(size,1))) {
                    mstore(0,bad)
                    revert(28,4)
                }
                extcodecopy(addr,page,1,size)
                mstore(tmp,leafDomain)
                for {let i:=0} lt(i,count) {i:=add(i,1)} {
                    // store() fixed the exact calldata length to n*9.
                    let record := calldataload(next)
                    next:=add(next,9)
                    let w := shr(192,record)
                    let flags := byte(8,record)
                    switch flags
                    case 0 {}
                    case 1 {
                        first:=add(first,w)
                        if shr(64,first) {overflow()}
                    }
                    case 2 {
                        active:=add(active,w)
                        if shr(64,active) {overflow()}
                    }
                    default {
                        mstore(0,bad)
                        revert(28,4)
                    }
                    // ID and account are the first two words of each record.
                    mcopy(add(tmp,32),add(page,mul(i,160)),64)
                    mstore(add(tmp,96),w)
                    mstore(add(tmp,128),eq(flags,1))
                    mstore(add(tmp,160),eq(flags,2))
                    let entry:=add(leaves,mul(i,64))
                    mstore(entry,keccak256(tmp,192))
                    mstore(add(entry,32),w)
                }
                // 32 is a power of two. On a short last page, carrying
                // the odd tail through empty levels leaves its root unchanged.
                fold(leaves,count,tmp,nodeDomain)
                mcopy(add(peaks,mul(k,64)),leaves,64)
            }
            fold(peaks,width,tmp,nodeDomain)
            top:=mload(peaks)
            weight:=mload(add(peaks,32))
            // Every partial sum is nonnegative and bounded by this total.
            // The wide accumulator fits 1024 uint64 values without wrapping.
            if shr(64,weight) {overflow()}
        }
        d.x=uint64(active);
        d.f=uint64(first);
        d.w=uint64(weight);
