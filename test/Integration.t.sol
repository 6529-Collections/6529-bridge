// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Message, Proof} from "../src/BridgeTypes.sol";
import {Header, Vote, CheckpointBridge} from "../src/CheckpointBridge.sol";
import {DecisionExecutor} from "../src/DecisionExecutor.sol";
import {AssetVault} from "../src/AssetVault.sol";
import {AssetToken, Asset20, Asset721, Asset1155} from "../src/AssetTokens.sol";
import {FixtureFactory, Setting} from "./Scenario.sol";

interface LocalVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function etch(address, bytes calldata) external;
    function setNonce(address, uint64) external;
    function deal(address, uint256) external;
    function getCode(string calldata) external view returns (bytes memory);
    function getDeployedCode(string calldata) external view returns (bytes memory);
    function toString(uint256) external pure returns (string memory);
    function readFileBinary(string calldata) external view returns (bytes memory);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function roll(uint256) external;
    function warp(uint256) external;
    function chainId(uint256) external;
    function prank(address) external;
    function startPrank(address) external;
    function stopPrank() external;
    function expectRevert() external;
    function expectRevert(bytes calldata) external;
}

abstract contract Scenario {
    LocalVm constant vm = LocalVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    FixtureFactory constant factory = FixtureFactory(0x9999999999999999999999999999999999999999);
    address constant HOLDER = 0x5555555555555555555555555555555555555555;
    bytes32 constant ACCOUNT = keccak256("native fixture user");
    CheckpointBridge bridge;
    DecisionExecutor action;
    Setting target;
    AssetVault[7] vault;
    uint256[7] id = [uint256(0), 0, 101, 102, 0, 201, 202];
    uint256[7] qty = [uint256(1000), 555, 1, 9, 321, 1, 17];
    bytes32[] expected;

    function setUp() public virtual {
        vm.etch(address(factory), vm.getDeployedCode("Scenario.sol:FixtureFactory"));
        vm.setNonce(address(factory), 1);
        bridge = CheckpointBridge(factory.create(vm.getCode("CheckpointBridge.sol:CheckpointBridge")));
        target = Setting(factory.create(vm.getCode("Scenario.sol:Setting")));
        action = DecisionExecutor(
            payable(factory.create(
                    bytes.concat(
                        vm.getCode("DecisionExecutor.sol:DecisionExecutor"),
                        abi.encode(bridge, target, Setting.configure.selector)
                    )
                ))
        );
        address[4] memory token;
        token[1] = factory.create(vm.getCode("AssetTokens.sol:Asset20"));
        token[2] = factory.create(vm.getCode("AssetTokens.sol:Asset721"));
        token[3] = factory.create(vm.getCode("AssetTokens.sol:Asset1155"));
        bytes memory init = vm.getCode("AssetVault.sol:AssetVault");
        for (uint256 i; i < 7; ++i) {
            address t = i < 4 ? token[i] : address(0);
            bytes32 code = t == address(0) ? bytes32(0) : t.codehash;
            AssetVault.Kind kind = AssetVault.Kind(i < 4 ? i : i - 3);
            vault[i] = AssetVault(factory.create(bytes.concat(init, abi.encode(bridge, kind, t, code, i >= 4))));
            if (t != address(0)) factory.issue(AssetToken(t), HOLDER, id[i], i == 3 ? 18 : qty[i]);
        }
        (bytes32 domain, bytes32[] memory logs) =
            abi.decode(vm.readFileBinary("fixtures/events.abi"), (bytes32, bytes32[]));
        expected = logs;
        require(bridge.domain() == domain && bridge.total() == 18, "domain or roster");
        vm.deal(HOLDER, 1000);
        vm.deal(address(action), 17);
        vm.roll(101);
        vm.warp(1_800_000_000);
    }

    function _lock() internal {
        vm.startPrank(HOLDER);
        Asset20(vault[1].token()).approve(address(vault[1]), 555);
        Asset721(vault[2].token()).approve(address(vault[2]), 101);
        Asset1155(vault[3].token()).setApprovalForAll(address(vault[3]), true);
        for (uint256 i; i < 4; ++i) {
            uint256 amount = i == 3 ? 18 : qty[i];
            vault[i].deposit{value: i == 0 ? 1000 : 0}(ACCOUNT, id[i], amount);
            require(vault[i].escrow(id[i]) == amount);
        }
        vm.stopPrank();
    }

    function _cert(uint256 i) internal view returns (Header memory, bytes32[] memory, Vote[] memory) {
        bytes memory data = vm.readFileBinary(string.concat("fixtures/cert", vm.toString(i), ".abi"));
        return abi.decode(data, (Header, bytes32[], Vote[]));
    }

    function _claim(uint256 i) internal view returns (Message memory, Proof memory, bytes memory) {
        bytes memory data = vm.readFileBinary(string.concat("fixtures/claim", vm.toString(i), ".abi"));
        return abi.decode(data, (Message, Proof, bytes));
    }

    function _submit(uint256 i) internal {
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(i);
        vm.warp(1_800_000_000 + 240 * i);
        vm.roll(100 + i);
        vm.prank(address(uint160(0x6600 + i)));
        bridge.submit(h, leaves, votes);
        require(bridge.finalized() == i - 1 && bridge.head() == bridge.digest(h), "bad head");
    }

    function _through(uint256 n) internal {
        _lock();
        for (uint256 i = 1; i <= n; ++i) {
            _submit(i);
        }
    }
}

