// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Message, Proof, IBridge} from "../src/BridgeTypes.sol";
import {AssetVault} from "../src/AssetVault.sol";
import {AssetToken, Asset20, Asset721, Asset1155} from "../src/AssetTokens.sol";

interface AssetVM {
    function deal(address who, uint256 amount) external;
    function etch(address who, bytes calldata code) external;
    function expectRevert() external;
    function expectEmit(bool, bool, bool, bool, address) external;
    function prank(address who) external;
    function chainId(uint256 id) external;
    function roll(uint256 height) external;
}

/// Unit-test double for isolating vault accounting. No finality or cryptography here.
contract AssetTestBridge is IBridge {
    function depositsOpen() external pure returns (bool) {
        return true;
    }
    bytes32 public constant domain = keccak256("local escrow accounting test");
    mapping(address => mapping(uint64 => bytes32)) private expected;
    mapping(address => mapping(uint64 => bool)) public spent;

    function program(Message calldata m) external {
        expected[m.adapter][m.nonce] = keccak256(abi.encode(m));
    }

    function consume(Message calldata m, Proof calldata p) external {
        require(msg.sender == m.adapter && !spent[m.adapter][m.nonce]);
        require(expected[m.adapter][m.nonce] == keccak256(abi.encode(m)));
        require(p.height == 1 && p.index == 0 && p.siblings.length == 0);
        spent[m.adapter][m.nonce] = true;
    }
}

contract AssetRetryRecipient {
    bool public ready;
    bool public reentryFailed;

    function allow() external {
        ready = true;
    }

    receive() external payable {
        require(ready);
        // Even a successful receiver cannot re-enter the bridge through its own ETH receipt.
        (bool ok,) =
            msg.sender.call{value: msg.value}(abi.encodeCall(AssetVault.deposit, (bytes32(uint256(1)), 0, msg.value)));
        reentryFailed = !ok;
    }

    function onERC721Received(address, address, uint256, bytes calldata) external view returns (bytes4) {
        require(ready);
        return this.onERC721Received.selector;
    }

    function onERC1155Received(address, address, uint256, uint256, bytes calldata) external view returns (bytes4) {
        require(ready);
        return this.onERC1155Received.selector;
    }
}

contract AssetTestFeeToken is Asset20 {
    uint256 public fault;

    function breakTransfer(uint256 mode) external {
        fault = mode;
    }

    function transferFrom(address from, address to, uint256 value) external override returns (bool) {
        allowance[from][msg.sender] -= value;
        return _faultyMove(from, to, value);
    }

    function transfer(address to, uint256 value) external override returns (bool) {
        return _faultyMove(msg.sender, to, value);
    }

    function _faultyMove(address from, address to, uint256 value) private returns (bool) {
        if (fault == 1) return false;
        _move(from, to, value);
        if (fault == 2) _move(to, address(0xfee), 1);
        if (fault == 3) _move(from, address(0xfee), 1);
        return true;
    }
}

contract AssetForwardingRecipient {
    function onERC721Received(address, address, uint256 id, bytes calldata) external returns (bytes4) {
        Asset721(msg.sender).transferFrom(address(this), address(0xB0B), id);
        return this.onERC721Received.selector;
    }
}

/// A dummy multi-token can deliberately omit, mutate or repeat its receipt.
contract AssetFaultyReceipt {
    mapping(address => mapping(uint256 => uint256)) public balanceOf;
    uint256 private mode;

    constructor(address holder) {
        balanceOf[holder][23] = 4;
    }

    function fault(uint256 value) external {
        mode = value;
    }

    function safeTransferFrom(address from, address to, uint256 id, uint256 amount, bytes calldata) external {
        balanceOf[from][id] -= amount;
        balanceOf[to][id] += amount;
        if (mode == 1) return;
        AssetVault(to)
            .onERC1155Received(
                mode == 2 ? from : msg.sender,
                mode == 3 ? msg.sender : from,
                mode == 4 ? id + 1 : id,
                mode == 5 ? amount + 1 : amount,
                mode == 6 ? bytes("unexpected") : bytes("")
            );
        if (mode == 7) AssetVault(to).onERC1155Received(msg.sender, from, id, amount, "");
    }
}

