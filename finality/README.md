# Signed checkpoints on local test schedules

The [34-block history](../fixtures/r19/finality/history.json) exercises asset and identity proofs on a mapped test schedule. Separate histories exercise wallet transactions on schedules the validator accepts for local rehearsals. Rust runs the validator's consensus steps. Python checks signatures, ancestry, commitments and finality independently. Each test uses fixed starting values and test keys. None gives authority over funds.

## Reproduce offline

From the bridge root, use the repository's Python dependencies. For the Rust run, set `VALIDATOR_SCRATCH` to a clean, disposable checkout of the [public validator](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318) at `bd0c6069bf03b4440a83034741d14a91654fd318`. Rust 1.96.0 and the locked crates must already be available offline.

```sh
python -B finality/rebuild.py "$VALIDATOR_SCRATCH"
python -B -m finality.replay
python -B -m finality.replay --checked
python -B -m finality.replay --checked-network
python -B -m finality.replay --checked-assets
python -B -m unittest -v finality.test_replay finality.test_network finality.test_assets
```

The [rebuild script](rebuild.py) temporarily adds test modules to the checkout, runs the [exporter](export.rs) and restores the files. It compares both mapped schedule exports byte for byte after normalizing line endings. The [checked schedule](../checked_schedule/) has a separate generator. The [reader](replay.py) prints the head height, finalized height and finalized block root. The initial zero pair means no checkpoint has finalized in this trace.

## Checked identity schedule

For the [identity history](../fixtures/r19/checked-schedule/history.json), the `--checked` reader reconstructs the schedule file and its root from 19 daily activations. It compares the root to a fixed value and to every signed state. Rust checks the schedule rules and executes the seven earlier blocks through slot 120. Python starts at slot 432, height 8. It trusts fixed values for the genesis roots, slot 120 parent and randomness, transaction history through height 7, first roster and justified checkpoint at epoch 1. After the gap it starts with zero target weights, empty justification bits and no finalized checkpoint. It does not replay the earlier raw blocks.

Two wallets create identities at slot 433. One submits ratings at slots 434, 435 and 457. The [transaction reader](transactions.py) reconstructs the EIP-712 IDs from the signed bytes, recovers the wallet signers and checks them against the header keys. The block reader binds the signatures and execution results to the signed header and checks the cumulative history. Rust checks admission and executes these transactions. Python does not evaluate account permissions or repeat the state changes.

All six keys stay active. The roster for slot 456 appears in the signed state at slot 444. The identity checkpoints at slots 456 and 458 have heights 32 and 34. They finalize at heads 40 and 42. Blocks omit votes from slot 467 through 472. Height 36 remains final through head 55. At slot 480, head 56, the epoch transition finalizes slot 472 at height 48. The reader follows the checked parent links from that checkpoint to the roster announcement at slot 468 before using the new roster. The last block at head 58 finalizes height 50. This history has an empty outbox.

## Checked NETWORK schedule

The [NETWORK history](../fixtures/r19/checked-network/history.json) shares that starting point and uses its own schedule root. It sets the Ethereum chain ID to 31337 and lists line 2 as the open register. The six keys sign a synthetic Ethereum head at slot 436. The [NETWORK reader](network.py) checks the aggregate signature and the Ethereum input root, then rebuilds the account trie from the register address and scheduled code hash. It compares the leaf with the proof in the paid transaction at slot 437. These checks give no evidence of an actual Ethereum block.

The same wallet submits the CALL proposal, approval list and execution at slots 440, 441 and 442. The reader checks the six direct wallet signatures against the proposal ID, action hash and expiry. It matches each distinct signer to an active roster index and counts 540,000 weight. It reconstructs the CALL payload, policy and entry ID, and compares the cumulative outbox root to every signed state. The outbox first contains the entry at height 18. That checkpoint finalizes at head 26, slot 450. The reader leaves the individual state proofs and destination execution to the consumers.

## Checked asset schedule

The [59-block asset history](../fixtures/r19/checked-assets/history.json) adds a twentieth schedule entry. It activates two bridge lines under rule 19 at slot 456. The reader computes the root of the first 19 entries for slots 432 through 455 and the full root from slot 456 onward. The [Ethereum input reader](eth_input.py) reconstructs the account trie for the register, gateway and escrow contracts. It checks three paid account proofs at slot 437 against the head at slot 436.

| Slot | Height | Signed input or checkpoint |
| --- | --- | --- |
| 458 | 34 | A wallet locks 100 units. The outbox contains one MINT. This checkpoint finalizes at head 42. |
| 466 | 42 | The validator processes four limits and a deposit of 100 units. |
| 467 | 43 | The depositor transfers 40 units to a second wallet. |
| 468 | 44 | The validator processes the MINT receipt and a gateway burn of 15 units. The second wallet requests a burn of 15 escrow units. The outbox adds WITHDRAW. |
| 472 | 48 | The checkpoint includes both cumulative outbox entries. It finalizes at head 56. Height 44 never becomes a finalized checkpoint in this history. |
| 482 | 58 | The validator processes the WITHDRAW receipt. The checkpoint finalizes at head 66, slot 490. |

