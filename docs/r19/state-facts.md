# Read 6529chain facts at one finalized block

An Ethereum application can read a wallet's TDH, find its principal and check that principal's NIC against the same block. It can also request any other supported state key without changing how the bridge advances. The application supplies the keys. Anyone can supply the proof bytes.

[StateFacts](../../test/r19/state/StateFacts.sol) and the other readers here are offline prototypes. They depend on the [bridge](../../test/r19/state/IStateBridge.sol) to authenticate native finality. They have no signers, update privileges, reward rules or custody functions.

- [Choose the block and key](#choose-the-block-and-key)
- [Select an interpretation](#select-an-interpretation)
- [Read an earlier finalized checkpoint](#read-an-earlier-finalized-checkpoint)
- [Verify a positive Art rating at one block](#verify-a-positive-art-rating-at-one-block)
- [Check voting and NFT schemas in isolation](#check-voting-and-nft-schemas-in-isolation)
- [Send common proof fields once](#send-common-proof-fields-once)
- [Reproduce the reader tests](#reproduce-the-reader-tests)

## Choose the block and key

1. Pin the verifier address, implementation and bootstrap independently of the proof service. The bootstrap must bind the intended network, genesis, anchor, activation and rule schedule. A matching digest from an arbitrary contract gives no assurance about its implementation.
2. Read `latest()` and select the exact `blockRoot`. Check the source network and the versions your application supports. Apply your own age limit to the block's `nativeTimeMs` if required.
3. Derive the key locally. Request its Validator `StateProof` at this block and call `value(blockRoot, key, proof)`. For several keys call `values(blockRoot, keys, proofs)`. The latter checks one snapshot and returns records in request order. It requires a nonempty list with a proof for every key.
4. If the bridge has advanced, obtain proofs at the new root or use the earlier checkpoint method below. If bytes are unavailable, wait or ask another provider. Never substitute a default value for a failed call.

| Result | Meaning |
| --- | --- |
| `(true, record)` or a nonempty batch element | Authenticated bytes including the two-byte family and two-byte schema. A stored score of zero belongs here. |
| `(false, "")` or an empty batch element | Authenticated absence at that exact key. |
| Revert | No usable result. An omitted path, wrong key, wrong block or failed opening invalidates the whole call. |

The [proof verifier](../../src/r19/StateProof.sol) checks the v1 header fields hash and the 420-byte canonical encoding of `State.v2` against the block root. The reader checks the bridge's state root, network, rule, height, native time, roster and schedule against the same opening. The bridge authenticates the slot and checkpoint epoch. The reader requires a positive checkpoint epoch, height no greater than the slot and state epoch no greater than the checkpoint epoch. The two epochs can differ when slots were skipped.

A key of 2 to 128 bytes starting with `0c` addresses the registration tree. All other supported keys address the application tree. The proof includes the tree count and top hash, the exact key, the optional record, a path terminal, a sibling mask and the siblings. Records can contain 4 to 4,096 bytes. The verifier checks the family and the sparse tree path for membership or absence. A contract using the raw result must check the applicable schema, length, enum values and application policy. A new schema can have its own decoder while keeping this verifier if the underlying commitments and proof format stay compatible.

## Select an interpretation

The table uses hexadecimal prefixes and big-endian integers. Concatenate fields without ABI padding except where the key specifies a 32-byte holder. A wallet has 20 bytes. IDs, principals and categories have 32. The typed helpers reject rules later than 19. The lower bounds describe the decoder profiles. They do not certify a chain activation.

| Reader | Exact key or opening | Meaning and limits |
| --- | --- | --- |
| `walletTdh`, rules 1–19 | `0001`, then `0d03` + applied cycle u32, then the daily wallet leaf | Returns cycle, TDH rule ID, group, wallet TDH, consolidated TDH and wallet count. |
| `identity`, rules 6–19 | `0102` + wallet, then `0101` + principal from the binding | Selects an active person. An absent binding requires an empty second argument. Other statuses need an explicit policy over raw records. |
| `rating`, rules 6–19 | `070401` + principal + matter u8 + category | Signed i128 total, u64 rater count and presence. Matter 1 uses the category ID or 32 bytes of `ff` for aggregate REP. Matter 2 uses 32 zero bytes for NIC. |
| `outcome`, rules 7–19 | `060a` + decision ID + round time in milliseconds u64 | A native DECIDED result at FINAL stage, with outcome hash, settled height, ranked entries and signed scores. Imported, skipped, cancelled and unfinished results do not qualify. |
| `mainStage`, rule 19 | `0f06` | Current Main Stage designation. A reset can remove it. |
| `balance`, rules 1–19 | `0901` + holder kind u8 + holder + asset ID | A u128 balance for a principal (1) or left-padded address (2). Other accounts require their own semantics. |
| `unit`, rules 12–19 | `1711` + work ID + class u8 + serial u64 | Holder, status and flags of a numbered native NFT. Require HELD (1) to claim a holder. PENDING (2) and BURNED (3) also leave records. |

For **TDH**, the [daily opening](../../src/r19/WalletTdhReader.sol) uses the applied cycle's day record and the wallet list root. The reader recomputes the cycle commitment using the native daily network ID, which is distinct from the devnet identifier. It verifies the wallet's list position, count and siblings. The group total describes the historical consolidation for that day. A later address binding can differ. Applications must decide which TDH rule and daily lag they accept. A missing wallet opening supplies no authenticated balance.

The [two-wallet Validator vectors](../../fixtures/r19/standing/reference.json) illustrate the distinction. Wallets with TDH of 60 and 40 shared a group total of 91 on the first day and 125 on the second. Both wallets opened the same group total each day. Substituting 100 for the group failed. These detached records exercise the decoder with synthetic checkpoint metadata. They have no native finality evidence.

For **identity and ratings**, use the principal returned by the binding at the same block. An application can ask separately for `010a` + principal + index u8 to check the reverse association. A category definition uses `0705` + category. Aggregate REP can count the same rater in several categories. A personal rating is a different record from a total. Wallet control, authorization to act for another person and eligibility under a particular app all require separate checks.

To establish the whole roster of wallets, obtain the u8 wallet count from the active principal and open every `BoundAt` index starting at zero. Require distinct addresses and match each `AddressBinding` back to the principal and index. The signed Rule 7 example checks both directions for the sole wallet. It also opens `0701` + rater + matter u8 + target kind u8 + target + category. That personal NIC rating was 36 at update height 1,893. The reader opens the total independently.

The Validator [derives principal TDH and Level](standing.md). The profiled rules have no direct state key for either result. Applications can open the daily group TDH and the aggregate REP independently. A direct proof of principal TDH or Level would require another native commitment or a proof of the native computation.

For **governance**, open `010b` + proposal ID, then check the exact proposal type, authority, action, payload commitment and execution status. The Rule 19 NETWORK vote record uses `013d` + proposal ID. A designation alone says nothing about which proposal was executed. The [application examples](app-examples.md) include a NETWORK action and separate wallet and REP checks. For **transaction inclusion**, [NativeHistory](../../test/r19/state/NativeHistory.sol) checks the transaction and its position against the block's transaction section and history accumulator. A successful side effect needs its own state opening or a committed execution result.

A held NFT can be locked. A balance does not establish beneficial ownership, a transfer, an Ethereum escrow deposit or a right to mint. The [signed Rule 19 balance test](../../test/r19/state/StateFactsBalance.t.sol) reads an address balance of 15 and a separate lock balance of 85 at height 48. The read fails at slot 479, succeeds after native finality at slot 480 and fails once the latest checkpoint changes at slot 482. The test pins a post-gap branch, accepts synthetic Ethereum inputs and performs no settlement.

For facts absent from the native commitments, define a native commitment and proof or verify a derivation from existing openings. For facts with missing historical witnesses, retain and serve those witnesses. Adding a trusted response from a proof server would change the authority model.

## Read an earlier finalized checkpoint

[EarlierFacts](../../test/r19/state/EarlierFacts.sol) accepts an end root E, its 17 state fields, an earlier root A, an exact key and the evidence below. It checks the pinned bridge's latest E and the commitment of those state fields. The reader returns A's finalized epoch, height, native block time, rule, presence and raw record.

1. Select an observer B. Set B to E and use `0100` for the history witness, or prove B's successor under E's `TxHistory.v2` using the version 1 ancestry witness. The latter binds B's height and root.
2. Open `0c1a` at B. The opening also authenticates B's network, height, time and state epoch. Check the 149-byte `Finality` v1 record. The finalized epoch occupies bytes [85,93) and the finalized root [93,125) including the four-byte record header in the offsets. Require a positive epoch and the requested A. The preceding two checkpoints represent justification only.
3. Verify the separate key opening at A. Require the same network and a strictly earlier height and native time. Allow a state epoch before the checkpoint epoch.

This method relies on native consensus having accepted E's state and the history it commits to. An ancestor alone supplies no proof of its own finalization. A usable observer must carry the requested finalized checkpoint, and both state paths must be available. This method does not reconstruct arbitrary missing history.

The signed synthetic Rule 7 [end fixture](../../fixtures/r19/state/proofnic.pin.json) and two earlier openings give three different answers for one principal.

| Block | Checkpoint epoch | NIC | Evidence under height 1,895 |
| --- | ---: | ---: | --- |
| 1,895 | 237 | 36 | Current state key |
| 1,879 | 235 | 27 | End block's [finalized checkpoint](../../fixtures/r19/state/prior-nic.pin.json) and earlier state key |
| 1,863 | 233 | 31 | [Successor at 1,880](../../fixtures/r19/state/prior-history.bin), [finality at 1,879](../../fixtures/r19/state/prior-older-nic.pin.json) and older state key |

The [integration test](../../test/r19/state/StateFactsNative.t.sol) starts at an independently [pinned height 1,847](../../test/r19/state/StateFactLink.sol). The latest and earlier calls refuse the requested end before the [compact verifier](../../test/r19/compact/CompactLink.sol) advances. After the native evidence advances it to 1,895, the readers accept the wallet, twelve keys and both earlier NIC readings. This uses the verifier's regular devnet profile. It assumes native FFG safety, previously authenticated roster keys and at least one honest participant that validates the full block in each counted endorsement. It does not establish the starting checkpoint from genesis.

The 487-byte history witness opens the successor at zero-based index 1,879 in a tree of 1,895 entries. It carries that block's 128-byte context, transaction section root and count, then ten siblings from leaf to root. The successor's context names the root at height 1,879. The Validator prototype reproduces the encoding with `AncestryBuilder::new(&end, 1879, observer_root)`, pushing matched blocks 1 through 1,895 in height order and encoding the result of `finish()`. The [native generation tool](../../checked_schedule/run_native_opening.py) with `--ancestor 1879` produced the same witness byte for byte.

At height 1,895 the applied cycle was 20,752. The wallet and its one-wallet consolidation each had 24,540 TDH. The twelve-key batch returned nine records and three proven absences for aggregate REP, Art REP and the category definition. The separate Rule 19 [Validator vectors](../../fixtures/r19/identity/vectors.json) exercise stored REP of 200 overall and 125 in one category. Neither fixture establishes the other's rule schedule.

## Verify a positive Art rating at one block

The [positive trial](../../test/r19/state/StateFactsPositive.t.sol) uses a second signed synthetic Rule 7 network. The principal and Art IDs match the first trial. The network, wallet and history differ. These two runs do not show a change from absent REP to positive REP on one chain.

The [shared setup](../../test/r19/state/StateFactLink.sol) loads the [compact evidence](../../fixtures/r19/state/prooflive-link.abi) for height 1,743, epoch 218, through height 1,855, epoch 232. The native start digest covers genesis and schedule inputs. The CompactLink pin also covers the accepted starting point and the helper's runtime hash. The test checks both digests and rejects a compact verifier configured with only the native start digest.

| Input for the positive test | Digest |
| --- | --- |
| CompactLink source at the original trial, SHA-256 | `cca1ba8cab70d7e10e7b399c645e1e1cd26b8f1a184b6735cc64752933fe06b3` |
| Evidence package, SHA-256 | `aca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c` |
| Native start, Keccak | `a8b6f38912fc57c649e5a37d36a99c33c0628a67ec7b6342ec19ffde315fb0e4` |
| LinkProofs runtime, Keccak | `4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf` |
| CompactLink bootstrap, Keccak | `ae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1` |

The [operator trial](operator-wire.md) distinguishes that historical source digest from the current source and the checked creation bytecode. At the start, the reader refuses the proposed end block. After the signed update, it accepts all [twelve keys](../../fixtures/r19/state/prooflive.pin.json) plus the [individual Art rating](../../fixtures/r19/state/prooflive-art-rating.pin.json). The wallet and its single-wallet consolidation each have 24,540 TDH on cycle 20,752. NIC is 36. Aggregate REP and Art REP each report 17 from one rating. The `art` category record and the individual Art rating both give height 1,804. The personal NIC rating gives update height 1,845. Each total proves the single principal's direct `RatingTotal` record. Applications that combine earlier principals after a merge need additional evidence for those records.

The REP totals have identical bytes. Swapping their paths still fails because the category keys differ. A personal rating cannot replace a total. A proof from the other network fails even for the same principal and category. The Solidity and SDK encoders agree on the update, thirteen-key request and packed request bytes.

The state export ends at 1,871, when the chain records finality for 1,855. The compact evidence also needs later signed blocks through 1,879. Both select the same end root at 1,855. The [transaction checks](live-transactions.md) open three rating writes and their execution results under that root. The [application checks](app-examples.md) use the Art total for admission.

## Check voting and NFT schemas in isolation

The [detached records](../../fixtures/r19/state/records.json) combine the Validator's `settleChunks[0]` result with six numbered units in class 3 from `nftHandlers.steps[65]`. The [Rust generator](../../fixtures/r19/state/records.rs) restores the settlement height from the voting vector. It uses the native codecs to build and verify state proofs in a synthetic tree. This tree has no block execution, signed header or native finality.

* The three winners at height 123 have scores 53, 46 and 40. The test checks the exact decision, round time, ranked IDs and outcome hash.
* Serial 1 is burned. Serial 2 has a holder. Serial 4 is pending with no holder. Serial 7 has an authenticated absence. Substituting another class fails even at the same serial.
* The [Solidity fixtures](../../test/r19/state/StateFactFixture.sol) exercise separate schema and policy cases including a negative score, a stored zero rating, a designation and a proposal.

To reproduce these detached proofs, pass a Validator checkout to `python -B fixtures/r19/state/rebuild_records.py PATH_TO_VALIDATOR`. The [script](../../fixtures/r19/state/rebuild_records.py) checks that the Cargo manifests, lockfile and the two crates match `bd0c6069bf03b4440a83034741d14a91654fd318`. It uses Rust 1.96.0 and cached dependencies in a temporary project. It compares the output without changing the checkout.

## Send common proof fields once

[PackedFacts](../../test/r19/state/PackedFacts.sol) offers an optional transport for `values`. Pin the underlying reader. Use `pack(keys, proofs)` off chain to create a packet. Packing checks framing and common fields. The on-chain call `values(blockRoot, keys, packet)` reconstructs all original paths and delegates verification to the reader.

* Start with byte `01` and the shared first 458 proof bytes.
* In caller key order, include the 40-byte count and top hash from proof bytes [459,499) on first use of each tree. Derive the tree, key length and key bytes from the supplied key.
* For each key, append a big-endian u16 length and the proof suffix starting at byte `503 + key.length`. No trailing bytes are allowed.

Packing saves calldata but adds execution work. On a local Prague EVM the same twelve results used 429,020 gas with 13,988 calldata bytes or 334,968 gas with 7,012 bytes packed. The optional wrapper cost 755,004 gas to deploy. Nine batches of this size cover that extra deployment under the measured conditions. Smaller batches can save much less. Reading with `eth_call` pays no transaction fee.

For the positive trial, these [local Prague receipts](state-costs.md) used the result of the signed update directly. Each number covers a separate transaction. The initial update cost 8,063,642 gas and 39,268 input bytes. Reusing that accepted block required only the chosen read.

| Read at height 1,855 | Gas | Calldata bytes |
| --- | ---: | ---: |
| Aggregate REP | 73,736 | 1,124 |
| Art REP | 73,306 | 1,124 |
| Individual Art rating | 74,669 | 1,252 |
| Twelve records | 419,540 | 13,796 |
| Same twelve packed | 332,290 | 6,852 |
| Thirteen including individual Art | 456,000 | 15,012 |
| Same thirteen packed | 355,020 | 7,364 |

For thirteen records, packing saved 100,980 gas and 7,648 input bytes. Eight such paid reads cover the optional wrapper deployment under these conditions. Packing does not reduce the number of checked paths.

## Reproduce the reader tests

Use Foundry 1.7.1 and Solidity 0.8.37 from the repository root.

```sh
forge test --offline -j 2 --out work/facts-out --cache-path work/facts-cache --match-path test/r19/state/StateFacts.t.sol --fuzz-seed 0x6529
forge test --offline -j 2 --out work/facts-out --cache-path work/facts-cache --match-path 'test/r19/state/StateFacts*.t.sol' --fuzz-seed 0x6529
forge test --offline -j 2 --out work/facts-out --cache-path work/facts-cache --match-path 'test/r19/state/StateFacts*.t.sol' --match-test testMeasure --fuzz-seed 0x6529 -vvvv
```

The [reader tests](../../test/r19/state/StateFacts.t.sol) use a fixed bridge on chain 31337. It supplies E directly and rejects updates. The two thirteen-record measurements use the compact verifier after the signed update to 1,855. The measured events include a pre-encoded static call and return copy, then an immediate repeat. They exclude native consensus verification, proof generation, transaction overhead and deployment. The [paid local measurements](../../tools/r19/annual_cost_claims.py) include transaction gas on that fixed adapter. The two earlier NIC transactions cost 111,271 and 131,057 gas respectively for heights 1,879 and 1,863.

| Read | First call gas | Repeat gas | Calldata bytes |
| --- | ---: | ---: | ---: |
| Wallet and consolidated TDH | 59,970 | 36,951 | 2,500 |
| Active binding and person | 54,636 | 31,615 | 2,148 |
| NIC | 41,806 | 18,785 | 1,156 |
| Aggregate REP, Rule 19 vector | 41,463 | 18,451 | 1,124 |
| Category REP, Rule 19 vector | 39,768 | 16,757 | 1,060 |
| Twelve records | 182,394 | 159,387 | 13,988 |
| Same twelve packed | 228,753 | 205,754 | 7,012 |
| Earlier NIC from end block | 58,356 | 35,337 | 3,076 |
| Earlier NIC from history | 70,667 | 47,647 | 3,556 |
| Thirteen records after the signed update | 196,048 | 173,043 | 15,012 |
| Same thirteen packed | 245,965 | 222,959 | 7,364 |

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
