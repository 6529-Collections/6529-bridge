// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Message, Proof} from "../src/BridgeTypes.sol";
import {Header, Vote, CheckpointBridge} from "../src/CheckpointBridge.sol";
import {AssetVault} from "../src/AssetVault.sol";
import {Asset20, Asset721, Asset1155} from "../src/AssetTokens.sol";
import {Outbox} from "../src/Outbox.sol";
import {NativeVotes} from "../src/NativeVotes.sol";

interface ProofVM {
    function deal(address holder, uint256 balance) external;
    function prank(address sender) external;
    function warp(uint256 time) external;
    function roll(uint256 height) external;
    function snapshotState() external returns (uint256);
    function revertToStateAndDelete(uint256 snapshot) external returns (bool);
}

/// Only for conditional proofs. Assume a finalized checkpoint containing one message.
/// The real consumption, expiry, membership and asset paths run below that boundary.
contract FinalizedPremise is CheckpointBridge {
    function assumeOneLeaf(Message calldata m) external {
        require(finalized == 0);
        bytes32[] memory leaves = new bytes32[](1);
        leaves[0] = keccak256(abi.encode(keccak256("6529.bridge.message.v1"), domain, m));
        headers[1] = Header(1, GENESIS, bytes32(uint256(1)), Outbox.fold(leaves), 1);
        justified = 2;
        finalized = 1;
    }

    /// For the separate exhaustive vote-mask check only. Assume all set bits
    /// already passed their signature checks for precisely this header.
    function assumeStaged(Header calldata h, uint256 voters) external {
        verified[digest(h)] = voters;
    }
}

contract ProofRecipient {
    bool private ready;

    function accept() external {
        ready = true;
    }

    receive() external payable {
        require(ready);
    }
}

