# Resuming an update with a second relayer

**The local verifier went from genesis to height 4,895 with one change visible to applications.** Two test accounts alternated. They prepared 17 changes of daily voting weights. The last transaction published the requested state. The two paths agreed on the final root. The work still grows with the number of daily changes.

This is the synthetic `prooflive` run, with six native BLS keys, 300 seconds per protocol slot and two seconds per slot on the test machine. It spans the 18 rules in its test schedule. No assets, extra signatures, trusted relay or off-chain approval enter the test.

## State available to applications

An application pins its verifier and bootstrap. It reads [`latest()`](../../test/r19/state/IStateBridge.sol), checks the block, applies its own policy to the native time and verifies the requested record. [StateFacts](../../test/r19/state/StateFacts.sol) refused the new opening during preparation and verified it after publication.

* [RecoveryLink](../../test/r19/compact/RecoveryLink.sol) and its 30-second variant `RecoveryClock` retain a single published state A. The scope binds the destination chain and address, bootstrap and **all fields** of A.
* For a handover, `prepare` takes the current scope and one link. The [ordinary compact verifier](../../test/r19/compact/CompactLink.sol) checks ancestry, the old roster, the native finality record, the exact signed suffix, its votes and the committed successor. The first step starts from A. Later steps start from the authenticated preceding day.
* `progress(day)` identifies the exact predecessor height, its block root and the incoming roster root. `installed(day)` identifies a cached list. A cache hit alone confers no authority. Preparation can emit `Realized`, `Justified`, `Authorized` and `Prepared` as evidence of internal checks. It leaves the public `authorized(day)`, `latest()` and `publishedThrough()` unchanged. Use only `Advanced` followed by a read of the published state to identify an application update.
* Anyone can submit the next proof. No one reserves the path. The final `advance` input is the 32-byte scope followed by the ABI encoding of one `Link[]` with one element. It authenticates the requested E from the verified predecessor for E's day and publishes E. Direct updates remain possible from the current published range throughout the work.
* A shorter publication changes the scope. Old intermediate results disappear from `progress`. A replacement relay can reuse verified lists but must prove its path from the new A. A failed final transaction leaves the earlier preparations available for retry.

The [SDK rehearsal](../../sdk/README.md#resume-recovery-after-an-outage) used three callers and tested a shorter update in the middle. No caller receives an automatic reward here. A prover bidding for a checkpoint must account for preparation costs and interrupted work. preparation must also cover those costs and consider interrupted work. Paying the last caller alone leaves the other operators exposed.

## Measured outage recovery

These are local Prague receipts. Gas includes transaction overhead. The duplicate column prices a different account sending each successful payload again. The EVM reverted those transactions without logs. Totals for the successful path exclude these optional losses and deployment.

| Elapsed source time | Published height | Preparations | Successful calls | Gas | Input bytes | Duplicate gas |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 day | 288 | 1 | 2 | 14,471,382 | 68,552 | 2,047,580 |
| 7 days | 2,015 | 7 | 8 | 64,904,752 | 304,864 | 9,245,980 |
| 17 days | 4,895 | 17 | 18 | 149,476,378 | 697,928 | 21,398,360 |

The proof reader used 2,074,245 gas and 9,372 input bytes to deploy. The verifier used 9,549,320 gas and 47,406 bytes. Across 17 days, preparation cost 142,437,624 gas and publication cost 7,038,754 gas. The largest call cost 8,636,082 gas. At an assumed 5 gwei, successful calls total 0.74738189 ETH. Running the same case again gave the same gas, bytes and final root. After the eighth handover, a new proof builder reconstructed the identical ninth input in 369 ms from the public archive and the verifier's progress. Each builder used its own local cache.

### Comparing the same published endpoint

| Path | Successful gas after deployment | Visible updates | Final height |
| --- | ---: | ---: | ---: |
| Full replay including 18 lists | 3,224,582,461 | 611 | 4,895 |
| Compact links, publishing each step | 145,315,433 | 18 | 4,895 |
| Compact links, one publication | 149,476,378 | 1 | 4,895 |

The full relay consumed the stable blocks through 4,911 to observe finality at 4,895. The compact path also needed a later signed endorsement through slot 4,920, in the retained suffix. All paths used the same recorded branch. The compact experiment authenticated a narrower class of native finality histories. Its savings rely on ordinary Validator execution and an honest validating participant in the counted endorsements. A configured anchor, schedule, old roster, authenticated enrollment and available native evidence remain necessary. An incomplete [handover](roster-turn.md) stops the path.

The 18-day calendar bounds these contracts. One-month and one-year costs in the [cost model](stock-costs.md) are projections. A longer history needs authenticated schedule continuity and a policy for old trust anchors. Nothing here extends an expired trust assumption.

## Reproduce the checks

The [signed fixture](../../fixtures/r19/compact/recovery/prooflive.abi) contains the shorter genesis to 264 to 552 to 576 case. The [contract tests](../../test/r19/compact/RecoveryLink.t.sol) need no live source.

```sh
forge test --offline -j 2 --match-path 'test/r19/compact/RecoveryLink.t.sol'
python -B -m unittest tools.r19.recovery_cost_test
```

For the long cases the [local driver](../../tools/r19/recovery_cost.py) requires the full synthetic native export and compact openings. The SHA-256 of the signed history is `4e98a937213614da1836a73335926863c1d71715d3a3af29efc470c18e6d2c73`, using an eight-byte big-endian length before every block. Its deployment pin is `0x7775db279f0758843f43b8f50d30ee644b554b77f40cd765ff8fbb94c249a4b9`. The final block root is `0xcb5752743cf00600cac125065e2d8908ed8958064a078c2105faf27e433f2fea`. Here `ROWS` and `OPENINGS` name the two local input directories.

```sh
python -B -m tools.r19.recovery_cost "$ROWS" "$OPENINGS" 0 33 36 --restart-after 1 --price-duplicates
python -B -m tools.r19.recovery_cost "$ROWS" "$OPENINGS" 0 33 69 105 141 177 213 249 252 --restart-after 4 --price-duplicates
python -B -m tools.r19.recovery_cost "$ROWS" "$OPENINGS" 0 33 69 105 141 177 213 249 285 321 357 393 429 465 501 537 573 609 612 --restart-after 8 --price-duplicates
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
