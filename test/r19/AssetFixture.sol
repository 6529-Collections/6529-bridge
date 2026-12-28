// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointVm} from "./CheckpointFixture.sol";
import {BridgeAdmissions, BridgeRecords} from "../../src/r19/BridgeAdmissions.sol";
import {ConsumptionRegister} from "../../src/r19/ConsumptionRegister.sol";
import {Escrow, EscrowToken} from "../../src/r19/Escrow.sol";
import {Gateway} from "../../src/r19/Gateway.sol";

interface HistoryAssetVm is CheckpointVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function etch(address account, bytes calldata code) external;
    function setNonce(address account, uint64 nonce) external;
    function roll(uint256 number) external;
    function deal(address owner, uint256 amount) external;
    function prank(address caller, address origin) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

abstract contract AssetFixture {
    HistoryAssetVm internal constant vm = HistoryAssetVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    ConsumptionRegister internal constant closed = ConsumptionRegister(0x0101010101010101010101010101010101010101);
    Gateway internal constant gateway = Gateway(0x0303030303030303030303030303030303030303);
    Escrow internal constant escrow = Escrow(0x0404040404040404040404040404040404040404);
    address internal constant ALICE = 0x1111111111111111111111111111111111111111;
    address internal constant BOB = 0x2222222222222222222222222222222222222222;
    address internal constant RELAYER = 0x3333333333333333333333333333333333333333;

    BridgeAdmissions internal admissions;

    function installAssets(BridgeAdmissions authority, bytes32 lockId, bytes32 escrowId) internal {
        admissions = authority;
        vm.etch(
            address(closed),
            address(new ConsumptionRegister(authority.checkpoints(), authority.network(), admissions)).code
        );
        vm.etch(address(gateway), address(new Gateway(closed, lockId, 1000)).code);
        vm.setNonce(address(gateway), 1);
        vm.etch(address(escrow), address(new Escrow(closed, escrowId, EscrowToken(address(0)))).code);
    }

    function admission(string memory json, string memory path, bytes32 root)
        internal
        pure
        returns (BridgeAdmissions.Proof memory p)
    {
        p.blockRoot = root;
        p.lineNumber = uint16(vm.parseJsonUint(json, string.concat(path, ".lineNumber")));
        p.contractProof = vm.parseJsonBytes(json, string.concat(path, ".contractProof"));
        p.lineProof = vm.parseJsonBytes(json, string.concat(path, ".lineProof"));
        p.ethLineProof = vm.parseJsonBytes(json, string.concat(path, ".ethLineProof"));
        p.registerProof = vm.parseJsonBytes(json, string.concat(path, ".registerProof"));
    }

    // The native lock and the withdrawal in flight are Balance records with
    // holder kind 21. Recover the asset from the authenticated BridgeLine.
    function backing(bytes32 root, bytes32 lineId, bytes calldata lineProof, bytes calldata balanceProof)
        external
        view
        returns (uint128)
    {
        admissions.checkpoints().checkpoint(root);
        bytes calldata line = BridgeRecords.record(root, abi.encodePacked(hex"1601", lineId), lineProof, 405);
        bytes memory key = abi.encodePacked(hex"090115", lineId, bytes32(line[6:38]));
        bytes calldata balance = BridgeRecords.record(root, key, balanceProof, 20);
        return uint128(bytes16(balance[4:20]));
    }
}
