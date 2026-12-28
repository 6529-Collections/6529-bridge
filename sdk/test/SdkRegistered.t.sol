// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {RegisteredFixture as Fixture} from "../../test/r19/shs/Registered.t.sol";
import {ShsFixture} from "../../test/r19/shs/ShsRelay.t.sol";
import {ShsLink} from "../../test/r19/shs/ShsLink.sol";
import {TrialDuties} from "../../test/r19/shs/TrialDuties.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {StateFacts} from "../../test/r19/state/StateFacts.sol";
import {SdkShs} from "./SdkShs.sol";

/// SDK calldata against the existing synthetic registered verifier. No separate signer.
contract SdkRegistered is SdkShs {
    ShsLink private bridge;

    function setUp() public {
        TrialDuties duties = Fixture.enroll(Fixture.window());
        (Wire.Prior[4] memory prior,,,) = Fixture.load();
        bytes32 pin = keccak256(abi.encode(keccak256("6529.ShsLink.v1"), duties.prefix().plan(), duties.manifest()));
        bridge = new ShsLink(duties, pin, prior[0]);
        require(bridge.latest().blockRoot == Fixture.AUTH && bridge.prefix().grantPin() == 0);
        require(bridge.roster() == Fixture.ROSTER && bridge.manifest() == Fixture.MANIFEST);
    }

    function _checkRegistration(StateFacts reader) private view {
        (bytes memory query, bytes32 expected) =
            abi.decode(vm.readFileBinary("fixtures/sdk-registration.abi"), (bytes, bytes32));
        require(bytes4(query) == StateFacts.values.selector);
        (bool ok, bytes memory data) = address(reader).staticcall(query);
        require(ok && keccak256(data) == expected);
    }

    function testRegisteredSdkUpdateAndRead() external {
        Sample memory sample = abi.decode(vm.readFileBinary("fixtures/sdk.abi"), (Sample));
        StateFacts facts = new StateFacts(bridge, sample.pin);
        (,,, bytes memory proof) = Fixture.load();
        require(bridge.latest().height == 264 && keccak256(abi.encode(bridge.latest())) == sample.startHash);
        _checkRegistration(facts);
        require(
            keccak256(sample.query) == keccak256(abi.encodeCall(facts.value, (Fixture.E, ShsFixture.nicKey(), proof)))
        );
        (bool premature,) = address(facts).staticcall(sample.query);
        require(!premature);

        require(_advance(bridge, sample) == 2);
        FinalizedState memory end = bridge.latest();
        require(end.height == 296 && end.blockRoot == Fixture.E && end.verifierVersion == 3);
        _claim(facts, sample);
        _refuseReplay(bridge, sample);
    }
}
