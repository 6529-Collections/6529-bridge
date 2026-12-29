# Prover selection, bonds and missed delivery

The [auction](bonded.py) selects a prover before anyone needs to compute the proof. Each bidder quotes a proving fee and a delivery fee. The lowest eligible total wins. The winner risks its own bond if it fails to commit an output or if nobody delivers the proof on time.

The network pays for scheduled checkpoints out of settled issuance. Requesters fund earlier updates with pooled deposits. Both use the same bidding rules. All amounts below use synthetic $6529.

## What a prover does

1. Quote two prices for one job. The quote covers the destination, funding, deadlines and bond. It contains no proof or proof hash.
2. The leading bidder locks 3 from its own balance. A cheaper bid releases those coins immediately. Selection uses total price, then worker address, then the signed message digest. When no signing domain is available, the local replay refuses a tie between two quotes from the same worker.
3. At selection the [worker service](bond_run.py) dispatches one job. The 380 bid beats 430. Only the winner can bind an output hash. A worker can still choose to compute early at its own expense. If the selection block passes without an award, the auction returns the leading bond and releases the scheduled allowance or refunds each selected deposit in full. Other requests stay open. A new auction requires a new deposit from each refunded user.
4. Anyone can deliver. A matching first delivery after binding and strictly before the cutoff pays the worker 200 and the actual courier 180. The worker also gets its 3 back. The accelerated buyers put up 300, 200 and 500 and get back 186, 124 and 310.

If selection never happens, release the leading bond. If the selected worker misses the output window, return the entire job budget and forfeit all 3. No one needs Ethereum evidence in that case. A job cannot be sold again. A later auction needs a fresh eligible statement.

## If nobody delivers after the winner binds an output

Wait for evidence under a verified Ethereum header at or after the cutoff. A stopped relay or an unanswered request proves nothing. The next window can open while the earlier money stays locked.

The Validator trial records who first paid for each required native evidence transaction. Both must use the same header. An account proof checks the contract code. A storage proof can show an empty slot or the retained result. A receipt can show a late delivery. A missing log alone cannot prove absence.

A proved failure returns all job funds to the reserve or depositors. The bond pays 0.65 to the account submitter and 0.60 to the result submitter. The remaining 1.75 stays in a system balance with no spending path. Neither repeated evidence nor the caller who closes the job can redirect the payment. If two jobs share an account proof at the same contract and block, only the first failed job to settle pays the account reward. A cached proof with no known payer still supports a refund. Its reward stays forfeited.

| Evidence with two payers | Fee | Reward after fee |
| --- | ---: | ---: |
| Account | 0.4844736 | 0.1655264 |
| Empty storage | 0.3814912 | 0.2185088 |
| Late storage | 0.4093440 | 0.1906560 |
| Late receipt | 0.4718336 | 0.1281664 |

One wallet submitting both absence proofs spent 0.8470848 and received 1.25. A defaulting worker doing that itself lost 2.5970848 including fees. No extra coins came from daily issuance or refunds. Only a completed evidence pair earns these rewards on failure. On success the submitters pay their own fees. A courier can submit both proofs from its delivery budget.

The rewards are trial constants. They cover the measured native fees. They exclude Ethereum fees, retry costs and a price for storing payer records. A fee above either reward removes that payer's incentive. The 3 bond has no calibration against the harm from delaying a 380 job. The worker also risks its bond if it produces a proof but no courier delivers.

## What was tested

The Validator test revision is `3da6a62361ff5c96778a347e3ebabf7a66b6a13e`. The [previous delivery test](SETTLED.md) supplies signed height 32 fixtures on chain 31337. The [comparison](bond_readback.py) checks nine Validator settlements. Eight cover scheduled and accelerated success, late delivery and proved absence using the applicable evidence routes. The ninth starts bidding earlier and allows a skipped output slot. It checks the signed terms, two prices, job, output, payer records, returned funds and balances after restart. Eight additional controls cover one payer, repeat submissions and failure to bind an output.

