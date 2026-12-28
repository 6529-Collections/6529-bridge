// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {StateFacts} from "../state/StateFacts.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {PrefixFixture, PrefixVm} from "./BlsWindow.t.sol";
import {NativeDuty as D} from "./NativeDuty.sol";
import {NativeEnrollment} from "./NativeEnrollment.sol";
import {NativeShs} from "./NativeShs.sol";
import {ShsRelay} from "./ShsRelay.sol";
import {ShsFixture} from "./ShsRelay.t.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";
import {TrialDuties} from "./TrialDuties.sol";

/// Synthetic trial 02b. The bootstrap identifies the old chain and schedule.
/// The new keys come from the finalized old state. The expected manifest
/// below is a cross-check of the result, never an input to enrollment.
library RegisteredFixture {
    PrefixVm private constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant PIN = 0x1328754154a63c427ca7858ac5c655fb7a367c5fc7b835c0822b205aa3cb2e9c;
    bytes32 internal constant AUTH = 0x655e27ed2fd4c153c699db0d2d9c859a2e1d9ebdb006557b6d13fd61e40507b7;
    bytes32 internal constant ROSTER = 0x546a03764b223c974ea672ff8cab16dbdb7f625859638741f3306cf1b6021dc0;
    bytes32 internal constant MANIFEST = 0x2cdb6f603a1648abd92dd3285b197933aee1882f47597e6725558f045a3b9371;
    bytes32 internal constant REPLAY = 0x0c32ed886adb8980c35893516f150b621f1ab6c45c2723480f9013151d2cd527;
    bytes32 internal constant E = 0x5500d12879b176d6fe06feb36d5c25b1f8e93f43cda078db56d9692dd3578a0d;
    bytes32 internal constant T = 0x2d0ba4e92db93729f1a070304c9d7f776618a6030813b448352b518f08a8b7a6;

    function window() internal returns (BlsWindow w) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/prefix-02.abi");
        require(sha256(data) == 0x3ef527996ad968260c5d7a7aae64af41a3ac191fe6f1e00a8b7808e49ffdb91d);
        (
            NativeRelay.Start memory start,
            NativeRoster.Entry[] memory first,
            NativeRoster.Entry[] memory next,
            NativeEvidence.Frame[] memory frames
        ) = abi.decode(data, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[]));
        require(frames.length == 287);
        w = new BlsWindow(PIN, start, bytes32(0));
        require(w.grantPin() == 0 && w.plan() == 0xb9891ee461c245c3ba9fbdef314d033cfae84022c4b6dc14bc67c6f7bdcd87c9);
        w.openRoster(20746, first);
        PrefixFixture.relay(w, frames, 264);
        require(w.head() == AUTH && w.announced(20747) == ROSTER && w.authorized(20747) == 0);
        PrefixFixture.relay(w, frames, 279);
        require(w.authorized(20747) == 0);
        PrefixFixture.relay(w, frames, 280);
        (bytes32 root, uint64 epoch, uint64 slot, uint64 height, uint32 rule,) = w.latest();
        require(root == AUTH && epoch == 33 && slot == 264 && height == 264 && rule == 1);
        require(w.authorized(20747) == ROSTER);
        PrefixFixture.relay(w, frames, 287);
        w.openRoster(20747, next);
        require(w.head() == 0x33f63820141d0da556b2e48a998e04753891f7349d562844e3ca3c71588c1a1c);
    }

    function registration() internal view returns (bytes memory proof) {
        proof = VM.readFileBinary("fixtures/r19/shs/registration-02.abi");
        require(sha256(proof) == 0x69c66634d5c4773440390d0354ec28291ff414e0010b9c31d4dff289269be9da);
    }

    function rows(BlsWindow w) internal view returns (D.Day memory day, bytes32[] memory heads, bytes memory init) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/trial-02.abi");
        require(sha256(data) == 0x8120deec8cde5a301b6c8a79ebd1bd46efdf03c6dd445cde50d6fc26c6dc982c);
        D.Config memory config;
        (config, day, heads) = abi.decode(data, (D.Config, D.Day, bytes32[]));
        require(D.configPin(config) == w.configPin());
        init = VM.readFileBinary("fixtures/r19/lean-xmss/init.bin");
    }

    function enroll(BlsWindow w) internal returns (TrialDuties d) {
        (D.Day memory day, bytes32[] memory heads, bytes memory init) = rows(w);
        d = new TrialDuties(w, bytes32(0), day, heads, init, registration());
        require(d.manifest() == MANIFEST && d.roster() == ROSTER && d.network() == w.network());
    }

    function load() internal view returns (Wire.Prior[4] memory, bytes32[] memory, Wire.Frame[] memory, bytes memory) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/suffix-02.abi");
        require(sha256(data) == 0xc0579ca504900bbf84c3f9c76c0e182c05aab1aa279e53b55101db731d2bcf8d);
        return abi.decode(data, (Wire.Prior[4], bytes32[], Wire.Frame[], bytes));
    }
}

