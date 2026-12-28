# Old BLS checkpoint from the final eight signed blocks

This local experiment compares a direct link to the [1,000-seat replay](../thousand_prefix/README.md) and the [larger replays](../many_prefix/README.md). Both approaches start at the same independently pinned synthetic genesis. They agree on the finalized root at height 264, the signed tip at 287, and the ordered incoming roster. The direct contract verifies the eight signed blocks from 280 through 287. Validator execution remains responsible for the intervening history.

## Evidence

1. The [builder](build.py) retains each full replay's exact SeatBook, NativeEvidence and NativeBody bytecode. The same genesis-authorized weighted list supplies the old public keys and weights. The helper creation programs are hash-checked and the window itself creates them. No sender can appoint an electorate.
2. The [proof helper](ShortProofs.sol) recomputes the selected checkpoint E at 264 and the parent P at 279 from their field hashes and state commitments. Three [native history proofs](../../test/r19/state/NativeHistory.sol) link genesis to E, E to P, and the 272 checkpoint to P. The proof helper checks both checkpoint records under P. These history proofs alone establish no finality.
3. State openings at P supply the exact finality record, the participation sets for epochs 33 and 34 and the three RANDAO mixes for epochs 32 through 34. The replay checks both carried tallies against the old list. It applies the native epoch step before counting the late inclusion at 280. The resulting checkpoint must be E. The complete finality record must agree with the signed state at 280.
4. The signed block T at 280 must extend P. All eight proposal signatures, reveals, commitments, parents, clocks and aggregate votes use the prior authorized list. Each vote names the preceding signed head. The first completes epoch 34. The remaining seven must endorse T from the 272 checkpoint. The epoch 35 tally starts at zero. Every contributing public key has its own checked index, with one weight per index.
5. Before granting authority, the verifier checks the finality and both participation records at 287. The old epoch must already have enough support to justify T under the native weighted test. A hypothetical epoch step checks sufficiency without importing 288. The published checkpoint remains E, with 287 as a signed successor. The incoming roster can open only after this publication.

The [window methods](WindowMethods.sol.in) split the evidence into bounded transactions. Preparation records a hash scoped to the contract, bootstrap, prior tip and exact evidence. Intermediate calls leave the published state and incoming authorization untouched. Other callers can reproduce the return data with the original public inputs. They can continue the same path or prepare another path. A rejected completion leaves the earlier work usable. The simulation replays with different senders and checks refusals for swapped openings, wrong-block proofs, identity ancestry, altered intermediate bytes, premature opening and completion, wrong frame order, prior list substitution and stale completion.

## Reproduction

Use the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1 and cached Solidity 0.8.37. Run offline in the checkout root with the frozen synthetic predecessor archives, matching companion JSON files and new external work directories. The [companion reader](__init__.py) checks the separate digest, signed archive and profile hashes, parent fields, expected key order, values and exact proof bytes. The companion provides public state paths and has no authority of its own.

```sh
python -B -m research.short_prefix "$ARCHIVE05" "$COMPANION05" "$WORK05" 1000
python -B -m research.short_prefix "$ARCHIVE06" "$COMPANION06" "$WORK06" 2000
python -B -m research.short_prefix "$ARCHIVE07" "$COMPANION07" "$WORK07" 4096
```

Each run starts a fresh chain 31337 and uses development accounts for zero-value transactions. Results are in `receipts.json` and `summary.json`. In Python use `build(work, seats=1000)` to obtain the artifact directory and `install(lab, archive, companion, seats=1000)` with a fresh [Lab](../../tools/r19/shs_cost.py). The result and BlsWindow duty getters match the full replay. The contract does not expose a general block relay. Its compact authorization rule applies only to the stated eight-slot epochs, exact committee coverage, unbroken block sequence and old-day realization.

## Local Prague measurements

These totals include deployment, helpers, both complete lists and all accepted submissions. The narrower link figures include only preparation, resumption and completion. Simulated refusal checks use read-only calls outside the receipt totals. No inference about a different fork's state costs follows from these figures.

| Seats | Receipts | Total input bytes | Full replay gas | Direct gas | Reduction | Largest charge |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 21 | 542,817 | 736,372,506 | 149,811,862 | 79.66% | 10,104,746 |
| 2,000 | 39 | 992,689 | 1,307,412,882 | 281,204,540 | 78.49% | 10,111,719 |
| 4,096 | 75 | 1,938,203 | 2,536,989,015 | 557,319,282 | 78.03% | 12,278,379 |

| Seats | Frames per call | Link calls | Link input bytes | Link gas |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 4 | 2 | 38,888 | 19,623,384 |
| 2,000 | 2 | 4 | 45,360 | 33,965,953 |
| 4,096 | 1 | 8 | 62,400 | 65,063,299 |

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
