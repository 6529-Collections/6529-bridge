// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../compact/CompactLink.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {UnitLink} from "./UnitLink.sol";
import {UnitVote} from "./UnitVote.sol";
import {UnitFactory} from "./UnitFactory.sol";
import {UnitOpenings} from "./UnitOpenings.sol";

interface UnitVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 error) external;
    function expectRevert() external;
    function prank(address sender) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

contract UnitLinkTest {
    UnitVm private constant vm = UnitVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PIN = 0xc8c496aaef46982221e39f5766ccfda42e4288f6043a8cae0fc2fdafc5fcfaad;
    bytes32 private constant END = 0x27f1dd1d8f31853640ce899a10b2a2ac741dfcf69f81bf59b3c1c54f16a2a168;
    bytes32 private constant TARGET = 0x1b91484963ab0c761fb5df75b992b5d5913d10ada1fa88e7239f499bd65e3d9d;
    bytes32 private constant F4 = 0x12bbfec152b20f82ae2c3ceff576241629dba3583cf8a71351028b139369a0d9;

    function _fixture()
        private
        view
        returns (CompactLink.Start memory, bytes[] memory, bytes[] memory, bytes memory, bytes memory)
    {
        bytes memory f = vm.readFileBinary("fixtures/r19/compact/scale-1000.abi");
        require(sha256(f) == 0x9a098425c4f83d5b54d444d76b3f76a740582c9bbe3589daed07d284a02f7750);
        return abi.decode(f, (CompactLink.Start, bytes[], bytes[], bytes, bytes));
    }

    function _apply(address a, bytes memory data, bool second) private {
        vm.prank(second ? address(47) : address(11));
        (bool success,) = a.call(data);
        require(success);
    }

    function _ready() private returns (UnitLink b, bytes memory delivery, bytes memory fact) {
        (CompactLink.Start memory s, bytes[] memory list, bytes[] memory prep, bytes memory proof, bytes memory key) =
            _fixture();
        require(list.length == 4 && prep.length == 18);
        b = new UnitLink(s, new UnitFactory(), new UnitOpenings());
        require(b.bootstrap() == PIN && b.latest().blockRoot == s.root);
        for (uint256 i; i < list.length; ++i) {
            _apply(address(b.roster()), list[i], i % 2 == 1);
        }
        for (uint256 i; i < prep.length; ++i) {
            if (i + 1 == prep.length) {
                // The aggregate in H enters after its transition but remains
                // part of a signed block and must be checked.
                vm.expectRevert(UnitVote.Incomplete.selector);
                b.advance(proof);
                require(b.latest().height == 0);
            }
            _apply(address(b.votes()), prep[i], i % 2 == 0);
        }
        require(b.latest().height == 0);
        return (b, proof, key);
    }

    function testFullSignedArchiveReplacedSenderAndSpecificFact() public {
        (UnitLink b, bytes memory proof, bytes memory key) = _ready();
        StateFacts reader = new StateFacts(b, PIN);
        vm.expectRevert();
        reader.value(END, hex"0c1a", key);
        vm.recordLogs();
        vm.prank(address(92));
        FinalizedState memory result = b.advance(proof);
        UnitVm.Log[] memory events = vm.getRecordedLogs();
        require(events.length == 2 && events[0].emitter == address(b) && events[1].emitter == address(b));
        require(events[0].topics[0] == keccak256("Supported(bytes32,uint64,uint64)") && events[0].topics[1] == TARGET);
        (uint64 atStep, uint64 afterStep) = abi.decode(events[0].data, (uint64, uint64));
        require(atStep == 874 && afterStep == 999);
        require(events[1].topics[1] == END && uint256(events[1].topics[2]) == 48);
        require(result.blockRoot == END && result.epoch == 6 && result.slot == 48 && result.height == 48);
        require(b.latest().blockRoot == END);
        (bool present, bytes memory f) = reader.value(END, hex"0c1a", key);
        require(present && f.length == 149 && bytes4(f) == 0x0c1a0001);
        bytes32 earlier;
        assembly ("memory-safe") { earlier := mload(add(f, 125)) }
        require(earlier == F4);
        vm.expectRevert();
        reader.value(END, hex"0c19", key);
        vm.expectRevert(UnitLink.BadProof.selector);
        vm.prank(address(11));
        b.advance(proof);
        require(b.latest().blockRoot == END);
    }

    function testPrecheckedSignaturesDoNotReplaceTheNativeCommitments() public {
        (UnitLink b, bytes memory proof,) = _ready();
        UnitLink.Link memory input = abi.decode(proof, (UnitLink.Link));
        input.priorDuty[1] ^= 0x01;
        vm.expectRevert(UnitLink.BadVote.selector);
        b.advance(abi.encode(input));
        input.priorDuty[1] ^= 0x01;
        input.boundaries[0][550] ^= 0x01;
        vm.expectRevert();
        b.advance(abi.encode(input));
        input.boundaries[0][550] ^= 0x01;
        input.proofs[7][520] ^= 0x01;
        vm.expectRevert();
        b.advance(abi.encode(input));
        input.proofs[7][520] ^= 0x01;
        input.frames[2].signedBlock[100] ^= 0x01;
        vm.expectRevert(UnitLink.BadDuty.selector);
        b.advance(abi.encode(input));
        input.frames[2].signedBlock[100] ^= 0x01;
        input.path[1][42] ^= 0x01;
        vm.expectRevert();
        b.advance(abi.encode(input));
        require(b.latest().height == 0);
    }

    function testDistinctInitialTrustAndHelper() public {
        (CompactLink.Start memory s,,,,) = _fixture();
        UnitFactory factory = new UnitFactory();
        UnitOpenings helper = new UnitOpenings();
        vm.expectRevert(UnitLink.BadSetup.selector);
        new UnitLink(s, UnitFactory(address(helper)), helper);
        s.schedule[0] = 0;
        vm.expectRevert(UnitLink.BadSetup.selector);
        new UnitLink(s, factory, helper);
    }
}