contract RegisteredTest {
    PrefixVm private constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    BlsWindow private window;

    function setUp() public {
        window = RegisteredFixture.window();
    }

    function _start() private returns (ShsRelay relay, Wire.Frame[] memory frames, bytes memory nic) {
        TrialDuties duties = RegisteredFixture.enroll(window);
        Wire.Prior[4] memory prior;
        bytes32[] memory peaks;
        (prior, peaks, frames, nic) = RegisteredFixture.load();
        relay = new ShsRelay(duties, RegisteredFixture.REPLAY, prior, peaks);
        require(relay.latest().blockRoot == RegisteredFixture.AUTH && relay.height() == 287 && frames.length == 41);
    }

    function testRegistrationCannotBeOmittedOrReplacedByAPin() public {
        (D.Day memory day, bytes32[] memory heads, bytes memory init) = RegisteredFixture.rows(window);
        bytes memory proof = RegisteredFixture.registration();
        VM.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(window, bytes32(0), day, heads, init, "");
        VM.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(window, RegisteredFixture.MANIFEST, day, heads, init, "");
        VM.expectRevert(TrialDuties.BadSetup.selector);
        new TrialDuties(window, RegisteredFixture.MANIFEST, day, heads, init, proof);
        proof[6] ^= 0x01;
        VM.expectRevert(StateProof.WrongBlock.selector);
        new TrialDuties(window, bytes32(0), day, heads, init, proof);
        proof[6] ^= 0x01;
        proof[proof.length - 1] ^= 0x01;
        VM.expectRevert(StateProof.InvalidProof.selector);
        new TrialDuties(window, bytes32(0), day, heads, init, proof);
    }

    function testRegisteredRolesHeadsAndLifetimeMustMatch() public {
        (D.Day memory day, bytes32[] memory heads, bytes memory init) = RegisteredFixture.rows(window);
        bytes memory proof = RegisteredFixture.registration();
        for (uint256 i; i < 3; ++i) {
            day.grants[0].keys[i][0] ^= 0x01;
            VM.expectRevert(NativeEnrollment.WrongRecord.selector);
            new TrialDuties(window, bytes32(0), day, heads, init, proof);
            day.grants[0].keys[i][0] ^= 0x01;
        }
        heads[0] ^= bytes32(uint256(1));
        VM.expectRevert(NativeEnrollment.WrongRecord.selector);
        new TrialDuties(window, bytes32(0), day, heads, init, proof);
        heads[0] ^= bytes32(uint256(1));
        ++day.grants[0].slotCount;
        VM.expectRevert(NativeEnrollment.WrongWindow.selector);
        new TrialDuties(window, bytes32(0), day, heads, init, proof);
    }

    function testOldFinalizedRootCarriesEnrollmentAndRoster() public {
        (ShsRelay relay,,) = _start();
        StateFacts facts = new StateFacts(relay, RegisteredFixture.REPLAY);
        (bool present, bytes memory record) =
            facts.value(RegisteredFixture.AUTH, hex"0c280000510b", RegisteredFixture.registration());
        require(present && record.length == 152);
        bytes memory expected = abi.encodePacked(
            hex"0c280001",
            window.configPin(),
            window.authorized(20747),
            hex"2e5c3105ae24fb3605f7d1a03916b4516df296d4b2753d4ed7b1690c34cc7672",
            hex"17e7d8ee85f330503ae3be162be0e5932b0dd9d6390b9c4fd88ec405cb18e1a6",
            uint32(6),
            uint64(288),
            uint64(352)
        );
        require(keccak256(record) == keccak256(expected));
        // The trial fixes a new day, keeping the same identities and
        // weights. It changes the duty keys without adding another quorum.
        bytes32[] memory oldIds = window.ids(20746);
        require(oldIds.length == 6 && window.authorized(20746) != window.authorized(20747));
        require(keccak256(abi.encode(oldIds)) == keccak256(abi.encode(window.ids(20747))));
        for (uint32 i; i < oldIds.length; ++i) {
            require(window.activeWeight(20746, i) == window.activeWeight(20747, i));
        }
    }

    function testInvalidSignatureRollsBackTheWholeTransition() public {
        (ShsRelay relay, Wire.Frame[] memory frames,) = _start();
        frames[2].vote[3] ^= 0x01;
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        relay.advance(ShsFixture.batch(frames, 0, 3));
        require(
            relay.height() == 287 && relay.head() == window.head() && relay.latest().blockRoot == RegisteredFixture.AUTH
        );
        require(relay.participation(36) == 0);
        frames[2].vote[3] ^= 0x01;
        VM.prank(address(0x1001));
        require(relay.advance(ShsFixture.batch(frames, 0, 3)).height == 272);
    }

    function _deliver(ShsRelay relay, bytes memory payload) private returns (FinalizedState memory result) {
        // The first local relayer runs out of gas. The replacement submits
        // byte-identical calldata, without reassembling or resigning it.
        bytes memory callData = abi.encodeCall(ShsRelay.advance, (payload));
        VM.prank(address(0x1001));
        (bool ok, bytes memory reply) = address(relay).call{gas: 100000}(callData);
        require(!ok && reply.length == 0 && relay.height() == 304 && relay.latest().height == 288);
        VM.prank(address(0x2002));
        (ok, reply) = address(relay).call(callData);
        require(ok);
        result = abi.decode(reply, (FinalizedState));
        VM.expectRevert(ShsRelay.WrongSuccessor.selector);
        VM.prank(address(0x1001));
        relay.advance(payload);
    }

    function testNativeTransitionWithMissingParticipantAndRelayFailover() public {
        (ShsRelay relay, Wire.Frame[] memory frames, bytes memory nic) = _start();
        StateFacts facts = new StateFacts(relay, RegisteredFixture.REPLAY);
        bytes memory key = ShsFixture.nicKey();
        VM.prank(address(0x3003));
        require(relay.advance(ShsFixture.batch(frames, 0, 9)).height == 280 && relay.head() == RegisteredFixture.E);
        VM.expectRevert(StateFacts.WrongSnapshot.selector);
        facts.value(RegisteredFixture.E, key, nic);
        VM.prank(address(0x1001));
        require(relay.advance(ShsFixture.batch(frames, 9, 17)).height == 288);
        FinalizedState memory selected = _deliver(relay, ShsFixture.batch(frames, 17, 25));
        require(selected.blockRoot == RegisteredFixture.E && selected.height == 296 && selected.epoch == 37);
        require(selected.stateRoot == 0xda5889896c91a68e67c20ef901ed6ad16884738c9d52b75815439f43ed455a59);
        require(
            selected.rule == 2 && selected.rosterRoot == RegisteredFixture.ROSTER && relay.head() == RegisteredFixture.T
        );
        Ffg.State memory s = relay.finality();
        Ffg.Weights memory day = window.weights(20747);
        require(day.w == 106500 && day.x == day.w && day.f == 0);
        require(s.previousWeight == 89000 && Ffg.justified(s.previousWeight, day));
        require(relay.participation(38) == 31 && window.activeWeight(20747, 5) == day.w - s.previousWeight);
        (bool present, bytes memory record) = facts.value(selected.blockRoot, key, nic);
        require(present && keccak256(record) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
        key[35] = 0x01;
        VM.expectRevert(StateProof.WrongKey.selector);
        facts.value(selected.blockRoot, key, nic);
        key[35] = 0x02;
        VM.prank(address(0x4004));
        require(relay.advance(ShsFixture.batch(frames, 25, 33)).height == 304);
        VM.prank(address(0x2002));
        FinalizedState memory last = relay.advance(ShsFixture.batch(frames, 33, 41));
        require(last.blockRoot == RegisteredFixture.T && last.height == 312 && relay.height() == 328);
        require(relay.head() == 0x28eccea71243c6acc364a3b198bd1687d99a799b1f4a4f47d8170bab5e27c1d1);
        VM.expectRevert(StateProof.WrongBlock.selector);
        facts.value(last.blockRoot, key, nic);
    }
}