contract IntegrationTest is Scenario {
    function testDepositClosesAtEndWithoutBlockingPriorClaims() public {
        _through(5);
        require(!bridge.depositsOpen());
        vm.expectRevert("deposits closed");
        vault[0].deposit{value: 1}(ACCOUNT, 0, 1);
        (Message memory m, Proof memory p, bytes memory payload) = _claim(0);
        vault[0].deliver(m, p, payload);
        require(HOLDER.balance == 1000);
    }

    function testNoAdmissionWhenNextCheckpointIsAlreadyStale() public {
        vm.warp(1_800_000_720);
        require(!bridge.depositsOpen());
        vm.expectRevert("deposits closed");
        vault[0].deposit{value: 1}(ACCOUNT, 0, 1);
        require(vault[0].lastNonce() == 0);
    }

    function testSevenRoundTripsAndDecision() public {
        vm.recordLogs();
        _through(4);
        for (uint256 i; i < 7; ++i) {
            (Message memory m, Proof memory p, bytes memory payload) = _claim(i);
            vm.prank(address(uint160(0x7777 + i)));
            vault[i].deliver(m, p, payload);
            require(bridge.spent(address(vault[i]), 1) && vault[i].escrow(id[i]) == (i == 3 ? 9 : 0));
            if (i > 3) require(vault[i].issued(id[i]) == qty[i]);
            vm.expectRevert("replay");
            vault[i].deliver(m, p, payload);
        }
        require(HOLDER.balance == 1000);
        for (uint256 i = 1; i < 7; i += 3) {
            require(Asset20(vault[i].token()).balanceOf(HOLDER) == qty[i]);
            require(Asset721(vault[i + 1].token()).ownerOf(id[i + 1]) == HOLDER);
            require(Asset1155(vault[i + 2].token()).balanceOf(HOLDER, id[i + 2]) == qty[i + 2]);
        }
        (Message memory msg_, Proof memory path, bytes memory callData) = _claim(7);
        vm.prank(address(0xABCD));
        action.execute(msg_, path, callData);
        require(target.setting() == 6529 && target.lastCaller() == address(action));
        require(address(target).balance == 17 && address(action).balance == 0);
        for (uint256 i = 4; i < 7; ++i) {
            vm.prank(HOLDER);
            vault[i].deposit(ACCOUNT, id[i], qty[i]);
            require(vault[i].issued(id[i]) == 0);
        }
        for (uint256 j = 8; j < 10; ++j) {
            (Message memory late, Proof memory p,) = _claim(j);
            vm.prank(address(0xABCE));
            bridge.expire(late, p);
            require(bridge.spent(late.adapter, 2));
        }
        require(vault[3].escrow(102) == 9 && vault[6].issued(202) == 0);
        _submit(5);
        _submit(6);
        // Reopening the same message under a different finalized prefix must fail.
        path.height = 5;
        vm.expectRevert("replay");
        action.execute(msg_, path, callData);

        LocalVm.Log[] memory actual = vm.getRecordedLogs();
        uint256 seen;
        for (uint256 i; i < actual.length; ++i) {
            LocalVm.Log memory item = actual[i];
            if (
                item.topics[0] == AssetVault.Locked.selector || item.topics[0] == CheckpointBridge.Expired.selector
                    || item.topics[0] == CheckpointBridge.CheckpointAccepted.selector
            ) {
                require(keccak256(abi.encode(item.emitter, item.topics, item.data)) == expected[seen++], "log mismatch");
            }
        }
        require(seen == 14 && seen == expected.length, "missing event");
    }
}

