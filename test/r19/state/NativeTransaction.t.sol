// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {FinalizedState} from "./IStateBridge.sol";
import {HistorySourceFixture, HistoryEndpoint, HistoryVm} from "./NativeHistory.t.sol";
import {NativeHistory} from "./NativeHistory.sol";
import {NativeTransaction, NativeTransactionReader} from "./NativeTransaction.sol";

/// Public validator proofnic-transaction-1867-1895.json. A fixed bridge fixture
/// supplies the endpoint. Native consensus authentication is tested separately.
contract NativeTransactionTest is HistoryEndpoint {
    HistoryVm private constant vm = HistoryVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    NativeTransactionReader private immutable reader =
        new NativeTransactionReader(new HistorySourceFixture(), keccak256("history fixture"));
    bytes32 private constant ID = 0xf9ed0225f7fdcc78f988c58ff7cb4e6463c8ee953b61eb22441e9ba886c8059d;
    bytes32 private constant ROOT = 0xdb097319ab9a00b21ad5ff3a2a61a9883fb4b3816f558bd016823b93b742eb52;
    bytes32 private constant SIGNATURES = 0xcc0b5653bb9cdb0558b02e135bce76ae4419e36bc8cc5632a76fd8bb7e187898;

    function _ancestry() private pure returns (bytes memory) {
        return hex"0101000000000000074d000001a17807326000000000000000e90000511000000007db097319ab9a00b21ad5ff3a2a61"
            hex"a9883fb4b3816f558bd016823b93b742eb52ccc2b1d7d7f789765adaf28d7b05e9d3f75d8f4641a7021b9162549126f2"
            hex"b059445ffff2a7762ac08f6fa50029e222a4b1e410d692ceab8976bf4e9ffbdcad7df9640d938c6d1e7bee9c37d2fb54"
            hex"d16c908d1831d606e12c18253d83726a257f000000000a27beed78ed09c9797d7c210e4bec6e9af3ba9960a9069c439c"
            hex"b29699ae4256c3b353837d416581b77e5cfea293d35db0e9605aa8558b4d62f94bc97611987ddf7afaf99227a67988c9"
            hex"6e641adff51bf2c973bc19bf0f147b3b018c44df0f3cae9ac0fb0277e4bb6f8b59dea749c7c6ff150ef1831332349bd4"
            hex"6cabafb702c38358953048b0509acde0d3a92f3ae3cd808dc486579366069a88e24acfc5fbc6f806b6c551fa6ff550e4"
            hex"e9ae4c4637fc7f7e5a901669c4b6307200d101909bcb9c2543b6520f46f4854f21ca22595e2968f83e6036f3e69964af"
            hex"1401bd7334dec01baa2ba61ca9c35428935aa7c01087ea65553c62ca87e948a09d2064c213a376fb4b1801f1eed0dfce"
            hex"f5b792510babb58ba179e6a8bd3ff96de29527f684e090ca162d7084fc05e4d90e178935e60444e5c99ea700204ccc8b"
            hex"b76e976a865a8c";
    }

    function _header() private pure returns (bytes memory) {
        return hex"410100011f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b00000007000000000000074c"
            hex"000000000000074b9b7962382656ae816a87e4c6ddd9ac02074a97a9cc4f90cfe70743b54306bc86ccc2b1d7d7f78976"
            hex"5adaf28d7b05e9d3f75d8f4641a7021b9162549126f2b059b765503d3da528e5f5c04e52e694b77e745f52386cdbbb17"
            hex"7ba713ad360c8fc346f288af7586a40de235e880158b79580889f285566bc193390a5e1ee7f67911b42bbc4dbb1f9007"
            hex"5426a62744a90a042abe7f21c5c18bc9441c23d87e693f60f89be421423d58e1a0adee8c3fcff9dc7bc43ccfa2d5b427"
            hex"1c32ae806fe988266da6be7b29ff908558a04987964e20f6170d7b8536e1b18ee89c5769d0f48181716871c2caa262fb"
            hex"41ad35dba4a2f9b769edc5629a4361e02a0b282fb712afaf0000030000010000000201000000000000015a0000000000"
            hex"00000000000174876e800002000000000002a238000000000000000000000003b9aca00086b5985f73324edfac4730cd"
            hex"f58524e9cec25840ef8b58eab5d54360e8a7e096ba2a276a5f823b47fb8fbe754353a48301015b7a6cd19dd0327e0c01"
            hex"5c8eb7031998a5fc7436e4e635fd570528539b4e81784d1224dab92317f5e11388732281";
    }

    function _included() private pure returns (bytes memory) {
        return hex"010200000001cc0b5653bb9cdb0558b02e135bce76ae4419e36bc8cc5632a76fd8bb7e18789800020301ead1a77b897b"
            hex"2fed6faf7724f9ea6e43fc27113d582b2b04668c378cd6c29dc3";
    }

    function _paired() private pure returns (bytes memory) {
        return hex"010300000001cc0b5653bb9cdb0558b02e135bce76ae4419e36bc8cc5632a76fd8bb7e18789800020301ead1a77b897b"
            hex"2fed6faf7724f9ea6e43fc27113d582b2b04668c378cd6c29dc30000000000000000000000000000000bc728265c0000"
            hex"000000000002a23800";
    }

    function testNativeInclusionOnly() external view {
        bytes memory opening = _included();
        require(opening.length == 74);
        NativeTransaction.Outcome memory r = reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
        require(!r.hasResult && r.height == 1867 && r.blockRoot == ROOT && r.signaturesHash == SIGNATURES);
    }

    function testNativePairedExecutionResult() external view {
        bytes memory opening = _paired();
        require(opening.length == 105);
        NativeTransaction.Outcome memory r = reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
        require(r.hasResult && r.height == 1867 && r.blockRoot == ROOT && r.signaturesHash == SIGNATURES);
        require(r.code == 0 && r.detail == 0 && r.feePaid == 3315200000000000 && r.ruUsed == 172600);
    }

    function testRejectWrongHeaderOrState() external {
        bytes memory header = _header();
        header[317] = 0x02;
        vm.expectRevert(NativeTransaction.BadHeader.selector);
        reader.transaction(_state(), _ancestry(), header, 0, ID, _paired());
        header[317] = 0x01;
        header[248] ^= 0x01;
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        reader.transaction(_state(), _ancestry(), header, 0, ID, _paired());
        StateFields memory state = _state();
        state.txHistoryAcc = 0;
        vm.expectRevert(NativeHistory.WrongState.selector);
        reader.transaction(state, _ancestry(), _header(), 0, ID, _paired());
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        reader.transaction(_state(), hex"0100", _header(), 0, ID, _paired());
    }

    function testRejectWrongTransactionOrSection() external {
        vm.expectRevert(NativeTransaction.BadOpening.selector);
        reader.transaction(_state(), _ancestry(), _header(), 1, ID, _included());
        vm.expectRevert(NativeTransaction.WrongBody.selector);
        reader.transaction(_state(), _ancestry(), _header(), 0, bytes32(0), _included());
        bytes memory opening = _included();
        opening[6] ^= 0x01;
        vm.expectRevert(NativeTransaction.WrongBody.selector);
        reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
        opening = _paired();
        opening[42] ^= 0x01;
        vm.expectRevert(NativeTransaction.WrongBody.selector);
        reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
    }

    function testRejectMalformedLengthsAndKinds() external {
        bytes memory opening = _included();
        opening[1] = 0x03;
        vm.expectRevert(NativeTransaction.BadOpening.selector);
        reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
        opening = _paired();
        opening[1] = 0x02;
        vm.expectRevert(NativeTransaction.BadOpening.selector);
        reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
        // Version, kind, tx count, transaction path, section path and result path.
        uint256[6] memory offsets = [uint256(0), 1, 2, 38, 41, 104];
        opening = _paired();
        for (uint256 i; i < offsets.length; ++i) {
            uint256 pos = offsets[i];
            bytes1 saved = opening[pos];
            opening[pos] = 0xff;
            vm.expectRevert(NativeTransaction.BadOpening.selector);
            reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
            opening[pos] = saved;
        }
        vm.expectRevert(NativeTransaction.BadOpening.selector);
        reader.transaction(_state(), _ancestry(), _header(), 0, ID, bytes.concat(opening, hex"00"));
    }

    function testRejectChangedResultFields() external {
        bytes memory opening = _paired();
        uint256[4] memory offsets = [uint256(74), 76, 80, 96];
        for (uint256 i; i < offsets.length; ++i) {
            opening[offsets[i]] ^= 0x01;
            vm.expectRevert(NativeTransaction.WrongResult.selector);
            reader.transaction(_state(), _ancestry(), _header(), 0, ID, opening);
            opening[offsets[i]] ^= 0x01;
        }
    }

    function _pair(bytes32 tag, bytes32 left, bytes32 right) private pure returns (bytes32) {
        bytes32 top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), left, right));
        return keccak256(abi.encode(tag, 2, top));
    }

    // Synthetic endpoint with two transactions. The second transaction failed
    // execution. Inclusion is still true, with the failure recorded at ordinal 1.
    function testNonzeroExecutionCodeAtSecondIndex() external view {
        FinalizedState memory e = reader.bridge().latest();
        bytes32 tx0 = keccak256("first transaction");
        bytes32 row0 = keccak256("first result");
        bytes32 ctx = keccak256("context section");
        bytes32 item = keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), ID, SIGNATURES));
        bytes32 txs = _pair(keccak256("6529.BodySection.v1"), tx0, item);
        bytes32 section = keccak256(abi.encode(keccak256("6529.BodySectionLeaf.v1"), 6, txs));
        bytes32 body = _pair(keccak256("6529.BodyRoot.v1"), ctx, section);
        bytes32 row = keccak256(abi.encode(keccak256("6529.TxResult.v1"), ID, 42, 19, 7, 11));
        bytes32 results = _pair(keccak256("6529.TxResults.v1"), row0, row);
        bytes memory header = abi.encodePacked(
            hex"41010001",
            e.network,
            e.rule,
            e.slot,
            e.height,
            new bytes(160),
            e.stateRoot,
            body,
            results,
            uint32(848),
            uint16(1),
            uint32(0),
            new bytes(96)
        );
        bytes32 fields = keccak256(
            abi.encode(
                keccak256("6529.BlockHeaderFields.v1"),
                e.network,
                e.rule,
                e.slot,
                e.height,
                bytes32(0),
                bytes32(0),
                keccak256(new bytes(96)),
                body,
                results,
                848,
                1,
                keccak256(hex"00000000")
            )
        );
        e.blockRoot = keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), 1, e.stateRoot, fields));
        bytes memory opening = abi.encodePacked(
            hex"010300000002",
            SIGNATURES,
            hex"01",
            tx0,
            hex"010201",
            ctx,
            uint16(42),
            uint32(19),
            uint128(7),
            uint64(11),
            hex"01",
            row0
        );
        NativeTransaction.Outcome memory r = this.atEndpoint(e, hex"0100", header, opening);
        require(r.hasResult && r.code == 42 && r.detail == 19 && r.feePaid == 7 && r.ruUsed == 11);
    }

    function atEndpoint(FinalizedState memory e, bytes calldata ancestry, bytes calldata header, bytes calldata opening)
        external
        pure
        returns (NativeTransaction.Outcome memory)
    {
        return NativeTransaction.verify(e, _state(), ancestry, header, 1, ID, opening);
    }
}
