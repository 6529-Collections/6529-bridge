# Delayed native updates and their cost

Keep this offline study internal. The local receipts show that the delayed verifier accepted selected synthetic records. They cannot establish availability on Ethereum. No fee, signer policy, application lifetime or budget has been approved here.

The [first roster change](rollover.md) adds 80 recorded advances, separates replay from continuing delivery and compares four measured paths into day two.

For the ten selected updates, the assumed Ethereum finality delay leaves no usable time for a 30-minute application even if the operator works for free. At a 60-minute lifetime, higher fees and competing submissions can still remove most of the useful time. Measure the application's remaining time after finality before deciding what to pay.

## Reproduce the closed sample

Run from the bridge checkout. The three inputs are sealed copies of the 900-slot trial, its native records and the separate direct and paid comparison. The loader checks the two report hashes in [inputs.py](inputs.py) and the [reference summary](../../fixtures/r19/compact/delayed-summary.json). It checks record order, height, root, support and receipt continuity. It relies on the original verifier run for signature and proof checks.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.delayed_costs.test_model
$inputs = @(
  '--trial', '../finality/stock-path/later-03.json',
  '--records', '../finality/stock-path/prefix-900/evidence/records.jsonl',
  '--paid', '../finality/price-guard/delay/current/summary.json'
)
python ../run.py ../.venv/Scripts/python.exe -B -m research.delayed_costs @inputs
python ../run.py ../.venv/Scripts/python.exe -B -m research.delayed_costs @inputs --price-wei 4000000000 --losses 0
python ../run.py ../.venv/Scripts/python.exe -B -m research.delayed_costs @inputs --price-wei 3000000000 --losses 0 --procurement-s 30
python ../run.py ../.venv/Scripts/python.exe -B -m research.delayed_costs @inputs --topup-wei 0
```

Repeat `--price-wei`, `--losses` or `--lifetime-s` to choose scenarios. All monetary calculations use integer wei. The tables round ETH for display. The CLI prints JSON and uses no network.

For a longer closed run, keep the three reference inputs. Add `--timeline` and `--snapshot-records` with immutable copies of the event log and matching native records. Supply their independent hex digests with `--timeline-sha256` and `--snapshot-records-sha256` and the agreed end slot with `--through-slot`. Use only a sealed prefix where the producer has finished the interval. Hash checks alone cannot prove completeness. The native prefix must match the 900-slot sample. The optional `--fork-fees` compares the original twenty direct calls with a separate Amsterdam execution report. It checks the fork revision and calldata matches and reports totals separately. Neither optional input contributes to the figures below.

## What the receipts show

The 30-second clock has eight slots per epoch and 360 epochs per day. The prefix reaches slot 900 at height 860, leaving 40 slots without blocks. It includes 103 native finality records. The delayed sample selected epochs 86, 87, 90, 96, 98, 100, 101, 102, 103 and 105. Each counts five of six active weight units in the first-day missing participant exercise. This sample does not identify responsibility for individual missing slots.

| Prague on local chain 31337 | Gas | Input bytes |
| --- | ---: | ---: |
| First direct update | 10,527,073 | 50,596 |
| Nine subsequent direct updates combined | 74,168,455 | 388,548 |
| Ten direct updates combined | 84,695,528 | 439,144 |
| Ten failed repeats of those calls | 13,242,970 | 439,144 |

The verifier and its helper cost 11,488,296 gas to deploy. The separate application reader cost 2,339,168 gas. Claim estimates are separate from relay receipts. Local proof assembly took 182.766 ms combined, including 120.736 ms for the first. The local submit calls took 1,521.169 ms combined. These figures exclude archive preparation, continuous observation and public inclusion. The model retains each measurement in `deliveries`.

Two additional runs started each route from genesis. At epoch 86, direct and paid delivery cost 10,527,073 and 10,619,585 gas. At 87 the figures were 10,543,130 and 10,635,630 gas. Both wrappers added 160 bytes. Both paid calls credited 0.05 test ETH, leaving about 0.03515 and 0.03513 before withdrawal at their local transaction prices. The model uses the larger difference of 92,512 gas as a proxy for subsequent paid calls. It uses the difference of 1,281,697 gas between fresh and sequential direct delivery at 87 to approximate loading a roster if the first candidate was skipped.

## When an application can use an update

The native record appeared 720 seconds after the selected epoch three times and 960 seconds after it seven times. The extra endorsement raised total age to 1,200 seconds four times and 1,440 seconds six times. The table covers 6,360 protocol seconds from the start of epoch 86 through the end of the sample at slot 900. The full report also covers the 27,000 seconds from genesis. Earlier native records count toward native availability. Only the ten selections count toward bridge availability.

| Allowed age in seconds | Native seconds | With support | At inclusion | After Ethereum finality |
| ---: | ---: | ---: | ---: | ---: |
| 1,530 | 6,360 | 1,230 | 836 | 0 |
| 1,800 | 6,360 | 3,420 | 3,111 | 0 |
| 2,700 | 6,360 | 4,920 | 4,798 | 1,472 |
| 3,600 | 6,360 | 5,160 | 5,099 | 3,698 |

Each application reserves 60 seconds for its action. An update can serve requests from availability until its timestamp plus the allowed age less that reserve. A newer result supersedes it. Epochs 102 and 103 shared support slot 864, so their overlap earns no extra time. The model assumes zero procurement delay, measured preparation rounded up to a second, 12 seconds of transport, 48 for inclusion and a further 1,000 for finality. These are scenarios. None of the Ethereum timing assumptions came from a live chain.

The original ten calls replay history. The support clock gives the earliest modeled opportunity. For a closed event log, `from_observation` instead starts delivery at the captured header slot. That distinction matters when an operator starts late. Neither clock measures public service. The model allows calls to land together in order and ignores block capacity and queues.

## Who pays and when

The illustrative offer requires at least one epoch of advancement and a native age of at most 1,530 seconds at inclusion. The routine pool starts its linear rise when the previously delivered native timestamp is 1,530 plus 300 seconds old. It reaches 0.02 ETH over the next 900 seconds. Two assumed user deposits add 0.03 ETH in total per successful update. This assumes renewed, eligible deposits with adequate expiry and a funded pool. A missed update earns nothing and leaves the previous timestamp unchanged. A subsequent update can draw only one capped offer. A direct relay can reset this clock without taking money. The simulation assumes none intervene.

Each paid winner bears the measured direct gas, the wrapper proxy and a 50,460 gas withdrawal proxy from the earlier pool trial. Each included loser bears the matching failed direct call. For logs without repeats, the model substitutes the Prague calldata floor of 21,000 plus ten times the sum of bytes and three times nonzero bytes. The model has no measurements for losing paid calls. Every attempt also costs an assumed 0.0001 ETH plus optional compute at `--per-hour-wei` times measured preparation hours. Sponsor credits are transfers. Adding them to operator outlay would double count funding. The model excludes deposits' transaction fees, ongoing infrastructure, capital costs and profit margins.

For each candidate the model finds the earliest integer inclusion second when the credit covers aggregate cost. It declines work that cannot break even by expiry. This represents equally likely winners sharing risk over repeated races. A specific losing operator receives zero. No one is guaranteed another opportunity. The simulation prices a new proof after a skip using the original receipt and the roster proxy. It cannot verify that alternate path. If a required handover is missed it gives no later day credit without recorded authorization.

| Gas price in gwei | Solo deliveries | With one loss per win | Solo 60-minute service in seconds | With one loss |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 10 | 10 | 3,698 | 3,698 |
| 3 | 10 | 9 | 3,698 | 3,698 |
| 5 | 2 | 1 | 499 | 19 |
| 10 | 0 | 0 | 0 | 0 |

At 4 gwei solo the model accepts five immediately, waits 169 seconds for epoch 105 and declines four. An operator with no competition has an incentive to wait longer while the payment rises. At 3 gwei solo, adding 30 seconds of procurement makes six calls expire before inclusion. Removing all user deposits at 3 gwei leaves one affordable call solo and none with one loss. At 5 gwei ignoring the cold load changes two and one affordable calls to four and two. This sensitivity is a reason to measure actual skipped paths.

## Annual procurement sensitivity

These are requested updates over 365 days, priced as if every target were available. Each target rounds forward to an epoch boundary. The 15-minute schedule produces 72 gaps of 16 minutes and 24 of 12 minutes per day. The model pairs each gap with each of the nine subsequent jobs, quotes at earliest inclusion and starts every next gap from a successful update. It does not extrapolate acceptance or promise continuous coverage.

| Minutes | Requests | Combined credits ETH | Outlay at 1 gwei with one loss | Solo at 5 | One loss at 5 | One loss at 10 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 35,040 | 1,433.5253 | 346.4845 | 1,472.3654 | 1,704.3905 | 3,401.7729 |
| 30 | 17,520 | 876 | 173.2422 | 736.1827 | 852.1952 | 1,700.8865 |
| 60 | 8,760 | 438 | 86.6211 | 368.0913 | 426.0976 | 850.4432 |
| 240 | 2,190 | 109.5 | 21.6553 | 92.0228 | 106.5244 | 212.6108 |
| 1,440 | 365 | 18.25 | 3.6092 | 15.3371 | 17.7541 | 35.4351 |

At 5 gwei with one loss, an average paid update needs 0.04864128 ETH. The 0.05 ETH cap covers an average gas price up to about 5.14 gwei with one loss and 5.95 solo. The hourly example offers 175.2 ETH from routine funds and 262.8 from users. Even though 438 exceeds 426.10, four of nine individual calls fall short. Covering those deficits without redistributing excess would require another 12.34 ETH over a year. The JSON reports deficits in `required_extra_wei` and the share of underfunded opportunities in `short_basis_points`.

Annual costs round mean gas per component upward. They exclude deployment, initial load and handover work. Adding the daily load proxy once per day would add 2.3391 ETH at 5 gwei. A longer sample needs separate evidence for roster changes, support across day boundaries, availability after missed updates and real operator competition. The ten receipts cannot price those risks.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