contract CertificateTest is Scenario {
    function testPartialVotesCannotLockHeightMixDigestsOrDoubleCount() public {
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(1);
        Vote[] memory batch = new Vote[](2);
        batch[0] = votes[2];
        batch[1] = votes[3];
        vm.prank(address(0xAA));
        bridge.stage(h, batch);
        vm.expectRevert("no progress");
        bridge.stage(h, batch);
        batch[0] = votes[0];
        batch[1] = votes[1];
        vm.prank(address(0xBB));
        bridge.stage(h, batch);
        bytes32 key = bridge.digest(h);
        require(bridge.verified(key) == 15 && bridge.justified() == 0);
        vm.expectRevert("quorum");
        bridge.submit(h, leaves, batch);
        batch = new Vote[](1);
        batch[0] = votes[4];
        h.appRoot ^= bytes32(uint256(123));
        require(bridge.verified(bridge.digest(h)) == 0);
        vm.expectRevert("signature");
        bridge.stage(h, batch);
        h.appRoot ^= bytes32(uint256(123));
        vm.prank(address(0xCC));
        bridge.stage(h, batch);
        require(bridge.verified(key) == 79 && bridge.justified() == 0);
        vm.prank(address(0xDD));
        bridge.submit(h, leaves, new Vote[](0));
        require(bridge.verified(key) == 0 && bridge.head() == key && bridge.finalized() == 0);
    }

    function setUp() public override {
        super.setUp();
        vm.warp(1_800_000_240);
    }

    function testExactlyTwoThirdsFails() public {
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(1);
        Vote[] memory boundary = new Vote[](4);
        for (uint256 i; i < 4; ++i) {
            boundary[i] = votes[i];
        }
        vm.expectRevert("quorum");
        bridge.submit(h, leaves, boundary);
        require(bridge.justified() == 0);
        bridge.submit(h, leaves, votes);
        require(bridge.justified() == 1 && bridge.finalized() == 0);
    }

    function testNoEmptyRepeatedOrReassignedVote() public {
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(1);
        vm.expectRevert("quorum");
        bridge.submit(h, leaves, new Vote[](0));
        votes[1].index = 0;
        vm.expectRevert("voter order");
        bridge.submit(h, leaves, votes);
        votes[1].index = 2;
        vm.expectRevert("signature");
        bridge.submit(h, leaves, votes);
        votes[0].index = 7;
        vm.expectRevert("voter order");
        bridge.submit(h, leaves, votes);
    }

    function testNoWrongAncestrySkipRewindOrDifferentDeployment() public {
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(1);
        CheckpointBridge other = CheckpointBridge(factory.create(vm.getCode("CheckpointBridge.sol:CheckpointBridge")));
        require(other.domain() != bridge.domain());
        vm.expectRevert("signature");
        other.submit(h, leaves, votes);
        h.height = 2;
        vm.expectRevert("height");
        bridge.submit(h, leaves, votes);
        h.height = 1;
        h.parent = bytes32(0);
        vm.expectRevert("ancestry");
        bridge.submit(h, leaves, votes);
        h.parent = bridge.GENESIS();
        bridge.submit(h, leaves, votes);
        vm.expectRevert("height");
        bridge.submit(h, leaves, votes);
    }

    function testNoSubstitutionOfStateOutboxCount() public {
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(1);
        h.appRoot ^= bytes32(uint256(1));
        vm.expectRevert("signature");
        bridge.submit(h, leaves, votes);
        h.appRoot ^= bytes32(uint256(1));
        h.count = 1;
        vm.expectRevert("signature");
        bridge.submit(h, leaves, votes);
        h.count = 0;
        h.outboxRoot = bytes32(uint256(3));
        vm.expectRevert("signature");
        bridge.submit(h, leaves, votes);
        require(bridge.head() == bridge.GENESIS());
    }

    function testNoOutsideWindowOrProductionChain() public {
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(1);
        vm.warp(1_800_000_239);
        vm.expectRevert("window");
        bridge.submit(h, leaves, votes);
        vm.warp(1_800_000_720);
        vm.expectRevert("window");
        bridge.submit(h, leaves, votes);
        vm.warp(1_800_000_240);
        vm.chainId(1);
        vm.expectRevert("height");
        bridge.submit(h, leaves, votes);
        bytes memory init = vm.getCode("CheckpointBridge.sol:CheckpointBridge");
        vm.expectRevert();
        factory.create(init);
    }

    function testCannotWithholdOrRewriteAppends() public {
        _through(2);
        (Header memory h, bytes32[] memory leaves, Vote[] memory votes) = _cert(3);
        vm.warp(1_800_000_720);
        vm.expectRevert("count");
        bridge.submit(h, new bytes32[](0), votes);
        leaves[1] ^= bytes32(uint256(1));
        vm.expectRevert("outbox");
        bridge.submit(h, leaves, votes);
        require(bridge.justified() == 2 && bridge.finalized() == 1);
        _submit(3);
    }

    function testParentWaitsForAdjacentJustifiedChild() public {
        _through(3);
        (Message memory m, Proof memory p, bytes memory data) = _claim(7);
        vm.expectRevert("unfinalized");
        action.execute(m, p, data);
        _submit(4);
        action.execute(m, p, data);
        require(bridge.finalized() == 3);
    }
}