abstract contract AssetCase {
    AssetVM internal constant vm = AssetVM(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant DEST = keccak256("native fixture recipient");
    address internal constant A = address(0xA11CE);
    address internal constant B = address(0xB0B);
    address internal constant RELAY = address(0xCA11);
    AssetTestBridge internal bridge;
    event Locked(
        bytes32 indexed domain, uint64 indexed nonce, bytes32 indexed recipient, uint256 tokenId, uint256 amount
    );

    function setUp() public {
        bridge = new AssetTestBridge();
    }

    function _eth() internal returns (AssetVault) {
        return new AssetVault(bridge, AssetVault.Kind.ETH, address(0), 0, false);
    }

    function _existing(AssetVault.Kind kind, address token) internal returns (AssetVault) {
        return new AssetVault(bridge, kind, token, token.codehash, false);
    }

    function _native(AssetVault.Kind kind) internal returns (AssetVault) {
        return new AssetVault(bridge, kind, address(0), 0, true);
    }

    function _auth(AssetVault vault, uint64 nonce, address to, uint256 id, uint256 amount)
        internal
        returns (Message memory m, Proof memory p, bytes memory data)
    {
        data = abi.encode(to, id, amount);
        m = Message(address(vault), nonce, uint64(block.number + 20), keccak256(data));
        bridge.program(m);
        p = Proof(1, 0, new bytes32[](0));
    }

    function _deliver(AssetVault vault, uint64 nonce, address to, uint256 id, uint256 amount) internal {
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, nonce, to, id, amount);
        vm.prank(RELAY);
        vault.deliver(m, p, data);
        require(bridge.spent(address(vault), nonce));
        vm.expectRevert();
        vault.deliver(m, p, data);
    }

    function _deposit(AssetVault vault, address sender, uint256 id, uint256 amount, uint64 nonce) internal {
        bytes32 d = bridge.domain();
        uint256 value = vault.kind() == AssetVault.Kind.ETH ? amount : 0;
        vm.expectEmit(true, true, true, true, address(vault));
        emit Locked(d, nonce, DEST, id, amount);
        vm.prank(sender);
        require(vault.deposit{value: value}(DEST, id, amount) == nonce);
        require(vault.lastNonce() == nonce);
    }
}

