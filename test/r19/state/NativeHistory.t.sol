// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {IStateBridge, FinalizedState} from "./IStateBridge.sol";
import {NativeHistory, NativeHistoryReader} from "./NativeHistory.sol";

interface HistoryVm {
    function expectRevert(bytes4) external;
}

/// Public offline validator trial, heights 1847 and 1895. The fixture substitutes
/// the bridge's finality check. No continuation or consensus proof is supplied.
contract HistorySourceFixture is IStateBridge {
    bytes32 public constant bootstrap = keccak256("history fixture");

    function latest() external pure returns (FinalizedState memory) {
        return FinalizedState(
            0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b,
            0x43a24b25662f90fc07125a0a3a0643610de3f0c4918561766504401e10076092,
            0x890a042b674d83f305a02f23f61aac8deca37877d55880ea0e677b874e4c4e71,
            237,
            1896,
            1895,
            1793023200000,
            7,
            0xb6b2e4a8409a746f32f8f3edeaa851cc8203dac814ca043e012122936e7806e7,
            0xbe908f2219ebf2ce813396d20d205240daa267fa52278fca85895e26d3e0cdad,
            bytes32(0),
            1
        );
    }

    function advance(bytes calldata) external pure returns (FinalizedState memory) {
        revert();
    }
}

abstract contract HistoryEndpoint {
    function _state() internal pure returns (StateFields memory) {
        return StateFields(
            0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b,
            7,
            1895,
            1793023200000,
            237,
            0x4562483d529b58c15aa93971639aa88b03c6f38b5beca9fb8b9dc6e6fb29aaac,
            0x70f4df9dd2776129129212e2e84ba37367d3bdfdd86a2e3202b603faeaa96259,
            bytes32(0),
            0xf00d8b2d308be1b810124e6357f0030be97b8e18be697dbb5f9448f7dcd6d1ab,
            0xfb6f61d3e4d914ae019e38d52ee7f678f66e505135cb9f4bb0baa3ff7a6145c3,
            bytes32(0),
            0xbe908f2219ebf2ce813396d20d205240daa267fa52278fca85895e26d3e0cdad,
            bytes32(0),
            0,
            bytes32(0),
            0x1e4ac0f07ec01fc9ced1bbd05371cdeddb3ec18a7452a21d8e202e4731342273,
            0xb6b2e4a8409a746f32f8f3edeaa851cc8203dac814ca043e012122936e7806e7
        );
    }
}

