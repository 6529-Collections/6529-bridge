// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Asset721} from "../../../src/AssetTokens.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";
import {IStateBridge, FinalizedState} from "./IStateBridge.sol";
import {StateFacts} from "./StateFacts.sol";

/// Each application chooses the verifier address and independently obtained
/// bootstrap. These examples accept only test data on a local chain.
abstract contract StateConsumer {
    error WrongSource();
    error InvalidPolicy();

    IStateBridge public immutable bridge;
    bytes32 public immutable bootstrap;

    constructor(IStateBridge source, bytes32 pin) {
        if (block.chainid != 31337 || address(source).code.length == 0 || pin == 0 || source.bootstrap() != pin) {
            revert WrongSource();
        }
        bridge = source;
        bootstrap = pin;
    }

    function _checkSource() internal view {
        if (block.chainid != 31337 || bridge.bootstrap() != bootstrap) revert WrongSource();
    }
}

abstract contract FactConsumer is StateConsumer {
    error WrongCheckpoint();
    error StaleCheckpoint();

    StateFacts public immutable facts;

    constructor(IStateBridge source, bytes32 pin, StateFacts reader) StateConsumer(source, pin) {
        if (
            address(reader).code.length == 0 || address(reader.bridge()) != address(source) || reader.bootstrap() != pin
        ) {
            revert WrongSource();
        }
        facts = reader;
    }

    /// A zero age limit here opts out of the application's time filter.
    function _checkpoint(bytes32 blockRoot, uint64 maxAgeMs) internal view returns (FinalizedState memory state) {
        _checkSource();
        state = bridge.latest();
        if (blockRoot == 0 || state.blockRoot != blockRoot || state.stateRoot == 0 || state.height == 0) {
            revert WrongCheckpoint();
        }
        uint256 nowMs = block.timestamp * 1000;
        if (state.nativeTimeMs == 0 || state.nativeTimeMs > nowMs) revert WrongCheckpoint();
        if (maxAgeMs != 0 && nowMs - state.nativeTimeMs > maxAgeMs) revert StaleCheckpoint();
    }
}

/// One local NFT per qualifying wallet, even after transfer. Only the mint
/// applies the TDH gate. Use walletTDH alone, never add the group total.
contract WalletTdhMint is FactConsumer {
    error AlreadyMinted();
    error WrongDay();
    error BelowMinimum();

    event Minted(address indexed wallet, uint256 indexed tokenId, bytes32 indexed blockRoot, uint32 cycle, uint64 tdh);

    Asset721 public immutable token;
    bytes32 public immutable tdhRule;
    uint64 public immutable minimum;
    uint64 public immutable maxAgeMs;
    uint32 public immutable maxDayLag;
    mapping(address wallet => bool) public minted;

    constructor(
        IStateBridge source,
        bytes32 pin,
        StateFacts reader,
        bytes32 ruleId,
        uint64 minWalletTdh,
        uint64 ageMs,
        uint32 dayLag
    ) FactConsumer(source, pin, reader) {
        if (ruleId == 0 || minWalletTdh == 0 || ageMs == 0) revert InvalidPolicy();
        token = new Asset721();
        tdhRule = ruleId;
        minimum = minWalletTdh;
        maxAgeMs = ageMs;
        maxDayLag = dayLag;
    }

    /// Supply empty evidence to use the latest root. A failed claim also
    /// rolls back any advance made in this call.
    function mint(bytes calldata evidence, bytes32 blockRoot, WalletTdhReader.Proofs calldata proof)
        external
        returns (uint256 tokenId)
    {
        if (minted[msg.sender]) revert AlreadyMinted();
        if (evidence.length != 0) {
            _checkSource();
            bridge.advance(evidence);
        }
        FinalizedState memory state = _checkpoint(blockRoot, maxAgeMs);
        (uint32 cycle, bytes32 rule, WalletTdhReader.Standing memory standing) =
            facts.walletTdh(blockRoot, msg.sender, proof);
        uint64 day = state.nativeTimeMs / 86_400_000;
        if (rule != tdhRule || cycle > day || day - cycle > maxDayLag) revert WrongDay();
        if (standing.walletTDH < minimum) revert BelowMinimum();

        minted[msg.sender] = true;
        tokenId = uint256(uint160(msg.sender));
        token.mint(msg.sender, tokenId, 1);
        emit Minted(msg.sender, tokenId, blockRoot, cycle, standing.walletTDH);
    }
}

