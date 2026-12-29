# Publishing block 304 in one transaction

The verifier had already accepted block 296. For the same 4,096 synthetic validator seats, the relayer published block 304 for **4,956,290 gas** with 16 pages of fixed proof data. Installing that verifier cost **92,559,649 gas** across several transactions. Accepting 296 cost another **7,015,680 gas**.

All three proofs fit this installation. The largest cost 4,996,060 gas, only 3,940 below the target. A different proof can exceed it. The trial covers one step from 296 to 304. These numbers cannot price an arbitrary jump, a roster change or a first deployment.

## What the transaction does

The gate verifies evidence of native finality, publishes a root and records which address delivered the proof. It leaves the underlying records on 6529chain. Applications can share this checkpoint and pay separately to [check a record](../overview.md). No rating, token transfer or native payout enters the update cost.

The [earlier verifier](../../research/paid_relay/STOPWATCH.md) needed two transactions. The [new reader](../../research/paid_relay/carry21.py) uses work that the verifier already checked for block 296.

1. Publication of 296 required evidence through 320. The gate saves the voting state, history tree peaks, randomness, assignments, last duty batch and state fields under the prior claim identifier. Block 320 already reports 304 as final. The gate still needs evidence that the native voters supported 320.
2. The relayer supplies the next assignment and eight frames from 321 through 328. The reader reconstructs the history commitment as each frame arrives. It uses the saved batch at 320 and checks the new statement against the proof covering 4,626 signed duties.
3. The gate publishes 304 and records delivery in the same transaction. A second sender who repeats the bytes pays for a failed transaction.

The reader depends on the first verification, including its treatment of participation and randomness. It does not reopen the old state paths on each update. The trial assumes a previously finalized block 264, authorized role keys and enough honest voters executing the target. The verifier checks a subset of the native transition. See the [review questions](../audit/community-review.md) before drawing conclusions about a live chain.

## Installation cost and savings per update

The [receipts](../../research/paid_relay/updates21.json) come from Anvil on chain 31337 under Prague rules. Each cell gives gas for one successful update. Each run starts from the same accepted parent for that installation. The three columns use proofs of the same target with different bytes.

| Fixed pages | Installation gas | Archived proof | Cold run | Returning prover |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 63,076,841 | 4,998,030 | Skipped | 4,977,960 |
| 16 | 92,559,649 | 4,976,300 | 4,996,060 | 4,956,290 |
| 32 | 151,537,901 | 4,954,540 | 4,974,360 | 4,934,560 |
| 128 | 505,546,873 | 4,911,110 | 4,931,140 | 4,891,130 |

Add 7,015,680 gas for 296 to each installation. With 16 pages the total through the returning prover's update was **104,531,619 gas**. The 128-page installation saved 65,160 gas on that update at an extra 412,987,224 gas up front. At update 6,339 the 128-page installation overtakes the 16-page installation. At that point **32 pages still save 78,706,202 gas over 128 pages**.

For each installation that accepted both measured proofs, the [lifetime calculation](../../research/paid_relay/lifetime.py) adds installation, initial publication and the returning receipt multiplied by the number of subsequent updates.

| Subsequent updates | Lowest cumulative gas |
| ---: | ---: |
| 1 to 2,714 | 16 pages |
| 2,715 to 8,151 | 32 pages |
| 8,152 or more | 128 pages |

Each row assumes one installation lasts for the entire period and every update costs the same as the returning receipt. Switching installations incurs a new setup cost. These thresholds compare initial choices.

The cold proof with eight pages required 125,420 bytes. The runner skipped it because it exceeds the trial's 125,000-byte input limit. Its calculated gas floor was 5,017,820. It has no receipt.

### Where the bytes went

The sender omits proof siblings the verifier can read from the fixed program tree. The [encoder](../../research/paid_relay/atomic21.py) restores the original proof and checks every byte before submitting. Each call adds 3,316 bytes of native evidence and a four-byte selector to the remaining proof. Here are the lengths for the 16-page installation.

| Input | Original proof bytes | Proof bytes sent | Total bytes sent |
| --- | ---: | ---: | ---: |
| Archived | 125,364 | 121,044 | 124,364 |
| [Cold](../../research/paid_relay/height304.bin) | 126,004 | 121,556 | 124,876 |
| [Returning](../../research/paid_relay/repeat304.bin) | 124,596 | 120,564 | 123,884 |

