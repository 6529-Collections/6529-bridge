// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BlsWindow} from "./BlsWindow.sol";
import {PrefixFixture, PrefixVm} from "./BlsWindow.t.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeShs} from "./NativeShs.sol";
import {RotationDuties} from "./RotationDuties.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";

/// Signed synthetic trial 03. The bootstrap was checked before signing.
/// All observed roots below are regression checks on outputs of the verifier.
library RotationFixture {
    PrefixVm private constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant PIN = 0xb816f79dd1ae643bcd1c31617a5fadcfaddbb79c99eb041964cda7a6b29050a8;
    bytes32 internal constant AUTH = 0xeb0d56ac10d3f89d9e9270a53514be701dca32f2a3eef8604783a33c57ad0a47;
    bytes32 internal constant PARENT = 0x65af75b3cf856622643e2e21ba91728a6353f6acf60668224a4108ea9d279d1f;
    bytes32 internal constant FIRST = 0x2e7c8bc6446a10343a6cd56c1d00965d3110f278123d928a97764a782d7be0d0;

    function window() internal returns (BlsWindow w) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/prefix-03.abi");
        require(sha256(data) == 0x9d8516b367a65c80224607f2db3e73975d0250c3cfac555e827c39c7fcbeb981);
        (
            NativeRelay.Start memory start,
            NativeRoster.Entry[] memory old,
            NativeRoster.Entry[] memory incoming,
            NativeEvidence.Frame[] memory frames
        ) = abi.decode(data, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[]));
        require(frames.length == 287 && keccak256(data) == keccak256(abi.encode(start, old, incoming, frames)));
        w = new BlsWindow(PIN, start, bytes32(0));
        require(
            w.grantPin() == 0 && w.configPin() == 0xbf41e3f30404715cab489017f0061c36bd74eaa6b69010307bf0b93728cfb1b8
        );
        w.openRoster(20746, old);
        PrefixFixture.relay(w, frames, 279);
        require(w.authorized(20747) == 0 && w.announced(20747) == FIRST);
        PrefixFixture.relay(w, frames, 280);
        (bytes32 root, uint64 epoch, uint64 slot, uint64 height,,) = w.latest();
        require(root == AUTH && epoch == 33 && slot == 264 && height == 264 && w.authorized(20747) == FIRST);
        PrefixFixture.relay(w, frames, 287);
        w.openRoster(20747, incoming);
        require(w.head() == PARENT);
    }

    function verifier() internal returns (NativeShs) {
        return new NativeShs(VM.readFileBinary("fixtures/r19/lean-xmss/init.bin"));
    }

    function prior() internal view returns (Wire.Prior[4] memory, bytes32[] memory) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/prior-03.abi");
        require(sha256(data) == 0x092781b5635004ed888e4889ee41dc32e49f4a53ea0ff8e8c7a8f547984f475f);
        return abi.decode(data, (Wire.Prior[4], bytes32[]));
    }

    function day(uint32 dayNumber) internal view returns (RotationDuties.Setup memory) {
        require(dayNumber == 20747 || dayNumber == 20748);
        bytes memory data =
            VM.readFileBinary(dayNumber == 20747 ? "fixtures/r19/shs/day1-03.abi" : "fixtures/r19/shs/day2-03.abi");
        require(
            sha256(data)
                == (dayNumber == 20747
                        ? bytes32(0x9526b756e785fea2d57a46482ccadcdeb05cf72a8b63e0fc682ca622b57b5a28)
                        : bytes32(0xe80ad2d53122644eccfbedcd1c612dcc80a63135ebc75564fc9dfbee7dc43565))
        );
        return abi.decode(data, (RotationDuties.Setup));
    }

    function suffix() internal view returns (Wire.Frame[] memory, bytes memory, bytes memory) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/suffix-03.abi");
        require(sha256(data) == 0xbfae691c68715f353a8c42e6d9212cbf6ad758541dd1c10fedb04da42de75faf);
        return abi.decode(data, (Wire.Frame[], bytes, bytes));
    }

    function links() internal view returns (bytes[] memory evidence) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/links-03.abi");
        require(sha256(data) == 0xf2cba2f4dd75f01dc772b6f16a9094820f539a8f01c43b5e1d8aa785ca4146fc);
        (uint64[] memory starts, uint64[] memory epochs, bytes[] memory paths) =
            abi.decode(data, (uint64[], uint64[], bytes[]));
        require(keccak256(data) == keccak256(abi.encode(starts, epochs, paths)));
        require(starts.length == 3 && starts[0] == 264 && starts[1] == 552 && starts[2] == 584);
        require(epochs.length == 3 && epochs[0] == 69 && epochs[1] == 73 && epochs[2] == 74);
        require(paths.length == 3 && paths[0][0] == 0x01 && paths[1][0] == 0x02 && paths[2][0] == 0x03);
        return paths;
    }
}
