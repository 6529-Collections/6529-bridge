# Native $6529 payouts

See the [full checkpoint rehearsal](SETTLED.md) for funding, competing bids, delivery, refunds and spending from both wallets.

In this test, 6529chain holds the money. Ethereum records who delivered the proof. The native ledger pays the selected prover and the courier who made the successful call. Anyone can submit the evidence without changing either recipient. Workers still need ETH to pay Ethereum gas.

The Rust exercise uses the Validator's $6529 asset, balances and escrow with synthetic funds. It starts with a funded reserve or user balances and an authorized offer. This experiment supplies the result of the [auction and daily allocation](NETWORK.md) as input. The later settlement trial includes both steps. There is no live transaction that opens or settles this job.

## Follow the money

These are test prices in $6529. Start each row from the same balances.

| Outcome | Prover | Courier | Users get back | Reserve after |
| --- | ---: | ---: | ---: | ---: |
| Scheduled success | 200 | 180 | No deposits | 8,595.396 |
| Accelerated success | 200 | 180 | 620 | 8,975.396 |
| Accelerated delivery at the deadline | 0 | 0 | 1,000 | 8,975.396 |
| Accelerated absence at the deadline | 0 | 0 | 1,000 | 8,975.396 |

The native trial locks the selected price of 380 for a scheduled job. A window has one use. A proven miss returns the 380 to the reserve. The Python budget sets aside a whole window before selection. It returns the unused part. Both lead to the same free balance after settlement.

An accelerated job locks the users' full 300, 200 and 500 from their addresses. Charge them 114, 76 and 190. Return 186, 124 and 310 to the same addresses. The native exercise uses one deposit per address. The application must authenticate each request and fix their order before locking funds. No payment creates more coins.

## What the two clients checked

The [exporter](native_pair.py) captured four separate local histories for each of two deployments. Each snapshot uses an independently assumed Ethereum header. A test never combines competing snapshots. The account proof must open the expected contract and runtime. A successful receipt must open the exact event, or a storage proof must open its corresponding commitment. The event and slot use the same output, courier and time. The statement includes the prior checkpoint.

The storage key is the Keccak hash of the statement followed by a zero word. The value is the Keccak hash of the ABI encoding of the output, courier address and delivery time in seconds. The output commits to both report and proof bytes. The slot stays available after delivery. For absence, require a proof at or after the cutoff. An unavailable proof keeps the funds locked. The native importer converts a single RLP empty string to zero proof nodes only for a proven empty storage trie. The integrated contract also exercises absence in a populated trie.

The separate Rust test adds `checkpoint_pay` to a lab copy of `chain-exec` based on Validator `a212d1ee610ea0224ae2e6b638c0d8313b4a35b6`. It uses the Ethereum input handler and the native money ledger. The [bridge comparison](payout_check.py) checks all 14 settlement results. For each deployment, three cases have both receipt and storage evidence and one has absence evidence. The two methods led to the same native state roots. These are alternative ways to close one job. A second attempt cannot pay it again. The job ID binds the source network, destination chain and statement. The selected offer binds the endpoint and its runtime. Changing the endpoint cannot create a second job for the same statement.

A separate local test used two disposable wallets. The courier signed the Ethereum delivery. Both wallets then signed a native transfer of one coin each. The prover paid 0.40648 in fees and kept 198.59352. The courier paid 0.39032 and kept 178.60968. Both ways of proving delivery gave the same balances and state roots for each job. A third test used three signed requests, held their deposits before selection and spent the refunds with the original wallets.

