// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "./CompactLink.sol";
import {LinkProofs} from "./LinkProofs.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";

interface CompactVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function getCode(string calldata artifact) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function expectRevert() external;
    function prank(address sender) external;
    function snapshotState() external returns (uint256);
    function revertToState(uint256 snapshotId) external returns (bool);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

contract CompactLinkTest {
    CompactVm constant VM = CompactVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant SAME = 0x2cc9ea72d7a9d0e039d00555818bf116ac35b5d2657e69b09d4840b184c309a2;
    bytes32 constant CROSS = 0x94aaf03e6418a19d2ebddd1caf15255e275c02aa74bc899d07692c61bff1af71;
    bytes32 constant A = 0x0b473ec7a221f48946b382eaaa4f180ad196da963482cbae085272a91b619d3e;
    bytes32 constant E = 0x43a24b25662f90fc07125a0a3a0643610de3f0c4918561766504401e10076092;
    bytes32 constant T = 0x733ff199c5337d4d6045375ae330e676c0276bb68b8f95abe3eac2c3572903bb;
    bytes32 constant GENESIS = 0x9d04b4c968dd5f805d01713089b231fafffbcfd92094bca69c1bf38bc33e6f4a;
    bytes32 constant END = 0x534af2034192f7e1490142dc9916868adbdd7060ea75785bf57f7326750ffd8c;
    bytes32 constant ADVANCED = keccak256("Advanced(bytes32,uint64,bytes32,uint64)");

    function fixture(bool cross)
        private
        view
        returns (CompactLink.Start memory, CompactLink.Point memory, bytes memory)
    {
        return abi.decode(
            VM.readFileBinary(cross ? "fixtures/r19/compact/cross.abi" : "fixtures/r19/compact/proofnic.abi"),
            (CompactLink.Start, CompactLink.Point, bytes)
        );
    }

    // Keep the large constructor out of the test's deployed bytecode.
    function create(bytes memory code) private returns (address deployment) {
        assembly ("memory-safe") { deployment := create(0, add(code, 32), mload(code)) }
    }

    function deploy(bytes32 pin, CompactLink.Start memory start, CompactLink.Point memory initial)
        private
        returns (CompactLink bridge)
    {
        LinkProofs helper = LinkProofs(create(VM.getCode("LinkProofs.sol:LinkProofs")));
        require(address(helper).codehash == 0x4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf);
        bytes memory code = VM.getCode("CompactLink.sol:CompactLink");
        return CompactLink(create(bytes.concat(code, abi.encode(pin, start, initial, helper))));
    }

    function useFixture(bool cross) private returns (CompactLink bridge, bytes memory data) {
        (CompactLink.Start memory start, CompactLink.Point memory initial, bytes memory proof) = fixture(cross);
        bytes32 pin = cross ? CROSS : SAME;
        bridge = deploy(pin, start, initial);
        require(address(bridge) != address(0) && bridge.bootstrap() == pin);
        require(bridge.latest().blockRoot == (cross ? GENESIS : A));
        data = proof;
    }

    function testBootstrapBindsExactProfileAndInitialState() external {
        (CompactLink.Start memory start, CompactLink.Point memory initial,) = fixture(false);
        require(address(deploy(CROSS, start, initial)) == address(0));
        initial.fieldsHash ^= bytes32(uint256(1));
        require(address(deploy(SAME, start, initial)) == address(0));
        initial.fieldsHash ^= bytes32(uint256(1));
        start.schedule[6] ^= bytes32(uint256(1));
        require(address(deploy(SAME, start, initial)) == address(0));
    }

    function testNativeFinalityAndIdenticalRelayFailover() external {
        (CompactLink bridge, bytes memory data) = useFixture(false);
        require(
            data.length == 39520 && sha256(data) == 0xd5b664fceb7b3ff7c4d62a0ba831963737c2d4ca57e09318420561d7e97a2789
        );
        // A's simulation succeeds but is discarded. B independently submits
        // the same bytes. The original sender cannot advance them twice.
        uint256 preflight = VM.snapshotState();
        VM.prank(address(1001));
        require(bridge.advance(data).blockRoot == E);
        require(VM.revertToState(preflight));
        require(bridge.latest().blockRoot == A);
        VM.recordLogs();
        VM.prank(address(1002));
        FinalizedState memory end = bridge.advance(data);
        CompactVm.Log[] memory events = VM.getRecordedLogs();
        require(end.height == 1895 && end.epoch == 237 && end.slot == 1896 && end.rule == 7 && end.blockRoot == E);
        require(end.stateRoot == 0x890a042b674d83f305a02f23f61aac8deca37877d55880ea0e677b874e4c4e71);
        require(end.blockRoot == bridge.latest().blockRoot && events.length == 3);
        require(
            events[0].topics[0] == keccak256("Realized(uint64,bytes32,bytes32,bytes32)") && events[0].topics[2] == E
        );
        (bytes32 parent, bytes32 endorsed) = abi.decode(events[0].data, (bytes32, bytes32));
        require(parent == 0xb86e34ec3e244424c47f47b45752051f2cb38a770c7b66b9a6ed9a4abc03c5e5 && endorsed == T);
        require(events[1].topics[0] == keccak256("Justified(uint64,bytes32,uint64,uint64,uint64,uint64)"));
        require(uint256(events[1].topics[1]) == 239 && events[1].topics[2] == T);
        (uint64 count, uint64 w, uint64 x, uint64 f) = abi.decode(events[1].data, (uint64, uint64, uint64, uint64));
        require(count == 99133 && w == 123900 && x == w && f == 0);
        require(events[2].topics[0] == ADVANCED && events[2].topics[1] == E);
        VM.expectRevert(CompactLink.BadSequence.selector);
        VM.prank(address(1001));
        bridge.advance(data);
    }

    function testOldDayCommitmentChangesRosterTwiceWithSinglePublication() external {
        (CompactLink bridge, bytes memory data) = useFixture(true);
        require(bridge.authorized(20747) == 0 && bridge.authorized(20748) == 0);
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        require(links.length == 2 && links[0].selected.state.epoch == 33 && links[1].selected.state.epoch == 69);
        require(links[0].selected.state.nextRosterHeight == 288 && links[1].selected.state.nextRosterHeight == 576);
        require(
            links[1].selected.state.height == 551 && links[1].selected.state.nativeTime == (20746 * 288 + 552) * 300000
        );
        VM.recordLogs();
        FinalizedState memory end = bridge.advance(data);
        CompactVm.Log[] memory events = VM.getRecordedLogs();
        uint256 updates;
        for (uint256 i; i < events.length; ++i) {
            if (events[i].topics[0] == ADVANCED) ++updates;
        }
        require(updates == 1 && end.blockRoot == END && end.height == 551 && end.rule == 2);
        require(
            bridge.authorized(20747) == links[0].selected.state.nextRosterRoot
                && bridge.authorized(20747) == end.rosterRoot
        );
        require(bridge.authorized(20748) == links[1].selected.state.nextRosterRoot);
        require(
            bridge.authorized(20746) != bridge.authorized(20747) && bridge.authorized(20747) != bridge.authorized(20748)
        );
    }

    // This network lacks timely old-day finality at the first handover.
    // Pin a separate, explicit finalized start for the later removal.
    function removalFixture() private returns (CompactLink bridge, bytes memory data) {
        (CompactLink.Start memory start, CompactLink.Point memory initial, bytes memory proof) = abi.decode(
            VM.readFileBinary("fixtures/r19/compact/turn.abi"), (CompactLink.Start, CompactLink.Point, bytes)
        );
        bridge = deploy(0x204eda5747f68f740f793255ee904ea00b0e92fcc69f25515312af4ecb54f7f3, start, initial);
        require(bridge.latest().height == 2139 && bridge.latest().epoch == 276);
        require(bridge.latest().blockRoot == 0xbcb816f05583d519b6a7f84755753fdf5ddfe9dfecc4294507d4d31f53e50ffb);
        require(bridge.authorized(20754) == 0);
        require(sha256(proof) == 0x614d3b8815764a719d2cde9565fb13b4db16cb9c6d5496af3d79649c377a2056);
        data = proof;
    }

    function testRemovalAndFiveWeightChangesInOneUpdate() external {
        (CompactLink bridge, bytes memory data) = removalFixture();
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        require(links.length == 2 && links[0].selected.state.height == 2211);
        require(links[0].selected.state.nextRosterHeight == 2304 && links[0].suffix[0].state.height == 2227);
        NativeRoster.Entry[] memory old = links[0].current;
        NativeRoster.Entry[] memory fresh = links[0].successor;
        require(old.length == 6 && fresh.length == 5 && !old[5].active && old[5].weight == 16487);
        require(old[5].keyId == 0xe0d3daec86ea1d21a1a86c38879df38da555070cc6a78050e5328fc818b0c4a7);
        for (uint256 i; i < fresh.length; ++i) {
            require(old[i].keyId == fresh[i].keyId && old[i].active && fresh[i].active);
            require(old[i].weight != fresh[i].weight);
        }
        VM.recordLogs();
        VM.prank(address(2002));
        FinalizedState memory end = bridge.advance(data);
        CompactVm.Log[] memory events = VM.getRecordedLogs();
        require(end.height == 2251 && end.epoch == 290 && end.rule == 9 && end.slot == 2320);
        require(end.blockRoot == 0xcf739800837e98d7fd749ee05c79c6a5a56e8be058cb952b94d31347ddb9dfca);
        require(bridge.authorized(20754) == end.rosterRoot && end.rosterRoot == links[0].selected.state.nextRosterRoot);
        require(events.length == 6 && events[5].topics[0] == ADVANCED);
        require(events[2].topics[0] == keccak256("Authorized(uint32,bytes32,bytes32)"));
        require(events[2].topics[3] == events[0].topics[2] && events[2].topics[2] == end.rosterRoot);
        checkCount(events[1], 287, 87526, 128553, 112066);
        checkCount(events[4], 292, 92261, 123483, 123483);
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.advance(data);
    }

    function checkCount(CompactVm.Log memory row, uint64 epoch, uint64 weight, uint64 total, uint64 active)
        private
        pure
    {
        require(row.topics[0] == keccak256("Justified(uint64,bytes32,uint64,uint64,uint64,uint64)"));
        require(uint256(row.topics[1]) == epoch);
        require(keccak256(row.data) == keccak256(abi.encode(weight, total, active, uint64(0))));
    }

    function testRemovalNeedsTheOldSetAndTheNewWeights() external {
        (CompactLink bridge, bytes memory data) = removalFixture();
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        CompactLink.Link[] memory last = new CompactLink.Link[](1);
        last[0] = links[1];
        last[0].current = links[0].successor;
        VM.expectRevert(CompactLink.BadRoster.selector);
        bridge.advance(abi.encode(last));
        links[1].current = new NativeRoster.Entry[](0);
        links[0].successor[0].weight = links[0].current[0].weight;
        VM.expectRevert(NativeRoster.WrongRoster.selector);
        bridge.advance(abi.encode(links));
        require(bridge.latest().height == 2139 && bridge.authorized(20754) == 0);
    }

    function testBadListInSecondLinkRollsBackBothDays() external {
        (CompactLink bridge, bytes memory data) = useFixture(true);
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        links[1].successor[0].weight++;
        VM.expectRevert(NativeRoster.WrongRoster.selector);
        bridge.advance(abi.encode(links));
        require(bridge.authorized(20747) == 0 && bridge.authorized(20748) == 0 && bridge.latest().blockRoot == GENESIS);
        require(bridge.advance(data).blockRoot == END);
    }

    function testIncomingListCannotAuthorizeItself() external {
        (CompactLink bridge, bytes memory data) = useFixture(true);
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        CompactLink.Link[] memory next = new CompactLink.Link[](1);
        next[0] = links[1];
        next[0].current = links[0].successor;
        VM.expectRevert(CompactLink.BadRoster.selector);
        bridge.advance(abi.encode(next));
        links[0].successor[0].active = !links[0].successor[0].active;
        VM.expectRevert(NativeRoster.WrongRoster.selector);
        bridge.advance(abi.encode(links));
        require(bridge.latest().blockRoot == GENESIS);
    }

    function testWrongParentAndAncestryRefused() external {
        (CompactLink bridge, bytes memory data) = useFixture(false);
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.verify(links);
        links[0].parent.fieldsHash ^= bytes32(uint256(1));
        VM.expectRevert(StateProof.WrongBlock.selector);
        bridge.advance(abi.encode(links));
        links[0].parent.fieldsHash ^= bytes32(uint256(1));
        links[0].ancestry[34] ^= bytes1(0x01);
        VM.expectRevert();
        bridge.advance(abi.encode(links));
        require(bridge.latest().blockRoot == A);
    }

    function testParentParticipationSeedsAndBothFinalityOpeningsRequired() external {
        (CompactLink bridge, bytes memory data) = useFixture(false);
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        bytes[] memory proofs = links[0].proofs;
        require(proofs.length == 14);
        for (uint256 i; i < proofs.length; ++i) {
            bytes memory original = proofs[i];
            proofs[i] = proofs[(i + 1) % proofs.length];
            VM.expectRevert();
            bridge.advance(abi.encode(links));
            proofs[i] = original;
        }
        require(bridge.latest().blockRoot == A);
    }

    function testSignedSuffixCannotBeShortenedOrSubstituted() external {
        (CompactLink bridge, bytes memory data) = useFixture(false);
        CompactLink.Link[] memory links = abi.decode(data, (CompactLink.Link[]));
        NativeEvidence.Frame[] memory original = links[0].suffix;
        require(original.length == 9 && original[0].state.height == 1911 && original[8].state.height == 1919);
        // Even a real signed target and a real signed terminal block do
        // not suffice without the counted votes included in between.
        NativeEvidence.Frame[] memory short = new NativeEvidence.Frame[](2);
        short[0] = original[0];
        short[1] = original[8];
        links[0].suffix = short;
        VM.expectRevert(CompactLink.BadLink.selector);
        bridge.advance(abi.encode(links));
        links[0].suffix = original;
        original[0].signedBlock[60] ^= bytes1(0x01);
        VM.expectRevert(NativeEvidence.BadHeader.selector);
        bridge.advance(abi.encode(links));
        original[0].signedBlock[60] ^= bytes1(0x01);
        original[8].state.registrationRoot ^= bytes32(uint256(1));
        VM.expectRevert(NativeEvidence.BadHeader.selector);
        bridge.advance(abi.encode(links));
        require(bridge.latest().blockRoot == A);
    }
}
