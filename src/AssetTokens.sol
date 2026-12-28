// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

interface IAsset721Receiver {
    function onERC721Received(address operator, address from, uint256 id, bytes calldata data) external returns (bytes4);
}

interface IAsset1155Receiver {
    function onERC1155Received(address operator, address from, uint256 id, uint256 value, bytes calldata data)
        external
        returns (bytes4);

    function onERC1155BatchReceived(
        address operator,
        address from,
        uint256[] calldata ids,
        uint256[] calldata values,
        bytes calldata data
    ) external returns (bytes4);
}

/// A 6529-origin vault creates its own representation. Only that vault can change supply.
abstract contract AssetToken {
    address public immutable vault;

    constructor() {
        require(block.chainid == 31337, "local fixture only");
        vault = msg.sender;
    }

    modifier onlyVault() {
        require(msg.sender == vault && block.chainid == 31337, "vault only");
        _;
    }

    function mint(address to, uint256 id, uint256 value) external virtual;
    function burn(address from, uint256 id, uint256 value) external virtual;

    function _validTo(address to) internal view {
        require(to != address(0) && to != vault && to != address(this), "bad recipient");
    }
}

/// Minimal fungible representation. Amounts are in the original asset's base units.
contract Asset20 is AssetToken {
    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    function approve(address spender, uint256 value) external returns (bool) {
        allowance[msg.sender][spender] = value;
        emit Approval(msg.sender, spender, value);
        return true;
    }

    function transfer(address to, uint256 value) external virtual returns (bool) {
        _move(msg.sender, to, value);
        return true;
    }

    function transferFrom(address from, address to, uint256 value) external virtual returns (bool) {
        uint256 approved = allowance[from][msg.sender];
        if (approved != type(uint256).max) allowance[from][msg.sender] = approved - value;
        _move(from, to, value);
        return true;
    }

    function _move(address from, address to, uint256 value) internal {
        _validTo(to);
        require(from != address(0), "zero sender");
        balanceOf[from] -= value;
        balanceOf[to] += value;
        emit Transfer(from, to, value);
    }

    function mint(address to, uint256 id, uint256 value) external override onlyVault {
        _validTo(to);
        require(id == 0 && value > 0, "bad quantity");
        totalSupply += value;
        balanceOf[to] += value;
        emit Transfer(address(0), to, value);
    }

    function burn(address from, uint256 id, uint256 value) external override onlyVault {
        require(id == 0 && value > 0, "bad quantity");
        balanceOf[from] -= value;
        totalSupply -= value;
        emit Transfer(from, address(0), value);
    }
}

abstract contract AssetOperators is AssetToken {
    mapping(address => mapping(address => bool)) public isApprovedForAll;

    event ApprovalForAll(address indexed owner, address indexed operator, bool approved);

    function setApprovalForAll(address operator, bool approved) external {
        require(operator != msg.sender, "self approval");
        isApprovedForAll[msg.sender][operator] = approved;
        emit ApprovalForAll(msg.sender, operator, approved);
    }
}

contract Asset721 is AssetOperators {
    mapping(uint256 => address) private owners;
    mapping(uint256 => address) private approved;
    mapping(address => uint256) private counts;

    event Transfer(address indexed from, address indexed to, uint256 indexed tokenId);
    event Approval(address indexed owner, address indexed approved, uint256 indexed tokenId);

    function supportsInterface(bytes4 id) external pure returns (bool) {
        return id == 0x01ffc9a7 || id == 0x80ac58cd;
    }

    function balanceOf(address who) external view returns (uint256) {
        require(who != address(0), "zero account");
        return counts[who];
    }

    function ownerOf(uint256 id) public view returns (address owner) {
        owner = owners[id];
        require(owner != address(0), "no such NFT");
    }

    function getApproved(uint256 id) external view returns (address) {
        ownerOf(id);
        return approved[id];
    }

    function approve(address spender, uint256 id) external {
        address owner = ownerOf(id);
        require(msg.sender == owner || isApprovedForAll[owner][msg.sender], "unauthorized");
        approved[id] = spender;
        emit Approval(owner, spender, id);
    }

    function transferFrom(address from, address to, uint256 id) public {
        _validTo(to);
        require(ownerOf(id) == from, "wrong owner");
        require(msg.sender == from || isApprovedForAll[from][msg.sender] || approved[id] == msg.sender, "unauthorized");
        delete approved[id];
        owners[id] = to;
        counts[from]--;
        counts[to]++;
        emit Transfer(from, to, id);
    }

    function safeTransferFrom(address from, address to, uint256 id) external {
        safeTransferFrom(from, to, id, "");
    }

    function safeTransferFrom(address from, address to, uint256 id, bytes memory data) public {
        transferFrom(from, to, id);
        _checkReceiver(from, to, id, data);
    }

    function mint(address to, uint256 id, uint256 value) external override onlyVault {
        _validTo(to);
        require(value == 1 && owners[id] == address(0), "duplicate NFT or bad quantity");
        owners[id] = to;
        counts[to]++;
        emit Transfer(address(0), to, id);
        _checkReceiver(address(0), to, id, "");
    }

    function burn(address from, uint256 id, uint256 value) external override onlyVault {
        require(value == 1 && ownerOf(id) == from, "wrong holder or quantity");
        delete approved[id];
        delete owners[id];
        counts[from]--;
        emit Transfer(from, address(0), id);
    }

    function _checkReceiver(address from, address to, uint256 id, bytes memory data) private {
        if (to.code.length > 0) {
            require(
                IAsset721Receiver(to).onERC721Received(msg.sender, from, id, data)
                    == IAsset721Receiver.onERC721Received.selector,
                "NFT refused"
            );
        }
    }
}

