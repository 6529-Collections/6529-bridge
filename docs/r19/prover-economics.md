# Prover incentives in the earlier funding model

The [current trial](../../research/paid_relay/NETWORK.md) pays both workers in $6529 from emissions or a user request. This earlier study used a separate payer. Keep its figures as a comparison. Paying only the first prover to finish can leave the network with one supplier.

The [service study](service-cost.md) combines an observed two-epoch source wait, Sepolia settlement delays and the cost of withholding a late job. It measures how often the app has a usable result.

This [offline model](../../tools/r19/prover_economics.py) compares offers. It assumes every supplier produces the complete proof bundle the route requires. It cannot verify a proof, establish finality, change a contract, pay anyone or authorize a transfer.

## What Sepolia measured

The [recovery run](recovery.md) used 138,226,338 gas across 16 receipts. Deployment took 47,034,428 gas. Two roster updates and ten block batches took 90,652,344 gas. Recording two NIC scores took 539,566 gas. The total fee was 0.000074412545583186 Sepolia ETH. That trial measured relay and storage costs on a synthetic history. It tells us neither the cost of building a post-quantum proof nor the gas to verify one on Ethereum. The later [signature simulation](hash-checkpoints.md) estimated about 12 million gas for a temporary verifier and a five-signature read. That estimate excludes the original relay. It cannot price an aggregated proof for a larger roster.

One score arrived with 16 seconds left. Another arrived eight seconds too late. A consumer that waits for Ethereum finality needs enough time for proof generation, delivery **and** finality before the source data expire.

## Reproduce the comparison

Run these commands from the repository root with Python 3.10 or later.

```sh
python -B -m unittest tools.r19.prover_economics_test
python -B -m tools.r19.prover_economics
```

The first comparison covers three daily jobs. All amounts below are synthetic. The sponsor starts with 300 million gwei, offers 4 million per proof and covers publication up to 50 gwei per gas. The example price is 10 gwei per gas. A supplier spends 1 million gwei per period plus 2 million per attempt. A takes 90 seconds and B takes 120. The source starts 15 seconds old. Inclusion adds 12 seconds and finality adds 780. These are inputs, including the assumed finality delay. Replace them with measurements.

| Scenario | Sponsor spend in millions of gwei | Fresh reads | Supplier earnings after costs in millions of gwei |
| --- | ---: | ---: | --- |
| A alone, 6 million gas per job | 192 | 300 | A earns 5 |
| Both race on every job | 192 | 300 | A earns 5 and B loses 7 |
| A offline for the period | 192 | 300 | B earns 5 |
| Nobody reads | 192 | 0 | A earns 5 |
| Lifetime falls from 1,200 to 180 seconds | 192 | 0 | A earns 5 |
| A needs 1,200 seconds to prove | 0 | 0 | A loses 7 |
| Publication takes 20 million gas | 204 | 100 | A earns 1 |
| Price rises to 51 gwei per gas | 0 | 0 | A loses 1 |

For A alone, one publication costs 60 million gwei. Add the proof fee and divide by 100 reads to get 640,000 gwei per read. This is the amount needed to recover sponsor spend if each reader pays. A public view can be free to copy. Demand alone creates no revenue. With zero useful reads the program returns `null` for that price.

At 20 million gas the first job costs 204 million gwei. The remaining 96 million cannot cover another job. At the short lifetime, A reaches inclusion at 117 seconds but finality at 897. Paying on inclusion spends the full three days of fees without serving a finality-sensitive reader.

## Standby prover deadlines

The second comparison gives the sponsor 195 million gwei for three days. A standby earns 3 million for one successful independent rehearsal. This covers B's fixed cost and one attempt. It leaves exactly 192 million for the three scheduled jobs. B then sits out until A is unavailable. On an outage day, detecting the outage and starting B adds 60 seconds.

The app now needs 20 seconds to act after finality. With a lifetime of 950 seconds, B can finish in a race. The data reach finality at 927 seconds, leaving 23 seconds for the app. Starting B after an outage pushes finality to 987 seconds. In these examples A misses day two unless the row says otherwise. Amounts are in millions of gwei.

