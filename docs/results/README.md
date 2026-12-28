# Bridge test results

## Checkpoint publication

The [one-transaction trial](continuation.md) advanced the verifier from block 296 to block 304 with 4,096 synthetic validator seats. Both proofs below used the same installation with 16 pages of fixed data. The gas figures come from Anvil on chain 31337 under Prague rules.

| Prover | Time to produce the proof | Transaction input | Publication gas |
| --- | ---: | ---: | ---: |
| Cold start | 4,770.048 s | 124,876 bytes | 4,996,060 |
| Reused 64 verified jobs | 4,616.165 s | 123,884 bytes | 4,956,290 |

Each run used eight logical CPUs and peaked at 60.35 GiB of committed memory. The clock stopped at proof completion. Ethereum inclusion and finality take additional time. Installing the verifier cost 92,559,649 gas and accepting block 296 cost another 7,015,680 gas. The publication column covers the next update and its delivery record. Applications pay separately for state reads.

## Auction timing

The cold run exceeded the original proving budget by about 330 seconds. In the [earlier auction model](continuation.md#when-can-the-auction-start), bidding opens as soon as the last required evidence arrives, 7,200 seconds after block 304. A 600-second auction leaves time for the winner to commit the output at second 12,600, before the cutoff at 14,100. The relayer must deliver before second 14,400.

That calculation uses the trial's 300-second slots. The [settlement tests](../../research/paid_relay/SETTLED.md) use prepared proofs and simulated clocks. The [test inventory](checks.md) records suite results and skipped checks. The [review guide](../audit/community-review.md) explains how to check the assumptions.

## Earlier experiments

The two-transaction measurements and related experiments use commit `ac5fa34fd4e424ba83bb7a9227f717bc6005de7e`. The Keccak trial assumes native finality at height 264, valid role grants and enough honest voters executing the target state. The [security policy](../../SECURITY.md) rules out custody of real funds.

## Proving time

| Experiment | Measured work | Limit |
| --- | --- | --- |
| [Full run](../../research/paid_relay/STOPWATCH.md) | 4,770.048 seconds to prove, 4,770.190 through local acceptance. One operator used eight logical CPUs and peaked at 60.35 GiB of committed memory. | One run with 4,096 synthetic seats and 408 jobs. Height 296 and the verifier were already installed. The scheduled budget allowed under 4,440 seconds to prove. |
| [Worker comparison](../../research/paid_relay/BONDED.md) | Two processes with four threads each averaged 54.023 seconds for nine proofs. | The estimate of 42 minutes and 12 seconds extrapolates from that sample. |
| [Range verifier](../../research/paid_relay/SETTLED.md) | The last two stages took 423.641 seconds on eight CPUs. | The 3,961.609 second total includes earlier archived work. |
| [Shared table](../../research/paid_relay/PAYOUTS.md) | Setup and both final proving steps took 472.156 seconds including shutdown. | This reused inputs from earlier stages. |

The [raw timings](../../research/paid_relay/timing20.json) index the [job list](../../research/paid_relay/proving_jobs.json). The list refers to an earlier 125,364-byte proof. Use the [126,004-byte proof](../../research/paid_relay/height304.bin) for the cold run. The [second run](continuation.md) measured the cost of reusing 64 previously verified jobs.

## Publication costs

These [Anvil](../../research/indexed/replay.py) receipts cover height 296 to 304 on local chain 31337 under Prague rules. The update column includes preparation and confirmation. Count installation and the first checkpoint separately. Application reads, rejected calls and native fees cost extra.

| Experiment | Installation gas | Height 296 gas | Update gas |
| --- | ---: | ---: | ---: |
| [Integrated gate in the wallet trial](../../research/paid_relay/SETTLED.md) | 58,134,228 | 6,632,115 | 5,504,087 |
| [Compact input with earlier proof](../../research/paid_relay/BONDED.md) | 60,502,644 | 6,460,522 | 5,342,558 |
| [Compact input with fresh proof](../../research/paid_relay/STOPWATCH.md) | 60,502,644 | 6,460,522 | 5,357,120 |
| [Eight ordered pages with fresh proof](../../research/paid_relay/STOPWATCH.md) | 60,015,381 | 7,181,529 | 5,296,368 |

Compare the last two rows to isolate the change on the same proof. The eight-page route saved 60,752 gas per update in this example. Installation plus height 296 cost 233,744 more. The trial measured one repeat.

The [route comparison](../../research/indexed/README.md) covers unpaid publication. Compare the [choice](../../research/indexed/choice.json) and [cached](../../research/indexed/cached.json) manifests. Earlier [checkpoint and application costs](../r19/state-costs.md) use different histories. The [annual model](../r19/stock-costs.md) projects costs under assumed gas prices.

## Funding and payouts

* The [funding model](../../research/paid_relay/NETWORK.md) splits the free reserve across six daily windows. The [native arithmetic cases](../../research/paid_relay/issue_vectors.json) give the inputs and expected amounts.
* [Settlement](../../research/paid_relay/SETTLED.md) follows the 380 bid. Success paid the prover 200 and the courier 180 in test $6529. Accelerated buyers recovered 186, 124 and 310. Missing evidence left funds locked. The separate Validator trial checked signed spending and restarts against synthetic Ethereum headers.
* [Bonded bidding](../../research/paid_relay/BONDED.md) added a bond of 3 and rewards for proving failure.

## Verification and accounting

| Question | Evidence and limits |
| --- | --- |
| Can a competing relay change an accepted result? | [Relay races](../../research/indexed/STATE-MACHINE.md), [recovery](../operations/README.md#recover-from-interruptions) and [publication mutations](../testing/publication.md) check pending state, duplicate calls and event fields. |
| Can a reader distinguish absence from an outage? | [Published roots](../../research/indexed/READ-PATHS.md), [archive fallback](../../research/indexed/ARCHIVE.md) and [SDK tests](../../sdk/TESTING.md) cover reads and refusals. |
| Which verifier paths ran? | [Bytecode coverage](../testing/keccak.md) and [recorded thresholds](../../research/indexed/coverage_floors.json) distinguish instructions, lines and conditional outcomes. The Keccak module reached all 124 mapped start lines but only 240 of 272 conditional outcomes. |
| Do balances reconcile? | [Native payments](../../research/paid_relay/PAYOUTS.md) and [asset accounting](../../formal/README.md) |
| Which histories carry authority? | The [signed decision](../../replay/README.md), [identity observation](../../identity/README.md) and [asset model](../../native/README.md) are independent. The [Validator histories](../r19/README.md) and [Sepolia pilots](../r19/sepolia.md) also use synthetic inputs. |

## Repeat the local checks

Follow the [offline setup](../../research/indexed/README.md#run-locally). From the repository root, check the timing record, replay the saved proof and run the compact payment cases.

```sh
python -B -m research.paid_relay.timing20
python -B -m research.paid_relay.clock20
python -B -m research.paid_relay.bond_run --compact
```

The [checkpoint workflow](../../.github/workflows/checkpoint.yml) lists the wider suite. Fresh proving needs the original job directories and program table. The signed native comparison needs the matching Validator checkout, fixtures and logs.

The [rule index](../spec/README.md) lists three gaps in the evidence. The tests assume the starting state, cover only selected gaps between checkpoints and leave worker costs under real demand and competition open.

[Documentation](../README.md)
