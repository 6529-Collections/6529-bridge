# Checkpoint funding and pricing

Scheduled checkpoints draw on a reserve of settled $6529 issuance. Users can pool deposits for an earlier checkpoint. The same fee structure applies to both. One payment covers proof generation and another covers delivery. Applications pay separately to read records under the published root.

The [funding model](native_market.py) prices a delivery in two Ethereum transactions. The prover pays for preparation and the relayer pays for confirmation. The [bonded auction](BONDED.md) adds bid replacement and penalties. The [single-call continuation](../../docs/results/continuation.md) has a different gas cost. The amounts below describe local trials with synthetic balances.

## Six regular windows

The original model funds all six windows at settlement. The [rolling proposal](ROLLING.md) reserves a share at each occupied block and issues only the shortfall at an award. It also tests the midnight deadline against both measured proving times.

1. At daily settlement, find the smaller of scheduled issuance and unused supply. Call that amount D. Measure the day from the currency's own issuance start. Count both free and locked reserves against the cap.
2. Allocate the smaller of `floor(D * bps / 10000)` and remaining room. Call that B. The trial uses a **maximum 0.10%** and a **60,000 coin** reserve cap. Both numbers are test choices. At launch D is 8,975,396 and an empty reserve receives 8,975.396. When full it receives zero.
3. Apply the native proposer share to D minus B. The trial floors half for proposers and gives the remainder to voters. Preserve eligibility, incidents, vesting, fees and the separate forfeit release. Increase issued supply by B plus the shares validators earned. Missed shares stay unissued. A settled day with no validator earnings still allocates B in this version. The share reduces what validators can earn.
4. Use settled funds for later windows only. Divide the free reserve once per UTC service day into six budgets. Earlier windows take the extra base units. One coin contains 10^18 base units. Leave unused funds for future days. Never issue again on payment, return or unlock. Keep each currency's reserve and counters separate.

The [15 reference cases](issue_vectors.json) come from a separate Rust test of Validator `a212d1ee610ea0224ae2e6b638c0d8313b4a35b6`. See `crates/chain-econ/src/daily.rs` for the curve, split and actual payout walk. [Python checks](test_emissions.py) also cover clipping at the supply cap. The longer simulations assume full validator earnings.

## Pay for an earlier checkpoint

The trial assumes an authenticated native sender and nonce. The 32-byte body contains minimum height (8 bytes), exclusive deadline in milliseconds (8 bytes) and maximum $6529 deposit in base units (16 bytes). All fields are unsigned and big endian. This version requires whole seconds. The deadline can extend to the next four-hour boundary. An early job must end before that boundary.

Lock the deposit from the sender's balance. Group up to 64 requests that one finalized height can cover within their deadlines. Split the accepted price in proportion to deposits. Sort by sender and nonce, floor the charge on each cumulative deposit and subtract the preceding charge. This distributes even the last base unit without overspending.

For example, three users lock 300, 200 and 500 coins. Two provers ask 430 and 380. The winning price pays 200 to the prover and 180 to the courier. Users pay 114, 76 and 190 and get 186, 124 and 310 back. The emissions reserve stays intact. These bids test accounting. They do not quote a live market.

Return free deposits if a regular publication covers them. Leave a second auction's locked deposits alone when an earlier result arrives. Refund an unsuccessful batch. Unselected users can reclaim at expiry. Native transaction fees are outside this deposit calculation.

## When workers earn credit

* Native consensus supplies the authorized route, parent and exact eligible finalized target. The proof must advance the height. The model assumes the caller has verified those inputs and ordered bids. No prover chooses the trust anchor or supplies the finality verdict.
* Keep one active auction. The first lowest total within budget wins. Offers quote proving and delivery separately in $6529. The prover covers preparation gas and commits to the hash of the exact report and proof after bidding closes. The courier covers confirmation gas. A different courier can finish without changing the prover or its price.
* The [endpoint](Publication.sol) forwards confirmation to the pinned verifier. Its event records the accepted statement, output hash, courier and time. Slot zero holds the mapping from statement to `keccak256(abi.encode(output, courier, deliveredAt))`. The output is `keccak256(abi.encode(report, proof))`. Times here use seconds.
* Credit the exact nonzero courier address, including a replacement with no prior enrollment. The native analogue is `money::credit_unbound` for an address holder. This trial assumes a relayer can sign for that address. Contract couriers need a way to bind a usable payout address at delivery in both the event and stored commitment. No later redirect.
* Require delivery after the commitment and before expiry. A delayed observation can still pay. After expiry, park the liability until the chain learns the outcome. A missing RPC response proves nothing. To establish non-delivery, require a finalized Ethereum header at or after the cutoff, the pinned account and runtime at the same height, and proof of an empty slot or incompatible record. Do not pay twice. A winner who never commits can time out without Ethereum evidence.
* [The replay](cycle.py) checks one type-2 receipt under each local receipts root and verifies account and storage paths under the state root. It tests success, duplicate rejection, absence and delivery exactly at expiry. The local header stands in for Ethereum finality. A live Validator must authenticate that header and prove ordering across the two clocks. A direct submission outside the endpoint can advance the verifier without earning the auction reward.

