// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

interface BlsWindow {
    function roster(uint32) external view returns (bytes32, uint256, uint64, uint64, uint64);
    function authorized(uint32) external view returns (bytes32);
    function configPin() external view returns (bytes32);
    function network() external view returns (bytes32);
    function committeeAt(uint64, bytes32) external view returns (uint32[] memory);
    function proposerAt(uint64, bytes32, uint32) external view returns (bytes32);
    function activeWeights(uint32) external view returns (bytes memory);
    function book() external view returns (address);
}

interface CompleteRoles {
    function descriptorTables() external view returns (bytes32, address[] memory);
    function prefix() external view returns (BlsWindow);
    function configPin() external view returns (bytes32);
    function roster() external view returns (bytes32);
    function network() external view returns (bytes32);
    function manifest() external view returns (bytes32);
}

/// Reconstruct public inputs only. No proof, signature or finality verification.
/// The caller authenticates the deployed code, both seeds, roots, source,
/// target and exact included indices from the staged signed frame.
contract DescriptorKeys {
    error BadRoles();
    error BadContext();
    error BadSigner();
    error WrongRole(); // NativeDuty ABI. Only the three fixed roles occur here.
    address internal immutable book;

    struct Context {
        uint64 slot;
        uint32 proposer;
        bytes32 proposalSeed;
        bytes32 voteSeed;
        bytes32 root;
        bytes32 parent;
        uint64 sourceEpoch;
        bytes32 source;
        bytes32 target;
    }

    bytes32 private constant TAG = keccak256("6529.Pilot.IndexedLeanXmssBatch.v1");
    address public immutable duties;
    uint32 public immutable count;
    BlsWindow internal immutable prefix;
    bytes32 internal immutable config;
    bytes32 internal immutable network;
    bytes32 internal immutable roster;

    constructor(address checker, uint32 size) {
        if (block.chainid != 31337 || (size != 1000 && size != 2000 && size != 4096)) revert BadRoles();
        duties = checker;
        count = size;
        CompleteRoles role = CompleteRoles(checker);
        prefix = role.prefix();
        config = role.configPin();
        network = role.network();
        roster = role.roster();
        (bytes32 list, uint256 n, uint64 w, uint64 x, uint64 f) = prefix.roster(20747);
        if (
            role.manifest() == 0 || list != roster || list != prefix.authorized(20747) || n != size || w == 0 || w != x
                || f != 0 || prefix.configPin() != config || prefix.network() != network
        ) revert BadRoles();
        book = prefix.book();
        _authenticateWeights(size);
        (, address[] memory tables) = _tables();
        for (uint256 i; i < tables.length; ++i) {
            uint256 remaining = size - i * 100;
            if (tables[i].code.length != 1 + 184 * (remaining > 100 ? 100 : remaining)) revert BadRoles();
        }
    }

    function _tables() internal view returns (bytes32 assignment, address[] memory tables) {
        if (block.chainid != 31337) revert BadRoles();
        (assignment, tables) = CompleteRoles(duties).descriptorTables();
        if (assignment == 0 || tables.length != (count + 99) / 100) revert BadRoles();
    }

    function openingHead(uint32 proposer) external view returns (bytes32 head) {
        if (proposer >= count) revert BadSigner();
        (, address[] memory tables) = _tables();
        address page = tables[proposer / 100];
        uint256 offset = 153 + 184 * uint256(proposer % 100);
        assembly ("memory-safe") {
            extcodecopy(page, 0, offset, 32)
            head := mload(0)
        }
    }

    // SeatBook creates one immutable code page per 128 entries. Day two
    // comes after ceil(count/128) pages. CREATE nonces are all below 128.
    function _weightPages(uint256 size) internal view returns (address[] memory pages) {
        address creator = book;
        uint256 n = (size + 127) >> 7;
        pages = new address[](n);
        assembly ("memory-safe") {
            mstore(0, or(shl(240, 0xd694), shl(80, creator)))
            for { let i := 0 } lt(i, n) { i := add(i, 1) } {
                mstore8(22, add(add(n, 1), i))
                mstore(
                    add(add(pages, 32), shl(5, i)),
                    and(keccak256(0, 23), 0xffffffffffffffffffffffffffffffffffffffff)
                )
            }
        }
    }

    // The nonce is only a locator. Compare every weight against the old
    // authorized state. The STOP prefix prevents execution or replacement.
    function _authenticateWeights(uint256 size) private view {
        bytes memory weights = prefix.activeWeights(20747);
        if (weights.length != 8 * size) revert BadRoles();
        address[] memory pages = _weightPages(size);
        for (uint256 j; j < pages.length; ++j) {
            address page = pages[j];
            uint256 remain = size - 128 * j;
            uint256 n = remain < 128 ? remain : 128;
            if (page.code.length != 1 + 169 * n) revert BadRoles();
            uint256 bad;
            assembly ("memory-safe") {
                extcodecopy(page, 0, 0, 1)
                bad := byte(0, mload(0))
                // The last load ends exactly at the final weight.
                let start := add(add(weights, 8), shl(10, j))
                for { let i := 0 } lt(i, n) { i := add(i, 1) } {
                    extcodecopy(page, 0, add(33, mul(i, 169)), 9)
                    let value := mload(0)
                    let expected := and(mload(add(start, shl(3, i))), 0xffffffffffffffff)
                    bad := or(bad, or(xor(byte(8, value), 1), xor(shr(192, value), expected)))
                }
            }
            if (bad != 0) revert BadRoles();
        }
    }

    // The first eight words are NativeDuty.message's static ABI.
    // The last three words hold the role page's ID and contiguous vote key.
    function _primary(
        bytes memory output,
        address[] memory tables,
        bytes32[11] memory msgWords,
        Context calldata c,
        bytes32 primary
    ) private view {
        address page = tables[c.proposer / 100];
        uint256 row = 1 + 184 * uint256(c.proposer % 100);
        assembly ("memory-safe") { extcodecopy(page, add(msgWords, 160), row, 32) }
        if (msgWords[5] != primary) revert BadSigner();
        msgWords[4] = bytes32(uint256(c.slot));
        msgWords[6] = bytes32(uint256(c.slot - 288));
        for (uint256 role = 2; role <= 3; ++role) {
            msgWords[3] = bytes32(role);
            msgWords[7] = role == 2
                ? keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), network, c.slot, c.root))
                : keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), network, c.slot / 8));
            assembly ("memory-safe") {
                let dst := add(output, mul(sub(role, 1), 96))
                let key := add(add(row, 32), mul(sub(role, 1), 40))
                extcodecopy(page, dst, add(key, 20), 20)
                extcodecopy(page, add(dst, 20), key, 20)
                mstore(add(dst, 64), shl(96, mload(add(msgWords, 192))))
                mstore(add(dst, 40), shl(192, 0x3635323953485331))
                mstore(add(dst, 48), keccak256(msgWords, 256))
            }
        }
    }

    function _committee(Context calldata c, uint32[] calldata voters) private view {
        uint32[] memory selected = prefix.committeeAt(c.slot - 1, c.voteSeed);
        uint256 size = count;
        if (selected.length != size / 8 || voters.length + (c.slot == 312 ? 1 : 0) != selected.length) {
            revert BadSigner();
        }
        uint256[16] memory bits;
        uint256 lowest = size;
        uint256 bad;
        assembly ("memory-safe") {
            let end := add(add(selected, 32), shl(5, mload(selected)))
            for { let ptr := add(selected, 32) } lt(ptr, end) { ptr := add(ptr, 32) } {
                let index := mload(ptr)
                if iszero(lt(index, size)) {
                    bad := 1
                    break
                }
                let addr := add(bits, shl(5, shr(8, index)))
                let mask := shl(and(index, 255), 1)
                let used := mload(addr)
                bad := or(bad, and(mask, used))
                mstore(addr, or(mask, used))
                if lt(index, lowest) { lowest := index }
            }
            let prev := 0
            for { let i := 0 } lt(i, voters.length) { i := add(i, 1) } {
                let index := calldataload(add(voters.offset, shl(5, i)))
                if or(lt(index, prev), iszero(lt(index, size))) {
                    bad := 1
                    break
                }
                let addr := add(bits, shl(5, shr(8, index)))
                bad := or(bad, iszero(and(shr(and(index, 255), mload(addr)), 1)))
                prev := add(index, 1)
            }
        }
        if (bad != 0 || (c.slot == 312 && voters[0] == lowest)) revert BadSigner();
    }

    // _committee bounds every index, the number of seats and uniqueness.
    function _votes(bytes memory output, address[] memory tables, bytes32[11] memory msgWords, uint32[] calldata voters)
        private
        view
        returns (uint64)
    {
        address[] memory weights = _weightPages(count);
        uint256 sum;
        uint256 missing;
        assembly ("memory-safe") {
            let scratch := add(msgWords, 256)
            let dst := add(output, 288)
            let leaf := shl(96, mload(add(msgWords, 192)))
            for { let i := 0 } lt(i, voters.length) { i := add(i, 1) } {
                let index := calldataload(add(voters.offset, shl(5, i)))
                let page := mload(add(add(tables, 32), shl(5, div(index, 100))))
                extcodecopy(page, scratch, add(1, mul(mod(index, 100), 184)), 72)
                mstore(add(msgWords, 160), mload(scratch))
                mstore(dst, mload(add(scratch, 52)))
                mstore(add(dst, 20), mload(add(scratch, 32)))
                mstore(add(dst, 64), leaf)
                mstore(add(dst, 40), shl(192, 0x3635323953485331))
                mstore(add(dst, 48), keccak256(msgWords, 256))
                dst := add(dst, 96)
                let wp := mload(add(add(weights, 32), shl(5, shr(7, index))))
                extcodecopy(wp, 0, add(33, mul(and(index, 127), 169)), 8)
                let value := shr(192, mload(0))
                missing := or(missing, iszero(value))
                sum := add(sum, value)
            }
        }
        if (missing != 0 || sum > type(uint64).max) revert BadSigner();
        // forge-lint: disable-next-line(unsafe-typecast)
        return uint64(sum);
    }

    /// Subclass hook. Pass the pages from _weightPages(count).
    function _weight(address[] memory pages, uint32 index) internal view returns (uint64 active) {
        if (index >= count) revert BadSigner();
        address page = pages[index / 128];
        assembly ("memory-safe") {
            extcodecopy(page, 0, add(33, mul(and(index, 127), 169)), 8)
            active := shr(192, mload(0))
        }
        if (active == 0) revert BadSigner();
    }

    /// The caller authenticates the staged frame. Return the native
    /// primary ID for comparison with the registered proposal row.
    function _validateFrame(Context calldata c, uint32[] calldata voters) internal view returns (bytes32 primary) {
        if (
            c.slot < 312 || c.slot > 320 || c.proposer >= count || c.parent == 0 || c.root == 0
                || c.sourceEpoch >= (c.slot - 1) / 8 || c.source == 0 || c.target == 0 || c.proposalSeed == 0
                || c.voteSeed == 0 || (c.slot % 8 != 0 && c.voteSeed != c.proposalSeed)
        ) revert BadContext();
        _committee(c, voters);
        return prefix.proposerAt(c.slot, c.proposalSeed, c.proposer);
    }

    function frame(Context calldata c, uint32[] calldata voters)
        external
        view
        virtual
        returns (bytes32 digest, uint64 totalWeight)
    {
        bytes32 primary = _validateFrame(c, voters);
        (bytes32 grant, address[] memory tables) = _tables();
        uint256 n = voters.length + 2;
        bytes memory output = new bytes(64 + 96 * n);
        bytes32 tag = TAG;
        assembly ("memory-safe") {
            mstore(add(output, 32), tag)
            mstore(add(output, 64), n)
        }
        bytes32[11] memory msgWords;
        msgWords[0] = keccak256("6529.NativeDuty.v1");
        msgWords[1] = config;
        msgWords[2] = grant;
        _primary(output, tables, msgWords, c, primary);
        uint64 duty = c.slot - 1;
        msgWords[3] = bytes32(uint256(1));
        msgWords[4] = bytes32(uint256(duty));
        msgWords[6] = bytes32(uint256(duty - 288));
        msgWords[7] = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"),
                network,
                duty,
                c.parent,
                c.sourceEpoch,
                c.source,
                duty / 8,
                c.target,
                roster
            )
        );
        totalWeight = _votes(output, tables, msgWords, voters);
        digest = keccak256(output);
    }
}