The main test supplies the header trust anchor, the native job, price, payer consent and timing. It assumes the source and destination clocks can be compared. Before activation, connect the transaction executor, consensus selection, reserve funding and finalized Ethereum header path. Account for fact retention, arbitrary contract couriers and missing evidence. The [synthetic Keccak assumptions](../indexed/README.md#what-the-verifier-assumes) still apply. No relay or proof supplier has authority to set native state.

## Cost of recording the courier

[NativeGate](NativeGate.sol) inherits the existing verifier. It hashes the ABI pair in temporary memory before verification, then records delivery only after acceptance. The direct method stays open and earns no credit. This is a fresh deployment with a different runtime and storage layout. The new route needs its own pin.

| Local Prague profile | Separate contract | Integrated | Gas saved | Calldata floor for both calls |
| --- | ---: | ---: | ---: | ---: |
| Cached | 5,535,452 | 5,504,087 | 31,365 | 5,360,140 |
| Choice | 5,559,254 | 5,527,887 | 31,367 | 5,422,650 |

The 4,096-seat cached update from height 296 to 304 uses 1,528,936 gas for preparation and 3,975,151 for confirmation. The direct route on the same deployment uses 5,451,630 in total. The paid route adds 52,457. The [comparison](combined.py) checks both calls, including the base cost and the calldata floor. Getting below five million for one update requires fewer charged bytes or a different way to submit them.

Installation and the first checkpoint cost 58,134,228 and 6,632,115 gas for cached, or 32,163,035 and 6,703,394 for choice. These amounts sit outside the table. Neither profile covers native fees or a later read.

## Sharing proving work

The [two-input driver](warm_driver.py) builds the public verification table once. It repeats witness execution, proof generation and the native checks for each input. The two fresh proofs also passed the [local Ethereum replay](range_replay.py).

| Four logical CPUs | Seconds |
| --- | ---: |
| Build the shared table | 77.526 |
| Final proving step for height 296 | 198.013 |
| Final proving step for height 304 | 195.244 |
| Whole process including setup and shutdown | 472.156 |

Peak memory was 54,856,835,072 bytes. A previous standalone run for 304 took 264.719 seconds including setup. The new final step saves about 69 seconds once the table is ready. With earlier measured jobs, the sum falls from 4,294 to about 4,225 seconds. We reused those earlier inputs. The sum excludes the cost of keeping a worker ready between jobs.

This range verifier differs from both indexed profiles above. Its new 141,364-byte proof for 304 cost 6,083,964 gas with the separate endpoint. The previous 139,476-byte proof cost 6,057,060. Proof size varies even for the same target. Do not combine its time with the cached gas figure.

## Repeat the checks

Use the [offline setup](../indexed/README.md). Pick new output filenames. The exporter refuses to overwrite a previous record.

```sh
python -B -m research.paid_relay.native_pair separate.json
python -B -m research.paid_relay.native_pair integrated.json --integrated
python -B -m research.paid_relay.payout_check separate.json integrated.json
python -B -m research.paid_relay.combined choice
python -B -m research.paid_relay.combined cached
```

The fixture reader assumes each local header. In a real client the trusted hash must come from a finalized chain. Local block hashes can change between runs. Preserve each pair with its own proofs.

For the native comparison, use the matching Validator lab checkout, place copies of the two exports in its test directory as `records.json` and `integrated.json`, and keep the lab's `signed.json` there. Run the Cargo command below from that checkout and save its output. Run the bridge comparison from the bridge checkout. The ordinary Validator release has no such module. The optional wallet check needs the separate signed fixture and the matching Validator test log. It checks seven outcomes, three refund totals and both wallet spends. The standard exporter uses different addresses.

```sh
cargo test --locked --offline -p chain-exec --test checkpoint_pay -- --show-output
python -B -m research.paid_relay.payout_check separate.json integrated.json --rust-log "$PAYOUT_LOG"
python -B -m research.paid_relay.payout_check separate.json integrated.json --rust-log "$PAYOUT_LOG" --wallet-pair "$SIGNED_FIXTURE"
```

The optional timing reproduction needs the archived Rust sources, builds and proof directories. The driver check reconstructs the source from the archived single-job driver and compares it byte for byte. The replay accepts only the two recorded proofs.

```sh
python -B -m research.paid_relay.warm_driver "$SINGLE_SOURCE" --check "$WARM_SOURCE"
python -B -m research.paid_relay.range_replay "$RANGE_BUILDS" "$WARM_OUTPUT" --warm
```

[Checkpoint rewards](README.md) · [Research index](../README.md)
