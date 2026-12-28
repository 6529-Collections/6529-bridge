    // Only the pinned controller supplies points from validated, immutable
    // R20Roster pages. G1ADD alone does not validate subgroup membership.
    // Retain the original G1MSM inputs for all other callers and counts.
    function _registeredSum(bytes memory signers) private view {
        if (msg.sender != CHECKED_CONTROLLER || signers.length <= 160) return;
        assembly ("memory-safe") {
            let ok := 1
            let base := add(signers, 32)
            let end := add(base, mload(signers))
            // Check every packed scalar before touching any of the inputs.
            for { let p := base } lt(p, end) { p := add(p, 160) } {
                if iszero(eq(mload(add(p, 128)), 1)) {
                    ok := 0
                    break
                }
            }
            if ok {
                // The first two 160-byte entries provide the whole scratch
                // buffer. MCOPY handles the overlapping first right operand.
                for { let p := add(base, 160) } lt(p, end) { p := add(p, 160) } {
                    mcopy(add(base, 128), p, 128)
                    let success := staticcall(gas(), 0x0b, base, 256, base, 128)
                    if iszero(and(success, eq(returndatasize(), 128))) {
                        revert(0, 0)
                    }
                }
                mstore(add(base, 128), 1)
                mstore(signers, 160)
            }
        }
    }
