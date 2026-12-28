# Decision authorization and Ethereum execution

An organization can authorize a specific Ethereum call on 6529chain. The destination account needs to establish which organization approved it, which operation it approved and whether the account can still execute it.

The [signed replay](../replay/README.md) uses a test issuer, SLH-DSA signatures and an adjacent-quorum finality rule. The [Keccak verifier](architecture.md) uses a different history and signature scheme. The receiving account here accepts the replay's own certificates.

| Check | Evidence | Contract |
| --- | --- | --- |
| Source history | The next certificate extends the trusted snapshot. Each change of roster follows a commitment by the preceding authority. | [NativeFinality](../src/NativeFinality.sol) |
| Issuer and operation | The message and decision ID occupy matching positions. The active registry key signed this operation. | [NativeInbox](../src/NativeInbox.sol) |
| Execution | The instruction targets this account, uses the next nonce and remains within its deadline. | [EthereumAccount](../src/EthereumAccount.sol) |

## Consensus and handover

[NativeFinality](../src/NativeFinality.sol) checks the schedule and network binding. The schedule puts two slots in each epoch and four epochs in a day. At the second epoch of the day, the current voters commit to tomorrow's native roster root and the corresponding PQ roster hash. Both must persist in the next epoch. At the day boundary the new voters must match those commitments. A relayer cannot select the next electorate.

[NativeVotes](../src/NativeVotes.sol) hashes the roster in ascending order by key ID. Each row has 32 bytes each for key ID and account, 8 for weight, three one-byte flags and a 32-byte public key. The rule requires more than two thirds of the weight of all seats. An unbound seat has no vote and remains in the denominator. Inactive and first-day seats count. The link is the SHA-256 digest of the exact 192-byte vote target. A proposal signature also binds the selected proposer to this link.

Each signature uses [SLH-DSA-SHA2-128s](../src/SLH.sol) over a 32-byte message with empty context. There is no pairing-based final wrapper. A relayer can pass a complete batch or stage votes across transactions. The bitmap is specific to a digest. An invalid stage cannot hold the client on that digest. The source candidate treats one adjacent quorum as final. This differs from the earlier synthetic two-link protocol and from the deployed validator rules.

The snapshot and voter honesty remain assumptions. Solidity checks the transition commitment, clock, proposer, hash-chain opening and signed successor. It does not validate every native transaction, compute the daily roster from Ethereum events or establish whether the base validator adopted the rule. Native signatures cannot authenticate Ethereum consensus. The extra [identity test](../identity/README.md) checks a second transcript with a different domain. It has no spending method.

## Execution boundary

The execution domain binds the network, destination chain ID and account address. The source policy also binds the issuer. The [inbox](../src/NativeInbox.sol) checks the signed registry preimage, reads the active control key and reconstructs the operation. Only a certified, authorized instruction can settle. The issuer is a test stand-in for a future native governance operation.

The ABI encodes the instruction as `(address,bytes32,uint256,uint64,bytes,bytes32)`. The [receiving account](../src/EthereumAccount.sol) accepts a canonical encoding of at most 4,096 bytes. The six fields occupy six 32-byte words, including an offset to the call data. A seventh word holds the data length. That leaves 3,872 bytes for call data including padding.

| Field | Constraint |
| --- | --- |
| Target | Excludes addresses through 65535, the account itself and its inbox. |
| Runtime hash | A contract call requires the exact code hash. A zero hash selects a plain ETH payment to an address without code. |
| Value | Amount in wei. A plain payment requires a positive value. |
| Gas limit | 5,000 to 5,000,000 gas including the value stipend. |
| Calldata | At most 3,872 bytes. A plain payment requires empty data. |
| Expected return hash | The commitment must be nonzero. The Keccak-256 hash of the returned bytes must match it. Return data has its own 4,096-byte limit. |

The account executes an ordinary EVM call. It accepts the next nonce in sequence. A failed call or unexpected return value reverts the transaction and leaves that nonce available for a retry through the Unix deadline.

After the deadline anyone can prove expiry and consume the nonce. Success and expiry are mutually exclusive. To authorize a refund, the source chain would also need a finalized receipt and the corresponding debit. The [asset tests](../native/test_continuity.py) use their own event format and block deadlines.

## What the tests substitute

* Test wallets, public dummy keys and a stand-in for the base BLS layer. Rust runs the native test executor twice. The [Python reader](../reader/README.md) and Solidity check its signed output independently.
* The EVM test installs the account and test token runtime at addresses fixed in the source replay. It funds test balances and sets the fixture clock. The inbox constructor runs normally. It checks every signature used for the decision path.
* Asset accounting uses its own synthetic source roster and Ethereum beacon fixture. A historical Ethereum log exercises the verifier separately. It never authorizes asset movement.
* The NFT continuity check accepts an assumed identity map and Ethereum owner at each observed boundary. It stops during incomplete settlement. It cannot award TDH or prove ownership history.

The bitmap supports 256 seats. The outbox permits 64 messages. The control proof accepts a registry of at most 128 KiB and 512 accounts. The twelve-seat fixture uses 94,494 certificate bytes per epoch. The EVM test limits one advance to 14.5 million execution gas before transaction overhead. An entire eight-epoch replay is a sequence of transactions. Efficient proof compression, larger roster support and long-running storage costs are open.

[Documentation](README.md)
