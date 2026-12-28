// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../compact/CompactLink.sol";
import {LinkProofs} from "../compact/LinkProofs.sol";
import {NativeStatus, SepoliaNativeReplay} from "./NativeStatus.sol";
import {WalletTdhReader as Tdh} from "../../../src/r19/WalletTdhReader.sol";

interface RecordedVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function chainId(uint256 id) external;
    function getCode(string calldata artifact) external view returns (bytes memory);
    function getNonce(address account) external view returns (uint64);
    function load(address account, bytes32 slot) external view returns (bytes32);
    function prank(address sender, address origin) external;
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function roll(uint256 height) external;
    function setNonce(address account, uint64 nonce) external;
    function warp(uint256 timestamp) external;
}

/// Replay the four public Sepolia inputs at blocks 12397742, 12397749,
/// 12397750 and 12397751 in a fresh local EVM. The recorded hashes and
/// words are comparison values only. No fork, remote reads or signatures.
/// Inclusion, fees and Ethereum finality require separate evidence.
contract RecordedStatusTest {
    RecordedVm private constant vm = RecordedVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    address private constant SENDER = 0xc905429eCF9C12ca0194ce593047401D31015F72;
    address private constant HELPER = 0x904e956D5D29037a6e51E88f1Fd0A9D756e26C49;
    address private constant SOURCE = 0xECe6bE5F0968EF4f3d585875B60F3118612406B9;
    address private constant APP = 0xd8655465081A8644AeeE43Ab32F896334be688b5;
    address private constant SUBJECT = 0x940A0704C52A8f434AC3BF7Fa23E2135d8747C59;

    bytes32 private constant PIN = 0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1;
    bytes32 private constant ROOT = 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0;
    bytes32 private constant STATE = 0xa0556f4e12bd0636695dbcbb815841638d827fe2c3267e1e2100c9b71bb6d0d8;
    bytes32 private constant DIGEST = 0x0830b615d64bc859cf4bc45f29e102c61fd64c264247942cf30fa58ab7820532;
    bytes32 private constant PERSON = 0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204;

    struct Leaf {
        Tdh.Standing standing;
        uint32 index;
        bytes32[] siblings;
    }

    error InputMismatch(uint64 nonce, uint256 length, bytes32 hash);
    error DeploymentMismatch(address expected, address actual, bytes32 runtime);
    error StorageMismatch(uint256 slot, bytes32 expected, bytes32 actual);

    function _prepare(uint64 nonce, uint256 height, uint256 timestamp, bytes memory input, uint256 size, bytes32 hash)
        private
    {
        require(vm.getNonce(SENDER) == nonce, "nonce");
        if (input.length != size || keccak256(input) != hash) {
            revert InputMismatch(nonce, input.length, keccak256(input));
        }
        vm.roll(height);
        vm.warp(timestamp);
        vm.prank(SENDER, SENDER);
    }

    /// Execute precisely the bytes just hashed, including constructor arguments.
    function _deploy(bytes memory input, address expected, bytes32 runtime) private {
        address actual;
        assembly ("memory-safe") {
            actual := create(0, add(input, 32), mload(input))
        }
        if (actual != expected || actual.codehash != runtime) {
            revert DeploymentMismatch(expected, actual, actual.codehash);
        }
    }

    function _deployReplay() private returns (bytes memory update) {
        bytes memory input = vm.getCode("LinkProofs.sol:LinkProofs");
        _prepare(
            110,
            12_397_742,
            1_798_048_620,
            input,
            9372,
            0x4803f0c8692f3f3c621b38866962450d0de7eedc3c28495b0fc636ed31aa7a53
        );
        _deploy(input, HELPER, 0x4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf);

        bytes memory fixture = vm.readFileBinary("fixtures/r19/state/prooflive-link.abi");
        require(sha256(fixture) == 0xaca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c);
        CompactLink.Start memory start;
        CompactLink.Point memory initial;
        (start, initial, update) = abi.decode(fixture, (CompactLink.Start, CompactLink.Point, bytes));
        input = bytes.concat(
            vm.getCode("NativeStatus.sol:SepoliaNativeReplay"), abi.encode(start, initial, LinkProofs(HELPER))
        );
        _prepare(
            111,
            12_397_749,
            1_798_048_704,
            input,
            45638,
            0x90f8db88c4f3cf45a35130d34e2af8eb35db347a118263af0ce21ddf952e8271
        );
        _deploy(input, SOURCE, 0x92842d166409a9a6c2ca0a89490328c00327488490abe0d4b12fb80d7996db0c);
        SepoliaNativeReplay feed = SepoliaNativeReplay(SOURCE);
        require(feed.bootstrap() == PIN && address(feed.openings()) == HELPER && feed.latest().height == 1743);

        input = bytes.concat(vm.getCode("NativeStatus.sol:NativeStatus"), abi.encode(feed));
        _prepare(
            112,
            12_397_750,
            1_798_048_716,
            input,
            15291,
            0x1320abbfdb740870ef38b7493995f4c7aea2f4acf47d89b178baba20281d5680
        );
        _deploy(input, APP, 0x694c796b860543d5e4c3b2214797286b9130a2a3dbb9ab7b20100d22a387ece1);
        require(address(NativeStatus(APP).source()) == SOURCE && NativeStatus(APP).digest() == 0);
    }

    function _proof() private view returns (NativeStatus.Evidence memory) {
        bytes memory fixture = vm.readFileBinary("fixtures/r19/state/prooflive.abi");
        require(sha256(fixture) == 0x8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb);
        (, address subject, bytes32 principal,, bytes[] memory p, Leaf memory leaf) =
            abi.decode(fixture, (bytes, address, bytes32, bytes32, bytes[], Leaf));
        require(subject == SUBJECT && principal == PERSON && p.length == 12);
        return NativeStatus.Evidence(
            [p[3], p[4]], p[6], p[7], p[8], Tdh.Proofs(p[0], p[1], leaf.standing, leaf.index, leaf.siblings)
        );
    }

    function _storage() private view {
        // FinalizedState occupies nine consecutive words on this exact runtime.
        bytes32[9] memory words = [
            bytes32(0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26),
            ROOT,
            STATE,
            bytes32(0x000001a177cbb000000000000000073f000000000000074000000000000000e8),
            bytes32(uint256(7)),
            bytes32(0x08d0c3145789d2d361d59f14e83a8204cf4b2e771874f888fc0cbdbe8703b43c),
            bytes32(0x7c58987f3207ac54e61aa958a12ab813fc20c73dfa37f105a9e42eb4b29d794c),
            bytes32(0xf480ae3ac11be22ffe129b7e201ac8d8ef9c7b0e69663f952cbaff727754fc84),
            bytes32(uint256(1))
        ];
        for (uint256 i; i < words.length; ++i) {
            bytes32 actual = vm.load(SOURCE, bytes32(0x16 + i));
            if (actual != words[i]) revert StorageMismatch(0x16 + i, words[i], actual);
        }
        require(vm.load(APP, 0) == DIGEST && NativeStatus(APP).digest() == DIGEST);
    }

    function _observation(RecordedVm.Log[] memory logs, NativeStatus.Evidence memory proof) private view {
        NativeStatus.Observation memory value = NativeStatus(APP).read(proof);
        require(value.principal == PERSON && value.nic == 36 && value.rep == 17 && value.art == 17);
        require(value.cycle == 20752 && value.walletTdh == 24540 && value.identityTdh == 24540);
        require(
            keccak256(
                abi.encode(keccak256("6529.RecordedStatus.v1"), block.chainid, APP, SOURCE, PIN, ROOT, SUBJECT, value)
            ) == DIGEST
        );
        uint256 count;
        for (uint256 i; i < logs.length; ++i) {
            RecordedVm.Log memory item = logs[i];
            if (item.emitter != APP) continue;
            ++count;
            require(item.topics.length == 4 && item.topics[0] == NativeStatus.Recorded.selector);
            require(
                item.topics[1] == ROOT && item.topics[2] == DIGEST
                    && item.topics[3] == bytes32(uint256(uint160(SUBJECT)))
            );
            require(keccak256(item.data) == keccak256(abi.encode(value)));
        }
        require(count == 1);
    }

    function testRecordedDeploymentsAndAtomicStatus() external {
        require(block.chainid == 31337 && SENDER.code.length == 0 && vm.getNonce(SENDER) == 0);
        require(HELPER.code.length == 0 && SOURCE.code.length == 0 && APP.code.length == 0);
        vm.chainId(11155111);
        vm.setNonce(SENDER, 110);
        bytes memory update = _deployReplay();
        NativeStatus.Evidence memory proof = _proof();
        bytes memory input = abi.encodeCall(NativeStatus.record, (update, proof));
        vm.recordLogs();
        _prepare(
            113,
            12_397_751,
            1_798_048_728,
            input,
            46628,
            0xba463ba37a8eac8bc957512502eb9e5e89439651674559d597397777f78c7f7b
        );
        (bool ok, bytes memory result) = APP.call(input);
        require(ok && result.length == 32 && abi.decode(result, (bytes32)) == DIGEST);
        RecordedVm.Log[] memory logs = vm.getRecordedLogs();
        _storage();
        _observation(logs, proof);
    }
}