contract AssetEscrowTest is AssetCase {
    function testWrongMissingAndDuplicateCallbacks() external {
        AssetFaultyReceipt token = new AssetFaultyReceipt(A);
        AssetVault vault = _existing(AssetVault.Kind.ERC1155, address(token));
        for (uint256 i = 1; i <= 7; ++i) {
            token.fault(i);
            vm.expectRevert();
            vm.prank(A);
            vault.deposit(DEST, 23, 4);
            require(vault.escrow(23) == 0 && vault.lastNonce() == 0 && token.balanceOf(A, 23) == 4);
        }
        token.fault(0);
        _deposit(vault, A, 23, 4, 1);
        require(vault.escrow(23) == 4 && token.balanceOf(address(vault), 23) == 4);
    }

    function testRejectForwardingInsideReceipt() external {
        Asset721 nft = new Asset721();
        AssetVault vault = _existing(AssetVault.Kind.ERC721, address(nft));
        nft.mint(A, 0, 1);
        vm.prank(A);
        nft.approve(address(vault), 0);
        _deposit(vault, A, 0, 1, 1);
        address redirect = address(new AssetForwardingRecipient());
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, redirect, 0, 1);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(nft.ownerOf(0) == address(vault) && !bridge.spent(address(vault), 1) && vault.escrow(0) == 1);
        AssetVault wrapped = _native(AssetVault.Kind.ERC721);
        (m, p, data) = _auth(wrapped, 1, redirect, 0, 1);
        vm.expectRevert();
        wrapped.deliver(m, p, data);
        require(!bridge.spent(address(wrapped), 1) && wrapped.issued(0) == 0);
        Asset721 representation = Asset721(wrapped.token());
        vm.expectRevert();
        representation.ownerOf(0);
    }

    function testFuzzCustodyAfterMixedTransfers(bytes32 commands) external {
        Asset20 coin = new Asset20();
        AssetVault vault = _existing(AssetVault.Kind.ERC20, address(coin));
        coin.mint(A, 0, 500);
        vm.prank(A);
        coin.approve(address(vault), type(uint256).max);
        uint64 nonce;
        uint256 held;
        for (uint64 i; i < 32; ++i) {
            uint8 step = uint8(commands[i]);
            uint256 amount = 1 + (step % 15);
            if (step < 128 || held < amount) {
                _deposit(vault, A, 0, amount, ++nonce);
                held += amount;
            } else {
                _deliver(vault, i + 1, B, 0, amount);
                held -= amount;
            }
            require(held == vault.escrow(0) && held == coin.balanceOf(address(vault)));
            require(coin.balanceOf(A) + coin.balanceOf(B) + held == 500);
        }
    }

    function testFuzzFungibleLockAndRelease(uint128 x, uint128 y) external {
        uint256 principal = uint256(x) + 1;
        uint256 remainder = uint256(y) + 1;
        Asset20 coin = new Asset20();
        AssetVault vault = _existing(AssetVault.Kind.ERC20, address(coin));
        coin.mint(A, 0, principal + remainder);
        vm.prank(A);
        coin.approve(address(vault), principal);
        _deposit(vault, A, 0, principal, 1);
        require(coin.balanceOf(A) == remainder && coin.allowance(A, address(vault)) == 0);
        require(coin.balanceOf(address(vault)) == principal && vault.escrow(0) == principal);
        _deliver(vault, 1, B, 0, principal);
        require(coin.balanceOf(B) == principal && coin.balanceOf(address(vault)) == 0);
        require(vault.escrow(0) == 0 && coin.totalSupply() == principal + remainder);
    }

    function testFungibleFalseReturnAndFeeOnEitherSideRollBack() external {
        AssetTestFeeToken coin = new AssetTestFeeToken();
        AssetVault vault = _existing(AssetVault.Kind.ERC20, address(coin));
        coin.mint(A, 0, 50);
        vm.prank(A);
        coin.approve(address(vault), 20);
        for (uint256 i = 1; i <= 3; i++) {
            coin.breakTransfer(i);
            vm.expectRevert();
            vm.prank(A);
            vault.deposit(DEST, 0, 20);
            require(coin.balanceOf(A) == 50 && coin.balanceOf(address(vault)) == 0);
            require(vault.lastNonce() == 0 && vault.escrow(0) == 0 && coin.allowance(A, address(vault)) == 20);
        }
        coin.breakTransfer(0);
        _deposit(vault, A, 0, 20, 1);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, B, 0, 10);
        for (uint256 i = 1; i <= 3; i++) {
            coin.breakTransfer(i);
            vm.expectRevert();
            vault.deliver(m, p, data);
            require(coin.balanceOf(B) == 0 && coin.balanceOf(address(vault)) == 20 && vault.escrow(0) == 20);
            require(!bridge.spent(address(vault), 1));
        }
        coin.breakTransfer(0);
        vault.deliver(m, p, data);
        require(coin.balanceOf(B) == 10 && vault.escrow(0) == 10);
    }

    function testCodeReplacementRejectsReleaseAndDeposit() external {
        Asset20 coin = new Asset20();
        AssetVault vault = _existing(AssetVault.Kind.ERC20, address(coin));
        coin.mint(A, 0, 8);
        vm.prank(A);
        coin.approve(address(vault), 8);
        _deposit(vault, A, 0, 4, 1);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, B, 0, 4);
        vm.etch(address(coin), hex"00");
        vm.expectRevert();
        vault.deliver(m, p, data);
        vm.expectRevert();
        vm.prank(A);
        vault.deposit(DEST, 0, 4);
        require(!bridge.spent(address(vault), 1) && vault.escrow(0) == 4 && vault.lastNonce() == 1);
    }

    function testFuzzNFTCustodyAndFailedDeliveryRetry(uint256 id) external {
        Asset721 nft = new Asset721();
        AssetRetryRecipient recipient = new AssetRetryRecipient();
        AssetVault vault = _existing(AssetVault.Kind.ERC721, address(nft));
        nft.mint(A, id, 1);
        vm.prank(A);
        nft.approve(address(vault), id);
        vm.expectRevert();
        vm.prank(A);
        vault.deposit(DEST, id, 2);
        vm.expectRevert();
        vm.prank(B);
        vault.deposit(DEST, id, 1);
        _deposit(vault, A, id, 1, 1);
        require(vault.escrow(id) == 1 && nft.ownerOf(id) == address(vault) && nft.getApproved(id) == address(0));
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, address(recipient), id, 1);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(!bridge.spent(address(vault), 1) && nft.ownerOf(id) == address(vault) && vault.escrow(id) == 1);
        recipient.allow();
        vault.deliver(m, p, data);
        require(vault.escrow(id) == 0 && nft.ownerOf(id) == address(recipient));
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(bridge.spent(address(vault), 1));
    }

    function testFuzz1155BalancesArePerId(uint256 id, uint128 units) external {
        Asset1155 editions = new Asset1155();
        AssetVault vault = _existing(AssetVault.Kind.ERC1155, address(editions));
        uint256 count = uint256(units) + 2;
        editions.mint(A, id, count);
        vm.prank(A);
        editions.setApprovalForAll(address(vault), true);
        _deposit(vault, A, id, count, 1);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, B, id ^ 1, 1);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(!bridge.spent(address(vault), 1));
        _deliver(vault, 2, B, id, count - 1);
        require(vault.escrow(id) == 1 && editions.balanceOf(address(vault), id) == 1);
        require(editions.balanceOf(B, id) == count - 1 && editions.balanceOf(B, id ^ 1) == 0);
        _deliver(vault, 3, B, id, 1);
        require(vault.escrow(id) == 0 && editions.balanceOf(B, id) == count);
    }

    function testRejectUnsolicitedCallbacksAndUnsafeDonations() external {
        Asset721 nft = new Asset721();
        Asset1155 editions = new Asset1155();
        AssetVault v721 = _existing(AssetVault.Kind.ERC721, address(nft));
        AssetVault v1155 = _existing(AssetVault.Kind.ERC1155, address(editions));
        nft.mint(A, 0, 1);
        editions.mint(A, 0, 1);
        vm.expectRevert();
        vm.prank(A);
        nft.safeTransferFrom(A, address(v721), 0);
        vm.expectRevert();
        vm.prank(A);
        editions.safeTransferFrom(A, address(v1155), 0, 1, "");
        vm.expectRevert();
        vm.prank(address(editions));
        v1155.onERC1155Received(address(v1155), A, 0, 1, "");
        uint256[] memory ids = new uint256[](1);
        uint256[] memory amounts = new uint256[](1);
        amounts[0] = 1;
        vm.expectRevert();
        vm.prank(A);
        editions.safeBatchTransferFrom(A, address(v1155), ids, amounts, "");
        require(nft.ownerOf(0) == A && editions.balanceOf(A, 0) == 1);
        // An unsafe transfer bypasses all callbacks. It remains uncredited and cannot be released.
        vm.prank(A);
        nft.transferFrom(A, address(v721), 0);
        (Message memory m, Proof memory p, bytes memory data) = _auth(v721, 1, B, 0, 1);
        vm.expectRevert();
        v721.deliver(m, p, data);
        require(v721.escrow(0) == 0 && nft.ownerOf(0) == address(v721) && !bridge.spent(address(v721), 1));
        require(v721.lastNonce() == 0 && v1155.lastNonce() == 0);
    }
}

