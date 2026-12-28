# Time a historical Sepolia check with all evidence local

The [reader on 23 December 2026](../../docs/r19/native-status.md#timing-and-finality) matched a finalized execution hash at 18:16:17.743 UTC. It finished checking parent links 21.733 seconds later. The remaining receipt and state checks finished another 1.665 seconds later. That makes **23.398 seconds** from the match to the last check.

With every byte already on disk, the median time from the same match through the SDK's freshness decision was **55.4 ms**. Doing some native work before the match reduced that interval to **18.8 ms**. Both runs returned the same refusal. The synthetic October checkpoint had already expired under the example application's 30-minute policy.

This comparison cannot apportion the original delay among fetching proofs, polling, scheduling and verification. It measures a Python replay with a local Node process. The live reader also used a Validator. This exercise measures neither that binary nor time to Ethereum finality.

## Run the comparison

Use the [proof environment](../../README.md) and [built SDK](../../sdk/README.md#run-the-example) from the repository root. The witness, SDK and historical pins match revision `22c176f4`. As in the [original example](../status_snapshot/README.md), the host must independently trust the beacon root at slot 11,845,632. The command uses the example's historical root. Passing a different root stops the exercise. Use `--sdk DIR` to select a trusted build elsewhere.

```sh
python -B -m unittest -v research.ready_snapshot.test_replay research.status_snapshot.test_snapshot ethproof.test_sepolia_status
python -B -m research.ready_snapshot --checkpoint 0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0 --samples 20 --cold 3
```

The [benchmark](bench.py) prints one JSON object. It includes elapsed nanoseconds in `rawNs`, milliseconds in `summaryMs` and differences within each pair in `pairedLocalMinusPrefetchedMs`. It makes no network requests. Cold runs use fresh Python and Node processes with temporary files. These runs leave operating system caches intact.

## What can happen before finality

Both modes reload the [sealed proof](../../ethproof/sepolia_status.py) and replay the sync committee transition from the host checkpoint. The optional [prefetch](replay.py) treats the candidate headers and paths as untrusted. It opens four transactions and their receipts and replays the synthetic native evidence before checking the last beacon update. Only this call can reuse the candidate's head hash, exact payload bytes and replay result. It sends nothing to the SDK at this stage.

Both modes then verify the update with 461 participants and require beacon slot 11,859,616 and the expected hash of execution block 12,397,772. **Timing after the match starts here.** Both modes then check all 31 execution headers and open the four signed transactions, their receipts and the previous receipts against the authenticated history. The prefetch mode requires the same head and byte-for-byte identical payloads. Any mismatch stops the run.

Both modes check events, open two contract accounts against the finalized state root, check their code hashes and compare ten storage words with the expected results. Only then does the [worker](worker.mjs) receive the four original SDK inputs, including all 13 state paths. The benchmark requires the exact [historical SDK](../../sdk/freshness.md) response with `ready: false` and reports only timings and pins. It assumes valid Ethereum execution and the fixed Rule 7 source example. It grants no access and cannot establish current freshness.

## Measurements

One run used Python 3.12.10 and Node 22.12.0. Three cold starts took 854.4 ms at the median and 858.1 ms at the maximum, including the original snapshot emitter and a fresh SDK command. The warm run discarded one pair and alternated the order of the next 20 pairs. Each cell shows median and 95th percentile elapsed milliseconds. The 95th percentile is the 19th sorted sample. Several rows overlap.

| Work | Native replay after the match | Native replay before the match |
| --- | ---: | ---: |
| Prior beacon history | 9.267 / 12.560 | 9.286 / 13.087 |
| Provisional work | 0 / 0 | 39.123 / 44.475 |
| Final update and hash match | 1.475 / 1.629 | 1.520 / 1.669 |
| Execution headers | 0.652 / 0.676 | 0.635 / 0.677 |
| Transactions and receipts | 2.888 / 3.603 | 2.851 / 3.074 |
| Native evidence or cache comparison and events | 36.062 / 41.642 | 0.015 / 0.022 |
| Accounts and storage | 2.955 / 3.065 | 2.968 / 3.173 |
| Evidence after the match | 42.627 / 48.905 | 6.492 / 6.728 |
| After the match through the SDK reply | 55.365 / 62.494 | 18.846 / 21.973 |
| All work including load and SDK | 69.443 / 75.425 | 71.820 / 80.721 |

Transactions, receipts and storage together took 5.848 ms at the median and 6.599 ms at the 95th percentile in the first mode. Across pairs, prefetch cut the remaining wait by a median 37.042 ms and added 1.522 ms to total elapsed time. It repeats receipt work and discards the entire provisional replay if the head changes.

For a **hypothetical** 30-minute limit, allow 720 seconds of source age, 12 seconds to inclusion and 1,049.743 seconds from the destination block timestamp to the observed match. That leaves **18.257 seconds**. The original 23.398 seconds would exceed that allowance by 5.141 seconds. Subtracting each local 95th percentile instead leaves 18.195 or 18.235 seconds for everything else. The calculation assumes all bytes are available when needed. It changes no expiry and predicts no live deadline.

[Application freshness](../continuity.md#application-freshness) · [Research index](../README.md)