## What it costs

These local Prague receipts cover the [4,096-seat synthetic case](../indexed/README.md#what-the-verifier-assumes) from height 296 to 304. Each row uses a separate verifier deployment. The paid update includes preparation and confirmation. Add 283,937 gas to install the receipt endpoint once. Native fees and later reads are outside this table.

| Profile | Install verifier and tables | First height 296 | Direct update | Paid update | Proof work in seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Choice | 32,052,138 | 6,703,349 | 5,475,385 | 5,559,254 | 8,071.921 |
| Cached | 58,023,320 | 6,632,070 | 5,451,583 | 5,535,452 | 8,071.921 |
| Range | 53,872,700 | 6,372,943 | 5,966,206 | 6,057,060 | 4,294.234 |

The earlier Ethereum auction cost 6,739,274 gas for cached publication. Moving bids and settlement to the native model saves 1,203,822 Ethereum gas. The verifier itself uses the same checks. None of these individual paid updates reached five million gas. Different gaps and roster changes need separate measurements.

The [job list](proving_jobs.json) reuses 64 results from height 296. For range, keep the same preceding proof and replace the 4,042.406 second final job with a fresh 264.719 second run on four logical CPUs. The new 139,476-byte proof passed local verification. The [budget](budget.py) pins its SHA-256. The [older range sample](range_cost.json) took 273.875 seconds for that step. Times in the table sum measured jobs. The fresh run only regenerated the final step. Parallel times from [the scheduler](latency.py) are estimates under fixed memory limits.

The test clock advances by hand. Its accelerated example leaves 2,399 seconds after the inputs arrive. Neither serial route fits. The scheduled example leaves 4,800 seconds before the source becomes four hours old. Allowing 60 seconds for bids and 300 seconds for publication leaves 145 seconds on range. Cached misses that deadline. Both fit if the full four hours remain. Check time left before taking an order. Include source finality, queueing and destination finality in a live estimate.

## Issuance for six scheduled updates

Assume $3,000 per ETH, $0.10 per $6529 and 20% markup on gas and compute. Use the [compute price and billing assumptions](proving_cost.py) of $5.542 per hour. Rounded serial compute estimates are $12.43 for cached and $6.61 for range. Prices are scenarios. Workers bid in $6529 without a price oracle. The table rounds the minimum share of day-zero issuance up to the next 0.01 percentage point before the reserve cap.

| Gas price | Cached coins per day | Cached share | Range coins per day | Range share |
| ---: | ---: | ---: | ---: | ---: |
| 1 gwei | 2,090.4 | 0.03% | 1,784.4 | 0.02% |
| 5 gwei | 6,873.0 | 0.08% | 7,017.7 | 0.08% |
| 20 gwei | 24,807.9 | 0.28% | 26,642.6 | 0.30% |
| 50 gwei | 60,677.6 | 0.68% | 65,892.3 | 0.74% |

At $0.01 per $6529 and 1 gwei the cached share rises to 0.24%. At $0.10 and 1 gwei it reaches 0.10% at year eight and 0.38% at year sixteen as issuance declines. With no new issuance the network can spend only what remains. User orders retain their own funding.

Starting empty with the trial limits, the cached route funds all 2,190 windows in a year at 1 gwei. Four windows at 1 gwei followed by one at 5 and one at 20 each day fund 2,187. Sustained 20 gwei funds 726. At 50 gwei even one sixth of a full reserve falls short. This measures affordability only. It assumes willing workers and excludes installation, failed calls, native fees, storage, exchange costs and missed deadlines.

## Reproduce

Use the [local verifier setup](../indexed/README.md) and run from the root.

```sh
python -B -m unittest research.paid_relay.test_budget research.paid_relay.test_native_market research.paid_relay.test_latency research.paid_relay.test_emissions
python -B -m research.paid_relay.cycle cached
python -B -m research.paid_relay.cycle choice
python -B -m research.paid_relay.latency
python -B -m research.paid_relay.budget
python -B -m research.paid_relay.emissions --gas 5535452 --seconds 8072 --bps 10
```

The optional range replay requires the archived verifier builds and terminal files. Supply `two-clean-1.json`, `build.json` and `gate.json` in the first directory and `proof.bin` and `fixed-through16.bin` in the second. The replay checks the file digests before use.

```sh
python -B -m research.paid_relay.range_replay "$RANGE_BUILDS" "$RANGE_TERMINAL"
```

Before activation, test native execution, historical recovery, retention of outstanding claims, stalled winners and competing direct publication. The model has no bond or standby prover. A low bid that never delivers can cost a window. Measure demand and how workers obtain ETH before choosing the reserve policy.

[Checkpoint rewards](README.md) · [Research index](../README.md)