contract Asset1155 is AssetOperators {
    mapping(uint256 => mapping(address => uint256)) private balances;
    mapping(uint256 => uint256) public totalSupply;

    event TransferSingle(address indexed operator, address indexed from, address indexed to, uint256 id, uint256 value);
    event TransferBatch(
        address indexed operator, address indexed from, address indexed to, uint256[] ids, uint256[] values
    );

    function supportsInterface(bytes4 id) external pure returns (bool) {
        return id == 0x01ffc9a7 || id == 0xd9b67a26;
    }

    function balanceOf(address who, uint256 id) public view returns (uint256) {
        require(who != address(0), "zero account");
        return balances[id][who];
    }

    function balanceOfBatch(address[] calldata accounts, uint256[] calldata ids)
        external
        view
        returns (uint256[] memory result)
    {
        require(accounts.length == ids.length, "length mismatch");
        result = new uint256[](ids.length);
        for (uint256 i; i < ids.length; ++i) {
            result[i] = balanceOf(accounts[i], ids[i]);
        }
    }

    function safeTransferFrom(address from, address to, uint256 id, uint256 value, bytes calldata data)
        external
        virtual
    {
        _authorize(from, to);
        balances[id][from] -= value;
        balances[id][to] += value;
        emit TransferSingle(msg.sender, from, to, id, value);
        _checkReceiver(from, to, id, value, data);
    }

    function safeBatchTransferFrom(
        address from,
        address to,
        uint256[] calldata ids,
        uint256[] calldata values,
        bytes calldata data
    ) external {
        _authorize(from, to);
        require(ids.length == values.length, "length mismatch");
        for (uint256 i; i < ids.length; ++i) {
            balances[ids[i]][from] -= values[i];
            balances[ids[i]][to] += values[i];
        }
        emit TransferBatch(msg.sender, from, to, ids, values);
        if (to.code.length > 0) {
            require(
                IAsset1155Receiver(to).onERC1155BatchReceived(msg.sender, from, ids, values, data)
                    == IAsset1155Receiver.onERC1155BatchReceived.selector,
                "batch refused"
            );
        }
    }

    function mint(address to, uint256 id, uint256 value) external override onlyVault {
        _validTo(to);
        require(value > 0, "zero amount");
        totalSupply[id] += value;
        balances[id][to] += value;
        emit TransferSingle(msg.sender, address(0), to, id, value);
        _checkReceiver(address(0), to, id, value, "");
    }

    function burn(address from, uint256 id, uint256 value) external override onlyVault {
        require(value > 0, "zero amount");
        balances[id][from] -= value;
        totalSupply[id] -= value;
        emit TransferSingle(msg.sender, from, address(0), id, value);
    }

    function _authorize(address from, address to) private view {
        _validTo(to);
        require(msg.sender == from || isApprovedForAll[from][msg.sender], "unauthorized");
    }

    function _checkReceiver(address from, address to, uint256 id, uint256 value, bytes memory data) private {
        if (to.code.length > 0) {
            require(
                IAsset1155Receiver(to).onERC1155Received(msg.sender, from, id, value, data)
                    == IAsset1155Receiver.onERC1155Received.selector,
                "transfer refused"
            );
        }
    }
}