| Service and proof fee | Sponsor spend | Fresh reads | A after costs | B after costs |
| --- | ---: | ---: | ---: | ---: |
| Race, pay for usable results | 192 | 300 | 3 | -3 |
| Standby, no outage, pay for usable results | 195 | 300 | 5 | 0 |
| Standby, pay on inclusion | 195 | 200 | 3 | 2 |
| Standby, pay for usable results | 191 | 200 | 3 | -2 |
| Standby, pay for usable results, lifetime of 1,200 seconds | 195 | 300 | 3 | 2 |

Withholding the proof fee on day two saves 4 million gwei. The sponsor still spends 60 million on that publication. B loses the cost of the attempt. Neither payment choice restores the missed update. For the 950-second lifetime, B must start in under three seconds to leave enough time. Measure that delay before buying standby service. If the deadline is predictably out of reach, skip the work before spending gas. These examples deliberately publish whenever inclusion still fits so we can compare who bears the cost of a late result.

The `requests` example adds two optional jobs to the standby case without an outage. One app offers 63 million gwei. Its job never starts. Another offers 64 million and gets 100 reads. The sponsor still pays 195 million for 300 scheduled reads, or 650,000 gwei each. The app pays separately. The example assumes enough spare capacity to avoid delaying daily work.

## What the accounting assumes

- Each offer names one eligible checkpoint. Use the canonical route, protocol version, cycle and statement identity. Keep the prover, proof bytes and delivery sender out of that identity. Scheduled jobs take priority over optional requests for the same checkpoint. Within each group the first offer consumes its slot even when skipped. The program ignores duplicates and models no retries or catch-up bonuses.
- Jobs run in order. Only a fully funded offer below or at the price cap starts work. The sponsor pays for the rehearsal first. Each optional request has its own budget and cannot call on the standby. The model activates B only when all regular suppliers are offline for a scheduled job. Every entrant incurs full attempt cost. The fastest wins. Input order breaks ties. A publication incurs exactly one delivery charge at the quoted gas price. Each job settles before the next one. The program omits failed transactions, competing delivery gas, financing, reorgs, deployment, end-user calls and action execution.
- At or beyond the lifetime the model withholds publication. It assumes perfect knowledge of inclusion delay after proving. This conservative cutoff differs from the trial reader, which accepted equality. A result is usable when its age at assumed finality plus the time to act stays strictly below the lifetime. Under `pay_on_usable`, only these results earn a proof fee, even when actual demand is zero. Otherwise inclusion earns the fee. The model omits later expiry and supersession. It assumes evidence of readiness, outages and finality. A real payout would require an agreed way to verify each condition.
- The sum of supplier losses shows the gap if every entrant stays active and each must cover its own costs. It excludes any return on capital. In the race B needs 7 million extra gwei to break even. Ask a standby supplier to quote idle and activation costs separately. The model assumes no automatic subsidy.

## Decisions before a funded trial

The design references here use 6529chain revision `2508c37075d773f9790c2514c69dfc5151690986`.

1. **Measure the required proofs together.** The post-quantum proposal (`P67`, section 8.1) calls for a direct hash-based proof on Ethereum for every value-bearing post. Its 6 million to 20 million gas estimates supply the two example inputs. Measure the full bundle, including any independent checks. Even the lower input exceeds the earlier daily anchor allowance (`P49`, section 5.4) of 3.5 million gas. Reprice each route before funding it. A second supplier running the same program cannot meet the requirement for independent TDH proof programs in `P52`.
2. **Keep payments separate.** Follow `P66` section 14. Fund capped offers before announcing them. Bind the prover beneficiary to the accepted job commitment. Credit each proof job once. Track delivery and action execution under separate identifiers and pay each only on success. Keep credits apart from asset reserves. A sender still needs upfront gas. Budget scheduled work separately from user requests.
3. **Test independent supply.** Compare an open race with a capped standby retainer earned through periodic independent rebuilds. Keep submission open. A retainer buys readiness and confers no authority. Repeat from archived inputs with the fastest supplier offline. Record cold start, proof time, hardware rental, storage, data transfer, gas and remaining useful lifetime for each job.
4. **Size a finite budget.** Decision `D104` distinguishes the daily certificate reward and the proposed ETH pools. Assume no new token issuance for provers and no reward income needed for liveness. Track each pool's balance, cost per successful fresh update and days until depletion, including days with no paying readers. When the budget runs out or evidence expires, pause the affected service. Keep all verification requirements in force.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