contract NativeHistoryTest is HistoryEndpoint {
    HistoryVm private constant vm = HistoryVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    HistorySourceFixture private immutable source = new HistorySourceFixture();
    NativeHistoryReader private immutable reader = new NativeHistoryReader(source, keccak256("history fixture"));

    function _ancestor() private pure returns (FinalizedState memory) {
        return FinalizedState(
            0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b,
            0x0b473ec7a221f48946b382eaaa4f180ad196da963482cbae085272a91b619d3e,
            0x4548c534d298f8b468019a33800e1e159ca99bff12f9fb95a2f89d548ee9b096,
            231,
            1848,
            1847,
            1793008800000,
            7,
            0xb6b2e4a8409a746f32f8f3edeaa851cc8203dac814ca043e012122936e7806e7,
            0xbe908f2219ebf2ce813396d20d205240daa267fa52278fca85895e26d3e0cdad,
            bytes32(0),
            1
        );
    }

    // Validator proofnic-ancestry-1847-1895.json, witness v1. The parent in
    // the context at height 1848 commits to A at height 1847.
    function _successor() private pure returns (bytes memory) {
        return hex"01010000000000000739000001a177aba4e000000000000000e700005110000000070b473ec7a221f48946b382eaaa4f"
            hex"180ad196da963482cbae085272a91b619d3eec76f613de8e7fe7c37ef3c659902a7562db556e9b2790d87304d8417dc0"
            hex"015db04e0666d1b0cc41353325b1c460373d6762b90860daef218efe007c3ebd5486f9640d938c6d1e7bee9c37d2fb54"
            hex"d16c908d1831d606e12c18253d83726a257f000000000a061894d0da13c64e15e017ff7077bd448bbb97bb3ff3e80001"
            hex"a27c33276a7be7dbf80035e2512afe3c253732383456fc3695d6a28f0a613e267958f1efe74dd0f7bc49019985d81fe5"
            hex"89034c3d3834b1da477f2a1673d31966a5333f3a4a02bdfab8f1616828d1da5ec581fcb0fd3bd707bde46f9090ee733e"
            hex"3962282fdc57a3322273d49247e8f08e35546beaf53f04b1f3f3e711f213fdf5aa42f42bf6141414c07d4500122fd1ad"
            hex"3af101500266ec4d0d9255d4c46ec1769de171c7e9fa394d3bd3768b5f9c918bc0f0f5a8fb9c9e5db1506b9f5da89db5"
            hex"198afa004e39c91baa2ba61ca9c35428935aa7c01087ea65553c62ca87e948a09d2064c213a376fb4b1801f1eed0dfce"
            hex"f5b792510babb58ba179e6a8bd3ff96de29527f684e090ca162d7084fc05e4d90e178935e60444e5c99ea700204ccc8b"
            hex"b76e976a865a8c";
    }

    function decode(bytes calldata witness) external pure returns (NativeHistory.Proof memory) {
        return NativeHistory.decode(witness);
    }

    // Signed NIC rating in the same ancestry, height 1867, TXS section index 0.
    function _rating1867() private view returns (NativeHistory.Proof memory, NativeHistory.Transaction memory) {
        bytes memory witness = hex"0101000000000000074c000001a178029e8000000000000000e900005110000000079b7962382656ae816a87e4c6ddd9"
            hex"ac02074a97a9cc4f90cfe70743b54306bc86ccc2b1d7d7f789765adaf28d7b05e9d3f75d8f4641a7021b9162549126f2"
            hex"b0591d12eacaa5b0956da56db922b0fa7c0924ba3602e7275b0a41c4d475bb510d43f496eb72757d4c0792a2a34ed492"
            hex"ca41391161dc16dacb3f8fac9d2b0340e753000000010ab58ba15a69ac0692f11e54eb8b93f59fb610dd0c652c735a8d"
            hex"0d348454bafaaab353837d416581b77e5cfea293d35db0e9605aa8558b4d62f94bc97611987ddf7afaf99227a67988c9"
            hex"6e641adff51bf2c973bc19bf0f147b3b018c44df0f3cae9ac0fb0277e4bb6f8b59dea749c7c6ff150ef1831332349bd4"
            hex"6cabafb702c38358953048b0509acde0d3a92f3ae3cd808dc486579366069a88e24acfc5fbc6f806b6c551fa6ff550e4"
            hex"e9ae4c4637fc7f7e5a901669c4b6307200d101909bcb9c2543b6520f46f4854f21ca22595e2968f83e6036f3e69964af"
            hex"1401bd7334dec01baa2ba61ca9c35428935aa7c01087ea65553c62ca87e948a09d2064c213a376fb4b1801f1eed0dfce"
            hex"f5b792510babb58ba179e6a8bd3ff96de29527f684e090ca162d7084fc05e4d90e178935e60444e5c99ea700204ccc8b"
            hex"b76e976a865a8c";
        return (
            this.decode(witness),
            NativeHistory.Transaction(
                1867,
                0,
                0xf9ed0225f7fdcc78f988c58ff7cb4e6463c8ee953b61eb22441e9ba886c8059d,
                0xcc0b5653bb9cdb0558b02e135bce76ae4419e36bc8cc5632a76fd8bb7e187898,
                new bytes32[](0)
            )
        );
    }

    // Signed NIC rating in the same ancestry, height 1893, TXS section index 0.
    function _rating1893() private view returns (NativeHistory.Proof memory, NativeHistory.Transaction memory) {
        bytes memory witness = hex"01010000000000000766000001a17879a34000000000000000ec00005110000000079cf6d73f84802d308bbba2c90b3a"
            hex"ec025a75858b3920fea82396c2143fbad042ccc2b1d7d7f789765adaf28d7b05e9d3f75d8f4641a7021b9162549126f2"
            hex"b05997fdec57db5c3a09c540c21a3a175d9c0d7400385a165f7768602351400958b26292cec4a69f46993437faa0599f"
            hex"fa6eacf47436ce0184adec0f8970797e2c360000000108df9d52ec7e7ca92cc09b0e620f2672ebe70c12c69b0f5b0493"
            hex"7645dec6276e8cda0434ab48accac5a74c645c5593560aa23f9c1be4c983b53d18e4d51d66ab8866d484f5a224cef928"
            hex"bd68b595d65ff213eb733128e03ad148ebea7269364c50e8d6a7f5c81729b177dab84a6c387b01939d0f1d60bafe4c9a"
            hex"b9e2d34da718c92543b6520f46f4854f21ca22595e2968f83e6036f3e69964af1401bd7334dec01baa2ba61ca9c35428"
            hex"935aa7c01087ea65553c62ca87e948a09d2064c213a376fb4b1801f1eed0dfcef5b792510babb58ba179e6a8bd3ff96d"
            hex"e29527f684e090ca162d7084fc05e4d90e178935e60444e5c99ea700204ccc8bb76e976a865a8c";
        return (
            this.decode(witness),
            NativeHistory.Transaction(
                1893,
                0,
                0x812e68e22580407b7c3bc920b011b9cb6f372a07e032bda4a1942333935e1758,
                0x4e12b32e8522b407db60a26b5015a20acd907b07fac87269413cf5a65ca0e200,
                new bytes32[](0)
            )
        );
    }

    function testAncestryFrom1847To1895() external view {
        FinalizedState memory a = _ancestor();
        require(keccak256(_successor()) == 0xef1280e264915b85464092a3c2769eefbb8edc25afd4cefe108a00737625f6a0);
        NativeHistory.Proof memory p = this.decode(_successor());
        require(p.txCount == 0 && p.siblings.length == 10);
        require(reader.ancestry(a, _state(), p) == a.blockRoot);
        require(reader.verify(a, _state(), _successor()));
        require(!reader.verify(source.latest(), _state(), hex"0100"));
    }

    function testSkippedEpochBoundary() external view {
        // Model a later checkpoint naming the previous block after empty slots.
        // The block and its State.v2 preimage stay unchanged.
        FinalizedState memory e = source.latest();
        ++e.epoch;
        NativeHistory.ancestry(_ancestor(), e, _state(), this.decode(_successor()));
    }

    function testBothTransactionsUnderOneState() external view {
        StateFields memory state = _state();
        (NativeHistory.Proof memory p, NativeHistory.Transaction memory t) = _rating1867();
        require(reader.inclusion(state, p, t) == 1793014800000);
        (p, t) = _rating1893();
        // Two odd-node promotions shorten the second path.
        require(p.siblings.length == 8 && reader.inclusion(state, p, t) == 1793022600000);
    }

    // Synthetic single-leaf history to exercise the empty sibling path.
    function testAnchorWithOneSuccessor() external view {
        FinalizedState memory a = _ancestor();
        a.height = 0;
        StateFields memory s = _state();
        FinalizedState memory e = source.latest();
        e.height = 1;
        s.height = 1;
        NativeHistory.Proof memory p = this.decode(_successor());
        p.siblings = new bytes32[](0);
        e.slot = 1849;
        e.epoch = 231;
        s.epoch = e.epoch;
        e.nativeTimeMs = 1793009100000;
        s.nativeTime = e.nativeTimeMs;
        bytes32 only = keccak256(
            abi.encode(keccak256("6529.TxHistoryLeaf.v2"), 1, s.nativeTime, keccak256(p.context), p.txSectionRoot, 0)
        );
        s.txHistoryAcc = keccak256(abi.encode(keccak256("6529.TxHistory.v2"), 1, only));
        e.stateRoot = StateV2.hash(s);
        NativeHistory.ancestry(a, e, s, p);
    }

    function testRejectWrongStateOrAncestor() external {
        FinalizedState memory a = _ancestor();
        StateFields memory state = _state();
        bytes memory witness = _successor();
        vm.expectRevert(NativeHistoryReader.WrongBootstrap.selector);
        new NativeHistoryReader(source, bytes32(uint256(1)));
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        reader.verify(a, state, hex"0100");
        FinalizedState memory e = source.latest();
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        reader.verify(e, state, witness);
        a.blockRoot = bytes32(uint256(1));
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        reader.verify(a, state, witness);
        a = _ancestor();
        a.height++;
        vm.expectRevert(NativeHistory.WrongHistory.selector);
        reader.verify(a, state, witness);
        a = _ancestor();
        a.network = 0;
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        reader.verify(a, state, witness);
        a = _ancestor();
        state.txHistoryAcc = 0;
        vm.expectRevert(NativeHistory.WrongState.selector);
        reader.verify(a, state, witness);
        state = _state();
        state.appStateRoot = 0;
        vm.expectRevert(NativeHistory.WrongState.selector);
        reader.verify(a, state, witness);
    }

    function testRejectMalformedWireAndPaths() external {
        FinalizedState memory a = _ancestor();
        StateFields memory state = _state();
        bytes memory wire = _successor();
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.verify(a, state, hex"010000");
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.verify(a, state, bytes.concat(wire, hex"00"));
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.verify(a, state, bytes.concat(hex"0101", new bytes(164), hex"41", new bytes(65 * 32)));
        wire[0] = 0x02;
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.verify(a, state, wire);
        wire[0] = 0x01;
        wire[166] = 0x09;
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.verify(a, state, wire);
        wire[166] = 0x0b;
        vm.expectRevert(NativeHistory.BadPath.selector);
        reader.verify(a, state, bytes.concat(wire, bytes32(0)));
        NativeHistory.Proof memory p = this.decode(_successor());
        p.siblings = new bytes32[](9);
        vm.expectRevert(NativeHistory.BadPath.selector);
        reader.ancestry(a, state, p);
        p.context = bytes.concat(p.context, hex"00");
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.ancestry(a, state, p);
    }

    function testRejectChangedCommitments() external {
        FinalizedState memory a = _ancestor();
        StateFields memory state = _state();
        bytes memory wire = _successor();
        // Parent, time, final byte of RANDAO, TX count, first and last sibling.
        uint256[6] memory indices = [uint256(34), 10, 129, 165, 167, wire.length - 1];
        for (uint256 i; i < indices.length; i++) {
            uint256 j = indices[i];
            wire[j] ^= 0x01;
            vm.expectRevert(NativeHistory.WrongHistory.selector);
            reader.verify(a, state, wire);
            wire[j] ^= 0x01;
        }
        wire[130] ^= 0x01;
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.verify(a, state, wire);
    }

    function testRejectWrongTransaction() external {
        StateFields memory state = _state();
        (NativeHistory.Proof memory p, NativeHistory.Transaction memory t) = _rating1867();
        t.height++;
        vm.expectRevert(NativeHistory.WrongHistory.selector);
        reader.inclusion(state, p, t);
        t.height--;
        t.id ^= bytes32(uint256(1));
        vm.expectRevert(NativeHistory.WrongTransaction.selector);
        reader.inclusion(state, p, t);
        t.id ^= bytes32(uint256(1));
        t.signaturesHash = 0;
        vm.expectRevert(NativeHistory.WrongTransaction.selector);
        reader.inclusion(state, p, t);
        t.index++;
        vm.expectRevert(NativeHistory.BadPath.selector);
        reader.inclusion(state, p, t);
        t.height = 0;
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.inclusion(state, p, t);
        t.height = state.height + 1;
        vm.expectRevert(NativeHistory.BadWitness.selector);
        reader.inclusion(state, p, t);
    }

    function _node(bytes32 a, bytes32 b) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), a, b));
    }

    // Synthetic P28 shapes not present in the trial. Open transaction 2 of
    // three in the final block of the largest representable history.
    function testOddTransactionSectionAndMaximumHistory() external view {
        StateFields memory state = _state();
        FinalizedState memory e = source.latest();
        (NativeHistory.Proof memory p, NativeHistory.Transaction memory t) = _rating1893();
        t.index = 2;
        t.siblings = new bytes32[](1);
        t.siblings[0] = _node(keccak256("tx0"), keccak256("tx1"));
        bytes32 leaf = keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), t.id, t.signaturesHash));
        p.txCount = 3;
        p.txSectionRoot = keccak256(abi.encode(keccak256("6529.BodySection.v1"), 3, _node(t.siblings[0], leaf)));
        e.height = type(uint64).max;
        state.height = e.height;
        t.height = e.height;
        state.nativeTime = 1793022600000;
        e.nativeTimeMs = state.nativeTime;
        bytes32 top = keccak256(
            abi.encode(
                keccak256("6529.TxHistoryLeaf.v2"),
                t.height,
                state.nativeTime,
                keccak256(p.context),
                p.txSectionRoot,
                p.txCount
            )
        );
        // The last leaf is promoted once. Every subsequent sibling is on its left.
        p.siblings = new bytes32[](63);
        for (uint256 j; j < 63; ++j) {
            p.siblings[j] = keccak256(abi.encode(j));
            top = _node(p.siblings[j], top);
        }
        state.txHistoryAcc = keccak256(abi.encode(keccak256("6529.TxHistory.v2"), e.height, top));
        e.stateRoot = StateV2.hash(state);
        require(NativeHistory.inclusion(e, state, p, t) == state.nativeTime);
    }

    // Measure the pre-encoded static call, including the fixture bridge read
    // and return copy. No native finality, transaction intrinsic or calldata gas.
    event Measured(uint256 executionGas, uint256 payloadBytes, uint256 nonzeroBytes);

    function _measure(bytes memory request, uint256 expected) private {
        uint256 start = gasleft();
        (bool ok, bytes memory data) = address(reader).staticcall(request);
        uint256 used = start - gasleft();
        require(ok && abi.decode(data, (uint256)) == expected);
        uint256 nonzero;
        for (uint256 i; i < request.length; i++) {
            if (request[i] != 0) ++nonzero;
        }
        emit Measured(used, request.length, nonzero);
    }

    function testMeasureAncestry() external {
        _measure(abi.encodeCall(reader.verify, (_ancestor(), _state(), _successor())), 1);
    }

    function testMeasureInclusion() external {
        (NativeHistory.Proof memory p, NativeHistory.Transaction memory t) = _rating1867();
        _measure(abi.encodeCall(reader.inclusion, (_state(), p, t)), 1793014800000);
    }
}
