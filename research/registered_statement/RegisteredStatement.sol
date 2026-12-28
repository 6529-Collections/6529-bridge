// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";

/// @notice Public calculations for the enrolled synthetic 02b projection only.
/// @dev A caller must independently accept the old BLS prefix AND verify the
/// leanVM execution against the exact program and input returned by prepare.
/// No proof is checked here. Even a fictitious rating can pass these checks.
contract RegisteredStatement {
    error WrongLength();
    error WrongPrefix();
    error WrongWindow();
    error WrongEnrollment();
    error WrongOpening();
    error WrongRating();
    error WrongDraw();
    error WrongVote();
    error WrongFinality();

    bytes32 private constant PROGRAM_IV = 0xfdd150dbf3e54a6775d91159af138ed34cf4feb23a700607a1301ed6a2a78abf;
    bytes32 private constant PRINCIPAL = 0xc08bd623d2be33093dad3e6b4c9a76ae507231fe4d9c50a3b42930cf3aae5d9c;
    bytes32 private constant PATH = keccak256("6529.StatePath.v1");
    uint64 private constant TOTAL = 106500;
    uint64 private constant FIRST = 288;
    uint64 private constant LAST = 328;

    /// @param w The 47 words of expected.bin in the enrolled guest's order.
    /// @param p The fields hash followed by all 17 State.v2 fields of E296.
    /// @return programIV Pinned Fiat-Shamir IV for the registered guest.
    /// @return publicInput Digest to supply to the execution verifier.
    function prepare(bytes32[47] calldata w, bytes32[18] calldata p)
        external
        pure
        returns (bytes32 programIV, bytes32 publicInput)
    {
        if (msg.data.length != 4 + (47 + 18) * 32) revert WrongLength();
        _prior(w);
        _endpoint(w, p);

        // Both days share these six weights in key order. All are active
        // with no first-day entries, so W = X = 106500 and F = 0.
        uint64[6] memory weights = [uint64(17000), 18000, 19000, 18500, 16500, 17500];
        Ffg.Weights memory day = Ffg.Weights(TOTAL, TOTAL, 0, true);
        bytes memory assignments = _draw(w, weights, day);
        _records(w, weights, day, assignments);
        return (PROGRAM_IV, keccak256(abi.encode(w)));
    }

    // Frozen independently replayed prefix, including the accepted seeds
    // and checkpoint roots. The enrollment is under A264, realized at 280.
    // The guest must open that enrollment and the old finality under P287.
    function _prior(bytes32[47] calldata w) private pure {
        if (
            w[0] != keccak256("6529.Pilot.EnrolledFinality.v1")
                || w[1] != 0x09995f2c82ec54757eddd4333903fa98688dc9b0f166fe9cb87ba50001dc0c26
                || w[2] != 0xf305ac54f1c9950b32c86a93295ad6e972c0f94b69c7b5e0dd2cd9e90ebb5b4c
                || w[4] != 0x546a03764b223c974ea672ff8cab16dbdb7f625859638741f3306cf1b6021dc0
                || w[6] != 0x655e27ed2fd4c153c699db0d2d9c859a2e1d9ebdb006557b6d13fd61e40507b7
                || w[8] != 0x33f63820141d0da556b2e48a998e04753891f7349d562844e3ca3c71588c1a1c
                || w[24] != 0x3d615bc37d7fdc0a54a3ab9f8d37bb9493f97f572b434b3dca8e9005ecbe6a59
                || w[25] != 0xa33b445972a22b857e2c4ff5ffc75a0b61d3562a9161fa1006cdd9eb6075d7dd
                || w[31] != 0xd73b193e238fa8f4ec1a9994dc53e33e7a6ed8ea507e15fb4d657cad560fa6b1
                || w[32] != 0xc020800249594ff89981c16e6d99c3ea347acf3420000a78d030aa03356b5a89
                || w[37] != 0x1328754154a63c427ca7858ac5c655fb7a367c5fc7b835c0822b205aa3cb2e9c
                || w[40] != 0x41e6bc46e722ffad25af19556a35515193db1d56a68b7797d64c98edb313d5a0
                || w[41] != 0x516b69653c8e92b4b22bb072e6d74b7c8a1df914fc6c83f0547a9a5e4d8c8c00
        ) revert WrongPrefix();
        if (
            uint256(w[5]) != 264 || uint256(w[7]) != 287 || uint256(w[9]) != 296 || uint256(w[13]) != 37
                || uint256(w[14]) != 312 || uint256(w[16]) != 39 || uint256(w[17]) != 38
                || w[42] != keccak256(abi.encodePacked(PATH, hex"0c28", uint32(20747))) || uint256(w[43]) != FIRST
                || uint256(w[44]) != 352 || uint256(w[45]) != 6
        ) revert WrongWindow();
        // Pin the manifest derived from the already opened native grant,
        // opening heads and parent. Rehashing a new role set cannot replace it.
        if (
            w[2] != keccak256(abi.encode(keccak256("6529.NativeShsConfig.v1"), w[1], w[38], w[39], w[43], 1, 1))
                || w[23] != keccak256(abi.encode(keccak256("6529.TrialManifest.v1"), w[2], w[3], w[22], w[8], 1))
                || w[23] != 0x2cdb6f603a1648abd92dd3285b197933aee1882f47597e6725558f045a3b9371 || w[46] == 0
        ) revert WrongEnrollment();
    }

    function _endpoint(bytes32[47] calldata w, bytes32[18] calldata p) private pure {
        // Direct principal NIC total. The guest binds the 28-byte record to
        // the state. Its signed i128 and u64 fields remain untrusted here.
        if (
            w[11] != keccak256(abi.encodePacked(PATH, hex"070401", PRINCIPAL, hex"02", bytes32(0)))
                || bytes4(w[12]) != 0x07040001 || uint32(uint256(w[12])) != 0
        ) revert WrongRating();
        bytes32[18] memory fields = p;
        fields[0] = keccak256("6529.State.v2");
        bytes32 state = keccak256(abi.encode(fields));
        if (
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), 1, state, p[0])) != w[10] || p[1] != w[1]
                || uint256(p[2]) != 2 || p[3] != w[9] || uint256(p[4]) != 20746 * 86400000 + 296 * 300000
                || p[5] != w[13] || p[12] != w[4] || p[13] != 0 || p[14] != 0 || p[17] != w[41]
        ) revert WrongOpening();
    }

    // Rule 2 draws the weighted primary from the entire Keccak word.
    function _proposer(bytes32 network, uint64 slot, bytes32 mix, uint64[6] memory weights)
        private
        pure
        returns (uint8)
    {
        uint256 ticket = uint256(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"), network, slot, mix))) % TOTAL;
        for (uint8 i; i < 6; ++i) {
            if (ticket < weights[i]) return i + 1;
            ticket -= weights[i];
        }
        revert WrongDraw();
    }

    function _shuffle(bytes32 network, uint64 epoch, bytes32 mix) private pure returns (uint8[6] memory order) {
        bytes32 seed = keccak256(abi.encode(keccak256("6529.ChainCommittees.v1"), network, epoch, mix));
        order = [uint8(0), 1, 2, 3, 4, 5];
        uint256 stream;
        for (uint256 i = 5; i != 0; --i) {
            uint256 n = 5 - i;
            if (n % 4 == 0) stream = uint256(keccak256(abi.encode(keccak256("6529.ChainShuffle.v1"), seed, n / 4)));
            uint256 j = uint64(stream >> (192 - 64 * (n % 4))) % (i + 1);
            (order[i], order[j]) = (order[j], order[i]);
        }
    }

    // Two one-based bytes per slot, with a zero for an empty or missed duty.
    function _draw(bytes32[47] calldata w, uint64[6] memory weights, Ffg.Weights memory day)
        private
        pure
        returns (bytes memory pairs)
    {
        pairs = new bytes(82);
        uint256 votes;
        for (uint64 epoch = 36; epoch <= 41; ++epoch) {
            bytes32 mix = w[24 + epoch - 36];
            uint8[6] memory order = _shuffle(w[1], epoch, mix);
            uint64 credit;
            uint256 count;
            for (uint64 offset; offset < 8; ++offset) {
                uint64 slot = epoch * 8 + offset;
                if (slot > LAST) break;
                uint256 pos = 2 * (slot - FIRST);
                pairs[pos] = bytes1(_proposer(w[1], slot, mix, weights));
                uint256 start = 6 * offset / 8;
                if (start == 6 * (offset + 1) / 8) continue;
                uint8 ix = order[start];
                if (slot == 311) {
                    if (ix != 5) revert WrongDraw();
                    continue;
                }
                pairs[pos + 1] = bytes1(ix + 1);
                credit += weights[ix];
                ++count;
            }
            if (epoch < 41 && !Ffg.justified(credit, day)) revert WrongDraw();
            if (epoch == 39 && (count != uint256(w[19]) || credit != uint256(w[20]))) revert WrongDraw();
            votes += count;
        }
        bytes memory header = abi.encode(keccak256("6529.Pilot.DrawSchedule.v1"), weights);
        if (votes != 29 || keccak256(bytes.concat(header, pairs)) != w[30]) revert WrongDraw();
    }

    // No gaps or old-day carry in this projection. Each included duty is
    // counted one slot later, AFTER the boundary step in the including block.
    function _records(bytes32[47] calldata w, uint64[6] memory weights, Ffg.Weights memory day, bytes memory pairs)
        private
        pure
    {
        bytes32[9] memory roots = [w[6], w[31], w[32], w[33], w[10], w[18], w[15], w[34], w[35]];
        Ffg.State memory s =
            Ffg.State(15, Ffg.Point(33, w[6]), Ffg.Point(34, w[31]), Ffg.Point(33, w[6]), TOTAL, 89500, 34);
        bytes32[42] memory digests;
        digests[0] = keccak256(Ffg.encode(s));
        uint8[6] memory seen;
        for (uint64 slot = FIRST; slot <= LAST; ++slot) {
            uint64 epoch = slot / 8;
            if (slot % 8 == 0) {
                uint64 prior = s.finalized.epoch;
                s = Ffg.step(s, epoch - 1, roots[epoch - 35], roots[epoch - 34], day, day);
                if (s.finalized.epoch < prior) revert WrongFinality();
                Ffg.retain(s, Ffg.retentionFloor(epoch, 2, 0));
            }
            if (slot > FIRST) {
                uint8 voter = uint8(pairs[2 * (slot - FIRST) - 1]);
                if (voter != 0) {
                    uint64 dutyEpoch = (slot - 1) / 8;
                    uint8 flag = uint8(1) << (voter - 1);
                    if (seen[dutyEpoch - 36] & flag != 0) revert WrongVote();
                    seen[dutyEpoch - 36] |= flag;
                    Ffg.Point memory source = Ffg.Point(dutyEpoch - 1, roots[dutyEpoch - 34]);
                    if (!Ffg.count(s, epoch, dutyEpoch, source, weights[voter - 1])) revert WrongVote();
                }
            }
            if (
                slot == 312
                    && (s.finalized.epoch != 37
                        || s.finalized.root != w[10]
                        || s.current.epoch != 38
                        || s.current.root != w[18]
                        || s.previousWeight != TOTAL - weights[5]
                        || s.currentWeight != 0)
            ) revert WrongFinality();
            digests[slot - FIRST + 1] = keccak256(Ffg.encode(s));
        }
        if (
            s.finalized.epoch != 39 || s.finalized.root != w[15]
                || keccak256(abi.encode(keccak256("6529.Pilot.FinalityRecords.v1"), 42, digests)) != w[36]
        ) revert WrongFinality();
    }
}