contract AssetRepresentationTest is AssetCase {
    function testReplayAfterBurnDoesNotRemint() external {
        AssetVault vault = _native(AssetVault.Kind.ERC721);
        Asset721 token = Asset721(vault.token());
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, A, 0, 1);
        vault.deliver(m, p, data);
        _deposit(vault, A, 0, 1, 1);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(vault.issued(0) == 0 && token.balanceOf(A) == 0 && bridge.spent(address(vault), 1));
    }

    function testMalformedRecipientsAndQuantitiesDoNotConsume() external {
        AssetVault vault = _native(AssetVault.Kind.ERC20);
        address[3] memory invalid = [address(0), address(vault), vault.token()];
        for (uint64 i; i < invalid.length; ++i) {
            (Message memory m, Proof memory p, bytes memory data) = _auth(vault, i + 1, invalid[i], 0, 1);
            vm.expectRevert();
            vault.deliver(m, p, data);
            require(!bridge.spent(address(vault), i + 1));
        }
        (Message memory bad, Proof memory proof, bytes memory payload) = _auth(vault, 4, B, 0, 0);
        vm.expectRevert();
        vault.deliver(bad, proof, payload);
        (bad, proof, payload) = _auth(vault, 5, B, 1, 1);
        vm.expectRevert();
        vault.deliver(bad, proof, payload);
        require(!bridge.spent(address(vault), 4) && !bridge.spent(address(vault), 5) && vault.issued(0) == 0);
    }

    function testFuzzWrappedFungibleTransfersAndBurns(uint128 x, uint128 y) external {
        uint256 first = uint256(x) + 1;
        uint256 second = uint256(y) + 1;
        AssetVault vault = _native(AssetVault.Kind.ERC20);
        Asset20 token = Asset20(vault.token());
        require(token.vault() == address(vault) && address(token).codehash == vault.codeHash());
        _deliver(vault, 1, A, 0, first + second);
        require(token.totalSupply() == first + second && vault.issued(0) == first + second);
        vm.prank(A);
        token.approve(B, first);
        vm.prank(B);
        token.transferFrom(A, B, first);
        _deposit(vault, B, 0, first, 1);
        require(token.totalSupply() == second && token.balanceOf(B) == 0 && vault.issued(0) == second);
        _deposit(vault, A, 0, second, 2);
        require(token.totalSupply() == 0 && vault.issued(0) == 0 && vault.escrow(0) == 0);
    }

    function testFuzzWrappedNFTNoDuplicatesBurnThenRemint(uint256 id) external {
        AssetVault vault = _native(AssetVault.Kind.ERC721);
        Asset721 nft = Asset721(vault.token());
        _deliver(vault, 1, A, id, 1);
        require(nft.ownerOf(id) == A && vault.issued(id) == 1);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 2, B, id, 1);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(!bridge.spent(address(vault), 2) && nft.ownerOf(id) == A && vault.issued(id) == 1);
        vm.prank(A);
        nft.approve(B, id);
        vm.prank(B);
        nft.safeTransferFrom(A, B, id);
        require(nft.getApproved(id) == address(0));
        _deposit(vault, B, id, 1, 1);
        require(nft.balanceOf(B) == 0 && vault.issued(id) == 0);
        vm.expectRevert();
        nft.ownerOf(id);
        _deliver(vault, 3, B, id, 1);
        require(nft.ownerOf(id) == B && vault.issued(id) == 1);
    }

    function testFuzzWrapped1155MintMoveAndBurn(uint256 id, uint128 x) external {
        AssetVault vault = _native(AssetVault.Kind.ERC1155);
        Asset1155 token = Asset1155(vault.token());
        uint256 amount = uint256(x) + 1;
        _deliver(vault, 1, A, id, amount);
        _deliver(vault, 2, A, id ^ 1, 5);
        uint256[] memory ids = new uint256[](2);
        uint256[] memory quantities = new uint256[](2);
        ids[0] = id;
        ids[1] = id ^ 1;
        quantities[0] = amount;
        quantities[1] = 3;
        vm.prank(A);
        token.safeBatchTransferFrom(A, B, ids, quantities, "");
        require(token.balanceOf(B, id) == amount && token.balanceOf(A, id ^ 1) == 2);
        _deposit(vault, B, id, amount, 1);
        require(token.totalSupply(id) == 0 && vault.issued(id) == 0 && vault.issued(id ^ 1) == 5);
        _deposit(vault, B, id ^ 1, 3, 2);
        require(token.totalSupply(id ^ 1) == 2 && vault.issued(id ^ 1) == 2);
    }

    function testCannotMintBurnOrDebitAnotherHolder() external {
        for (uint8 i = 1; i <= 3; ++i) {
            AssetVault vault = _native(AssetVault.Kind(i));
            AssetToken token = AssetToken(vault.token());
            vm.expectRevert();
            token.mint(A, 0, 1);
            _deliver(vault, 1, A, 0, 1);
            vm.expectRevert();
            vm.prank(A);
            token.burn(A, 0, 1);
            vm.expectRevert();
            vm.prank(B);
            vault.deposit(DEST, 0, 1);
            require(vault.issued(0) == 1 && vault.lastNonce() == 0);
            _deposit(vault, A, 0, 1, 1);
            require(vault.issued(0) == 0);
        }
    }

    function testReceiverFailureRevertsMintAndAllowsRetry() external {
        AssetRetryRecipient recipient = new AssetRetryRecipient();
        AssetVault vault = _native(AssetVault.Kind.ERC1155);
        Asset1155 token = Asset1155(vault.token());
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, address(recipient), 7, 9);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(token.totalSupply(7) == 0 && vault.issued(7) == 0 && !bridge.spent(address(vault), 1));
        recipient.allow();
        vault.deliver(m, p, data);
        require(token.balanceOf(address(recipient), 7) == 9 && vault.issued(7) == 9 && bridge.spent(address(vault), 1));
    }
}

