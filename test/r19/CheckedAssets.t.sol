// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {AssetFixture, HistoryAssetVm} from "./AssetFixture.sol";
import {CheckedAssetsFixture} from "./CheckedAssetsFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {BridgeAdmissions, BridgeRecords} from "../../src/r19/BridgeAdmissions.sol";
import {ConsumptionRegister} from "../../src/r19/ConsumptionRegister.sol";
import {GatewayToken} from "../../src/r19/Gateway.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {OutboxFixture} from "../OutboxFixture.sol";

/// The checked validator executes the signed native operations. This local
/// EVM replays the pinned branch and compares actual code and emitted logs
/// with its synthetic Ethereum inputs. The synthetic heads and the choice
/// of branch are trusted. This does not establish Ethereum finality.
contract CheckedAssetsTest is CheckedAssetsFixture, AssetFixture {
    string private constant ENROLL = ".blocks[24].proofs.";
    string private constant MINT = ".blocks[26].proofs.";
    string private constant PAYOUT = ".blocks[40].proofs.";

    address private depositor;
    address private recipient;
    bytes private pendingLogs;

    function setUp() public {
        loadAssetsHistory();
        bytes32 network = replay.NETWORK();
        cpVm.prank(0x7777777777777777777777777777777777777777);
        BridgeAdmissions authority = new BridgeAdmissions(replay, network);
        require(address(authority) == 0x917edDf18E01de40732e06445f79E67cDe15D28f);
        bytes32 lockId = cpVm.parseJsonBytes32(historyJson, string.concat(ENROLL, "gateway.lineId"));
        bytes32 escrowId = cpVm.parseJsonBytes32(historyJson, string.concat(ENROLL, "escrow.lineId"));
        installAssets(authority, lockId, escrowId);
        vm.setNonce(address(closed), 1);
        vm.setNonce(address(escrow), 1);
        depositor = abi.decode(cpVm.parseJson(historyJson, ".wallets[3]"), (address));
        recipient = abi.decode(cpVm.parseJson(historyJson, ".wallets[4]"), (address));
    }

    function paid(uint64 slot, uint256 i) private view returns (bytes32) {
        CheckpointReplay.Transaction memory item = frameAt(slot).txs[i];
        require(item.code == 0 && item.feePaid > 0 && item.ruUsed > 0 && item.signatures.length > 4);
        return item.id;
    }

    // Rebuild the three-account state root at synthetic Ethereum block 32.
    // Each account has nonce one, zero balance and empty storage. The first
    // nibbles select distinct branches. The leaf encodes the remaining 63.
    function checkAccounts(bytes calldata head) external view {
        address[3] memory accounts = [address(closed), address(gateway), address(escrow)];
        bytes32[16] memory children;
        for (uint256 i; i < accounts.length; ++i) {
            bytes32 path = keccak256(abi.encodePacked(accounts[i]));
            uint256 branch = uint8(path[0]) >> 4;
            require(children[branch] == 0);
            bytes32 compact = bytes32((uint256(3) << 252) | (uint256(path) & (type(uint256).max >> 4)));
            children[branch] = keccak256(
                abi.encodePacked(
                    hex"f869a0", compact, hex"b846f8440180a0", keccak256(hex"80"), hex"a0", accounts[i].codehash
                )
            );
            paid(437, i);
        }
        bytes memory node = hex"f871";
        for (uint256 i; i < 16; ++i) {
            if (children[i] == 0) node = bytes.concat(node, hex"80");
            else node = bytes.concat(node, hex"a0", children[i]);
        }
        require(uint64(bytes8(head[2:10])) == 32);
        require(bytes32(head[42:74]) == keccak256(bytes.concat(node, hex"80")), "account root");
    }

    function checkCode(bytes32 root, uint16 number, address account, bytes calldata proof) external view {
        replay.checkpoint(root);
        bytes calldata line = BridgeRecords.record(root, abi.encodePacked(hex"0e06", number), proof, 117);
        require(address(bytes20(line[4:24])) == account && bytes32(line[24:56]) == account.codehash, "listed code");
    }

    // Collect exactly the event bytes validated against the EVM logs.
    // The later batch check binds these bytes to the replayed SYSTEM item.
    function carried(uint64 slot, uint256 index, uint16 line, HistoryAssetVm.Log[] memory logs, uint32 position)
        private
    {
        string memory path =
            string.concat(".blocks[", cpVm.toString(slot - 432), "].events[", cpVm.toString(index), "]");
        require(block.number == cpVm.parseJsonUint(historyJson, string.concat(path, ".blockNumber")));
        HistoryAssetVm.Log memory item = logs[position];
        OutboxFixture.checkCarriedIn(historyJson, path, line, item.emitter, item.topics, item.data, position);
        pendingLogs = bytes.concat(pendingLogs, cpVm.parseJsonBytes(historyJson, string.concat(path, ".encoded")));
    }

    function activateAndDeposit() private returns (bytes32 issue) {
        replayThroughSlot(456);
        bytes32 root = replay.head();
        BridgeAdmissions.Proof memory lock = admission(historyJson, string.concat(ENROLL, "gateway"), root);
        BridgeAdmissions.Proof memory eth = admission(historyJson, string.concat(ENROLL, "escrow"), root);
        replayThroughSlot(458);
        issue = replay.head();
        replayThroughSlot(463);
        vm.roll(78);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        gateway.activate(lock);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        escrow.activate(eth);

        replayThroughSlot(464);
        require(replay.latest(replay.NETWORK()) == root);
        this.checkAccounts(frameAt(436).auxiliary[0]);
        this.checkCode(root, 1, address(closed), lock.registerProof);
        this.checkCode(root, 3, address(gateway), lock.ethLineProof);
        this.checkCode(root, 4, address(escrow), eth.ethLineProof);
        vm.recordLogs();
        gateway.activate(lock);
        HistoryAssetVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 3);
        carried(466, 0, 3, logs, 1);
        carried(466, 1, 3, logs, 2);
        vm.roll(79);
        vm.recordLogs();
        escrow.activate(eth);
        logs = vm.getRecordedLogs();
        require(logs.length == 3);
        carried(466, 2, 4, logs, 1);
        carried(466, 3, 4, logs, 2);
        vm.roll(80);
        vm.deal(depositor, 100);
        vm.recordLogs();
        vm.prank(depositor, depositor);
        escrow.deposit{value: 100}();
        logs = vm.getRecordedLogs();
        require(logs.length == 1 && address(escrow).balance == 100 && escrow.owed() == 100);
        carried(466, 4, 4, logs, 0);
    }

    function proofBytes(string memory group, string memory name) private view returns (bytes memory) {
        return cpVm.parseJsonBytes(historyJson, string.concat(group, name));
    }

    function checkBatch(bytes calldata item, uint64 head, uint32 count, bytes calldata logs) external pure {
        bytes32 end = keccak256(abi.encode(keccak256("6529.EthEvents.v1"), 0, bytes32(0)));
        require(
            keccak256(item) == keccak256(abi.encodePacked(hex"0005", head, uint32(0), count, logs, end)), "event batch"
        );
    }

    function mintAndReturn(bytes32 root) private returns (bytes32 mintId) {
        Outbox.Entry memory e = OutboxFixture.readEntry(historyJson, ".mint");
        require(e.origin == paid(458, 0) && e.index == 0);
        Outbox.Proof memory p = Outbox.Proof(root, 1, new bytes32[](0));
        bytes memory line = proofBytes(MINT, "gateway.lineProof");
        replayThroughSlot(465);
        vm.roll(97);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        gateway.execute(e, p, line, 1, ALICE, 100);
        require(!closed.consumed(address(gateway), 0));

        replayThroughSlot(466);
        this.checkBatch(frameAt(466).auxiliary[0], 96, 5, pendingLogs);
        delete pendingLogs;
        require(replay.latest(replay.NETWORK()) == root);
        uint128 locked = this.backing(root, gateway.lineId(), line, proofBytes(MINT, "lockProof"));
        require(locked == 100);
        vm.recordLogs();
        cpVm.prank(RELAYER);
        gateway.execute(e, p, line, 1, ALICE, locked);
        HistoryAssetVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 2 && closed.consumed(address(gateway), 0));
        carried(468, 0, 1, logs, 0);
        GatewayToken token = gateway.token();
        require(token.totalSupply() == locked && token.balanceOf(ALICE) == locked);
        mintId = Outbox.entryId(replay.NETWORK(), 31337, e);

        vm.roll(98);
        cpVm.expectRevert(ConsumptionRegister.AlreadyConsumed.selector);
        gateway.execute(e, p, line, 1, ALICE, locked);
        cpVm.prank(ALICE);
        require(token.transfer(BOB, 40));
        vm.roll(100);
        vm.recordLogs();
        vm.prank(BOB, BOB);
        gateway.burnToReturn(15);
        logs = vm.getRecordedLogs();
        require(logs.length == 2 && token.totalSupply() == 85);
        require(token.balanceOf(ALICE) == 60 && token.balanceOf(BOB) == 25);
        carried(468, 1, 3, logs, 1);
    }

    function withdraw(bytes32 mintId) private {
        replayThroughSlot(472);
        this.checkBatch(frameAt(468).auxiliary[0], 128, 2, pendingLogs);
        delete pendingLogs;
        paid(467, 0);
        bytes32 root = replay.head();
        Outbox.Entry memory e = OutboxFixture.readEntry(historyJson, ".entries[1]");
        require(e.origin == paid(468, 0) && e.index == 1);
        Outbox.Proof memory p = Outbox.Proof(root, 2, new bytes32[](1));
        p.siblings[0] = mintId;
        replayThroughSlot(479);
        vm.roll(129);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        escrow.withdraw(e, p, 2, recipient, 15);
        require(!closed.consumed(address(escrow), 1));

        replayThroughSlot(480);
        require(replay.latest(replay.NETWORK()) == root);
        bytes memory line = proofBytes(PAYOUT, "gateway.lineProof");
        require(
            this.backing(root, gateway.lineId(), line, proofBytes(PAYOUT, "lockProof")) == gateway.token().totalSupply()
        );
        this.checkBalance(root, gateway.lineId(), line, BOB, proofBytes(PAYOUT, "burnerBalance"), 15);
        uint128 held = this.backing(
            root, escrow.lineId(), proofBytes(PAYOUT, "escrow.lineProof"), proofBytes(PAYOUT, "holdProof")
        );
        require(held == 15);
        uint256 beforeBalance = recipient.balance;
        vm.recordLogs();
        cpVm.prank(RELAYER);
        escrow.withdraw(e, p, 2, recipient, held);
        HistoryAssetVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 2 && closed.consumed(address(escrow), 1));
        carried(482, 0, 1, logs, 0);
        require(recipient.balance == beforeBalance + held && escrow.owed() == 85);
        require(address(escrow).balance == 85 && escrow.reserved() == 0);

        vm.roll(131);
        cpVm.expectRevert(ConsumptionRegister.AlreadyConsumed.selector);
        escrow.withdraw(e, p, 2, recipient, held);
        require(recipient.balance == beforeBalance + held);
    }

    function checkBalance(
        bytes32 root,
        bytes32 lineId,
        bytes calldata lineProof,
        address holder,
        bytes calldata balanceProof,
        uint128 expected
    ) external view {
        replay.checkpoint(root);
        bytes calldata line = BridgeRecords.record(root, abi.encodePacked(hex"1601", lineId), lineProof, 405);
        bytes memory key = abi.encodePacked(hex"090102", bytes32(uint256(uint160(holder))), bytes32(line[6:38]));
        bytes calldata balance = BridgeRecords.record(root, key, balanceProof, 20);
        require(uint128(bytes16(balance[4:20])) == expected);
    }

    function checkEscrowSupply(
        bytes32 root,
        bytes calldata lineProof,
        bytes calldata holdProof,
        bytes calldata assetProof
    ) external view {
        replay.checkpoint(root);
        bytes32 lineId = escrow.lineId();
        bytes calldata line = BridgeRecords.record(root, abi.encodePacked(hex"1601", lineId), lineProof, 405);
        bytes32 assetId = bytes32(line[6:38]);
        require(StateProof.verify(root, abi.encodePacked(hex"090115", lineId, assetId), holdProof).length == 0);
        bytes calldata asset = BridgeRecords.record(root, abi.encodePacked(hex"0902", assetId), assetProof, 94);
        require(bytes32(asset[54:86]) == lineId);
        uint128 issued = uint128(bytes16(asset[22:38]));
        uint128 burned = uint128(bytes16(asset[38:54]));
        require(issued == 100 && burned == 15 && issued - burned == escrow.owed());
    }

    function settlement() private {
        replayThroughSlot(482);
        this.checkBatch(frameAt(482).auxiliary[0], 160, 1, pendingLogs);
        bytes32 root = replay.head();
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(root);
        replayThroughSlot(490);
        require(replay.latest(replay.NETWORK()) == root);
        string memory path = ".blocks[50].proofs.";
        bytes memory line = proofBytes(path, "escrow.lineProof");
        this.checkEscrowSupply(root, line, proofBytes(path, "holdProof"), proofBytes(path, "escrowAsset"));
        this.checkBalance(root, escrow.lineId(), line, depositor, proofBytes(path, "escrowDepositor"), 60);
        this.checkBalance(root, escrow.lineId(), line, recipient, proofBytes(path, "escrowRecipient"), 25);
    }

    function testSignedAssetRoundTrip() external {
        bytes32 issue = activateAndDeposit();
        bytes32 mintId = mintAndReturn(issue);
        withdraw(mintId);
        settlement();
    }
}
