# Validator departure and roster activation

One real departure on the six-node synthetic network changed both membership and weights. The old validators finalized the new list before it took over. An Ethereum contract checked the change in one local transaction. A separate, earlier change on this same history missed the deadline. The bridge correctly stopped there when starting at genesis.

## First change, from genesis

The offline source contains 2,940 signed blocks, 1,886 native vote items, 361 finalized records and 69 skipped slots. SHA-256 of the signed history, with an eight-byte big-endian length before every block, is `8ddc17720b79089904701a62023743e4fc4cedde4aaec4d0daa54df64d857032`. The [refusal test](../../test/r19/native/TurnRefusal.t.sol) uses the first 247 blocks. Its independently fixed bootstrap is `0xc2759b6ea1882790ea891971fc4138c3fd48477ac4e0fad1f078370477793bce`.

| Slot | Height | What the source recorded |
| ---: | ---: | --- |
| 264 | 230 | The old list announced the next roster for slot 288. |
| 287 | 246 | Finality reached epoch 31 at slot 248. No next roster was present there. |
| 288 | 247 | A vote from slot 287 carried over. Only epoch 32 at slot 256 became final. |
| 296 | 255 | Epoch 34 at slot 272 became final with the new voters participating. |

An announcement lets a relay open the next ordered list. It cannot authorize it. The old electorate alone did not finalize a block containing that commitment in time. Using new votes to certify the choice of new voters would be circular. The reference verifier refused height 247 with `UnknownRoster`. The two-block batch rolled back. The same caller retried 246 alone successfully. A second caller, `0xB02`, tried 247 alone and received the same refusal. The old final result remained available.

This is a real availability constraint. Replaying an internally valid extension from slot 256 does not select a unique subsequent branch. One possible native rule would derive the next roster deterministically from an earlier finalized snapshot and defer later changes to another period. That requires a native protocol decision, including the exact eligibility and lease clocks. The experiment made no such change.

## Later removal, from a separate explicit start

The participant last voted at slot 91, included at 92. Its seven-day lease ended at slot 2,107. The parent slots used by the two fixes were 1,991 and 2,279. Lease expiry uses parent time and expires at equality. Activity uses the fix time with a different equality rule. An inactive entry still contributes to total weight while it remains listed.

| Roster | Entries | Total | Active | First day | Strict minimum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Day 20753 | 6 | 128,553 | 112,066 | 0 | 74,711 |
| Day 20754 | 5 | 123,483 | 123,483 | 0 | 82,323 |

The removed entry had 16,487 inactive weight. Each of the five continuing participants changed weight. The old final block at height 2,211, slot 2,280, authorized the new list. Its finality was visible at 2,227, slot 2,296. The list became effective at **slot 2,304**, height 2,235. That first block included a vote from slot 2,303 with old weight 24,540. The next vote used the new day and weight 18,930.

The [compact test](../../test/r19/compact/CompactLink.t.sol) starts at 2,139 with bootstrap `0x204eda5747f68f740f793255ee904ea00b0e92fcc69f25515312af4ecb54f7f3`. It checks both links and publishes only 2,251. The justified targets received weights 87,526 and 92,261 respectively. Omitting the old evidence, substituting an old weight, or repeating the update failed. The start is an explicit test assumption. It does not repair the first gap or imply permission to replace a production checkpoint.

| Local update | Gas | Input bytes |
| --- | ---: | ---: |
| 2,139 to 2,251 directly | 15,250,305 | 76,868 |
| 2,139 to 2,211 | 8,952,486 | 41,284 |
| 2,211 to 2,251 | 6,449,508 | 35,716 |

A separate run started immediately after the gap at height 247 with bootstrap `0xaebe2a6fdb167291851fc71c94e4292a2db61534dcdc1c07a95ff7fb27c490a5`. It checked all nine remaining handovers on the way to 2,891. Ten updates used 76,856,610 gas. Installing the verifier and reader added 11,179,198. The old validator set authorized each change eight slots before use.

## Repeat offline

The tests use included public synthetic data. The optional regeneration commands take the complete `proofturn` vote export and the native state openings from that same signed history. The initial number is a height. Each following argument is a transaction containing one or more epochs.

```sh
forge test --offline --match-path test/r19/native/TurnRefusal.t.sol
forge test --offline --match-path test/r19/compact/CompactLink.t.sol
python -B -m tools.r19.turn_refusal proofturn fixtures/r19/native/turn-refusal.abi
python -B -m tools.r19.compact proofturn openings 2139 285 290 --output fixtures/r19/compact/turn.abi
python -B -m tools.r19.compact_cost proofturn openings 2139 285,290
python -B -m tools.r19.compact_cost proofturn openings 2139 285 290
python -B -m tools.r19.compact_cost proofturn openings 247 69 105 141 177 213 249 285 321 357 370
```

The [cost report](state-costs.md) separates receiver expenses and relay revenue, including the cost of a failed competition.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
