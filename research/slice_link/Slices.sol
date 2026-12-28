// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Fixed-width slices of the exact voter and detached hash lists
/// authenticated by the SHV2 proposal. A slice supplies no authority by
/// itself. The caller verifies each raw signature using the parent state.
library Slices {
    error WrongSlice();

    uint256 internal constant WIDTH = 32;
    uint256 internal constant STRIDE = 2 + 2264;

    function commit(uint32[] calldata voters, bytes32[] calldata hashes) internal pure returns (bytes32) {
        uint256 n = voters.length;
        if (n == 0 || n > 512 || hashes.length != n) revert WrongSlice();
        bytes32[] memory pages = new bytes32[]((n + WIDTH - 1) / WIDTH);
        for (uint256 i; i < n; i += WIDTH) {
            uint256 end = i + WIDTH < n ? i + WIDTH : n;
            pages[i / WIDTH] = keccak256(abi.encode(voters[i:end], hashes[i:end]));
        }
        return keccak256(abi.encode(pages));
    }

    function open(bytes32 expected, uint32 count, uint32 start, bytes32[] calldata pages, bytes calldata payload)
        internal
        pure
        returns (uint32[] memory voters, bytes[] memory signatures)
    {
        if (
            start >= count || start % WIDTH != 0 || count > 512 || pages.length != (count + WIDTH - 1) / WIDTH
                || keccak256(abi.encode(pages)) != expected
        ) revert WrongSlice();
        uint256 n = count - start;
        if (n > WIDTH) n = WIDTH;
        if (payload.length != n * STRIDE) revert WrongSlice();

        voters = new uint32[](n);
        signatures = new bytes[](n);
        bytes32[] memory hashes = new bytes32[](n);
        for (uint256 i; i < n; ++i) {
            uint256 pos = i * STRIDE;
            voters[i] = uint16(bytes2(payload[pos:pos + 2]));
            signatures[i] = payload[pos + 2:pos + STRIDE];
            hashes[i] = keccak256(signatures[i]);
        }
        if (keccak256(abi.encode(voters, hashes)) != pages[start / WIDTH]) revert WrongSlice();
    }
}