All 11 successful receipts reached the Prague gas floor for their input. Reducing execution alone would leave that bill unchanged. With the cold proof and 128 pages, the earlier two calls took 127,944 bytes and 5,272,847 gas. One call took 123,244 bytes and 4,931,140 gas. The difference includes the move to one transaction and the change in how the reader uses earlier work.

## How long the proof took

One operator used eight logical CPUs and the same proving program in both runs. The [returning prover](../../research/paid_relay/repeat21.json) already held 64 verified jobs locally. It checked them and ran the other 344 jobs. Both runs peaked at 60.35 GiB of committed memory. The times start before reading the signed inputs.

| Measured step | Cold seconds | Returning seconds |
| --- | ---: | ---: |
| Read the inputs and plan the jobs | 14.030 | 7.771 |
| Compute or check the first 64 jobs | 346.598 | 2.439 |
| Run the next 337 jobs | 1,936.451 | 2,049.253 |
| Finish the last seven jobs and check the files | 2,472.970 | 2,556.702 |
| Total through proof completion | 4,770.048 | 4,616.165 |
| Total through local acceptance in two calls | 4,770.190 | 4,616.329 |
| Total through local acceptance in one call, 128 pages | No timed run | 4,616.611 |

The two-call comparison saved 153.861 seconds. The remaining jobs took longer on the second run, so subtracting the first 64 jobs from the cold time overstates the gain. Final compression alone took 2,146.866 seconds on the second run. We have one observation per configuration.

Two independent local observers packed and submitted the returning proof. The clocks exclude compilation, contract installation, a remote cache transfer, public inclusion and Ethereum finality. A [separate payment test](../../research/paid_relay/SETTLED.md) used prepared proofs and synthetic balances. Neither timed run demonstrates live payment.

## When can the auction start?

The [schedule model](../../research/paid_relay/earlier21.py) assumes the complete evidence for 304 first arrives at 328, 7,200 seconds later on this 300-second clock. It uses a four-hour service window funded from the previous day's settled reserve. Moving the auction earlier still charges the original window once. The bidder must commit the proof output before 14,100 seconds and the relay must deliver before 14,400 seconds.

Both measured times through packing round up to the same occupied slot after the award. Times below are seconds since block 304.

| Bidding rule | Opens | Award | First slot for proof output | Fits |
| --- | ---: | ---: | ---: | --- |
| Original 60 seconds | 9,600 | 9,900 | 14,700 | No |
| Earlier 60 seconds | 7,200 | 7,500 | 12,300 | Yes |
| Earlier 600 seconds | 7,200 | 7,800 | 12,600 | Yes |

The shorter auction leaves no later slot for someone who learns the job when it opens. The 600-second version lets that bidder respond at 7,500. It leaves 1,800 seconds from the first slot for proof output to the exclusive delivery cutoff. The comparison uses bids present at opening. The [auction tests](../../research/paid_relay/test_earlier21.py) also exercise a later bid, skipped slots and unavailable funding. The model assumes immediate work after selection. It cannot predict queue delays or guarantee inclusion.

## Reproduce the checks

Follow the [local setup](../../research/indexed/README.md#run-locally). Run these commands from the repository root.

```sh
python -B -m research.paid_relay.timing21
python -B -m research.paid_relay.earlier21
python -B -m research.paid_relay.atomic21
```

The first command checks the saved timing record and proof digests. The second applies the schedules to the cold run. The third rebuilds the verifier variants and checks the receipts against the saved results. The depth keys 12, 13, 14 and 16 correspond to 8, 16, 32 and 128 pages. The [fixed tree data](../../research/paid_relay/level16.bin) contains the final 65,536 consecutive 32-byte nodes of the original `fixed-through16.bin` table. The runner hashes each adjacent pair with Keccak to rebuild every earlier level. It compares the SHA-256 digest of the entire table with the [earlier pin](../../research/paid_relay/clock20.py).

The runner checks each successful packet on its parent, changes 57 individual bytes one at a time, tries two wrong lengths and submits the duplicate after acceptance. Expect 60 refusals per accepted packet. The duplicate transaction cost as much gas as the successful update in every case. A relayer that loses a race bears that cost.

These commands replay saved evidence. Generating fresh proofs requires the original worker inputs and program table described in the [proving notes](../../research/paid_relay/STOPWATCH.md).

[All test results](README.md) · [Review guide](../audit/community-review.md)

[Documentation](../README.md)
