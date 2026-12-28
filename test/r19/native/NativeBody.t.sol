// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeBody} from "./NativeBody.sol";

interface BodyVm {
    function expectRevert(bytes4 selector) external;
}

contract NativeBodyTest {
    BodyVm private constant vm = BodyVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    NativeBody private immutable verifier = new NativeBody();

    // Raw BlockBody and signed bodyRoot from height 1156 of the 300-second trial.
    // One context, two SYSTEM items (attest, apply) and one VOTES item.
    bytes32 private constant EXPECTED = 0xe72ea7bfb41ff23cd9444da8ec8fe41a65dd7522be4f00c0840c4317d12aaa1e;

    function _sample() private pure returns (NativeBody.Context memory ctx, bytes memory body) {
        ctx = NativeBody.Context(
            0x0000000000000484,
            0x000001a16b475780,
            0x0000510e,
            0x00000005,
            0x302eb5370c06c93dc0d6eef9129800ef9227c5b720c265e31a40f890ad54df8f,
            0x0d58e03cbd1c2ab2bc5a5a6ac2b7a90df5476bd75012357acbf967e10ded57ce,
            0x40c20b59ed2e9d183464858ac4283717fff43fbed4a4aeac6c920cc1603b5cfa,
            0x211c06817975fda5fc2f3eb0325213704222abfa195e0bfa14c7b302e3457387
        );
        body = hex"4102000100000003000100000001000000800000000000000484000001a16b47578000000000000000900000510e0000"
            hex"0005302eb5370c06c93dc0d6eef9129800ef9227c5b720c265e31a40f890ad54df8f0d58e03cbd1c2ab2bc5a5a6ac2b7"
            hex"a90df5476bd75012357acbf967e10ded57ce40c20b59ed2e9d183464858ac4283717fff43fbed4a4aeac6c920cc1603b"
            hex"5cfa000200000002000000b800020000510e0000510e527b4265e57e4e2455a33b9858438846ef926ceb462093afbfa5"
            hex"c0084bff7ffab7096a1ce54417a1f6dc3630517ed97176f4ea88af3b6a1e7d1bdebbe100ae5c00000000000001b80200"
            hex"0000013f858ec95c6f63be741c8b20525e85a2f076aed11a159753febd57fe77d2c433a8ae22557eafd830513ba83824"
            hex"12de971f06d5d115dd6fdb1079e318bd51b3ee3ef2f21de936c03ae490e88123ca462d6e325b41d52ef71b66f0d0f11c"
            hex"584419ff0000011e00010000510e000000006adbf500772d61ed465c80ed3a801927d81183895e4d1f37b069bb9ceaef"
            hex"959a7418ab3f0000000000d0d4663ce897c33a95037c8f0a26bed9fab897d6faae791fc85a0de9e91fe75e5a2cdc0000"
            hex"00006adbf4f4ebea7054e18438a4974cf8946f35ae81e3c20643600c7719b91704ddcc9b418d00000006000000060000"
            hex"00000001f57fdcac4c58c86f5232df279bfc103ec491a61fb557e112a36bf4bf6b7ef21d22190000007f45ca9e634ea6"
            hex"8dcbb84ee148ee1f4b360d9b9b20d76d2afcb102eb467b9139f2000000009bd96e9365bf39b1ad46fbcc6c8afae9ca60"
            hex"9aedaa1a133391983a921eab6449000000004031518f5f82d991d298b304282f5d8fdded79771a2e481ac55d36666766"
            hex"87af00000000000300000001000001000000000000000483302eb5370c06c93dc0d6eef9129800ef9227c5b720c265e3"
            hex"1a40f890ad54df8f000000000000008fe7d79b92dd33fb41acce36e8f59edac6196b9e0d3d4b04d25d94aacddc57b9f4"
            hex"0000000000000090daf753a44fdce88e0de90f814691a2890f852281553204a7eeb5a8b4e48ab08e44c0123811d64934"
            hex"8c4566e33f7a372dfb82a3a949270da28725985da788c5ba000100000001000188cba0882e2e81933a222b42c2c3c3e2"
            hex"3a37c4b390b5cd58866b9c4106d1fb34f625f617070b569d4b1798cff1d4b54d1598025e833576ef4fefa4525686c491"
            hex"8988e04c6ea0f0b5d500ee63de3b16658a8867d79764672caf458d19621a89af";
    }

    function testTrialAtHeight1() external {
        NativeBody.Context memory ctx = NativeBody.Context(
            0x0000000000000001,
            0x000001a156a02be0,
            0x0000510a,
            0x00000001,
            0x8b38b436411a59115b0d84ba2f7a51ec2ed5487998789e5be4eb42d16e442ded,
            0x7d0977188717a22618e2f2f2f6064e5848c532f88893cf769ef380b47cd8e49b,
            0xe622642d0c2bbb77bc9c07e275dadbf0072d7308ceeabd8c76ba4dcf5435964e,
            0x211c06817975fda5fc2f3eb0325213704222abfa195e0bfa14c7b302e3457387
        );
        bytes memory body = hex"4102000100000001000100000001000000800000000000000001000001a156a02be000000000000000000000510a0000"
            hex"00018b38b436411a59115b0d84ba2f7a51ec2ed5487998789e5be4eb42d16e442ded7d0977188717a22618e2f2f2f606"
            hex"4e5848c532f88893cf769ef380b47cd8e49be622642d0c2bbb77bc9c07e275dadbf0072d7308ceeabd8c76ba4dcf5435"
            hex"964e";
        NativeBody.Tx[] memory none = new NativeBody.Tx[](0);
        bytes32 expected = 0x86cfdd3d26c0180c0ce9fef9d5e5b755be480216374937b855e89ee025fbadbe;
        require(verifier.check(body, ctx, expected, none).length == 0);
        // Flip one byte in each field, including the derived epoch.
        uint256[8] memory offsets = [uint256(0), 8, 16, 24, 28, 32, 64, 96];
        for (uint256 i; i < offsets.length; ++i) {
            uint256 index = 18 + offsets[i];
            body[index] ^= 0x01;
            vm.expectRevert(NativeBody.WrongContext.selector);
            verifier.check(body, ctx, expected, none);
            body[index] ^= 0x01;
        }
    }

    function testTrialAtHeight4912() external view {
        NativeBody.Context memory ctx = NativeBody.Context(
            0x0000000000001330,
            0x000001a1ae70f200,
            0x0000511b,
            0x00000012,
            0xc7f2064cc69a9daaac483ec91a03fea4d58eb567275504cfcd6355887ce8754c,
            0x7d0977188717a22618e2f2f2f6064e5848c532f88893cf769ef380b47cd8e49b,
            0x12f56c9cc17298a6635ca7dd382bafb9ca35d01b0d095831bda965b8bed1f7a9,
            0x211c06817975fda5fc2f3eb0325213704222abfa195e0bfa14c7b302e3457387
        );
        bytes memory body = hex"4102000100000002000100000001000000800000000000001330000001a1ae70f20000000000000002660000511b0000"
            hex"0012c7f2064cc69a9daaac483ec91a03fea4d58eb567275504cfcd6355887ce8754c7d0977188717a22618e2f2f2f606"
            hex"4e5848c532f88893cf769ef380b47cd8e49b12f56c9cc17298a6635ca7dd382bafb9ca35d01b0d095831bda965b8bed1"
            hex"f7a900030000000100000100000000000000132fc7f2064cc69a9daaac483ec91a03fea4d58eb567275504cfcd635588"
            hex"7ce8754c0000000000000264c17565efffd63f8b1ca7758016307eca4b9398ee50b46e89486f59ceb4332f9200000000"
            hex"00000265b65d72e19ca9512a9e12c9de722c6927a58b182dd339e93b0b22bc934115a45890a135af7fe6af30cfa41904"
            hex"99f11ff861c59f6b346924759edde806d80a91530001000000010001b6954b4f8e9c2965b5d7e6316738c6709bde1b06"
            hex"e9a0a4dd8ad9e721c9084ac824a2fd1464f70cf7c0421539e4947f470abc7e68931cbd3e87a5a309f330a308ab1fb098"
            hex"3ab27925a25994088501da2c5d691dca674b9c41132eb81396d5568b";
        NativeBody.Tx[] memory none = new NativeBody.Tx[](0);
        bytes32 expected = 0xa14f0e82c93b61c90dc46858bd8e68dc339a2de2ab736ca7299bd355f8863079;
        require(verifier.check(body, ctx, expected, none).length == 1);
    }

    function testSignedBodyAndCompleteVoteExtraction() external view {
        (NativeBody.Context memory ctx, bytes memory body) = _sample();
        bytes[] memory votes = verifier.check(body, ctx, EXPECTED, new NativeBody.Tx[](0));
        require(votes.length == 1 && votes[0].length == 256);
        for (uint256 i; i < 256; i++) {
            require(votes[0][i] == body[640 + i]);
        }
    }

    function testRejectOmissionAndTrailingData() external {
        (NativeBody.Context memory ctx, bytes memory body) = _sample();
        NativeBody.Tx[] memory none = new NativeBody.Tx[](0);
        vm.expectRevert(NativeBody.InvalidBody.selector);
        verifier.check(bytes.concat(body, hex"00"), ctx, EXPECTED, none);
        // Reframe a shorter body consisting solely of context and SYSTEM.
        body[7] = 0x02;
        assembly ("memory-safe") { mstore(body, 630) }
        vm.expectRevert(NativeBody.WrongCommitment.selector);
        verifier.check(body, ctx, EXPECTED, none);
    }

    function testRejectMisorderedSectionsAndUnsupportedItems() external {
        (NativeBody.Context memory ctx, bytes memory body) = _sample();
        NativeBody.Tx[] memory none = new NativeBody.Tx[](0);
        body[631] = 0x02;
        vm.expectRevert(NativeBody.InvalidBody.selector);
        verifier.check(body, ctx, EXPECTED, none);
        body[631] = 0x03;
        body[157] = 0xff;
        vm.expectRevert(NativeBody.UnsupportedItem.selector);
        verifier.check(body, ctx, EXPECTED, none);
    }

    function testRejectContextAndCountChanges() external {
        (NativeBody.Context memory ctx, bytes memory body) = _sample();
        NativeBody.Tx[] memory none = new NativeBody.Tx[](0);
        ctx.mix = bytes32(0);
        vm.expectRevert(NativeBody.WrongContext.selector);
        verifier.check(body, ctx, EXPECTED, none);
        (ctx, body) = _sample();
        body[640 + 157] = 0x02;
        vm.expectRevert(NativeBody.InvalidBody.selector);
        verifier.check(body, ctx, EXPECTED, none);
        body[640 + 157] = 0x01;
        body[895] ^= 0x01;
        vm.expectRevert(NativeBody.WrongCommitment.selector);
        verifier.check(body, ctx, EXPECTED, none);
    }

    function _node(bytes32 left, bytes32 right) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), left, right));
    }

    function _leaf(uint16 id, bytes memory item) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.BodyItem.v1"), id, keccak256(item)));
    }

    function _section(uint16 id, uint32 n, bytes32 top) private pure returns (bytes32) {
        return keccak256(
            abi.encode(
                keccak256("6529.BodySectionLeaf.v1"),
                id,
                keccak256(abi.encode(keccak256("6529.BodySection.v1"), n, top))
            )
        );
    }

    function testThreeVotesAndOptionalSections() external {
        (NativeBody.Context memory ctx,) = _sample();
        bytes memory context = abi.encodePacked(
            ctx.slot, ctx.nativeTime, uint64(ctx.slot / 8), ctx.day, ctx.version, ctx.parent, ctx.proposer, ctx.mix
        );
        // Synthetic commitment only. No signature or execution inference.
        bytes memory a = abi.encodePacked(uint64(1), new bytes(144), hex"0001000000010001", new bytes(96));
        bytes memory b = abi.encodePacked(uint64(2), new bytes(144), hex"0001000000010001", new bytes(96));
        bytes memory c = abi.encodePacked(uint64(3), new bytes(144), hex"0001000000010001", new bytes(96));
        bytes memory auth = hex"0001aa";
        bytes memory fault = hex"0002bb";
        bytes memory body = abi.encodePacked(
            hex"410200010000000400010000000100000080",
            context,
            hex"00030000000300000100",
            a,
            hex"00000100",
            b,
            hex"00000100",
            c,
            hex"00040000000100000003",
            auth,
            hex"00050000000100000003",
            fault
        );
        bytes32 voteRoot = _node(_node(_leaf(3, a), _leaf(3, b)), _leaf(3, c));
        bytes32 top = _node(
            _node(_section(1, 1, _leaf(1, context)), _section(3, 3, voteRoot)),
            _node(_section(4, 1, _leaf(4, auth)), _section(5, 1, _leaf(5, fault)))
        );
        bytes32 expected = keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), 4, top));
        NativeBody.Tx[] memory none = new NativeBody.Tx[](0);
        bytes[] memory votes = verifier.check(body, ctx, expected, none);
        require(
            votes.length == 3 && keccak256(votes[0]) == keccak256(a) && keccak256(votes[1]) == keccak256(b)
                && keccak256(votes[2]) == keccak256(c)
        );
        (body[163], body[423]) = (body[423], body[163]);
        vm.expectRevert(NativeBody.WrongCommitment.selector);
        verifier.check(body, ctx, expected, none);
    }

    // The synthetic no-vote test below shares this transaction with the signed trial.
    function _unsigned1867() private pure returns (bytes memory) {
        return hex"400100011f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b00000007f374465148490686"
            hex"4a7fac966ae12a306c44e4ab6dd28b3342817e4cb1b92d7a01000000000000000000000000d779f320022ba0232b34f0"
            hex"1b4437fa25d670d51400000000000000000000000000000001a177f8da4e000001a17830b32e00030000000000000000"
            hex"0000355be200cf8000000000000005d68800000000000000000000000000000000070100010201ad87ebe496a9a9c5d7"
            hex"b32b38868f0ce869ddc381d8182c4af984b19ea00e820400000000000000000000000000000000000000000000000000"
            hex"0000000000000000000000000000000000001b000000000000059f";
    }

    // Exact CE fields from the two validator-produced BlockBody records. Only
    // the common framing and the derived eight-slot epoch are reconstructed.
    function _signedRating(
        NativeBody.Context memory ctx,
        bytes32 root,
        bytes memory vote,
        bytes memory unsigned,
        NativeBody.Tx memory tx_
    ) private view {
        NativeBody.Tx[] memory txs = new NativeBody.Tx[](1);
        txs[0] = tx_;
        bytes memory context = abi.encodePacked(
            ctx.slot, ctx.nativeTime, uint64(ctx.slot / 8), ctx.day, ctx.version, ctx.parent, ctx.proposer, ctx.mix
        );
        bytes memory body = abi.encodePacked(
            hex"410200010000000300010000000100000080",
            context,
            hex"00030000000100000100",
            vote,
            hex"0006000000010000015a",
            unsigned,
            tx_.signatures
        );
        require(body.length == 768);
        bytes[] memory votes = verifier.check(body, ctx, root, txs);
        require(votes.length == 1 && keccak256(votes[0]) == keccak256(vote));
    }

    function testSignedRatingAtHeight1867() external view {
        NativeBody.Context memory ctx = NativeBody.Context(
            1868,
            1793014800000,
            20752,
            7,
            0x9b7962382656ae816a87e4c6ddd9ac02074a97a9cc4f90cfe70743b54306bc86,
            0xccc2b1d7d7f789765adaf28d7b05e9d3f75d8f4641a7021b9162549126f2b059,
            0x1d12eacaa5b0956da56db922b0fa7c0924ba3602e7275b0a41c4d475bb510d43,
            0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b
        );
        bytes32 root = 0x6da6be7b29ff908558a04987964e20f6170d7b8536e1b18ee89c5769d0f48181;
        bytes memory vote = hex"000000000000074b9b7962382656ae816a87e4c6ddd9ac02074a97a9cc4f90cfe70743b54306bc8600000000000000e8"
            hex"2bc48e57926962a5cd392cb350557b17a4242a5ea37b06e73e1240b838820bdb00000000000000e9d147c92229b61c9c"
            hex"e8b2f942d3c993db69bec25d1fc5c0f80d110664ad5dbc0cbe908f2219ebf2ce813396d20d205240daa267fa52278fca"
            hex"85895e26d3e0cdad000100000001000189dcc6401ada69e55e97e57a8841a7209a6532ab3d804a3e4e0178d316211746"
            hex"7c1f6dc408773224169268392daf9ebc0d740661c7e4adbaa634baf074b1c4ce87a69a56a82af677e32cdb4a292ab864"
            hex"8f0f416b5b81759145d41650c78e5fc2";
        bytes memory signatures = hex"00000001000100000041e2bf8393e338ef4153458f9c6649c1bf8faf5e71f35478976b326e732e89e49a413d9c95933d"
            hex"36d1be1c661313d4c19853d8d7be1b7c8bac2c6c5cea67d2da2d1b00000000";
        bytes memory unsigned = _unsigned1867();
        _signedRating(
            ctx,
            root,
            vote,
            unsigned,
            NativeBody.Tx(0xf9ed0225f7fdcc78f988c58ff7cb4e6463c8ee953b61eb22441e9ba886c8059d, signatures)
        );
    }

    function testSignedRatingAtHeight1893() external view {
        NativeBody.Context memory ctx = NativeBody.Context(
            1894,
            1793022600000,
            20752,
            7,
            0x9cf6d73f84802d308bbba2c90b3aec025a75858b3920fea82396c2143fbad042,
            0xccc2b1d7d7f789765adaf28d7b05e9d3f75d8f4641a7021b9162549126f2b059,
            0x97fdec57db5c3a09c540c21a3a175d9c0d7400385a165f7768602351400958b2,
            0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b
        );
        bytes32 root = 0xaef616a830336db840bf58c08c71b113491d1d9cd8d19be94be3e8fdebfb2308;
        bytes memory vote = hex"00000000000007659cf6d73f84802d308bbba2c90b3aec025a75858b3920fea82396c2143fbad04200000000000000eb"
            hex"dbf8b35f353369d78abf291bc23be4b3613616e412f10af75fb87d7e7550401400000000000000ecaaed7a31117c77fb"
            hex"deaeef94a07ed0266b46c3a3f5105ea653b871b0d7cb2d7dbe908f2219ebf2ce813396d20d205240daa267fa52278fca"
            hex"85895e26d3e0cdad0001000000010001b1583ff97e555d5dc750d149f4e04a5b839ddc3ca13681a472e6097e1c702169"
            hex"eb34930687a0689f97a3d32df1142827180b163dc5ac949071964e198bffb59d7e22e09cc75c7059096c943d2efa8e77"
            hex"50fd1afe624942bea0facd2cd966ed3b";
        bytes memory signatures = hex"00000001000100000041cb79804013a2bad4a1f2f6cb891a8fec5d59a6d6c3e0f834910ee677b1f62df92684e480adc3"
            hex"eccd15687c42da92c28217e79cc4cb5099fb17bdee3bb9b976181b00000000";
        bytes memory unsigned = hex"400100011f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b00000007f374465148490686"
            hex"4a7fac966ae12a306c44e4ab6dd28b3342817e4cb1b92d7a01000000000000000000000000d779f320022ba0232b34f0"
            hex"1b4437fa25d670d51400000000000000000000000001000001a1786b1bb8000001a178a2f49800030000000000000000"
            hex"0000355be200cf8000000000000005d68800000000000000000000000000000000070100010201ad87ebe496a9a9c5d7"
            hex"b32b38868f0ce869ddc381d8182c4af984b19ea00e820400000000000000000000000000000000000000000000000000"
            hex"00000000000000000000000000000000000024000000000000074b";
        _signedRating(
            ctx,
            root,
            vote,
            unsigned,
            NativeBody.Tx(0x812e68e22580407b7c3bc920b011b9cb6f372a07e032bda4a1942333935e1758, signatures)
        );
    }

    function testNativeNicTransaction() external {
        // Synthetic body and signature list with no VOTES section.
        bytes memory unsigned = _unsigned1867();
        NativeBody.Tx[] memory txs = new NativeBody.Tx[](1);
        txs[0] = NativeBody.Tx(
            0xf9ed0225f7fdcc78f988c58ff7cb4e6463c8ee953b61eb22441e9ba886c8059d,
            abi.encodePacked(hex"00000001000100000041", new bytes(65), uint32(0))
        );
        NativeBody.Context memory ctx = NativeBody.Context(
            1867,
            1793014200000,
            20752,
            7,
            bytes32(uint256(1)),
            bytes32(uint256(2)),
            bytes32(uint256(3)),
            0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b
        );
        bytes memory context = abi.encodePacked(
            ctx.slot, ctx.nativeTime, uint64(ctx.slot / 8), ctx.day, ctx.version, ctx.parent, ctx.proposer, ctx.mix
        );
        bytes memory body = abi.encodePacked(
            hex"410200010000000200010000000100000080", context, hex"0006000000010000015a", unsigned, txs[0].signatures
        );
        bytes32 txLeaf = keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), txs[0].id, keccak256(txs[0].signatures)));
        bytes32 top = _node(_section(1, 1, _leaf(1, context)), _section(6, 1, txLeaf));
        bytes32 expected = keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), 2, top));
        require(verifier.check(body, ctx, expected, txs).length == 0);

        vm.expectRevert(NativeBody.InvalidTransaction.selector);
        verifier.check(body, ctx, expected, new NativeBody.Tx[](0));
        bytes32 network = ctx.network;
        ctx.network = 0;
        vm.expectRevert(NativeBody.UnsupportedItem.selector);
        verifier.check(body, ctx, expected, txs);
        ctx.network = network;
        txs[0].signatures[11] = 0x01;
        vm.expectRevert(NativeBody.InvalidTransaction.selector);
        verifier.check(body, ctx, expected, txs);
        txs[0].signatures[11] = 0x00;
        body[156 + 258] ^= 0x01;
        vm.expectRevert(NativeBody.InvalidTransaction.selector);
        verifier.check(body, ctx, expected, txs);
        body[156 + 177] = 0x09;
        vm.expectRevert(NativeBody.UnsupportedItem.selector);
        verifier.check(body, ctx, expected, txs);
    }

    // Synthetic projection using the trial's signed height-1867 transaction
    // header and target. The independent EIP-712 IDs below use the validator's
    // typed schema. A zero signature tests serialization only.
    struct Projection {
        NativeBody.Context ctx;
        bytes body;
        NativeBody.Tx[] txs;
        bytes32 root;
    }

    function _art(string memory name, int64 value, uint64 prior, bytes32 id)
        private
        pure
        returns (Projection memory p)
    {
        p.ctx = NativeBody.Context(
            1868,
            1793014800000,
            20752,
            7,
            bytes32(uint256(1)),
            bytes32(uint256(2)),
            bytes32(uint256(3)),
            0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b
        );
        bytes memory prefix = _unsigned1867();
        prefix[181] = 0x01; // REP
        assembly ("memory-safe") { mstore(prefix, 215) }
        bytes32 category = 0xed34c09054688ddbbd73af85730b954bc123fee11e0687271c0f03d27ba9c951;
        bytes memory sigs = abi.encodePacked(hex"00000001000100000041", new bytes(65), uint32(0));
        bytes memory raw = abi.encodePacked(prefix, category, uint32(bytes(name).length), name, value, prior, sigs);
        p.txs = new NativeBody.Tx[](1);
        p.txs[0] = NativeBody.Tx(id, sigs);
        NativeBody.Context memory ctx = p.ctx;
        bytes memory context = abi.encodePacked(
            ctx.slot, ctx.nativeTime, uint64(ctx.slot / 8), ctx.day, ctx.version, ctx.parent, ctx.proposer, ctx.mix
        );
        p.body = abi.encodePacked(
            hex"410200010000000200010000000100000080", context, hex"000600000001", uint32(raw.length), raw
        );
        bytes32 item = keccak256(abi.encode(keccak256("6529.TxLeaf.v1"), id, keccak256(sigs)));
        bytes32 top = _node(_section(1, 1, _leaf(1, context)), _section(6, 1, item));
        p.root = keccak256(abi.encode(keccak256("6529.BodyRoot.v1"), 2, top));
    }

    function testNamedAndExistingRepCategory() external view {
        Projection memory p = _art("art", 17, 0, 0x360816f6040a164b4c6ee13fbd8ebdf7090a1a7464a5177b7374b7ccb541048e);
        require(p.body.length == 156 + 349 && verifier.check(p.body, p.ctx, p.root, p.txs).length == 0);
        p = _art("Art", 17, 0, 0x7c09798e09c7e445d99e30ca68f9b2e0540d2961604c6d0f9aac0f6c88d97618);
        require(verifier.check(p.body, p.ctx, p.root, p.txs).length == 0);
        p = _art("", -17, 1867, 0x83175d7c1ce2e3525c94d26bf187615304ec51b7d0ed776ac93fab7befc47aa4);
        require(p.body.length == 156 + 346 && verifier.check(p.body, p.ctx, p.root, p.txs).length == 0);
    }

    function testRejectWrongCategoryNameLengthOrPrincipal() external {
        Projection memory p = _art("art", 17, 0, 0x360816f6040a164b4c6ee13fbd8ebdf7090a1a7464a5177b7374b7ccb541048e);
        // Matter NIC with a REP category, unknown matter, wave, category key,
        // name length and name spelling outside the trial.
        uint256[6] memory positions = [uint256(181), 181, 182, 215, 250, 251];
        bytes memory bad = hex"020302ff0062";
        for (uint256 i; i < positions.length; ++i) {
            uint256 j = 156 + positions[i];
            bytes1 saved = p.body[j];
            p.body[j] = bad[i];
            vm.expectRevert(NativeBody.UnsupportedItem.selector);
            verifier.check(p.body, p.ctx, p.root, p.txs);
            p.body[j] = saved;
        }
        // Spelling still names the same key but changes the signed digest.
        p.body[156 + 251] = 0x41;
        vm.expectRevert(NativeBody.InvalidTransaction.selector);
        verifier.check(p.body, p.ctx, p.root, p.txs);
        p.body[156 + 251] = 0x61;
        p.body[156 + 270 + 10] = 0x01;
        vm.expectRevert(NativeBody.InvalidTransaction.selector);
        verifier.check(p.body, p.ctx, p.root, p.txs);
        // Updating the projection with the same altered signature list must
        // still disagree with the signed section commitment.
        p.txs[0].signatures[10] = 0x01;
        vm.expectRevert(NativeBody.WrongCommitment.selector);
        verifier.check(p.body, p.ctx, p.root, p.txs);
        p.txs[0].signatures[10] = 0x00;
        p.body[156 + 270 + 10] = 0x00;
        p.body[156 + 270 + 9] = 0x40;
        vm.expectRevert(NativeBody.InvalidTransaction.selector);
        verifier.check(p.body, p.ctx, p.root, p.txs);
        p.body[156 + 270 + 9] = 0x41;
        for (uint256 i; i < 32; ++i) {
            p.body[156 + 183 + i] = p.body[156 + 40 + i];
        }
        vm.expectRevert(NativeBody.UnsupportedItem.selector);
        verifier.check(p.body, p.ctx, p.root, p.txs);
        for (uint256 i; i < 32; ++i) {
            p.body[156 + 183 + i] = 0;
        }
        vm.expectRevert(NativeBody.UnsupportedItem.selector);
        verifier.check(p.body, p.ctx, p.root, p.txs);
    }
}
