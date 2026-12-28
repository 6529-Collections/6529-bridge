# Local trials 06 and 07

This is the 2,000- and 4,096-seat extension of [the 1,000-seat prefix](../small_prefix/README.md). It inherits the fixed synthetic chain 31337, bootstrap requirements, eight stateless contracts, creation-pinned roster store, signed slots 280 through 287 and original finality assumptions. Only the old electorate authorizes the incoming roster. New keys or accounts and inactive or first-day rows remain outside the successor reweighting profile. The output is the finalized checkpoint at slot 264 and a separate signed parent at 287.

## What changed

| Seats | Pages per day | Page witnesses | Slots per signature batch | Calls through the second roster |
| ---: | ---: | --- | ---: | ---: |
| 2,000 | 63 | 256 bytes for 32 rows, 216 bytes for the last 16 | 2 | 140 |
| 4,096 | 128 | 296 bytes for every 32 rows | 1 | 275 |

At 2,000 seats the 63rd page has no sibling at width 32. The proof omits that sibling, matching the native promotion of an unpaired subtree. Its fixed length is valid only at offset 1,984. All other offsets use six siblings. At 4,096 every page has seven siblings. Both days verify the exact original weighted roots using all rows. The second day transmits weights and recovers the original membership from the first day.

At 4,096 seats the earlier unsplit complete used 15,961,355 gas before refunds, leaving 38,645. This build separates the final signature and state verification from publication. The input to complete is unchanged. The output is now a byte string containing the checked terminal result. The window records a digest binding that exact result, its own address, the bootstrap and current head. A distinct mapping prevents treating an intermediate proof as a terminal result. Before publication the slot and incoming authority remain zero and latest still refuses. Any sender can recover a lost terminal output by simulating complete against the same tip. Repeating this step before publication incurs another charge and leaves the result unpublished. The publish call consumes the matching terminal receipt and writes the authentic finality, targets, mixes and participation. The original proof receipts remain in storage and are invalidated by the head change. This experiment assumes one branch with no rollback.

## Verification

Both clean builds reproduced all ten bytecode pairs per size. The two Prague preflights matched fresh reproductions in all 415 transactions, including exact inputs, senders, destinations, deployed runtime digests, event hashes and gas. The earlier ordered journals use different addresses. Each comparison therefore matches the original three constructor arguments, the prepare, resume and complete inputs and senders, and the six decoded controller events. All 42 shared function selectors match. At 4,096 the comparison separately checks the new complete return type and publish method. Each profile refused all eight helper substitutions, plus 24 local tests of proposal substitution and incorrect RANDAO and vote point lengths. The additional controls use eth_call and are excluded from paid totals. The 4,096-seat rehearsal tested publication before completion, with an intermediate payload, with one changed terminal byte and after publication. Only the exact checked result submitted by a different relay succeeded.

For independent execution-specs checks, the eels module binds every retained prefix receipt to its corresponding input, caller, target, log digest, chain state continuity and exact compiled artifact. It recomputes state charges from code, accounts and new slots and checks the 16 million cap before refunds. It compares finalized checkpoint bytes, slot, height, grant and signed head directly to the previous ordered replay and compares plan, source pin and authorized roster to the local preflight.

## Measured prefix charges

The execution-specs revision was `16898000911c1e3caa57be08509536c10ae92d3e`. These results cover the prefix only, through the new roster. They exclude subsequent role assignments, SHS duties, application reads and negative controls. The charge per state byte was 1,530. Each deployment includes all new contracts and slots.

| Seats | Accepted calls | Total input bytes | State gas | Gas charged | Peak gas before refund | Remaining at peak |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2,000 | 140 | 627,623 | 693,498,510 | 798,069,581 | 15,317,647 | 682,353 |
| 4,096 | 275 | 1,196,847 | 1,305,527,580 | 1,515,954,349 | 15,608,391 | 391,609 |

Both peaks were the BlsWindow constructor, with 21 slots in each case. For 2,000 seats, prepare consumed 11,190,801 and complete consumed 13,705,836 before its refund. For 4,096 seats, prepare consumed 13,864,302. The six resume calls each stayed below 8,410,000. Complete used 8,885,331 with zero logs, latest unavailable and authority still zero. The 2,212-byte publish call used 7,916,809 before refund and 7,905,193 after refund. Combined they cost 16,790,524, an increase of 840,785 over the original completion charge. The separate transactions preserve headroom within the 16 million limit.

The replay evidence is under each size's `eels-summary.json` and `reproduction/comparison.json`. The corresponding independent step ledgers are `fork-model/small-pages/run2k01` and `run4k01`.

## Reproducing the measurements

The frozen reference is the applicable reweight-prefix work tree with all 30 files hashed as a unit. The two build JSON files here pin creation bytecode and runtime templates. Actual deployed runtime hashes are recorded in each result. Scratch under `../finality/wide-small-prefix/n2000` and `n4096` contains the derived Solidity tree, compiler artifacts and unsigned replay evidence.

Set `BRIDGE_SHS_ARCHIVES` to the directory containing the sealed seat archives and their `old-openings-279` companion directory.

From the trial root the fresh-tree sequence for each size is `research.wide_small_prefix.split SIZE` then `research.wide_small_prefix SIZE` through the local Python interpreter. Reproduce and compare with `research.wide_small_prefix.split SIZE --wide-prefix-rebuild` followed by `research.wide_small_prefix.compare SIZE --wide-prefix-rebuild`. The fixed journals are required for the comparison. `research.wide_small_prefix.eels SIZE` reads the corresponding independent ledger and writes the checked summary. Only these two exact sizes are covered. These commands need only the frozen inputs. They make no new signatures, public deployments or payments.

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
