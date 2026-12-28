// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {AssetVault} from "../src/AssetVault.sol";
import {Asset1155} from "../src/AssetTokens.sol";
import {IBridge, Message, Proof} from "../src/BridgeTypes.sol";
import {InvariantTargets} from "./InvariantTargets.sol";

interface VaultVm {
    function startPrank(address) external;
    function stopPrank() external;
}

/// Only the transport is scripted. Each deposit creates one addressed message.
/// No statement about consensus or admissible proof bytes follows from this stub.
contract LedgerTransport is IBridge {
    bytes32 public constant domain = keccak256("vault-ledger");
    bool public depositsOpen = true;
    mapping(address => mapping(uint64 => bytes32)) public pending;
    mapping(address => uint256) public accepted;

    function enqueue(Message memory m) external {
        require(pending[m.adapter][m.nonce] == 0);
        pending[m.adapter][m.nonce] = keccak256(abi.encode(m));
    }

    function consume(Message calldata m, Proof calldata) external {
        require(msg.sender == m.adapter && pending[msg.sender][m.nonce] == keccak256(abi.encode(m)));
        delete pending[msg.sender][m.nonce];
        ++accepted[msg.sender];
    }
}

/// Connect custody and mint/burn modes as opposite ends of a local accounting model.
/// Holders can change across the route. Track both directions separately for each ID.
contract VaultBook {
    struct Parcel {
        Message m;
        uint256 side;
        uint256 to;
        uint256 id;
        uint256 amount;
        bool done;
    }

    VaultVm private constant vm = VaultVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    AssetVault[2] public vault;
    Asset1155[2] public token;
    LedgerTransport public pipe = new LedgerTransport();
    address[2] public holder = [address(0xa11ce), address(0xb0b)];
    uint256[2][2][2] public balances; // side, holder, ID
    uint256[2][2] public transit; // departure side, ID
    uint256[2] public sent;
    uint256[2] public delivered;
    Parcel[] private parcels;

    constructor() {
        token[0] = new Asset1155();
        vault[0] = new AssetVault(pipe, AssetVault.Kind.ERC1155, address(token[0]), address(token[0]).codehash, false);
        vault[1] = new AssetVault(pipe, AssetVault.Kind.ERC1155, address(0), 0, true);
        token[1] = Asset1155(vault[1].token());
        for (uint256 h; h < 2; ++h) {
            for (uint256 id; id < 2; ++id) {
                balances[0][h][id] = 500;
                token[0].mint(holder[h], id, 500);
            }
            vm.startPrank(holder[h]);
            token[0].setApprovalForAll(address(vault[0]), true);
            vm.stopPrank();
        }
    }

    function _send(uint256 side, uint256 from, uint256 to, uint256 id, uint256 seed) private {
        uint256 free = balances[side][from][id];
        if (free == 0) return;
        uint256 amount = 1 + seed % free;
        vm.startPrank(holder[from]);
        uint64 nonce = vault[side].deposit(bytes32(uint256(uint160(holder[to]))), id, amount);
        vm.stopPrank();
        assert(nonce == ++sent[side]);
        balances[side][from][id] -= amount;
        transit[side][id] += amount;
        bytes32 hash = keccak256(abi.encode(holder[to], id, amount));
        Message memory m = Message(address(vault[1 - side]), nonce, type(uint64).max, hash);
        pipe.enqueue(m);
        parcels.push(Parcel(m, side, to, id, amount, false));
    }

    function _deliver(uint256 index) private {
        Parcel storage p = parcels[index];
        Proof memory proof;
        bytes memory body = abi.encode(holder[p.to], p.id, p.amount);
        (bool ok,) = p.m.adapter.call(abi.encodeCall(AssetVault.deliver, (p.m, proof, body)));
        assert(ok == !p.done);
        if (ok) {
            p.done = true;
            ++delivered[p.side];
            transit[p.side][p.id] -= p.amount;
            balances[1 - p.side][p.to][p.id] += p.amount;
        }
        assert(pipe.pending(p.m.adapter, p.m.nonce) == 0);
    }

    function size() external view returns (uint256) {
        return parcels.length;
    }

    function step(uint256 seed) external {
        if (parcels.length > 0 && seed % 4 >= 2) {
            _deliver((seed >> 2) % parcels.length);
        } else {
            _send(seed % 2, (seed >> 2) % 2, (seed >> 3) % 2, (seed >> 4) % 2, seed >> 5);
        }
    }
}

