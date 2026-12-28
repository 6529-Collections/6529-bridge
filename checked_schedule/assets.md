# Two test assets on one signed history

The [asset history](../fixtures/r19/checked-assets/history.json) covers 59 blocks from slot 432 through 490. The validator executes a signed lock of 100 test currency units, a transfer of 40 test ETH units and a withdrawal of 15. The two routes each end with 85 units outstanding. All amounts count base units. Transaction fees use the signing wallet's currency balance and appear separately as `feePaid`.

## Reproduce the blocks

Use the [checked schedule setup](README.md) and run `python checked_schedule/rebuild.py CHECKOUT --assets` from the bridge root. The [asset exporter](assets.rs) uses the same genesis inputs, test wallets, vote rules and seven earlier blocks as the identity run. The schedule changes the history. Compare roots only within one run.

Rule 13 sets the Ethereum chain ID to 31337. Rule 18 lists the closed register, gateway and escrow as lines 1, 3 and 4 with roles 6, 5 and 4. Each address repeats its line number as a byte 20 times. The schedule pins the three runtime hashes. The gateway creates the token at nonce one.

The validator accepts the 20 schedule entries under its explicit Rule Set 19 devnet profile. The first 19 entries activate one version per day. The last entry keeps version 19 and sets the two asset lines after the validator has verified their listed contracts. Until slot 456 the state commits to the earlier schedule prefix.

## Follow a proof

| Native slot | First slot recording finality for that checkpoint | Evidence |
| --- | --- | --- |
| 456 | 464 | Admission records for the gateway, escrow and register |
| 458 | 466 | Wallet 4 locks 100. The MINT entry names the Ethereum address repeating byte `11`. |
| 472 | 480 | The native lock holds 85. The burner has 15. The withdrawal hold contains 15. |
| 482 | 490 | The withdrawal hold is absent. Wallets 3 and 4 hold 60 and 25 test ETH units. The validator records 15 units burned. |

Wallet numbers start at zero. The [Ethereum input helper](asset_escrow.rs) supplies signed head attestations and event items. At slot 436 a head commits to a three-account Ethereum trie. Three signed transactions at 437 prove the accounts. The empty head at 450 advances coverage.

At 465 the validators attest the two lines' limits and wallet 3's deposit. Slot 466 credits 100. Wallet 3 transfers 40 to wallet 4 at 467. At 468 the validator processes MINT consumption and a RETURN of 15 from the Ethereum address repeating byte `22`. In that same block wallet 4 burns 15 test ETH units for withdrawal. Slots 481 and 482 attest and process its consumption.

The JSON field `mint` opens the single entry at 458. The two entries in `entries` open the cumulative list at 472. The pending mint record has gone by then. Its original ID still forms the sibling for WITHDRAW. Under `blocks[50].proofs`, `holdProof` proves the cleared hold's absence. The other balance proofs at that slot prove membership.

## What the signatures cover

The validator checks signed transactions, proposals, votes, Ethereum head attestations, account proofs and event delivery. The exporter supplies synthetic Ethereum observations and test keys. It assumes the stated Ethereum head and event roots, without Ethereum consensus or receipt proofs. The schedule is local and the validator roster consists of six test accounts. This history establishes no authority over live assets.