contract DeliveryTest is Scenario {
    function testTerminalNonDeliveryExcludesPaymentAndViceVersa() public {
        (Message memory m, Proof memory p, bytes memory data) = _claim(8);
        vm.roll(103);
        vm.expectRevert("still live");
        bridge.expire(m, p);
        vm.roll(104);
        m.nonce = 1;
        vm.expectRevert("membership");
        bridge.expire(m, p);
        m.nonce = 2;
        bridge.expire(m, p);
        vm.expectRevert("replay");
        bridge.expire(m, p);
        vm.expectRevert("wrong message");
        vault[3].deliver(m, p, data);
        // Even a test clock rewind cannot undo the terminal bit.
        vm.roll(103);
        vm.expectRevert("replay");
        vault[3].deliver(m, p, data);
        (m, p, data) = _claim(3);
        vault[3].deliver(m, p, data);
        vm.roll(151);
        vm.expectRevert("replay");
        bridge.expire(m, p);
    }

    function setUp() public override {
        super.setUp();
        _through(4);
    }

    function testBadProofDoesNotSpend() public {
        (Message memory m, Proof memory p, bytes memory data) = _claim(7);
        vm.expectRevert("adapter");
        bridge.consume(m, p);
        p.index = 10;
        vm.expectRevert("index");
        action.execute(m, p, data);
        p.index = 6;
        vm.expectRevert("membership");
        action.execute(m, p, data);
        p.index = 7;
        p.siblings[0] ^= bytes32(uint256(1));
        vm.expectRevert("membership");
        action.execute(m, p, data);
        p.siblings = new bytes32[](0);
        vm.expectRevert("depth");
        action.execute(m, p, data);
        require(!bridge.spent(address(action), 1));
    }

    function testNoCalldataTargetOrAssetRedirection() public {
        (Message memory m, Proof memory p, bytes memory data) = _claim(7);
        data[31] ^= bytes1(uint8(1));
        m.payloadHash = keccak256(data);
        vm.expectRevert("target");
        action.execute(m, p, data);
        data[31] ^= bytes1(uint8(1));
        data[259] ^= bytes1(uint8(1));
        vm.expectRevert("payload");
        action.execute(m, p, data);
        m.payloadHash = keccak256(data);
        vm.expectRevert("membership");
        action.execute(m, p, data);
        (m, p, data) = _claim(0);
        data = abi.encode(address(this), uint256(0), uint256(1000));
        m.payloadHash = keccak256(data);
        vm.expectRevert("membership");
        vault[0].deliver(m, p, data);
        require(vault[0].escrow(0) == 1000);
    }

    function testCodeChangeExpiryAndWrongChainFail() public {
        (Message memory m, Proof memory p, bytes memory data) = _claim(7);
        vm.roll(151);
        vm.expectRevert("expired");
        action.execute(m, p, data);
        vm.roll(150);
        vm.chainId(1);
        vm.expectRevert("unavailable");
        action.execute(m, p, data);
        vm.chainId(31337);
        vm.etch(address(target), hex"6000");
        vm.expectRevert("target");
        action.execute(m, p, data);
        require(!bridge.spent(address(action), 1));
    }

    function testLowGasRevertWrongReplyOversizeAndRetryAtDeadline() public {
        (Message memory m, Proof memory p, bytes memory data) = _claim(7);
        vm.expectRevert("gas");
        action.execute{gas: 145000}(m, p, data);
        for (uint256 i = 1; i <= 3; ++i) {
            target.simulate(i);
            vm.expectRevert();
            action.execute(m, p, data);
            require(!bridge.spent(address(action), 1) && target.setting() == 0 && address(action).balance == 17);
        }
        target.simulate(0);
        vm.roll(150);
        vm.prank(address(0x8888));
        action.execute(m, p, data);
        require(bridge.spent(address(action), 1) && target.setting() == 6529);
    }

    function testRefusedReceiptRevertsSpentFlagAndCustody() public {
        (Message memory m, Proof memory p, bytes memory data) = _claim(0);
        vm.etch(HOLDER, hex"5f5ffd");
        vm.expectRevert("payment failed");
        vault[0].deliver(m, p, data);
        require(!bridge.spent(address(vault[0]), 1) && vault[0].escrow(0) == 1000);
        vm.etch(HOLDER, "");
        vault[0].deliver(m, p, data);
        require(HOLDER.balance == 1000 && bridge.spent(address(vault[0]), 1));
    }

    function testNonceDeadlineAndAdapterBinding() public {
        (Message memory m, Proof memory p, bytes memory data) = _claim(0);
        m.nonce = 2;
        vm.expectRevert("membership");
        vault[0].deliver(m, p, data);
        m.nonce = 1;
        m.deadline = 151;
        vm.expectRevert("membership");
        vault[0].deliver(m, p, data);
        m.deadline = 150;
        m.adapter = address(vault[1]);
        vm.expectRevert("membership");
        vault[1].deliver(m, p, data);
    }
}
