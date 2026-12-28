// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PopulationVotes as V} from "./PopulationVotes.sol";
import {Population} from "./Population.sol";
import {CheckpointBls} from "../CheckpointBls.sol";

interface VoteVm {
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

/// Public packets for slots 3209 and 3215 from stock_votes.rs at six
/// seats. The complete eight-size comparison runs in population_votes.py.
contract PopulationVotesTest {
    VoteVm private constant VM = VoteVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function _start() private pure returns (V.Setup memory s) {
        s.network = 0x2083dd7bfa7a62187d2624016fb1b4c53c12314777530b175c878c8be4b26002;
        s.root = 0xb8bc44166c19725aae982da621257a86bcc18fe65b756f87b2bae2e10ad5f2fb;
        s.header = Population.Header(
            20747, 6, 0xe951eb4883ee250e0bfe211044436e62280e110fc670b04431dfd127389944ef, 12500, 8100, 2000
        );
        s.source = 0x9de9cb3de907379b56763ad4814347f4016f812d2038e75572a6d8898c99135b;
        s.target = 0xf90b1178b951529e6acaa6068b00f64c8ca9253e4e5c203c207d193a859aa524;
        s.committees[1] = 0x3468901f11bf7a167361b9e89a80b1ee2708bdab864715b80fe3742af68c646b;
        s.committees[7] = 0x2d6d9eaff79618055be238d56c79ae432e1d5034b42c8f2b6727c5c9c9647382;
    }

    function _first() private pure returns (V.Evidence memory e) {
        e.included = 3210;
        e.wire = hex"0000000000000c893960417f8fe0674d368b6642c4594edf7dbdc19125e368159af2945f32e803940000000000000190"
            hex"9de9cb3de907379b56763ad4814347f4016f812d2038e75572a6d8898c99135b0000000000000191f90b1178b951529e"
            hex"6acaa6068b00f64c8ca9253e4e5c203c207d193a859aa524b8bc44166c19725aae982da621257a86bcc18fe65b756f87"
            hex"b2bae2e10ad5f2fb0001000000010002ab4682d5f1f07c75b1f6ded759700d117e4d453735933045af2166c2d69883a1"
            hex"89c6e0b38dada7636e484e7f2aabadc917e0d157fd5760d001bbdf7c9f1d2ea2aa3dfe5257c02d8ba06ef343be647fa1"
            hex"25a7d4bc1bd3f628922e450d9a5d52fb";
        e.members = hex"000384dc2600177687404934b3b2d11035c9332de6515c665861e28691f11806ab710000000000000000000000007706"
            hex"6a2e4e7253aedfcfda68ab63fe24c2a7fca100000000000008fc02";
        e.points = hex"81c8f4ee4a32edf95fd735206c202f24386c24fc98c3f4dea8fbd47924969a4770e42823952f4307e93c9caaed182855"
            hex"01c8f4ee4a32edf95fd735206c202f24386c24fc98c3f4dea8fbd47924969a4770e42823952f4307e93c9caaed182855"
            hex"07643ef2c586b5ff7a0b20e88e1fa5401fcceb71ffa35329c4859d5a4081a28299aa31e6598915082102780d1871a3e2";
        e.affine = hex"0b4682d5f1f07c75b1f6ded759700d117e4d453735933045af2166c2d69883a189c6e0b38dada7636e484e7f2aabadc9"
            hex"17e0d157fd5760d001bbdf7c9f1d2ea2aa3dfe5257c02d8ba06ef343be647fa125a7d4bc1bd3f628922e450d9a5d52fb"
            hex"16a4c58cbfe654db9b7852cdbaa46be0d65d27f7c70db8c63d967a7127bf1cb309de7f296d9929d8c9bff810819ee659"
            hex"017cdaf08608445518b63dd15db47bcfc06bcfc508d258c87d660f39fa8358019c5048e9c6cab47abd5d9119d15d3e20";
    }

    function _late() private pure returns (V.Evidence memory e) {
        e.included = 3216;
        e.wire = hex"0000000000000c8fb6d89d4dfc44b0d189c4f5e3d03017aa8136b78a3e47b3b1e98169af43db25bb0000000000000190"
            hex"9de9cb3de907379b56763ad4814347f4016f812d2038e75572a6d8898c99135b0000000000000191f90b1178b951529e"
            hex"6acaa6068b00f64c8ca9253e4e5c203c207d193a859aa524b8bc44166c19725aae982da621257a86bcc18fe65b756f87"
            hex"b2bae2e10ad5f2fb0001000000010001a4b0bd72410f6725bc3610088c060def1abceaa27e85ddc28af772b2d70a4c4b"
            hex"3912d52addfe0298cd1103da8fcc8d5411c9a56588dc16c3bb541d827cc0b91f186ac5b958e2ea194f9de4ffba5395cf"
            hex"265c5ab0c08e8d90ec77eda7c7cd9051";
        e.members = hex"0005d8e6d92c6eb223cddeff6474c69aa861e3aae22f9a4f4754c039d73571b686da0000000000000000000000002e9c"
            hex"61ebefa0fba5bb4eaec81a439e723f3e20c1000000000000064002";
        e.points = hex"91fe3ff905847f84a968b298e78e4a6aafd916b114966f59fd0059930f754aabd0132653d2ad83e496b85aed38290ae6"
            hex"11fe3ff905847f84a968b298e78e4a6aafd916b114966f59fd0059930f754aabd0132653d2ad83e496b85aed38290ae6"
            hex"0be5ae8bce9f2028892b578e70fde2d961d0a17817cc1e514cc7a4ebcd141cbbcb346fb563693f77c5ab8c87a618ca9a";
        e.affine = hex"04b0bd72410f6725bc3610088c060def1abceaa27e85ddc28af772b2d70a4c4b3912d52addfe0298cd1103da8fcc8d54"
            hex"11c9a56588dc16c3bb541d827cc0b91f186ac5b958e2ea194f9de4ffba5395cf265c5ab0c08e8d90ec77eda7c7cd9051"
            hex"192e05862965e8ef9fcb18eed470f911c54d69980ddd66b0362349ea99baa0c9996610da33f5de2eb6f8e01a20d07f6f"
            hex"1679cddb4f9e414af18a0d3c5824bcb34d18fbd6a6d9cf9c92ddb539237f29422b4bb05e0559edc61731bc0089dd0ee9";
    }

    function _pin(V.Evidence memory e) private pure returns (bytes32) {
        return keccak256(abi.encode(e.included, keccak256(e.wire), e.next));
    }

    function _new(V.Evidence memory e) private returns (V) {
        V.Setup memory s = _start();
        s.log = _pin(e);
        return new V(s);
    }

    function testCountTwoOnceAndCarryLateVoteWithNewSender() public {
        V.Evidence memory repeat = _first();
        repeat.included = 3217;
        V.Evidence memory late = _late();
        late.next = _pin(repeat);
        V.Evidence memory first = _first();
        first.next = _pin(late);
        V verifier = _new(first);
        VM.expectRevert(V.BadOrder.selector);
        verifier.consume(late);
        VM.prank(address(0x1001));
        V.Report memory a = verifier.consume(first);
        require(a.first == 1 && a.credited == 1 && a.current == 2300 && a.previous == 0);
        require(verifier.seen(0) == 8);
        VM.expectRevert(V.BadOrder.selector);
        verifier.consume(first);
        VM.prank(address(0x1002));
        V.Report memory b = verifier.consume(late);
        require(b.first == 1 && b.added == 1600 && b.previous == 3900 && b.current == 0);
        V.Report memory c = verifier.consume(repeat);
        require(c.first == 0 && c.credited == 0 && c.added == 0 && c.previous == 3900);
        require(verifier.seen(0) == 40 && verifier.timely() == 2300 && verifier.remaining() == 0);
    }

    function testWrongSourceAndTargetConsumeParticipationButNoWeight() public {
        V.Evidence memory e = _first();
        for (uint256 i; i < 2; ++i) {
            V.Setup memory s = _start();
            if (i == 0) s.source ^= bytes32(uint256(1));
            else s.target ^= bytes32(uint256(1));
            s.log = _pin(e);
            V verifier = new V(s);
            V.Report memory r = verifier.consume(e);
            require(r.first == 1 && r.credited == 0 && r.added == 0 && verifier.seen(0) == 8);
        }
    }

    function testDigestCannotRepeatInSameBlock() public {
        V.Evidence memory a = _first();
        V.Evidence memory b = _first();
        a.next = _pin(b);
        V verifier = _new(a);
        verifier.consume(a);
        VM.expectRevert(V.BadOrder.selector);
        verifier.consume(b);
    }

    function testInvalidVoteUnderMatchingLogStillFailsSignature() public {
        V.Evidence memory e = _first();
        // The item originally counts this signature twice. A changed count
        // must reach native BLS checks even if present in the test log.
        require(e.wire[159] == 0x02);
        e.wire[159] = 0x01;
        V verifier = _new(e);
        VM.expectRevert(CheckpointBls.BadSignature.selector);
        verifier.consume(e);
        require(verifier.seen(0) == 0 && verifier.total() == 0 && verifier.remaining() == _pin(e));
        e.wire[159] = 0x02;
        e.wire[8] ^= 0x01;
        verifier = _new(e);
        VM.expectRevert(CheckpointBls.BadSignature.selector);
        verifier.consume(e);
    }

    function testBadKeyOrderWeightAndPoint() public {
        V.Evidence memory e = _first();
        V verifier = _new(e);
        e.members[1] ^= 0x01;
        VM.expectRevert(V.BadCommittee.selector);
        verifier.consume(e);
        e.members[1] ^= 0x01;
        e.members[73] ^= 0x01;
        VM.expectRevert(V.BadCommittee.selector);
        verifier.consume(e);
        e.members[73] ^= 0x01;
        e.points[1] ^= 0x01;
        VM.expectRevert(V.BadKey.selector);
        verifier.consume(e);
        e.points[1] ^= 0x01;
        e.affine[1] ^= 0x01;
        VM.expectRevert(CheckpointBls.InvalidPoint.selector);
        verifier.consume(e);
        require(verifier.seen(0) == 0 && verifier.total() == 0);
    }

    function testEmptyCommitteeBadMaskAndExpiredInclusion() public {
        V.Evidence memory e = _first();
        e.wire[159] = 0;
        V verifier = _new(e);
        VM.expectRevert(V.BadCommittee.selector);
        verifier.consume(e);
        e.wire[159] = 0x02;
        e.wire[153] = 0x02;
        verifier = _new(e);
        VM.expectRevert(V.BadCommittee.selector);
        verifier.consume(e);
        e.wire[153] = 0x01;
        e.included = 3224;
        verifier = _new(e);
        VM.expectRevert(V.BadVote.selector);
        verifier.consume(e);
    }

    function testStrictThresholdWithBothNativeDenominators() public {
        V.Evidence memory e = _first();
        V a = _new(e);
        require(!a.sufficient(5400) && a.sufficient(5401));
        V.Setup memory s = _start();
        s.log = _pin(e);
        s.root = 0x969828d29c08374cf43f111b3dd271b409ca2a4bcb5c6e220c40c9b576450be0;
        s.header = Population.Header(
            20747, 7, 0xdf18331196f3ac23c2056928d92700ca11ddfc2ee8a17f582f501c9efd43cbb5, 14000, 4800, 2000
        );
        V b = new V(s);
        require(!b.sufficient(4000) && b.sufficient(4001));
        s.header.x += 1;
        VM.expectRevert(V.BadStart.selector);
        new V(s);
    }
}
