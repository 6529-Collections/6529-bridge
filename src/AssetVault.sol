// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IBridge, Message, Proof} from "./BridgeTypes.sol";
import {AssetToken, Asset20, Asset721, Asset1155, IAsset721Receiver, IAsset1155Receiver} from "./AssetTokens.sol";

/// Local experiment. A route is the exact vault address, chain, domain and immutable configuration.
/// No rescue, manual release, token registry or generic call capability.
contract AssetVault is IAsset721Receiver, IAsset1155Receiver {
    enum Kind {
        ETH,
        ERC20,
        ERC721,
        ERC1155
    }

    IBridge public immutable bridge;
    bytes32 public immutable bridgeCodeHash;
    bytes32 public immutable domain;
    Kind public immutable kind;
    address public immutable token;
    bytes32 public immutable codeHash;
    bool public immutable native6529;

    uint64 public lastNonce;
    mapping(uint256 => uint256) public escrow;
    mapping(uint256 => uint256) public issued;

    bool private busy;
    bytes32 private expectedReceipt;

    /// The immutable origin selects custody (Ethereum) or destruction (6529) of the local token.
    event Locked(
        bytes32 indexed domain, uint64 indexed nonce, bytes32 indexed recipient, uint256 tokenId, uint256 amount
    );

    constructor(IBridge bridge_, Kind kind_, address token_, bytes32 codeHash_, bool native6529_) {
        require(block.chainid == 31337 && address(bridge_).code.length > 0, "local bridge only");
        bridge = bridge_;
        bridgeCodeHash = address(bridge_).codehash;
        domain = bridge_.domain();
        require(domain != bytes32(0), "empty domain");
        kind = kind_;
        native6529 = native6529_;
        if (native6529_) {
            require(token_ == address(0) && codeHash_ == 0 && kind_ != Kind.ETH, "bad wrapper config");
            if (kind_ == Kind.ERC20) token_ = address(new Asset20());
            else if (kind_ == Kind.ERC721) token_ = address(new Asset721());
            else token_ = address(new Asset1155());
            codeHash_ = token_.codehash;
        } else if (kind_ == Kind.ETH) {
            require(token_ == address(0) && codeHash_ == 0, "bad ETH config");
        } else {
            require(
                token_ != address(bridge_) && token_.code.length > 0 && token_.codehash == codeHash_, "wrong token code"
            );
        }
        token = token_;
        codeHash = codeHash_;
    }

    modifier liveFixture() {
        require(block.chainid == 31337 && !busy, "wrong chain or reentry");
        busy = true;
        require(address(bridge).codehash == bridgeCodeHash && bridge.domain() == domain, "bridge changed");
        require(kind == Kind.ETH || token.codehash == codeHash, "token changed");
        _;
        busy = false;
    }

    /// The caller locks their Ethereum asset or destroys their own 6529 representation.
    function deposit(bytes32 recipient, uint256 tokenId, uint256 amount)
        external
        payable
        liveFixture
        returns (uint64 nonce)
    {
        require(bridge.depositsOpen(), "deposits closed");
        require(recipient != bytes32(0), "zero account");
        require(msg.value == (kind == Kind.ETH ? amount : 0), "wrong ETH");
        _validate(tokenId, amount);
        if (native6529) {
            issued[tokenId] -= amount;
            AssetToken(token).burn(msg.sender, tokenId, amount);
        } else {
            if (kind != Kind.ETH) _move(msg.sender, address(this), tokenId, amount, true);
            escrow[tokenId] += amount;
        }
        nonce = ++lastNonce;
        emit Locked(domain, nonce, recipient, tokenId, amount);
    }

    /// The relayer cannot change the destination, ID, amount or vault. A failed transfer
    /// unwinds consumption in the bridge and all accounting changes in this transaction.
    function deliver(Message calldata m, Proof calldata p, bytes calldata payload) external liveFixture {
        require(m.adapter == address(this) && m.nonce != 0 && block.number <= m.deadline, "wrong message");
        require(payload.length == 96 && keccak256(payload) == m.payloadHash, "wrong payload");
        (address recipient, uint256 id, uint256 amount) = abi.decode(payload, (address, uint256, uint256));
        require(recipient != address(0) && recipient != address(this) && recipient != token, "bad recipient");
        _validate(id, amount);
        bridge.consume(m, p);
        if (native6529) {
            uint256 beforeTo = kind == Kind.ERC721 ? 0 : _balance(recipient, id);
            issued[id] += amount;
            AssetToken(token).mint(recipient, id, amount);
            require(_balance(recipient, id) == beforeTo + amount, "inexact mint");
        } else {
            escrow[id] -= amount;
            if (kind == Kind.ETH) {
                (bool paid,) = payable(recipient).call{value: amount}("");
                require(paid && address(this).balance >= escrow[id], "payment failed");
            } else {
                _move(address(this), recipient, id, amount, false);
            }
        }
    }

    function _validate(uint256 id, uint256 amount) private view {
        require(amount > 0 && (kind != Kind.ERC721 || amount == 1), "bad quantity");
        require(id == 0 || kind == Kind.ERC721 || kind == Kind.ERC1155, "bad ID");
    }

    function _balance(address who, uint256 id) private view returns (uint256) {
        if (kind == Kind.ERC20) return Asset20(token).balanceOf(who);
        if (kind == Kind.ERC721) return Asset721(token).ownerOf(id) == who ? 1 : 0;
        return Asset1155(token).balanceOf(who, id);
    }

    /// Require exact debits and credits. Reviewed, non-rebasing, non-upgradeable tokens only.
    function _move(address from, address to, uint256 id, uint256 amount, bool inbound) private {
        uint256 beforeFrom = _balance(from, id);
        uint256 beforeTo = _balance(to, id);
        if (kind == Kind.ERC20) {
            bool ok = inbound ? Asset20(token).transferFrom(from, to, amount) : Asset20(token).transfer(to, amount);
            require(ok, "token refused");
        } else {
            if (inbound) expectedReceipt = keccak256(abi.encode(kind, from, id, amount));
            if (kind == Kind.ERC721) Asset721(token).safeTransferFrom(from, to, id);
            else Asset1155(token).safeTransferFrom(from, to, id, amount, "");
            require(expectedReceipt == 0, "missing callback");
        }
        uint256 afterFrom = _balance(from, id);
        uint256 afterTo = _balance(to, id);
        require(afterFrom + amount == beforeFrom && beforeTo + amount == afterTo, "inexact transfer");
        require((inbound ? beforeTo : afterFrom) >= escrow[id], "impaired custody");
    }

    function supportsInterface(bytes4 id) external pure returns (bool) {
        return id == 0x01ffc9a7 || id == 0x150b7a02 || id == 0x4e2312e0;
    }

    function onERC721Received(address operator, address from, uint256 id, bytes calldata data)
        external
        returns (bytes4)
    {
        _accept(Kind.ERC721, operator, from, id, 1, data);
        return IAsset721Receiver.onERC721Received.selector;
    }

    function onERC1155Received(address operator, address from, uint256 id, uint256 amount, bytes calldata data)
        external
        returns (bytes4)
    {
        _accept(Kind.ERC1155, operator, from, id, amount, data);
        return IAsset1155Receiver.onERC1155Received.selector;
    }

    function onERC1155BatchReceived(address, address, uint256[] calldata, uint256[] calldata, bytes calldata)
        external
        pure
        returns (bytes4)
    {
        revert("single deposit only");
    }

    function _accept(Kind k, address operator, address from, uint256 id, uint256 amount, bytes calldata data) private {
        require(busy && msg.sender == token && operator == address(this) && data.length == 0, "unsolicited receipt");
        require(expectedReceipt != 0 && expectedReceipt == keccak256(abi.encode(k, from, id, amount)), "bad receipt");
        delete expectedReceipt;
    }
}