The native tests use signed quotes, system votes, charged proof submissions and signed spending. Scheduling, bidding and settlement use direct test calls. The Ethereum headers and finality inputs are synthetic. The source uses the bounded SHS trial with an assumed authorized starting state. The new compact verifier has its own pinned code and route. It ran five local delivery histories through the bridge model. The signed Validator comparison used the original integrated verifier. Both use the prepared height 304 proof after selection. Neither run times fresh proving inside the bid.

## What one paid update costs

These local Prague measurements cover height 296 to 304 with 4,096 seats and the same omitted duty. The update includes both calls and the delivery record. Applications pay separately to read a fact.

| Version | Install | First checkpoint | Paid update |
| --- | ---: | ---: | ---: |
| Earlier compiler tuning | 59,009,416 | 6,630,467 | 5,499,884 |
| [Three recompiled modules](module_build.py) | 60,077,919 | 6,460,522 | 5,396,231 |
| [Modules and compact input](wire19.py) | 60,502,644 | 6,460,522 | 5,342,558 |

The last row costs 1,472,768 to prepare and 3,869,790 to confirm. A late delivery still burns gas. No delivery reward follows. A failed attempt can cost the preparation alone. Installation plus first use costs 1,323,283 extra versus earlier tuning. At 157,326 saved per repeat it would take nine similar updates to recover that premium. This two-checkpoint fixture cannot demonstrate nine repeats.

The compact encoder reconstructs shared fields for one frame layout. The runner checks exact expansion and uses the original encoding for the first checkpoint. Preparation fell from 37,924 to 36,708 bytes. Confirmation stayed at 96,804. The 96,048-byte proof and 25,536 opening bytes are unchanged. Zlib made each of the three parts larger. The [two calldata floors](floor_cost.py) total 5,327,100 gas. Getting below five million requires removing at least 8,178 nonzero bytes or equivalent at current trial prices. Execution must also fit.

## How long to allow for proving

See [the full run](STOPWATCH.md) for measured time and paid gas on the same checkpoint. The smaller experiment below used a sample.

The [timing comparison](time19.py) ran eight batches for slot 321 and their parent twice per layout, reversing the order. All 72 outputs matched their original proof bytes. The workers here are local processes run by one winning prover.

| Processes and threads | Mean seconds for nine proofs |
| --- | ---: |
| One with eight | 68.582 |
| Two with four each | 54.023 |
| Four with two each | 53.461 |

Two processes saved 21.2% on this sample with half the observed peak memory of four. Repeating that mean across 32 groups and adding the recorded remaining work gives an estimate of 42 minutes 12 seconds. This estimate uses the separate range verifier at 6,060,830 gas. It excludes queues, transfers and chain delays.

The worker policy reserves 300 seconds for delivery and rejects the short 2,399-second example. The scheduled 4,800-second window and the earlier accelerated auction have room for the estimate. The fixed 60-second binding example tests timing rules only. The longer native example binds 5,160 seconds after selection.

## Reproduce the tests

Run these from the bridge checkout with the checkpoint tools installed.

```sh
python -B -m unittest research.paid_relay.test_bonded
python -B -m research.paid_relay.bond_run --compact
python -B -m research.paid_relay.wire19
python -B -m research.paid_relay.floor_cost --compact
python -B -m research.paid_relay.floor_cost --sizes
python -B -m research.paid_relay.time19
```

The timing command reads measured records. Use `--records` with the original timing directory to compare its hashes. To check the separate signed trial, run the first command in the bonded Validator checkout. Run the second in the bridge checkout with the original two signed fixture exports and the captured log.

```sh
cargo test --locked --offline -p chain-exec --test checkpoint_pay together -- --show-output > "$BOND_LOG"
python -B -m research.paid_relay.bond_run --signed signed32.json --miss signed32-miss.json --native "$BOND_LOG"
```

[Checkpoint rewards](README.md) · [Research index](../README.md)
