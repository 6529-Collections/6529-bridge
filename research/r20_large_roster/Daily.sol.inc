    function store(Day storage d, bytes calldata rows) internal {
        if (d.count != 0 || rows.length == 0 || rows.length % 9 != 0 || rows.length > MAX_KEYS * 9) {
            revert WrongRoster();
        }
        d.count = uint16(rows.length/9);
        d.rowsHash = keccak256(rows);
        if (d.rowsHash == 0) revert WrongRoster();
    }

    /// All uses recheck the authenticated digest. Zero transient storage is not a witness.
    function _scope(Day storage d) private pure returns (uint256) {
        bytes32 slot;
        assembly ("memory-safe") { slot := d.slot }
        return uint256(keccak256(abi.encode("6529.LabV29.Rows",slot)));
    }

    function prepare(Day storage d, bytes calldata rows) internal {
        if (d.count == 0 || rows.length != uint256(d.count)*9 || keccak256(rows) != d.rowsHash) revert WrongRoster();
        uint256 index = _scope(d);
        assembly ("memory-safe") {
            tstore(index,1)
            for { let i := 0 } lt(i,rows.length) { i := add(i,32) } {
                index := add(index,1)
                tstore(index,calldataload(add(rows.offset,i)))
            }
        }
    }

    function loadRows(Day storage d) internal view returns (bytes memory rows) {
        uint256 size = uint256(d.count)*9;
        uint256 index = _scope(d);
        bool prepared;
        assembly ("memory-safe") { prepared := eq(tload(index),1) }
        if (size == 0 || !prepared) revert WrongRoster();
        rows = new bytes(size+32);
        assembly ("memory-safe") {
            for { let i := 0 } lt(i,size) { i := add(i,32) } {
                index := add(index,1)
                mstore(add(add(rows,32),i),tload(index))
            }
            mstore(add(add(rows,32),size),0)
            mstore(rows,size)
        }
        if (keccak256(rows) != d.rowsHash) revert WrongRoster();
    }

    /// Full native LT-sum opening, even when the validated identity pages already exist.
    function install(Day storage d, uint32 day, bytes32 trustedRoot, bytes32 pairs, bytes calldata rows, Book storage book)
        internal
    {
        address directory = book.directories[pairs];
        if (directory == address(0)) revert MissingPage();
        if (trustedRoot == 0 || d.root != 0 || d.count != 0) revert WrongRoster();
        store(d, rows);
        uint256 n = d.count;
        if (uint16(bytes2(_read(directory,1))) != n) revert WrongRoster();
        d.directory = directory;
        d.pairs = pairs;
        bytes32[] memory hashes = new bytes32[](n);
        uint64[] memory sums = new uint64[](n);
        uint64 active;
        uint64 first;
        address page;
        for (uint256 i; i < n; ++i) {
            if ((i & 31) == 0) page = pageAt(d,i);
            uint256 pos = 1+160*(i&31);
            bytes32 keyId = _read(page,pos);
            bytes32 account = _read(page,pos+32);
            uint64 weight = uint64(bytes8(rows[i*9:]));
            uint8 flags = uint8(rows[i*9+8]);
            if (flags == 1) first += weight;
            else if (flags == 2) active += weight;
            else if (flags != 0) revert WrongRoster();
            sums[i] = weight;
            hashes[i] = keccak256(abi.encode(keccak256("6529.ChainRosterLeaf.v1"),
                keyId, account, weight, flags == 1, flags == 2));
        }
        d.x = active;
        d.f = first;
