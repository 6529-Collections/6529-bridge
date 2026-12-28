    function directoryVote(
        bytes calldata v,
        bytes calldata point,
        bytes32 network,
        bytes32 roster,
        address directory,
        uint16 seats,
        bytes calldata positions
    ) external view returns (Vote memory vote) {
        if (msg.sender != CHECKED_CONTROLLER || positions.length % 2 != 0) revert BadVote();
        uint256 n = positions.length / 2;
        vote = _voteHeader(v,network,roster,n);
        (bytes memory signers,uint256 included) = _gather(v,directory,seats,positions);
        vote.participants = included;
        _verifyVote(v,point,vote,signers);
    }

    // The controller obtains the immutable directory from the authorized list.
    // Reuse the exact stage-validated coordinates, in committee order.
    function _gather(bytes calldata v,address directory,uint256 seats,bytes calldata positions)
        internal view returns (bytes memory signers,uint256 included)
    {
        if (seats == 0 || seats > 1024) revert BadVote();
        uint256 pages = (seats+31)/32;
        uint256 head = 3 + 20*pages;
        if (directory.code.length != head + 2*seats) revert BadVote();
        bytes memory table = new bytes(head+32);
        uint256 count;
        assembly ("memory-safe") {
            extcodecopy(directory,add(table,32),0,head)
            count:=shr(232,mload(add(table,32)))
        }
        if (count != seats) revert BadVote();

        // _voteHeader fixes n <= 128, n > 0 and the entire count vector.
        signers = new bytes((positions.length/2)*160);
        uint256 valid = 1;
        assembly ("memory-safe") {
            let dst:=add(signers,32)
            for {let j:=0} lt(j,positions.length) {j:=add(j,2)} {
                let i:=shr(240,calldataload(add(positions.offset,j)))
                if iszero(lt(i,seats)) { valid:=0 break }
                let multiplicity:=shr(240,calldataload(add(add(v.offset,158),j)))
                if multiplicity {
                    let page:=shr(96,mload(add(add(table,35),mul(shr(5,i),20))))
                    let offset:=add(65,mul(and(i,31),160))
                    if lt(extcodesize(page),add(offset,96)) {valid:=0 break}
                    mstore(dst,0)
                    // Read x||y in one copy, then insert the second 16-byte pad.
                    extcodecopy(page,add(dst,16),offset,96)
                    mstore(add(dst,96),mload(add(dst,80)))
                    mstore(add(dst,64),shr(128,mload(add(dst,64))))
                    mstore(add(dst,128),multiplicity)
                    dst:=add(dst,160)
                    included:=or(included,shl(shr(1,j),1))
                }
            }
            mstore(signers,sub(dst,add(signers,32)))
        }
        if (valid == 0 || included == 0) revert BadVote();
    }
