// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Test-only BLS12-381 proof-of-possession suite for the validator's 32-byte digests.
/// The fixture supplies affine coordinates. Check their compressed encodings before
/// using the Prague precompiles, which check the curve and subgroup for MSM/pairing.
/// This assumes the roster's key registration checked possession.
library CheckpointBls {
    error InvalidPoint();
    error BadSignature();
    error PrecompileFailed(uint256 id);

    bytes constant DST = "BLS_SIG_BLS12381G2_XMD:SHA-256_SSWU_RO_POP_";
    bytes constant P =
        hex"1a0111ea397fe69a4b1ba7b6434bacd764774b84f38512bf6730d2a0f6b0f6241eabfffeb153ffffb9feffffffffaaab";
    bytes constant NEG_G1 = hex"0000000000000000000000000000000017f1d3a73197d7942695638c4fa9ac0fc3688c4f9774b905a14e3a3f171bac586c55e83ff97a1aeffb3af00adb22c6bb"
        hex"00000000000000000000000000000000114d1d6855d545a8aa7d76c8cf2e21f267816aef1db507c96655b9d5caac42364e6f38ba0ecb751bad54dcd6b939c2ca";

    function run(uint256 id, bytes memory input, uint256 size) private view returns (bytes memory output) {
        bool ok;
        (ok, output) = address(uint160(id)).staticcall(input);
        if (!ok || output.length != size) revert PrecompileFailed(id);
    }

    // blst serializes Fp2 imaginary part first. Compare y to (p-1)/2 in
    // that order and use its real part when the imaginary part is zero.
    function checkEncoding(bytes calldata compressed, bytes calldata affine) private pure {
        uint256 n = compressed.length;
        if (affine.length != 2 * n || uint8(affine[0]) >= 32) revert InvalidPoint();
        uint256 i = n;
        if (bytes32(affine[i:]) == 0 && bytes16(affine[i + 32:]) == 0) {
            if (n == 48) revert InvalidPoint();
            i += 48;
        }
        uint128 hi = uint128(bytes16(affine[i:]));
        uint256 lo = uint256(bytes32(affine[i + 16:]));
        bool large = hi > 0x0d0088f51cbff34d258dd3db21a5d66b
            || (hi == 0x0d0088f51cbff34d258dd3db21a5d66b
                && lo > 0xb23ba5c279c2895fb39869507b587b120f55ffff58a9ffffdcff7fffffffd555);
        if (
            compressed[0] != (affine[0] | (large ? bytes1(0xa0) : bytes1(0x80)))
                || keccak256(compressed[1:]) != keccak256(affine[1:n])
        ) revert InvalidPoint();
    }

    function key(bytes calldata compressed, bytes calldata affine) internal view returns (bytes memory) {
        if (compressed.length != 48) revert InvalidPoint();
        checkEncoding(compressed, affine);
        // Validate every coordinate before retaining the roster, even for a key
        // whose first duty falls after the next committee's.
        bytes memory point = bytes.concat(bytes16(0), affine[:48], bytes16(0), affine[48:]);
        return run(0x0c, bytes.concat(point, bytes32(uint256(1))), 128);
    }

    // RFC 9380 expand_message_xmd with SHA-256 and four 64-byte field inputs.
    function hashToG2(bytes32 digest) private view returns (bytes memory) {
        bytes memory dstPrime = bytes.concat(DST, bytes1(uint8(DST.length)));
        bytes32 seed = sha256(abi.encodePacked(bytes32(0), bytes32(0), digest, hex"010000", dstPrime));
        bytes32 previous;
        bytes memory points;
        bytes memory pair;
        for (uint8 i = 1; i <= 8; i += 2) {
            bytes32 left = sha256(abi.encodePacked(seed ^ previous, i, dstPrime));
            previous = sha256(abi.encodePacked(seed ^ left, i + 1, dstPrime));
            // MODEXP with exponent 1 reduces the wide integer modulo p.
            bytes memory reduced =
                run(5, abi.encodePacked(uint256(64), uint256(1), uint256(48), left, previous, hex"01", P), 48);
            pair = bytes.concat(pair, bytes16(0), reduced);
            if (pair.length == 128) {
                points = bytes.concat(points, run(0x11, pair, 256));
                delete pair;
            }
        }
        return run(0x0d, points, 256);
    }

    /// Keys are padded G1 points with a 32-byte scalar of one each.
    function verify(bytes32 digest, bytes memory keys, bytes calldata compressed, bytes calldata affine) internal view {
        if (compressed.length != 96 || keys.length == 0) revert InvalidPoint();
        checkEncoding(compressed, affine);
        bytes memory pk = run(0x0c, keys, 128);
        if (keccak256(pk) == keccak256(new bytes(128))) revert InvalidPoint();
        bytes memory signature = bytes.concat(
            bytes16(0), affine[48:96], bytes16(0), affine[:48], bytes16(0), affine[144:], bytes16(0), affine[96:144]
        );
        bytes memory answer = run(0x0f, bytes.concat(pk, hashToG2(digest), NEG_G1, signature), 32);
        if (bytes32(answer) != bytes32(uint256(1))) revert BadSignature();
    }
}