contract VaultLedgerTest is InvariantTargets {
    VaultBook private book;
    AssetVault private custody;
    AssetVault private wrapper;
    Asset1155 private original;
    Asset1155 private mirror;

    function setUp() external {
        book = new VaultBook();
        custody = book.vault(0);
        wrapper = book.vault(1);
        original = book.token(0);
        mirror = book.token(1);
        // Deliver the second parcel first, burn part of it and keep the first pending.
        book.step(32 * 100);
        book.step(32 * 200 + 16 + 8);
        book.step(6);
        book.step(32 * 20 + 16 + 4 + 1);
    }

    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(book);
    }

    function invariant_originalSupply() public view {
        for (uint256 id; id < 2; ++id) {
            uint256 free = original.balanceOf(book.holder(0), id) + original.balanceOf(book.holder(1), id);
            assert(original.totalSupply(id) == 1000 && free + original.balanceOf(address(custody), id) == 1000);
        }
    }

    function invariant_backedByCustody() public view {
        for (uint256 id; id < 2; ++id) {
            assert(custody.escrow(id) == original.balanceOf(address(custody), id));
        }
    }

    function invariant_issuedMatchesSupply() public view {
        for (uint256 id; id < 2; ++id) {
            assert(wrapper.issued(id) == mirror.totalSupply(id));
        }
    }

    function invariant_perHolderBalances() public view {
        for (uint256 h; h < 2; ++h) {
            for (uint256 id; id < 2; ++id) {
                assert(original.balanceOf(book.holder(h), id) == book.balances(0, h, id));
                assert(mirror.balanceOf(book.holder(h), id) == book.balances(1, h, id));
            }
        }
    }

    function invariant_inFlightBacking() public view {
        for (uint256 id; id < 2; ++id) {
            assert(custody.escrow(id) == mirror.totalSupply(id) + book.transit(0, id) + book.transit(1, id));
        }
    }

    function invariant_depositSequence() public view {
        assert(custody.lastNonce() == book.sent(0) && wrapper.lastNonce() == book.sent(1));
    }

    function invariant_deliveryAccounting() public view {
        assert(book.pipe().accepted(address(wrapper)) == book.delivered(0));
        assert(book.pipe().accepted(address(custody)) == book.delivered(1));
    }

    function invariant_routeSeparation() public view {
        for (uint256 id; id < 2; ++id) {
            assert(wrapper.escrow(id) == 0 && custody.issued(id) == 0);
        }
    }

    /// Finish every pending parcel, redeem every holder, then finish all returns.
    /// No balances are changed by cheat code during closeout.
    function afterInvariant() external {
        uint256 count = book.size();
        for (uint256 i; i < count; ++i) {
            book.step(4 * i + 2);
        }
        for (uint256 h; h < 2; ++h) {
            for (uint256 id; id < 2; ++id) {
                uint256 value = book.balances(1, h, id);
                if (value != 0) book.step((value - 1) * 32 + id * 16 + h * 12 + 1);
            }
        }
        for (uint256 i = count; i < book.size(); ++i) {
            book.step(4 * i + 2);
        }
        for (uint256 id; id < 2; ++id) {
            assert(custody.escrow(id) == 0 && mirror.totalSupply(id) == 0);
            assert(book.transit(0, id) == 0 && book.transit(1, id) == 0);
        }
        invariant_originalSupply();
        invariant_backedByCustody();
        invariant_issuedMatchesSupply();
        invariant_perHolderBalances();
    }

    function testReturnBeforeEarlierDelivery() external {
        assert(book.transit(1, 1) == 21 && book.transit(0, 0) == 101);
        book.step(10);
        book.step(10);
        assert(original.balanceOf(book.holder(0), 1) == 320 && book.delivered(1) == 1);
        book.step(2);
        assert(book.transit(0, 0) == 0 && book.transit(1, 1) == 0);
        invariant_inFlightBacking();
        invariant_perHolderBalances();
    }
}