/// Each check starts from the same local setUp. Successful writes go through
/// low-level calls with explicit assertions so unexpected reverts fail the proof.
contract BridgeSymbolicTest {
    ProofVM private constant vm = ProofVM(address(uint160(uint256(keccak256("hevm cheat code")))));
    address private constant HOLDER = address(0xA11CE);
    bytes32 private constant ACCOUNT = keccak256("symbolic recipient");
    FinalizedPremise private bridge;
    AssetVault private eth;

    function setUp() public {
        bridge = new FinalizedPremise();
        vm.warp(bridge.START() + 480);
        eth = new AssetVault(bridge, AssetVault.Kind.ETH, address(0), 0, false);
    }

    function _commit(AssetVault v, address recipient, uint256 id, uint256 amount, uint64 deadline)
        private
        returns (Message memory m, Proof memory p, bytes memory payload)
    {
        payload = abi.encode(recipient, id, amount);
        m = Message(address(v), 1, deadline, keccak256(payload));
        p = Proof(1, 0, new bytes32[](0));
        (bool ok,) = address(bridge).call(abi.encodeCall(bridge.assumeOneLeaf, (m)));
        assert(ok);
    }

    function _pay(AssetVault v, Message memory m, Proof memory p, bytes memory payload) private returns (bool ok) {
        (ok,) = address(v).call(abi.encodeCall(v.deliver, (m, p, payload)));
    }

    function _deposit(AssetVault v, address from, uint256 id, uint256 amount) private returns (bool ok) {
        uint256 value = address(v) == address(eth) ? amount : 0;
        vm.prank(from);
        (ok,) = address(v).call{value: value}(abi.encodeCall(v.deposit, (ACCOUNT, id, amount)));
    }

    function check_ethConservation(uint96 depositSeed, uint96 requested) external {
        uint256 locked = uint256(depositSeed) + 1;
        vm.deal(HOLDER, locked);
        assert(_deposit(eth, HOLDER, 0, locked));
        assert(address(eth).balance == locked && eth.escrow(0) == locked);
        (Message memory m, Proof memory p, bytes memory data) = _commit(eth, HOLDER, 0, requested, 1);
        bool valid = requested != 0 && requested <= locked;
        assert(_pay(eth, m, p, data) == valid);
        assert(bridge.spent(address(eth), 1) == valid);
        assert(!_pay(eth, m, p, data));
        uint256 released = valid ? requested : 0;
        assert(HOLDER.balance == released);
        assert(eth.escrow(0) == locked - released);
        assert(address(eth).balance == locked - released);
        assert(eth.lastNonce() == 1);
    }

    function check_erc20LockRelease(uint128 seed, uint128 requested) external {
        Asset20 token = new Asset20();
        AssetVault v = new AssetVault(bridge, AssetVault.Kind.ERC20, address(token), address(token).codehash, false);
        uint256 locked = uint256(seed) + 1;
        (bool minted,) = address(token).call(abi.encodeCall(token.mint, (HOLDER, 0, locked)));
        assert(minted);
        vm.prank(HOLDER);
        assert(token.approve(address(v), locked));
        assert(_deposit(v, HOLDER, 0, locked));
        assert(token.allowance(HOLDER, address(v)) == 0);
        (Message memory m, Proof memory p, bytes memory data) = _commit(v, HOLDER, 0, requested, 1);
        bool valid = requested != 0 && requested <= locked;
        assert(_pay(v, m, p, data) == valid);
        assert(!_pay(v, m, p, data));
        uint256 paid = valid ? requested : 0;
        assert(token.totalSupply() == locked && token.balanceOf(HOLDER) == paid);
        assert(token.balanceOf(address(v)) == locked - paid && v.escrow(0) == locked - paid);
        assert(bridge.spent(address(v), 1) == valid);
    }

    function check_native20MintBurn(uint256 amount, uint256 burn) external {
        AssetVault v = new AssetVault(bridge, AssetVault.Kind.ERC20, address(0), 0, true);
        Asset20 token = Asset20(v.token());
        (Message memory m, Proof memory p, bytes memory data) = _commit(v, HOLDER, 0, amount, 1);
        assert(_pay(v, m, p, data) == (amount != 0));
        assert(bridge.spent(address(v), 1) == (amount != 0));
        assert(token.balanceOf(HOLDER) == amount && token.totalSupply() == amount && v.issued(0) == amount);
        bool valid = burn > 0 && burn <= amount;
        assert(_deposit(v, HOLDER, 0, burn) == valid);
        uint256 remaining = valid ? amount - burn : amount;
        assert(!_pay(v, m, p, data));
        assert(token.totalSupply() == remaining && token.balanceOf(HOLDER) == remaining);
        assert(v.issued(0) == remaining && v.lastNonce() == (valid ? 1 : 0));
    }

    function check_failedReceiverRestoresClaim(uint96 seed) external {
        uint256 locked = uint256(seed) + 1;
        vm.deal(HOLDER, locked);
        assert(_deposit(eth, HOLDER, 0, locked));
        ProofRecipient recipient = new ProofRecipient();
        (Message memory m, Proof memory p, bytes memory data) = _commit(eth, address(recipient), 0, locked, 1);
        assert(!_pay(eth, m, p, data));
        assert(!bridge.spent(address(eth), 1));
        assert(address(recipient).balance == 0);
        assert(eth.escrow(0) == locked && address(eth).balance == locked);
        recipient.accept();
        assert(_pay(eth, m, p, data));
        assert(bridge.spent(address(eth), 1) && address(recipient).balance == locked);
        assert(address(eth).balance == 0 && eth.escrow(0) == 0);
    }

    function check_exclusiveTerminalPath(uint64 height, uint64 deadline) external {
        vm.deal(HOLDER, 4);
        assert(_deposit(eth, HOLDER, 0, 4));
        (Message memory m, Proof memory p, bytes memory data) = _commit(eth, HOLDER, 0, 2, deadline);
        vm.roll(height);
        (bool expired,) = address(bridge).call(abi.encodeCall(bridge.expire, (m, p)));
        assert(expired == (height > deadline));
        assert(_pay(eth, m, p, data) == !expired);
        assert(bridge.spent(address(eth), 1));
        // Exercise the opposite terminal transition even if the environment rewinds.
        vm.roll(uint256(deadline) + 1);
        (bool twice,) = address(bridge).call(abi.encodeCall(bridge.expire, (m, p)));
        assert(!twice);
        vm.roll(deadline);
        assert(!_pay(eth, m, p, data));
        assert(eth.escrow(0) == (expired ? 4 : 2));
        assert(HOLDER.balance == (expired ? 0 : 2));
    }

    // Keep the original 192-byte preimage symbolic too. Halmos 0.3.3 omits
    // concrete preimages longer than 128 bytes from its hash axioms.
    function check_cannotSubstituteNonceOrPosition(uint64 nonce, uint64 height, uint32 index, uint32 extra) external {
        vm.deal(HOLDER, 2);
        assert(_deposit(eth, HOLDER, 0, 2));
        (Message memory m, Proof memory p, bytes memory data) = _commit(eth, HOLDER, 0, 1, uint64(extra) + 1);
        m.nonce = nonce;
        p.height = height;
        p.index = index;
        bool exact = nonce == 1 && height == 1 && index == 0;
        assert(_pay(eth, m, p, data) == exact);
        assert(bridge.spent(address(eth), nonce) == exact);
        assert(bridge.spent(address(eth), 1) == exact);
        assert(eth.escrow(0) == (exact ? 1 : 2));
    }

    function check_rehashCannotChangeAmount(uint96 seed, uint256 amount) external {
        uint256 original = uint256(seed) + 1;
        vm.deal(HOLDER, original + 1);
        assert(_deposit(eth, HOLDER, 0, original + 1));
        (Message memory m, Proof memory p,) = _commit(eth, HOLDER, 0, original, 1);
        bytes memory data = abi.encode(HOLDER, uint256(0), amount);
        m.payloadHash = keccak256(data);
        assert(_pay(eth, m, p, data) == (amount == original));
        assert(bridge.spent(address(eth), 1) == (amount == original));
        assert(HOLDER.balance == (amount == original ? original : 0));
    }

    function check_721CustodyFollowsOwner(uint256 id) external {
        AssetVault v = new AssetVault(bridge, AssetVault.Kind.ERC721, address(0), 0, true);
        Asset721 token = Asset721(v.token());
        (Message memory m, Proof memory p, bytes memory data) = _commit(v, HOLDER, id, 1, 1);
        assert(_pay(v, m, p, data));
        assert(token.ownerOf(id) == HOLDER && v.issued(id) == 1);
        address next = address(0xB0B);
        vm.prank(HOLDER);
        (bool ok,) = address(token).call(abi.encodeCall(token.transferFrom, (HOLDER, next, id)));
        assert(ok);
        assert(!_deposit(v, HOLDER, id, 1));
        assert(token.ownerOf(id) == next && v.issued(id) == 1);
        assert(_deposit(v, next, id, 1));
        assert(!_pay(v, m, p, data));
        assert(v.issued(id) == 0 && v.lastNonce() == 1);
        assert(token.balanceOf(HOLDER) == 0 && token.balanceOf(next) == 0);
    }

    function check_1155SupplyById(uint256 id, uint128 seed, uint128 burn) external {
        AssetVault v = new AssetVault(bridge, AssetVault.Kind.ERC1155, address(0), 0, true);
        Asset1155 token = Asset1155(v.token());
        uint256 amount = uint256(seed) + 1;
        (Message memory m, Proof memory p, bytes memory data) = _commit(v, HOLDER, id, amount, 1);
        assert(_pay(v, m, p, data));
        assert(!_deposit(v, HOLDER, id ^ 1, 1));
        bool valid = burn > 0 && burn <= amount;
        assert(_deposit(v, HOLDER, id, burn) == valid);
        uint256 remaining = valid ? amount - burn : amount;
        assert(token.balanceOf(HOLDER, id) == remaining && token.totalSupply(id) == remaining);
        assert(v.issued(id) == remaining && v.issued(id ^ 1) == 0);
        assert(v.lastNonce() == (valid ? 1 : 0));
    }

    function check_admissionWindow(uint64 timestamp) external {
        vm.warp(timestamp);
        vm.deal(HOLDER, 1);
        bool open = timestamp >= bridge.START() && timestamp < bridge.START() + 3 * bridge.PERIOD();
        assert(_deposit(eth, HOLDER, 0, 1) == open);
        assert(eth.lastNonce() == (open ? 1 : 0));
        assert(eth.escrow(0) == (open ? 1 : 0));
        assert(HOLDER.balance == (open ? 0 : 1));
    }

    function readTally(bytes calldata rows) external pure returns (NativeVotes.Tally memory) {
        return NativeVotes.tally(rows, 1, bytes32(0));
    }

    function openLast(bytes32 leaf, bytes32[] calldata path) external pure returns (bytes32) {
        return Outbox.open(leaf, 2, 3, path);
    }

    function check_oddOutbox(bytes32 left, bytes32 middle, bytes32 last, bytes32 candidate) external view {
        bytes32[] memory entries = new bytes32[](3);
        entries[0] = left;
        entries[1] = middle;
        entries[2] = last;
        bytes32 root = Outbox.fold(entries);
        bytes32[] memory path = new bytes32[](1);
        path[0] = Outbox.node(left, middle);
        (bool ok, bytes memory result) = address(this).staticcall(abi.encodeCall(this.openLast, (last, path)));
        assert(ok && abi.decode(result, (bytes32)) == root);
        path[0] = candidate;
        (ok, result) = address(this).staticcall(abi.encodeCall(this.openLast, (last, path)));
        assert(ok && (abi.decode(result, (bytes32)) == root) == (candidate == Outbox.node(left, middle)));
        (ok,) = address(this).staticcall(abi.encodeCall(this.openLast, (last, new bytes32[](2))));
        assert(!ok);
    }

    /// Only the first seat has a bound key. The unbound second seat must still
    /// count against the threshold, even at the uint64 sum boundary.
    function check_nativeWeightedThreshold(uint64 signed, uint64 absent) external view {
        bytes memory first = abi.encodePacked(uint256(1), uint256(10), signed, hex"000001", uint256(101));
        bytes memory second = abi.encodePacked(uint256(2), uint256(20), absent, hex"000000", uint256(0));
        (bool ok, bytes memory ret) =
            address(this).staticcall(abi.encodeCall(this.readTally, (bytes.concat(first, second))));
        uint256 sum = uint256(signed) + absent;
        bool valid = absent != 0 && sum <= type(uint64).max && uint256(signed) > 2 * uint256(absent);
        assert(ok == valid);
        if (ok) {
            NativeVotes.Tally memory t = abi.decode(ret, (NativeVotes.Tally));
            assert(t.total == sum && t.signed == signed);
            assert(t.proposer == bytes32(uint256(1)) && t.key == bytes32(uint256(101)));
        }
    }

    function testConcreteHashComparisons() external {
        uint256 snapshot = vm.snapshotState();
        this.check_cannotSubstituteNonceOrPosition(1, 1, 0, 0);
        assert(vm.revertToStateAndDelete(snapshot));
        snapshot = vm.snapshotState();
        this.check_cannotSubstituteNonceOrPosition(1048576, 1, 0, 0);
        assert(vm.revertToStateAndDelete(snapshot));
        snapshot = vm.snapshotState();
        this.check_rehashCannotChangeAmount(2, 2);
        assert(vm.revertToStateAndDelete(snapshot));
        this.check_rehashCannotChangeAmount(2, 3);
    }

    /// Forge enumerates the full toy roster here. Halmos only runs check_ methods.
    function testEveryStagedRosterBitmap() external {
        Header memory h = Header(1, bridge.GENESIS(), bytes32(uint256(1)), 0, 0);
        assert(bridge.total() == 18);
        for (uint256 mask; mask < 128; ++mask) {
            uint256 snapshot = vm.snapshotState();
            bridge.assumeStaged(h, mask);
            (bool ok,) = address(bridge).call(abi.encodeCall(bridge.submit, (h, new bytes32[](0), new Vote[](0))));
            uint256 expected;
            for (uint256 k; k < 7; ++k) {
                if ((mask >> k) & 1 == 1) expected += k < 5 ? 3 : 7 - k;
            }
            assert(ok == (expected >= 13));
            assert(bridge.justified() == (ok ? 1 : 0) && bridge.finalized() == 0);
            assert(bridge.verified(bridge.digest(h)) == (ok ? 0 : mask));
            assert(vm.revertToStateAndDelete(snapshot));
        }
    }
}
