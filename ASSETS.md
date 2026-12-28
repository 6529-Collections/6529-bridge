# Asset custody in the local bridge

**Use dummy assets only.** [AssetVault](src/AssetVault.sol) accepts deposits and deliveries only on chain ID 31337. Anyone can copy the code or deploy it with a different verifier. A valid route requires the exact vault, token, bridge, domain, origin and code identities pinned by the source network. The synthetic genesis in the [native ledger](native/ledger.py) models that choice. No real network has adopted it.

## What moves

| Original asset | Ethereum to 6529 | 6529 to Ethereum |
| --- | --- | --- |
| ETH | Lock exact wei in the vault and credit a 6529 representation | Burn the representation and release escrowed wei |
| Ethereum ERC-20 | Lock exact base units and credit a representation | Burn the representation and release that many base units |
| Ethereum ERC-721 or ERC-1155 | Lock the ID and quantity and credit the same ID and quantity | Burn the representation and release the original from custody |
| 6529 fungible or NFT | Burn the holder's Ethereum representation and release the original on 6529 | Lock original units on 6529 and mint matching ERC-20, ERC-721 or ERC-1155 units on Ethereum |

Each Ethereum vault serves one route. The two legs are asynchronous. On the 6529 side, credits remain pending until the ledger verifies the corresponding checkpoint acknowledgement on finalized Ethereum. On the Ethereum side, the [bridge](src/CheckpointBridge.sol) must consume an entry from a finalized synthetic source checkpoint. The vault has no way to submit a root, clear replay state, replace code, rescue tokens or authorize a payment by signature.

## Wire format

The constructor selects `Kind` in the order ETH, ERC-20, ERC-721 and ERC-1155. For an Ethereum token, pin its address and expected runtime code hash. ETH uses zeros for both fields. For a 6529 original, set `native6529` and leave both fields zero. The vault creates a new [representation contract](src/AssetTokens.sol) and pins its code. ETH is always an Ethereum original.

1. While checkpoint settlement is open, the holder calls `deposit(bytes32 recipient,uint256 tokenId,uint256 amount)`. Only ETH deposits carry ETH. Ethereum tokens require prior approval. Burns always debit the caller's own balance. Recipient and amount must be nonzero. Fungibles use ID zero. ERC-721 requires one unit. ID zero is valid for NFTs.
2. A successful lock or burn emits `Locked(bytes32 indexed domain,uint64 indexed nonce,bytes32 indexed recipient,uint256 tokenId,uint256 amount)`. The emitter identifies the asset and its origin. Each vault numbers events starting at one. Replaying an event with a different receipt witness must still fail against the same vault and nonce. A log alone cannot authorize credit.
3. A 6529 withdrawal commits to `abi.encode(address recipient,uint256 tokenId,uint256 amount)`. Any relayer can call `deliver(Message,Proof,bytes)`. The vault checks the 96-byte payload, its Keccak-256 digest, the vault address and the inclusive Ethereum block deadline. The bridge checks finality, membership and an unused positive nonce per vault. These outbound nonces are independent of the deposit counter.
4. The vault records the debit or issuance, then transfers or mints. A failure reverts the transfer, accounting and proof consumption together. Any relayer can retry the same authorization through its deadline. New authorizations for different amounts or recipients require new source decisions.
5. After the inclusive deadline, anyone can call `expire` on the bridge with the original withdrawal and opening while settlement remains available. The same spend bit excludes delivery. The bridge emits `Expired(bytes32 indexed domain,uint64 indexed nonce,bytes32 indexed leaf,address adapter,uint64 deadline)`. The native ledger verifies the finalized log, original message and debited account. It returns a native original from escrow or restores the burned representation as pending credit. A subsequent acknowledged seal is still required. No beneficiary can be selected by a refund relayer.

## Conservation and assumptions

For each vault and ID, `escrow` tracks original Ethereum deposits minus successful releases. Custody must cover this number. Direct donations never raise it. For a 6529 original, `issued` tracks Ethereum mints minus burns and must match the representation's outstanding units. Across the two ledgers, outstanding representations plus in-flight claims must remain backed by original locks. An authenticated but invalid source decision can violate that invariant. The vault does not independently recompute source ownership or the full 6529 transition.

The local token contracts use the core [ERC-20](https://eips.ethereum.org/EIPS/eip-20) interface. They also use the [ERC-721](https://eips.ethereum.org/EIPS/eip-721) and [ERC-1155](https://eips.ethereum.org/EIPS/eip-1155) transfer interfaces. The wrappers omit optional metadata and have no external mint or burn authority beyond their creating vault. Treat them as prototypes. NFT identity is the original route and token ID. A representation conveys no guarantee about metadata, royalties, governance eligibility or TDH.

- Use reviewed, immutable tokens with truthful balances. Runtime code hashes cannot rule out proxies, mutable dependencies, dishonest accounting or later changes to a token's behavior. ERC-20 transfers must return true. Transfer fees and rebases are unsupported.
- The vault checks both token balance changes or exact ERC-721 ownership. It accepts one matching NFT callback per requested deposit. Unsolicited transfers through the receiver interface and batch deposits fail. Token receivers that forward assets during the callback can fail the final balance check. ETH recipients can spend the payment in their own code. The vault checks ETH call success and remaining backing.
- Forced ETH, direct fungible transfers and unsafe NFT transfers can strand funds. The prototype has no recovery key. An unrelayed expiry, missing data or stalled finality can likewise strand a claim. The withdrawal refund needs a finalized proof of the terminal event. A separate mechanism for Ethereum deposits that never receive native credit remains missing.
- Production routes stay disabled. Additional work includes canonical genesis and code registration, full source finality and authorization, verified replay state across upgrades, caps and notice periods, proof of non-credit for deposits, independent review and asset-specific compatibility tests.

## Reproduce the vault tests

Run from the bridge directory with Foundry 1.7.1 and Solidity 0.8.37 installed.

```powershell
forge fmt --check src/AssetVault.sol src/AssetTokens.sol test/AssetVault.t.sol
forge build src/AssetVault.sol --offline --sizes
forge test --offline --match-path test/AssetVault.t.sol --fuzz-runs 2048 --fuzz-seed 0x6529
```

The [22 unit tests](test/AssetVault.t.sol) passed, including eight fuzz properties with 2,048 cases each. The mixed-transfer property checks custody after every step of 32 deposits or releases per case. Forge reported 7,715 bytes of runtime code and 18,281 bytes of initialization code for the vault. These tests use a programmable bridge double confined to the test directory. They establish local accounting and failure handling only. The cryptographic path requires the separate checkpoint and Ethereum proof tests.