/// One admission per active principal for this category. A second bound
/// wallet cannot claim again. An absent rating never satisfies the threshold.
contract CategoryRepGate is FactConsumer {
    error Ineligible();
    error AlreadyEntered();

    event Entered(bytes32 indexed principal, address indexed wallet, bytes32 indexed blockRoot, int128 score);

    bytes32 public immutable category;
    int128 public immutable minimum;
    uint64 public immutable maxAgeMs;
    mapping(bytes32 principal => address wallet) public enteredBy;

    constructor(IStateBridge source, bytes32 pin, StateFacts reader, bytes32 categoryId, int128 minScore, uint64 ageMs)
        FactConsumer(source, pin, reader)
    {
        if (categoryId == 0 || categoryId == bytes32(type(uint256).max) || ageMs == 0) revert InvalidPolicy();
        category = categoryId;
        minimum = minScore;
        maxAgeMs = ageMs;
    }

    function enter(bytes32 blockRoot, bytes[2] calldata identityProofs, bytes calldata categoryProof)
        external
        returns (bytes32 principal)
    {
        return _enter(blockRoot, identityProofs, categoryProof);
    }

    /// The applicant pays for the public update in this call. A failed
    /// admission rolls back both the advance and the application's writes.
    function advanceAndEnter(
        bytes calldata evidence,
        bytes32 blockRoot,
        bytes[2] calldata identityProofs,
        bytes calldata categoryProof
    ) external returns (bytes32 principal) {
        _checkSource();
        bridge.advance(evidence);
        return _enter(blockRoot, identityProofs, categoryProof);
    }

    function _enter(bytes32 blockRoot, bytes[2] calldata identityProofs, bytes calldata categoryProof)
        private
        returns (bytes32 principal)
    {
        _checkpoint(blockRoot, maxAgeMs);
        bool bound;
        (principal, bound) = facts.identity(blockRoot, msg.sender, identityProofs);
        if (!bound || principal == 0 || msg.sender == address(0)) revert Ineligible();
        if (enteredBy[principal] != address(0)) revert AlreadyEntered();
        (int128 score,, bool present) = facts.rating(blockRoot, principal, 1, category, categoryProof);
        if (!present || score < minimum) revert Ineligible();
        enteredBy[principal] = msg.sender;
        emit Entered(principal, msg.sender, blockRoot, score);
    }
}

/// Open a virtual exhibition when 6529chain commits a specific NETWORK
/// decision. Dispatch to the outbox is sufficient for this app. It does
/// not execute the underlying call or establish completion on Ethereum.
contract NetworkExhibit is FactConsumer {
    error AlreadyOpen();
    error WrongDecision();

    event Opened(bytes32 indexed proposalId, bytes32 indexed actionHash, bytes32 indexed blockRoot);

    bytes32 private constant NETWORK = keccak256(abi.encode(keccak256("6529.SystemAccount.v1"), keccak256("NETWORK")));
    bytes8 private constant CALL_APPROVE = 0x000000130d030001; // Rule 19, ETH_CALL_APPROVE, version 1
    bytes7 private constant EXECUTED = 0x02000000000001; // status 2, no member bits, one sum
    bytes32 public immutable proposalId;
    bytes32 public immutable actionHash;
    bytes32 public openedAt;

    constructor(IStateBridge source, bytes32 pin, StateFacts reader, bytes32 proposal, bytes32 action)
        FactConsumer(source, pin, reader)
    {
        if (proposal == 0 || action == 0) revert InvalidPolicy();
        proposalId = proposal;
        actionHash = action;
    }

    /// Anyone can prove this decision. It has no maximum age, but the proposal
    /// must still be present at the accepted root when opening the exhibit.
    function open(bytes32 blockRoot, bytes calldata proposalProof) external {
        if (openedAt != 0) revert AlreadyOpen();
        if (_checkpoint(blockRoot, 0).rule != 19) revert WrongDecision();
        (bool found, bytes memory p) = facts.value(blockRoot, abi.encodePacked(hex"010b", proposalId), proposalProof);
        // ProposalValue2 retains the typed action hash. Its 177-byte stored
        // body omits calldata. The last four bytes encode the marks count.
        if (
            !found || p.length != 437 || bytes4(_word(p, 0)) != 0x010b0002 || _word(p, 4) != NETWORK
                || bytes8(_word(p, 68)) != CALL_APPROVE || _word(p, 76) != actionHash
                || bytes4(_word(p, 108)) != bytes4(uint32(177)) || p[289] != 0 || bytes7(_word(p, 394)) != EXECUTED
                || uint32(uint256(_word(p, 405))) != 0
        ) revert WrongDecision();
        openedAt = blockRoot;
        emit Opened(proposalId, actionHash, blockRoot);
    }

    /// All offsets are constants at most 405, after checking the 437-byte length.
    function _word(bytes memory p, uint256 offset) private pure returns (bytes32 value) {
        assembly ("memory-safe") {
            value := mload(add(add(p, 32), offset))
        }
    }
}
