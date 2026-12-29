# Reserving issuance block by block

The midnight auction can open at 23:20 UTC if earlier blocks have already reserved its budget. Each occupied block sets aside a fraction of the issuance allowance. At most six scheduled awards per day can issue tokens. An award first uses available $6529 and issues only the shortfall into locked custody. If nobody wins, the auction issues nothing.

This is an offline proposal for Validator. The [published issuance rule](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-econ/src/daily.rs#L97-L133) applies exponential decay by cycle day. The [original bridge model](NETWORK.md#six-regular-windows) funds the reserve at settlement. The [alternative ledger](rolling.py) keeps that gross curve and changes when the bridge can reserve and draw its share.

## Why the midnight auction misses

On the synthetic 300-second clock, a target at 21:20 has its full support at 23:20. The original rule makes that auction wait for the next day's settlement at 00:00. The last usable block for committing the proof is 01:10. The commitment must precede 01:15 and delivery must precede 01:20. These deadlines stay fixed if an auction opens late.

| Funding and service window | First opening | Proving time with 60 s bidding | Proving time with 600 s bidding |
| --- | --- | ---: | ---: |
| Daily, 00:00 UTC | 00:00 | 3,900 s | 3,600 s |
| Daily, 04:00 through 20:00 UTC | 40 minutes before service | 6,300 s | 6,000 s |
| Rolling, all six after startup | 40 minutes before service | 6,300 s | 6,000 s |

The [cold run](timing20.json) took 4,770.136046 seconds through packing. The [returning run](repeat21.json) took 4,616.276240 seconds. Both fit all six rolling windows with prompt evidence, timely blocks, an affordable bid and 300 seconds for relay. The 60-second auction needs bids at opening because its next block arrives after bidding closes. The 600-second auction leaves one more block for bids. The last feasible cold award is 23:50. A 23:55 award misses.

## Accounting decision

1. At the start of an issuance day, bound gross issuance D by the remaining supply after protecting all earlier unpaid validator awards. Use one currency, one route and full 288-slot days in this trial.
2. Set the maximum bridge share B to `floor(D × bps / 10000)`. At the end of occupied slot i, starting at zero, reserve `floor((i+1) × B / 288) − floor(i × B / 288)`. Skip empty slots. Count free funds, locked funds and current reservations together against 60,000 $6529. Blocked shares stay available for validator settlement.
3. Open only after the complete source evidence arrives. Freeze the amount available before the opening block, capped at 10,000 $6529 per job. Use the target's absolute four-hour service window as the booking key. A second target cannot reopen it. A fresh network has no prior allowance for its first midnight.
4. At selection, issue the winning price less the free funds already held for it, down to zero. Lock the full price. An auction that misses its issuance day must close without an award. A selected job can remain locked through settlement while it awaits Ethereum finality.
5. Split D less actual bridge issuance between proposers and voters. Only earned shares enter issued supply. Unused reservations lapse. Previously issued funds remain available across days. User deposits and forfeits stay separate.

For example, an award of 380 with 100 available issues 280. A proved miss returns 380 to the reserve. Another award of 380 can then issue zero. Settlement deducts 280 once. The [bond and evidence rules](BONDED.md) still apply.

The native integration would need to bind the funding version, currency, issuance day, absolute service window and frozen limit to the signed terms. The model assumes authenticated inputs and canonical ordering. Live use also requires consensus rules for partial days, restarts, reorganization and currency changes.

## How much issuance would six awards need?

Under Prague rules the [calculation](lifetime.py) prices the [16-page returning receipt](../../docs/results/continuation.md) at 4,956,290 gas and rounds the measured time up to 4,617 seconds. It uses $3,000 per ETH, $0.10 per $6529, $5.542 per compute hour and a 20% markup. Each column counts affordable awards over 365 full days of openings. The first day starts at 04:00 service and ends with the following midnight service.

| Gas price | 0.10% ceiling | 0.25% | 0.40% | 1.00% | Lowest whole-basis-point ceiling for all 2,190 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 gwei | 2,190 | 2,190 | 2,190 | 2,190 | 0.03% |
| 5 gwei | 2,190 | 2,190 | 2,190 | 2,190 | 0.10% |
| 20 gwei | 730 | 1,825 | 2,190 | 2,190 | 0.35% |
| 50 gwei | 0 | 730 | 1,095 | 2,190 | 0.86% |

At 03:20 only 40 of 288 prior blocks have accrued credit. The first opening on the last day sets the minimum ceiling because issuance declines and later openings have more credit per job. The eight slots after 23:20 cannot increase that auction's frozen limit. At 20 gwei each award costs about 3,653.82 $6529. Six awards deduct about 21,922.92 $6529 from validator issuance even if the ceiling is higher.

The calculation assumes full occupancy, constant prices, timely successful delivery and no prior cash. It excludes setup, failed attempts, native fees, financing, conversion and contention. A different proof, delayed settlement or missed blocks can change the result.

## Compare the original daily reserve

Fresh day-zero issuance at 0.10% covers six returning updates through 7.906 gwei. The original reserve can accumulate unused funds over several days. This helps at sustained high gas prices. The rolling proposal releases unused issuance capacity to validators instead.

| Gas price | Cached route, affordability | Returning route, affordability | Returning route with midnight excluded |
| ---: | ---: | ---: | ---: |
| 1 or 5 gwei | 2,190 | 2,190 | 1,825 |
| 20 gwei | 726 | 822 | 820 |
| 50 gwei | 0 | 330 | 330 |

The last column carries the unused midnight balance into subsequent days. These are separate simulations of the original daily policy, each starting empty. Under Prague rules the [cached route](NETWORK.md) costs 5,535,452 gas and 8,072 billed seconds. Its column measures funding alone.

## Competition for one reward

The [sensitivity model](sensitivity.py) uses the returning proof, 16 pages, a 4,617-second compute bill at $5.542 per hour, ETH at $3,000 and $6529 at $0.10. It adds a 20% markup to compute, Ethereum gas and one native storage submission costing 0.8749376 $6529. The 03:20 opening has 40 prior slots and 1,246.582777777777777777 $6529 available at 10 basis points with an empty reserve.

The successful submission and the duplicate each consumed 4,956,290 gas in this receipt. Only one relayer earns a reward. If entrants have equal chances of winning, a bid that covers the expected cost of competing includes all mined attempts. Transactions that never reach a block cost no gas.

| Mined attempts per checkpoint | Total bid at 1 gwei, in $6529 | Maximum gas price at the first opening, in wei |
| ---: | ---: | ---: |
| 1 | 264.77 | 6,502,631,967 |
| 2 | 443.19 | 3,251,315,983 |
| 3 | 621.62 | 2,167,543,989 |
| 5 | 978.47 | 1,300,526,393 |

At 1 gwei, four successful submissions cost the winner 0.019825160 ETH. A second relayer that lands one duplicate spends 0.004956290 ETH and earns zero. The [two-day test](test_rolling.py) accounts for four native payouts, one missed deadline, two cleanup payments and reuse of the returned reserve. Three storage submissions and one receipt submission leave the successful relayer 716.43776 $6529 before Ethereum costs. The prover earns 797 $6529 after one forfeited bond. Two people who submit the [cleanup proofs](BONDED.md) separately earn 0.3840352 $6529 between them after fees. One wallet that submits both earns 0.4029152 $6529.

The initial allowance shrinks as issuance decays. At 5 gwei with one mined attempt, the minimum share for the first opening rises from 8 basis points on day zero to 16 on day 1,461 and 2,010 on day 11,688. These estimates assume full blocks, constant token prices and zero carry. They exclude installation and say nothing about how often duplicates land.

## Work before the auction

The returning run measured 4,616.276 seconds through packing. Its [job graph](proving_jobs.json) contains 280 jobs for slots 321 through 327 that depend only on jobs within the same slot. The model releases each group on arrival, assigns ready jobs to two four-thread workers and runs the final seven jobs on eight threads. It uses measured job durations through local checks. It charges the recorded input and packing time after slot 328 and omits launch delays between jobs.

The model estimates 2,848.364 seconds after slot 328. A bidder incurs 3,509.005 worker-seconds before that slot and risks losing the auction. The estimate assumes the bidder has the required inputs when each slot arrives. At $5.542 per hour, renting the whole machine continuously costs $3.23 before slot 328 and $7.62 in total. The measured run started with all inputs available and cost an estimated $7.11 at the same rate. A bidder can wait until selection and avoid the advance cost.

## Reproduce

Run these commands from the repository root with the [bridge dependencies](../../docs/testing.md).

```sh
python -B -m research.paid_relay.lifetime
python -B -m research.paid_relay.sensitivity
python -B -m unittest research.paid_relay.test_lifetime research.paid_relay.test_rolling
```
