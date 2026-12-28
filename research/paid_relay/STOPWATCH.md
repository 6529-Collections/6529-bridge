# Timing one paid checkpoint

We timed the 4,096-seat Keccak trial from synthetic signed inputs through a fresh proof of height 304. Ethereum already had height 296. The prover used the same width-35 program for the gas measurements and the clock. It used no previous proof as an input.

## What the clock includes

The timer started before loading the signed inputs. It covered witness construction, all 408 jobs, file transfers between processes and checks on the outputs. One operator used eight logical CPUs. Two processes took four each for the first 401 jobs. The final seven jobs ran in sequence with all eight CPUs available. The measured time includes the fixed program tree. Setup of the operating system, compilation and deployment of Ethereum contracts took place outside this clock.

The fresh proof took 4,770.048 seconds. The local chain accepted it 4,770.190 seconds after start. The prover and its workers peaked at 60.35 GiB of committed memory. This is a single run.

| Step | Elapsed seconds |
| --- | ---: |
| Read inputs and build the job plan | 14.030 |
| Rebuild the 64 reusable jobs | 346.598 |
| Run the other 337 jobs in the tree | 1,936.451 |
| Finish the last seven jobs and check files | 2,472.970 |
| Of those seven, final compression alone | 2,074.850 |

The final compression row is included in the row above it. An independent process had already installed the eight-page ordered verifier and accepted the previous checkpoint. It waited for the final proof, then packed and submitted it immediately. That step includes 53 milliseconds to notice completion, 34 milliseconds to prepare calldata and 54 milliseconds to receive both local receipts. Public inclusion and finality take additional time.

The 64 jobs available for reuse ran first. Their interval is part of the full time. The remaining interval uses outputs created in this run. It cannot tell us the time to download and authenticate another worker's cache. The relative times in [the record](timing20.json) use microseconds. Each row gives the index in the [job list](proving_jobs.json), worker number, CPU count, start, exit observation and completed check.

## Bid and delivery deadlines

Under the [trial terms](BONDED.md), the scheduled bidding window opens 9,600 seconds after the source checkpoint. Bidding takes 60 seconds and the relay needs 300 seconds. The prover must finish in under 4,440 seconds. This run missed that deadline by about 330 seconds. Even the measured interval after rebuilding the reusable work, 4,409.5 seconds through packing, leaves little room for reading inputs and checking an existing cache. The [returning prover](../../docs/results/continuation.md) later reused all 64 jobs and measured the full interval.

The short accelerated auction allows under 2,039 seconds. The early auction allows under 5,400 seconds and would fit this one measurement if the inputs were available at selection. The local payment checks use simulated block times and a prepared proof. They show the balances for timely delivery. They do not establish a right to payment for the late scheduled run.

## What Ethereum received

All five rows use the [same fresh proof](height304.bin) of 126,004 bytes. The raw proof size did not change across encoders. The confirmation carries 96,432 proof bytes. Preparation carries the opening paths and native evidence. The table counts all calldata in both transactions.

| Verifier | Installation gas | Height 296 gas | Paid update gas | Update bytes |
| --- | ---: | ---: | ---: | ---: |
| Previous compact input | 60,502,644 | 6,460,522 | 5,357,120 | 134,024 |
| Reuse earlier data | 60,077,207 | 7,181,529 | 5,309,910 | 130,120 |
| Reuse and order 8 pages | 60,015,381 | 7,181,529 | 5,296,368 | 130,120 |
| Order 32 pages | 148,476,441 | 7,181,529 | 5,294,666 | 129,032 |
| Order 128 pages | 502,485,413 | 7,181,529 | 5,272,847 | 127,944 |

The eight-page route cost 1,411,338 gas to prepare and 3,885,030 to confirm. It saved 60,752 gas over the previous update. First use cost 233,744 more, so four similar repeats would recover the difference. With 128 pages the update saved another 23,521 gas. Installation cost 442,470,032 more, equivalent to 18,812 similar repeats. The experiment covers one repeat per route.

The smallest update still has a Prague calldata floor of 5,115,300 gas. Even with free execution it needs at least 2,883 more nonzero bytes removed, or equivalent savings, to get below five million. The previous reference proof was 125,364 bytes. Its receipts cannot predict the exact cost of a fresh proof.

The [dictionary](pack20.py) stores 3,295 reader bytes and a 584-byte claim when preparing height 296. The accepted identifier selects the stored data at 304. The verifier reconstructs the prior claim and checks its hash. Its native reader sees the same input as before. Different layouts can use the original encoding. This experiment measures one transition. It does not establish savings on arbitrary later checkpoints.

The [ordered verifier](ordered20.py) checks each page against the fixed program root, then checks the address created for it. It requires pages in order. Anyone can install the next correct page. During proof verification it calculates the page address from its index and checks that the page has been installed. Each depth uses a separate verifier domain, parent identifier and payment route. The authenticated checkpoint root and delivered output agree across the five tests.

The [runner](clock20.py) asks the Ethereum verifier for its exact opening indices. It removes only the matching fixed siblings and checks it can reconstruct the full proof byte for byte. The update cost includes preparation and paid confirmation from different accounts. It excludes installation, height 296, a separate rejected duplicate and any later application reads. Rejecting a duplicate still costs gas. The timing and fee tests used synthetic data, a trusted initial roster and grants, and a bounded model of native execution. No live Ethereum finality or token transfer was involved.

## Reproduce the checks

Run these from the repository root with the checkpoint test dependencies.

```sh
python -B -m unittest research.paid_relay.test_timing20 research.paid_relay.test_pack20
python -B -m research.paid_relay.timing20
python -B -m research.paid_relay.pack20
python -B -m research.paid_relay.clock20
```

The last command reads the measured proof from the repository and replays the eight-page ordered gate on a local Prague chain. These checks do not generate a fresh proof. Checking the full local run also requires the measured job directories and the final program table.

```sh
python -B -m research.paid_relay.timing20 --run "$RUN"
python -B -m research.paid_relay.clock20 "$RUN/stripe-routine" --profile ordered12
python -B -m research.paid_relay.clock20 "$RUN/stripe-routine" --profile ordered16
```

[Checkpoint rewards](README.md) · [Research index](../README.md)
