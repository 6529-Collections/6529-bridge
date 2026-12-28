// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {R20Tx} from "../R20Tx.sol";

interface TxVm {
    function expectRevert(bytes4 reason) external;
}

/// Synthetic CE examples only. Signature fields are inert bytes. Expected
/// IDs and leaves were calculated separately with finality.transactions
/// struct_hash and typed_digest on the displayed fields, before CE encoding.
contract R20TxTest {
    TxVm private constant VM = TxVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant NET = keccak256("offline r20");
    uint64 private constant AT = 1_798_000_012_345;
    bytes32 private constant PROPOSAL = bytes32(uint256(12345));
    bytes32 private constant CREATE_ID = 0x815d334473ef4d58e8baed152f94b88c1b2f187ee72cbd0d71c9f5ee1e22a384;
    bytes32 private constant APPROVE_ID = 0xdc6a9a307c3a28aa2a3668366c00d2ad481371175a0e7a7d031a3846af165716;
    bytes32 private constant EXECUTE_ID = 0x0b2b9698a446d164cd504c0485fbc432894a50946620557b2bdaf3b474d4cb45;

    function leaf(bytes calldata raw, uint32 version, bytes32 network, bytes32 id, bytes calldata signatures)
        external
        pure
        returns (bytes32)
    {
        return R20Tx.leaf(raw, version, network, id, signatures);
    }

    function _bytes65(uint256 n) private pure returns (bytes memory) {
        return abi.encodePacked(n, n + 1, uint8(27));
    }

    function _sigs() private pure returns (bytes memory) {
        return abi.encodePacked(hex"00000001000100000041", _bytes65(34), uint32(0));
    }

    function _tx(bytes4 op, bytes memory body) private pure returns (bytes memory) {
        return bytes.concat(
            abi.encodePacked(hex"40010001", NET, uint32(20), bytes32(0), uint8(1), bytes32(uint256(0x1234)), uint8(0)),
            abi.encodePacked(uint32(3), uint64((1 << 48) + 9), AT - 5000, AT + 30000, hex"000300"),
            abi.encodePacked(uint128((1 << 96) + 74), uint64(123456), uint128((1 << 110) + 21), op, body),
            _sigs()
        );
    }

    function _create(bytes memory indices) private pure returns (bytes memory) {
        return _tx(
            0x01080002,
            abi.encodePacked(
                keccak256(abi.encode(keccak256("6529.SystemAccount.v1"), keccak256("NETWORK"))),
                AT + 1200000,
                hex"0d200001",
                uint64(31337),
                address(0x123456789abc),
                keccak256("6529.SetRecord.v1"),
                keccak256(abi.encode(uint256(42))),
                AT,
                AT + 900000,
                indices
            )
        );
    }

    function _proposal() private pure returns (bytes memory) {
        return _create(abi.encodePacked(uint32(3), uint32(0), uint32(3), uint32(5)));
    }

    function _first(uint32 n, uint32 co) private pure returns (bytes memory e) {
        e = abi.encodePacked(uint8(1), uint256(543), n);
        for (uint32 i; i < n; ++i) {
            e = abi.encodePacked(e, i);
        }
        e = abi.encodePacked(e, uint32(65), _bytes65(3), co);
        for (uint32 i; i < co; ++i) {
            e = abi.encodePacked(e, uint32(65), _bytes65(7));
        }
    }

    function _second(bool delegate) private pure returns (bytes memory) {
        bytes memory start = abi.encodePacked(uint8(1), uint256(890), uint32(2), uint32(1), uint32(3));
        if (!delegate) return abi.encodePacked(start, uint32(65), _bytes65(6), uint32(0));
        return abi.encodePacked(
            start,
            uint32(85),
            _bytes65(6),
            hex"7777777777777777777777777777777777777777",
            uint32(2),
            uint32(65),
            _bytes65(7),
            uint32(85),
            _bytes65(8),
            hex"8888888888888888888888888888888888888888"
        );
    }

    function _approval(uint32 n, uint32 co, bool delegate) private pure returns (bytes memory) {
        return _tx(0x01090002, abi.encodePacked(PROPOSAL, uint32(2), _first(n, co), _second(delegate)));
    }

    function _invalid(bytes memory raw, bytes32 id) private {
        bytes memory sigs = _sigs();
        VM.expectRevert(R20Tx.InvalidTransaction.selector);
        this.leaf(raw, 20, NET, id, sigs);
    }

    function _unsupported(bytes memory raw, uint32 version, bytes32 net) private {
        bytes memory sigs = _sigs();
        VM.expectRevert(R20Tx.UnsupportedTransaction.selector);
        this.leaf(raw, version, net, CREATE_ID, sigs);
    }

    function testOutboundWithOneOrManyCreators() public view {
        bytes memory first = _create(abi.encodePacked(uint32(1), uint32(0)));
        require(first.length == 420);
        bytes32 id = 0x6fd5e4bc1033891f34e73476bea616377e65876635ac994fd90c4d32ad7a37d4;
        require(
            this.leaf(first, 20, NET, id, _sigs()) == 0xb44cb977dad952601e6a7a740f5ac40dd50489b4b42a762af00636d0a1409913
        );
        require(
            this.leaf(_proposal(), 20, NET, CREATE_ID, _sigs())
                == 0xb8f43aba3c610f5b8fb23918b5d3300d1b505d568f7ef8e4cff57399766076c1
        );
    }

    function testDirectAndDelegatedApprovalCommitments() public view {
        require(
            this.leaf(_approval(1, 0, false), 20, NET, APPROVE_ID, _sigs())
                == 0x1b73a564b3eff2dbca92360c77bccb545278d2c6d4ef19a4880464592a601270
        );
        bytes32 id = 0x5cde1d174af3c47724b12d417cf0b29c6467884e8ce94982d2a668c516e4ad5f;
        require(
            this.leaf(_approval(1, 0, true), 20, NET, id, _sigs())
                == 0x782b13f103016e2ea727802a9d487d0968ed77705d68f56bc9bf037abd0db2bf
        );
    }

    function testExecuteIdAndSignatureBytesAreDistinctCommitments() public {
        bytes memory raw = _tx(0x010c0002, abi.encodePacked(PROPOSAL));
        bytes memory sigs = _sigs();
        bytes32 original = this.leaf(raw, 20, NET, EXECUTE_ID, sigs);
        require(original == 0xe3ac59ed55dc90e990227c80e725b32b781fce95251194968cd23a4214fb93e0);
        _invalid(raw, APPROVE_ID);
        sigs[10] ^= 0x01;
        VM.expectRevert(R20Tx.InvalidTransaction.selector);
        this.leaf(raw, 20, NET, EXECUTE_ID, sigs);
        raw[raw.length - 69] ^= 0x01;
        bytes32 changed = this.leaf(raw, 20, NET, EXECUTE_ID, sigs);
        require(
            changed != original
                && changed == keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), EXECUTE_ID, keccak256(sigs)))
        );
    }

    function testNoOtherRuleDomainHeaderOrOperation() public {
        bytes memory raw = _proposal();
        _unsupported(raw, 19, NET);
        _unsupported(raw, 20, bytes32(uint256(99)));
        uint16[8] memory offsets = [uint16(0), 39, 72, 105, 134, 136, 177, 221];
        for (uint256 i; i < offsets.length; ++i) {
            raw[offsets[i]] ^= 0x01;
            _unsupported(raw, 20, NET);
            raw[offsets[i]] ^= 0x01;
        }
        _unsupported(_tx(0x0d200001, abi.encodePacked(PROPOSAL)), 20, NET);
        _unsupported(_tx(0x01080002, abi.encodePacked(PROPOSAL)), 20, NET);
    }

    function testTypedActionAndHeaderFieldsAreSigned() public {
        bytes memory raw = _proposal();
        uint16[17] memory offsets =
            [uint16(40), 73, 109, 117, 125, 133, 135, 152, 160, 176, 220, 232, 252, 284, 316, 324, 332];
        for (uint256 i; i < offsets.length; ++i) {
            raw[offsets[i]] ^= 0x01;
            _invalid(raw, CREATE_ID);
            raw[offsets[i]] ^= 0x01;
        }
    }

    function testOrderedIndexSetsOnly() public {
        // IDs cover precisely the indicated arrays, even in these malformed cases.
        _invalid(
            _create(hex"000000020000000300000003"), 0x03ee2793f1044883d4059d9d9429de5f593ff6f61a28998a32b5e2f64e7fd15d
        );
        _invalid(
            _create(hex"000000020000000500000003"), 0xf3bf2e4eaa9e9db12fe251666657a979ee2d566e84817a102c29fc6275875036
        );
        _unsupported(_create(hex"00000000"), 20, NET);
        _invalid(_create(hex"0000000200000001"), CREATE_ID);
    }

    function testApprovalLimitsAcrossEntries() public {
        bytes memory raw = _tx(0x01090002, abi.encodePacked(PROPOSAL, uint32(1), _first(64, 15)));
        bytes32 id = 0x9b82bcbfd9e9f3a01cbbd535937e73e69a7e03d8e729d96d7f7832c4012e5bf3;
        require(
            this.leaf(raw, 20, NET, id, _sigs()) == 0xc2515da693d2d5a6884c146805cfac76ac5911a7aa0f93d81d9045ff9eaf99f7
        );
        _invalid(_approval(64, 0, false), 0x31f88be9d4e38c1506b2b30a0e17a6ab3d6403709943e3e4ca215da5d9829f23);
        _invalid(_approval(1, 15, false), 0x0ebe3cda30dec127979ed64d504252a24a73391fed4178102d4008aaa5f0e627);
        _invalid(
            _tx(0x01090002, abi.encodePacked(PROPOSAL, uint32(0))),
            0x40b904667479f737586002d12da2bfad15f413261c845de3a1ef2d9df743b5c0
        );
        _invalid(_tx(0x01090002, abi.encodePacked(PROPOSAL, uint32(9))), APPROVE_ID);
    }

    function testApprovalProofShapeAndExactFraming() public {
        bytes memory first = abi.encodePacked(PROPOSAL, uint32(1), uint8(1), uint256(543), uint32(1), uint32(0));
        _invalid(
            _tx(0x01090002, abi.encodePacked(first, uint32(85), _bytes65(3), bytes20(0), uint32(0))),
            0xb5c68f7395f839703db75709ba86c87b8ba4b4e2d91f56840c40458d778df789
        );
        _invalid(
            _tx(0x01090002, abi.encodePacked(first, uint32(64), uint256(3), uint256(4), uint32(0))),
            0x57843b39aaa74de424f2886f05d9832559e7a722fc823c0043a3a5ae449fccd0
        );
        _invalid(_tx(0x01090002, abi.encodePacked(first, uint32(65), _bytes65(3), uint32(1))), APPROVE_ID);
        _invalid(
            _tx(0x01090002, abi.encodePacked(PROPOSAL, uint32(2), _first(1, 0), _second(false), uint8(0))), APPROVE_ID
        );
        _invalid(_tx(0x010c0002, abi.encodePacked(PROPOSAL, uint8(0))), EXECUTE_ID);
        _invalid(
            _tx(0x010c0002, abi.encodePacked(bytes32(0))),
            0xae29a2e9c547e0571d4db28c69a9b73582cf18cbe9cd69f2487e4d6d8457ad02
        );
    }

    function testSingleOuterWalletWithoutProof() public {
        bytes memory raw = _proposal();
        bytes memory sigs = _sigs();
        uint8[5] memory offsets = [uint8(3), 4, 5, 9, 78];
        for (uint256 i; i < offsets.length; ++i) {
            sigs[offsets[i]] ^= 0x01;
            raw[raw.length - 79 + offsets[i]] ^= 0x01;
            VM.expectRevert(R20Tx.InvalidTransaction.selector);
            this.leaf(raw, 20, NET, CREATE_ID, sigs);
            sigs[offsets[i]] ^= 0x01;
            raw[raw.length - 79 + offsets[i]] ^= 0x01;
        }
    }
}