The [asset reader](assets.py) verifies five Ethereum head attestations and reconstructs three event batches. While a head awaits events, its sequence advances before the item enters the accumulator. The reader checks the Ethereum input root on both sides of that change. It also rebuilds both payloads, the entry IDs, their ordered list roots and their sibling proofs from the signed transactions. The event data comes from synthetic heads. These checks do not establish Ethereum receipt inclusion or run the validator's balance accounting. Separate state proofs open the balances.

## Mapped schedule

The local network ID is 32 copies of byte `07`. Ethereum uses chain 31337. Slot zero starts at 1,794,441,600,000 Unix milliseconds, the start of UTC day 20,769. Each slot lasts one hour. Each epoch has two slots. Every slot after the anchor has a block, so heights equal slots here.

| Head | What happened |
| --- | --- |
| 2 | Test handlers wrote MINT, WITHDRAW, CALL and VOID. The cumulative root stays the same through 34. |
| 4, 6, 8, 10 | Two wallets shared a principal. NIC changed, the second wallet left, then it joined another principal. |
| 9 | An authorization revoked one voting key. |
| 10 | The validator finalized height 2 and committed the next roster for slot 24. |
| 12, 14, 16, 18 | Heights 4, 6, 8, 10 finalized in order. This made the next roster commitment final before the handover. |
| 17 through 22 | Blocks included no votes. The earlier votes still advanced finality at 18. |
| 18 through 29 | Height 10 stayed final. A proof for 22 was available before its checkpoint qualified. |
| 24 | The active roster changed from six keys with weight 749 to five with weight 650. Votes for slot 23 still used the previous roster. |
| 26 | Height 22 became justified. |
| 30, 32, 34 | Heights 22, 24 and 26 finalized. Height 34 also announced the next roster for slot 48. |

Only a checkpoint that the trace explicitly finalizes qualifies here. A consumer must match its exact height and root. For example, height 20 never appears in that set. To verify an intermediate block, a separate ancestor verifier would have to follow parent roots back from a finalized descendant and check network, height, slot and schedule throughout.

## Which evidence counts

The [validator's vote processor](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-exec/src/consensus/votes.rs) checks a vote before crediting its first inclusion. A voter must target the chain's checkpoint and use the justified source for the current or previous epoch. Only active keys contribute finality weight. First-day and dormant keys contribute none.

The [FFG transition](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-exec/src/consensus/ffg.rs) processes the epoch before counting the new block's votes. From epoch two it tests both targets against their own rosters. Let W be total weight, X active weight and F first-day weight. Here the strict test is `6 * weight > 2 * max(2 * X, W - F)`. The validator shifts the justification bits and applies four ordered finality rules to the old justified checkpoints. The last applicable rule wins. This trace uses the post-state Finality record. It excludes the unrealized pair the node also computes for fork choice.

The reader pins the anchor, first roster and schedule outside the supplied JSON. For the mapped schedule, the anchor is the test world's labeled root. The initial randomness comes from the test genesis label and network ID. The first roster pin binds the ordered key IDs, accounts, flags and weights through the native Merkle sum tree. Later rosters must match commitments in signed state fields. The handover at slot 24 also requires the finalized commitment at height 10.

The reader rebuilds the primary proposer draw, committee shuffle and vote counts. It checks compressed BLS signatures for proposals, randomness reveals and aggregate votes. It reconstructs the block context, body and transaction history roots, opens the 18 state words and checks parent links. The Rust counts, justification bits and checkpoints serve as comparison outputs. The extra uncompressed point coordinates support Ethereum tests. Python uses the compressed native bytes.

## Mapped state and limits

The [asset proofs](../fixtures/r19/finality/assets.json) open the two lines, contracts, listings, transfers, balances and entries at heights 2 and 4. The validator checks 100 native units locked and 15 representation units held for withdrawal. All four entries have proofs against the same list root. Their deadlines follow this clock and therefore differ from the standalone outbox example. The two synthetic Consumed logs run on a copy of height 4. The validator accepts each once, refuses duplicate credit and checks the bridge accounting equations. This side branch assumes delivery and supplies no Ethereum inclusion proof.

The [identity seed](../identity/r19/state.rs) and [outbox seed](../outbox/bridge_seed.rs) apply state changes inside the test world's execution callback. The exporter verifies each StateProof against the corresponding block root. Identity proofs at height 22 repeat the binding, principal and REP reads for the recovery test. The Python reader leaves individual state openings to the consumers.

The local clock maps `Rules::rule19_devnet` over test parameters and carries earlier vesting values for settlement. Both entries begin at slot zero. The validator rejects this as a release schedule. The fixture records both diagnostics in `rules.scheduleFaults`, covering the invalid rehearsal profile and 46 registered keys without a value. The mapping and test-only LIVE lines are explicit inputs. The test assumes NETWORK approval. It applies no daily TDH export.

These blocks use the validator's test world, block codecs and [commitment builder](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-block/src/frame/commit.rs). The callback writes have no signed user transactions in the body. A node cannot reproduce them from the block bytes alone. The reader assumes valid execution and key registration and handles one primary-proposer chain with full committees or omitted votes. It does not choose among competing forks.

A live reader would need an independently authenticated starting state, valid schedule, key registration and possession evidence, and retained headers, bodies, roster lists and state witnesses through every handover. It would also need rules for missed slots, backups, partial participation, conflicting histories and checkpoint renewal. The [proof endpoint](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-api/src/api_mode/reads.rs) can bind a record to a block when the header fields are available. A finality label alone supplies none of the intervening vote history.
