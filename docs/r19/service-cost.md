# Historical cost model for checkpoint reads

Use the [current reward model](../../research/paid_relay/NETWORK.md) to price a checkpoint in $6529 tokens. The figures below measure an earlier experiment in ETH.

A sponsor needs two prices. One pays to prove a shared checkpoint. The other pays to deliver it while an application can still use it. A third, separate fee can keep a second operator available. None of these buys a vote, changes TDH or authorizes a withdrawal.

## What the timing experiment changes

In a six-node replay, the Validator finalized 611 consecutive checkpoints 16 slots after each checkpoint slot. At 30 seconds a slot that alone takes eight minutes. The [public pilot](recovery.md) used a different source and a three-minute lifetime. Its contract settings cannot cover that eight-minute wait.

The [service model](../../tools/r19/sponsor_service.py) combines the [120 observed Sepolia delays](settlement-window.md) in order with hypothetical service terms. Each job starts at the source checkpoint. Allow 480 seconds for source finality, 60 seconds for processing and inclusion, then the observed delay until both providers report finality. Leave 60 more seconds for the app. The model assumes the observer can use the result at the poll. It omits the final hash recheck. The 120 delays share 20 observed finality events. This is one sample.

The 480 seconds apply to a checkpoint on the epoch boundary. An event in the following slot waits seven more slots for the next checkpoint in this example. At 690 seconds of source delay, only 59 of the same 120 jobs finish with enough time left under a 30-minute limit. An empty slot or a missed vote can change that delay again.

## Availability at the start of a request

Each row starts with no accepted checkpoint and runs until the end of the 120th interval. The first coverage column counts when a user can start and keep using the same accepted result. The second requires the result to remain the latest for the entire minute. A new finalized checkpoint replaces the old one. The calculation counts overlapping time once, and excludes periods when the latest result has expired.

| Lifetime | New checkpoint every | Usable jobs | App keeps its snapshot | App needs latest throughout |
| --- | --- | ---: | ---: | ---: |
| 20 min | 32 min | 0 | 0% | 0% |
| 30 min | 32 min | 120 | 11.189% | 11.189% |
| 30 min | 16 min | 120 | 22.348% | 22.348% |
| 30 min | 8 min | 120 | 43.513% | 43.513% |
| 60 min | 32 min | 120 | 98.656% | 96.113% |

Every row uses the same number of jobs over a different length of time. An eight-minute cadence costs four times as many calls per day as a 32-minute cadence at the same price per call. The test contract accepts eight updates at eight-epoch spacing. The shorter spacings and the 120-job schedule are model inputs. They need their own implementation.

A job that qualifies exactly at the last permissible instant earns a credit under these terms and adds zero seconds of coverage. Totals include jobs that settle after the end of the observation window.

## Cost of late delivery by the primary

Assume a budget of 170 million gwei, a fee of 100,000 per usable job, a cost of 50,000 per attempt and a price of one gwei per unit of gas. The [Prague measurement](settlement-window.md#what-a-sponsor-would-have-to-cover) averages 765,463 per NIC publication after rounding. Both prices and fees are hypothetical. Every fifth primary takes four minutes after source finality. The standby starts after 90 seconds and needs a minute. Each operator that starts incurs the attempt cost. The faster operator sends, pays gas and can collect the job's single credit.

| 30-minute lifetime | Usable jobs | Paid by sponsor, gwei | Primary net, gwei | Backup net, gwei |
| --- | ---: | ---: | ---: | ---: |
| Normal primary | 120 | 103,855,560 | 6,000,000 | 0 |
| Slow primary alone | 109 | 94,335,467 | −3,520,093 | 0 |
| Slow primary and standby | 115 | 99,528,245 | 3,600,000 | −3,127,315 |

The standby spent 1,200,000 on 24 attempts. Five late calls cost 3,827,315 with no reimbursement. The other 19 earned 1,900,000 after reimbursing gas. Under this exact workload a fee of 264,596 per usable standby job covers its attempts and late gas. It excludes idle time, proof hardware, storage and network costs. A new fee also requires a new budget calculation. A fixed retainer for demonstrated readiness keeps the price independent of who wins an individual job.

The sponsor reserves one offer per scheduled duty until the poll. A standby uses the same reservation. Successful claims consume their reservation. Unusable results release it. A 50-million budget served 57 of 120 normal jobs. Under the [Amsterdam data floor](prover-scale.md) the offer for this particular input rises to at least 1,391,160 gwei at the same assumed price. These numbers cover the small local proof. We have no destination price for a full execution proof or a large roster.

## Refusing a late job

In the last scenarios the operator asks before sending whether the expected inclusion age leaves 20 minutes for settlement and one minute for use. It knows the quoted inclusion time, never the future poll. The 20-minute allowance is an illustrative round number close to the slowest observation. A later sample can exceed it.

* The short lifetime leads to zero publications. Without this check the primary lost 97,855,560 gwei. With the check it spent 50,000 on the first attempt and the feed stopped.
* With a 30-minute lifetime and the standby, the first four jobs pass. The fifth lacks room. Each successor needs its predecessor, so 115 later jobs wait. Independent recovery evidence matters as much as having a backup builder.
* With a 40-minute lifetime, eight-minute cadence and the same standby, all 120 jobs pass. Coverage is 97.285% for a pinned read and 85.097% for a continuously current one. The backup nets 1,200,000 gwei.
* With 65 minutes and 32-minute spacing, the same exercise gives 99.321% and 96.222%. The application has to accept much older information.

Choose age and replacement semantics per application. A historical reputation display and a withdrawal have different consequences. No age, provider, budget, recovery key or payment rule was activated. See the [funding options](prover-economics.md) and [proving measurements](prover-scale.md).

## Repeat offline

```sh
python -B -m tools.r19.sponsor_service
python -B -m unittest tools.r19.sponsor_service_test
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
