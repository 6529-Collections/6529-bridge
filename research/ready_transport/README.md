# Deliver the proof before the app needs it

An application can fetch execution headers, transactions, receipts and storage proofs as soon as it knows a candidate Ethereum block. It must still authenticate the finalized block and check every claim against that block. This [local reader](replay.py) performs all verification after the final update is available. Fetching bytes early changes only when the transfer happens.

## One historical read

The [Sepolia trial](../../docs/r19/native-status.md#timing-and-finality) already expired under the sample application policy. In every case the SDK returned the original refusal. Both sources in this experiment are local copies of the same sealed witness. No network provider, funded account or voting process is required.

The [transport](pages.py) divides the original evidence into two objects. The execution object contains 160,887 bytes of uncompressed RLP across 20 pages. The finality update is a separate 3,477-byte JSON object. The local test uses 8 KiB pages and a new socket pair per response. It checks page position and bytes against a fixed index. In the interruption cases the first sender supplies eight complete pages and 3,072 bytes of the ninth. The next sender starts at byte 65,536. The receiver discards the partial page. A digest identifies data and cannot authorize a checkpoint.

The reader starts with the pinned historical beacon root at slot 11,845,632. It verifies the prior committee history locally, then [checks the finality update](../../ethproof/sepolia_status.py), all 31 headers, four transactions, receipts and events, both accounts and ten storage words. It checks the underlying signed synthetic evidence and passes the same authenticated files to the [SDK](../status_snapshot/README.md). A missing object, wrong committee or failed check stops before that handoff.

## Time from availability of the final update to the SDK decision

We measured seconds for one local run at each rate. Each response includes 100 ms of scheduled wait. The clock starts when the finality update becomes available to the sender. It includes transfer of that update, any remaining pages, all verification and the resident SDK. The previous committee is ready in every case. Timings vary by run.

| Rate | Fetch both now | Execution ready | Replacement finished early | Replacement starts now |
| --- | ---: | ---: | ---: | ---: |
| 16 KiB/s | 10.296 | 0.378 | 0.374 | 6.297 |
| 32 KiB/s | 5.283 | 0.267 | 0.275 | 3.280 |
| 128 KiB/s | 1.521 | 0.188 | 0.194 | 1.017 |

At 16 KiB/s the early execution transfer took 9.927 seconds. Preparation moved that cost earlier. Total elapsed time in the uninterrupted prepared case was 10.304 seconds. The experiment assumes the candidate and its proofs were available early enough. A different finalized block needs matching proof data. A source that pruned the historical state cannot provide that proof.

## An illustrative 30-minute limit

The [day-365 application](../stock_consumer/README.md) had 720 seconds of source age before inclusion. At 24 seconds to inclusion plus the historical 1,049.743 seconds to the observed finality match, only 6.257 seconds remain. Charging the entire measured interval above against that remainder gives a conservative comparison. The slowest late replacement missed by about 40 ms. Both early transfers fit in that run. Even immediate delivery would exceed the age limit at 36 or 60 seconds to inclusion. This calculation combines two different experiments and predicts no live deadline. The original decision and observation timestamps are unchanged.

## Reproduce

Use the [project environment](../../README.md) and a current [built SDK](../../sdk/README.md#run-the-example). Run locally under the verified noninteractive runner. Save stdout outside the checkout. The optional `--sdk DIR` points at a separate trusted build. The checkpoint below belongs only to this historical test. A host must obtain its own trusted checkpoint for any new history.

```text
python -B -m unittest -v research.ready_transport.test_pages research.ready_snapshot.test_replay research.status_snapshot.test_snapshot ethproof.test_sepolia_status
python -B -m research.ready_transport --checkpoint 0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0 --rates 16 32 128 --wait-ms 100
```

The report keeps the real SDK result separate from the illustrative timing margins. Each transfer starts with a fresh receiver. The test uses the existing [worker](../ready_snapshot/worker.mjs) which replies only if the exact historical result matches.

[Application freshness](../continuity.md#application-freshness) · [Research index](../README.md)
