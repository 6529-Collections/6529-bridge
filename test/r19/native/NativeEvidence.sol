// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {CheckpointBls} from "../CheckpointBls.sol";
import {NativeBody} from "./NativeBody.sol";

/// Stateless checks on evidence exported by native Validators. The replay
/// contract selects the trusted key, roster, schedule and preceding block.
contract NativeEvidence {
    error BadHeader();
    error BadBody();
    error BadVote();

    struct Frame {
        bytes signedBlock;
        StateFields state;
        bytes reveal;
        bytes proposal;
        bytes[] votePoints;
        NativeBody.Tx[] transactions;
    }

    struct Vote {
        bytes32 digest;
        bytes32 target;
        bytes32 source;
        uint64 sourceEpoch;
        uint32 participants;
    }

    NativeBody public immutable bodies = new NativeBody();

    function _root(bytes calldata h, StateFields calldata s) private pure returns (bytes32) {
        if (
            h.length < 418 || h.length > 618 || bytes4(h) != 0x41010001
                || h.length != 418 + 25 * uint256(uint32(bytes4(h[318:]))) || bytes32(h[4:]) != s.networkId
                || uint32(bytes4(h[36:])) != s.ruleVersion || uint64(bytes8(h[48:])) != s.height
                || bytes32(h[216:]) != StateV2.hash(s)
        ) revert BadHeader();
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                s.networkId,
                s.ruleVersion,
                uint64(bytes8(h[40:])),
                s.height,
                bytes32(h[56:]),
                bytes32(h[88:]),
                keccak256(h[120:216]),
                bytes32(h[248:]),
                bytes32(h[280:]),
                uint32(bytes4(h[312:])),
                uint16(bytes2(h[316:])),
                keccak256(h[318:h.length - 96])
            )
        );
        return keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), 1, bytes32(h[216:]), fields));
    }

    function anchor(bytes calldata h, StateFields calldata s) external pure returns (bytes32) {
        if (
            s.height != 0 || s.epoch != 0 || s.ruleVersion != 1 || s.rosterRoot == 0 || s.nextRosterRoot != 0
                || s.nextRosterHeight != 0 || h.length < 418 || uint64(bytes8(h[40:])) != 0 || bytes32(h[56:]) != 0
                || bytes32(h[88:]) != 0 || keccak256(h[120:216]) != keccak256(new bytes(96))
                || keccak256(h[h.length - 96:]) != keccak256(new bytes(96))
        ) revert BadHeader();
        return _root(h, s);
    }

    function blockEvidence(Frame calldata frame, bytes32 head, bytes32 oldMix, bytes calldata key)
        external
        view
        returns (bytes32 root, bytes32 mix, bytes[] memory votes)
    {
        bytes calldata data = frame.signedBlock;
        if (data.length < 422 || bytes4(data) != 0x41030001 || key.length != 128) revert BadHeader();
        uint256 end = 422 + 25 * uint256(uint32(bytes4(data[322:])));
        if (end > data.length) revert BadHeader();
        bytes calldata h = data[4:end];
        StateFields calldata s = frame.state;
        root = _root(h, s);
        uint64 slot = uint64(bytes8(h[40:]));
        if (bytes32(h[56:]) != head || uint16(bytes2(h[316:])) != 1 || uint32(bytes4(h[312:])) != data.length - end) {
            revert BadHeader();
        }
        bytes memory signer = bytes.concat(key, bytes32(uint256(1)));
        bytes32 proposal = keccak256(abi.encode(keccak256("6529.ChainProposal.v1"), s.networkId, slot, root));
        CheckpointBls.verify(proposal, signer, h[h.length - 96:], frame.proposal);
        bytes32 reveal = keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), s.networkId, s.epoch));
        CheckpointBls.verify(reveal, signer, h[120:216], frame.reveal);
        mix = keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), oldMix, keccak256(h[120:216])));
        NativeBody.Context memory ctx = NativeBody.Context(
            slot, s.nativeTime, uint32(s.nativeTime / 86400000), s.ruleVersion, head, bytes32(h[88:]), mix, s.networkId
        );
        votes = bodies.check(data[end:], ctx, bytes32(h[248:]), frame.transactions);
        if (votes.length != frame.votePoints.length) revert BadBody();
    }

    /// All supported rosters have one committee per slot. A positive count
    /// contributes its full multiplicity to BLS and one bit to participation.
    function voteEvidence(
        bytes calldata v,
        bytes calldata point,
        bytes32 network,
        bytes32 roster,
        bytes[] calldata committee
    ) external view returns (Vote memory vote) {
        uint256 n = committee.length;
        if (
            n == 0 || n > 32 || v.length != 254 + 2 * n || uint16(bytes2(v[152:])) != 1 || uint32(bytes4(v[154:])) != n
                || bytes32(v[120:]) != roster
        ) revert BadVote();
        uint64 slot = uint64(bytes8(v));
        uint64 epoch = slot / 8;
        vote.sourceEpoch = uint64(bytes8(v[40:]));
        if (uint64(bytes8(v[80:])) != epoch || (vote.sourceEpoch >= epoch && (epoch != 0 || vote.sourceEpoch != 0))) {
            revert BadVote();
        }
        vote.source = bytes32(v[48:]);
        vote.target = bytes32(v[88:]);
        vote.digest = keccak256(
            abi.encode(
                keccak256("6529.ChainVote.v1"),
                network,
                slot,
                bytes32(v[8:]),
                vote.sourceEpoch,
                vote.source,
                epoch,
                vote.target,
                roster
            )
        );
        bytes memory signers;
        for (uint256 i; i < n; ++i) {
            uint16 count = uint16(bytes2(v[158 + 2 * i:]));
            if (count == 0) continue;
            if (committee[i].length != 128) revert BadVote();
            signers = bytes.concat(signers, committee[i], bytes32(uint256(count)));
            vote.participants |= uint32(1 << i);
        }
        if (vote.participants == 0) revert BadVote();
        CheckpointBls.verify(vote.digest, signers, v[v.length - 96:], point);
    }
}