contract AssetETHTest is AssetCase {
    function testFuzzEthPartialRelease(uint96 x, uint96 y) external {
        uint256 first = uint256(x) + 1;
        uint256 second = uint256(y) + 1;
        AssetVault vault = _eth();
        vm.deal(A, first + second);
        _deposit(vault, A, 0, first, 1);
        _deposit(vault, A, 0, second, 2);
        _deliver(vault, 2, B, 0, second);
        require(vault.escrow(0) == first && address(vault).balance == first && B.balance == second);
        _deliver(vault, 1, B, 0, first);
        require(vault.escrow(0) == 0 && address(vault).balance == 0 && B.balance == first + second);
    }

    function testEthFailureRollsBackThenRetryBlocksReentry() external {
        AssetRetryRecipient receiver = new AssetRetryRecipient();
        AssetVault vault = _eth();
        vm.deal(A, 8);
        _deposit(vault, A, 0, 8, 1);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, address(receiver), 0, 8);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(!bridge.spent(address(vault), 1) && vault.escrow(0) == 8);
        receiver.allow();
        vm.roll(m.deadline);
        vm.prank(RELAY);
        vault.deliver(m, p, data);
        require(receiver.reentryFailed() && address(receiver).balance == 8 && vault.lastNonce() == 1);
        require(vault.escrow(0) == 0 && address(vault).balance == 0 && bridge.spent(address(vault), 1));
    }

    function testBindingProofAndDeadline() external {
        AssetVault vault = _eth();
        AssetVault other = _eth();
        vm.deal(A, 10);
        _deposit(vault, A, 0, 5, 1);
        _deposit(other, A, 0, 5, 1);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, B, 0, 5);
        vm.expectRevert();
        other.deliver(m, p, data);
        vm.expectRevert();
        vault.deliver(m, p, abi.encode(RELAY, uint256(0), uint256(5)));
        m.nonce = 2;
        vm.expectRevert();
        vault.deliver(m, p, data);
        m.nonce = 1;
        p.height = 2;
        vm.expectRevert();
        vault.deliver(m, p, data);
        p.height = 1;
        vm.roll(m.deadline + 1);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(!bridge.spent(address(vault), 1) && vault.escrow(0) == 5 && other.escrow(0) == 5);
    }

    function testNoDonationOrOverdrawCanBecomeEscrow() external {
        AssetVault vault = _eth();
        vm.deal(A, 5);
        _deposit(vault, A, 0, 5, 1);
        vm.deal(address(vault), 50);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, B, 0, 6);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(!bridge.spent(address(vault), 1) && vault.escrow(0) == 5 && address(vault).balance == 50);
    }

    function testMalformedValuesAndNoncanonicalPayload() external {
        AssetVault vault = _eth();
        vm.deal(address(this), 100);
        vm.expectRevert();
        vault.deposit{value: 1}(bytes32(0), 0, 1);
        vm.expectRevert();
        vault.deposit{value: 1}(DEST, 1, 1);
        vm.expectRevert();
        vault.deposit{value: 1}(DEST, 0, 2);
        vm.expectRevert();
        vault.deposit(DEST, 0, 0);
        require(vault.lastNonce() == 0 && address(vault).balance == 0);
        vault.deposit{value: 1}(DEST, 0, 1);
        (Message memory m, Proof memory p, bytes memory data) = _auth(vault, 1, B, 0, 1);
        data = bytes.concat(data, hex"00");
        m.payloadHash = keccak256(data);
        bridge.program(m);
        vm.expectRevert();
        vault.deliver(m, p, data);
        require(!bridge.spent(address(vault), 1));
    }

    function testRoutePinningAndChainGuard() external {
        vm.expectRevert();
        new AssetVault(bridge, AssetVault.Kind.ETH, address(0), 0, true);
        vm.expectRevert();
        new AssetVault(bridge, AssetVault.Kind.ERC20, A, A.codehash, false);
        vm.expectRevert();
        new AssetVault(bridge, AssetVault.Kind.ERC20, address(this), bytes32(0), false);
        AssetVault vault = _eth();
        vm.deal(address(this), 10);
        vm.chainId(1);
        vm.expectRevert();
        new AssetVault(bridge, AssetVault.Kind.ETH, address(0), 0, false);
        vm.expectRevert();
        vault.deposit{value: 1}(DEST, 0, 1);
        vm.chainId(31337);
        vm.etch(address(bridge), hex"00");
        vm.expectRevert();
        vault.deposit{value: 1}(DEST, 0, 1);
        require(vault.lastNonce() == 0);
    }
}
