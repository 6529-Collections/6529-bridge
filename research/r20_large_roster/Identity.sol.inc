    // A page records only validated public identities. Root authorization is separate.
    struct Book {
        mapping(bytes32 => address) pages;
        mapping(bytes32 => address) directories;
    }

    error AlreadyInstalled();
    error MissingPage();
    event Staged(bytes32 indexed digest, address indexed page);
    event Registered(bytes32 indexed pairs, address indexed directory);

    function _save(bytes memory data) private returns (address page) {
        bytes memory runtime = bytes.concat(hex"00", data);
        page = address(new DataPage(runtime));
        if (page.codehash != keccak256(runtime)) revert WrongRoster();
    }

    function stage(Book storage book, bytes calldata payload) internal returns (address page) {
        uint256 n = payload.length / 176;
        if (n == 0 || n > 32 || n * 176 != payload.length) revert WrongRoster();
        bytes memory data = new bytes(160 * n);
        bytes memory pairs = new bytes(80 * n);
        bytes32 prior;
        for (uint256 i; i < n; ++i) {
            uint256 j = i * 176;
            bytes calldata compressed = payload[j:j+48];
            bytes calldata affine = payload[j+80:j+176];
            // Retain both coordinate checks, the compressed-key check and the subgroup check.
            bytes memory point = CheckpointBls.key(compressed, affine);
            bytes32 id = keccak256(abi.encode(keccak256("6529.KeyId.v1"), 4, keccak256(compressed)));
            if (i != 0 && id <= prior) revert WrongRoster();
            prior = id;
            assembly ("memory-safe") {
                let src := add(payload.offset, j)
                calldatacopy(add(add(pairs,32),mul(i,80)),src,80)
                let dst := add(add(data,32),mul(i,160))
                mstore(dst,id)
                // account || x || y, removing only the two 16-byte zero pads
                calldatacopy(add(dst,32),add(src,48),32)
                mcopy(add(dst,64),add(point,48),48)
                mcopy(add(dst,112),add(point,112),48)
            }
        }
        bytes32 digest = keccak256(pairs);
        if (book.pages[digest] != address(0)) revert AlreadyInstalled();
        page = _save(data);
        book.pages[digest] = page;
        emit Staged(digest, page);
    }

    function _read(address page, uint256 off) private view returns (bytes32 value) {
        assembly ("memory-safe") {
            extcodecopy(page,0,off,32)
            value := mload(0)
        }
    }

    function register(Book storage book, bytes calldata pairs, bytes calldata order)
        internal returns (address directory)
    {
        uint256 n = pairs.length / 80;
        if (n == 0 || n > MAX_KEYS || pairs.length != 80*n || order.length != 2*n) revert WrongRoster();
        bytes32 digest = keccak256(pairs);
        if (digest == 0 || book.directories[digest] != address(0)) revert AlreadyInstalled();
        bytes memory pages = new bytes(20*((n+31)/32));
        bytes32 last;
        for (uint256 j; j < n; j += 32) {
            uint256 end = j+32 < n ? j+32 : n;
            address page = book.pages[keccak256(pairs[80*j:80*end])];
            if (page == address(0)) revert MissingPage();
            if (page.code.length != 1+160*(end-j) || (j != 0 && _read(page,1) <= last)) revert WrongRoster();
            last = _read(page,1+160*(end-j-1));
            assembly ("memory-safe") {
                mstore(0,shl(96,page))
                mcopy(add(add(pages,32),mul(div(j,32),20)),0,20)
            }
        }
        // Strict (account, index) order over n in-range indices proves a bijection.
        // The index is a tie-breaker because all key IDs are strictly increasing.
        bytes32 previous;
        uint256 prior;
        for (uint256 i; i < n; ++i) {
            uint256 k = uint16(bytes2(order[2*i:]));
            if (k >= n) revert WrongRoster();
            bytes32 account = bytes32(pairs[80*k+48:]);
            if (i != 0 && (account < previous || (account == previous && k <= prior))) revert WrongRoster();
            previous = account;
            prior = k;
        }
        directory = _save(bytes.concat(bytes2(uint16(n)), pages, order));
        book.directories[digest] = directory;
        emit Registered(digest, directory);
    }

    function pageAt(Day storage d, uint256 i) internal view returns (address) {
        if (i >= d.count) revert WrongRoster();
        return address(bytes20(_read(d.directory,3+20*(i>>5))));
    }

    function orderAt(Day storage d, uint256 j) internal view returns (uint256) {
        if (j >= d.count) revert WrongRoster();
        return uint16(bytes2(_read(d.directory,3+20*((uint256(d.count)+31)/32)+2*j)));
    }

    function idAt(Day storage d,uint256 i) internal view returns(bytes32) {
        return _read(pageAt(d,i),1+160*(i&31));
    }

    function accountAt(Day storage d,uint256 i) internal view returns(bytes32) {
        return _read(pageAt(d,i),33+160*(i&31));
    }

    function keyAt(Day storage d,uint256 i) internal view returns(bytes memory point) {
        address page = pageAt(d,i);
        uint256 offset = 65+160*(i&31);
        point = new bytes(128);
        assembly ("memory-safe") {
            extcodecopy(page,add(point,48),offset,48)
            extcodecopy(page,add(point,112),add(offset,48),48)
        }
    }
