# Signature retirement during a relay outage

A relay has a queued identity update that passed the old rule. When service returns, the new roster lacks enough eligible TDH. In this proposal the reader keeps the last result as history and shows current status as unavailable. A missing result says nothing about the person's NIC or TDH.

This [offline exercise](../../tools/r19/migration_policy.py) compares policy choices for 6529chain. The schedule and weights are invented. No Validator rule or bridge contract implements this schedule. A qualifying checkpoint says nothing about how a user authorized an underlying action. It grants no right to transfer assets, recover an account or cast a governance vote.

## Example with 120 TDH

The threshold is **more than 80** in every epoch. Seats without active keys stay in the denominator. A and B enroll at epoch 1, C at epoch 2. E has a previously committed enrollment that takes effect at epoch 5. D never enrolls.

| Epoch | Version and test | Eligible TDH | Reading |
| --- | --- | ---: | --- |
| 1 | v1 counts classical signatures while enrollment is voluntary | 120 | Provisional |
| 2 | v2 requires both signatures from each counted seat | 100 | Paired |
| 3 | v2 applies the new roster and weights | 80 | Insufficient |
| 4 | v3 ignores every classical signature | 80 | Insufficient |
| 5 | v3 counts post-quantum signatures from A, B and E | 110 | PQ only |

The first roster assigns A, B, C and D 40, 35, 25 and 20 TDH. At epoch 3, E replaces D and the weights become 40, 30, 10 and 40. A, B and C now hold exactly two thirds. Even if E sends both signatures, its enrollment has yet to take effect. Checking the upcoming roster before scheduling retirement would expose this gap.

The relay loses access to history at epoch 4. On restart the old epoch 2 update is only 151 seconds old. It still fails because the reader checks the independently supplied current epoch, version, roster and exact tip again. A classical retry alone counts for zero. A fresh epoch 5 update qualifies until its source age exceeds the [demo limit](recovery.md) of 180 seconds. Delivery never resets that clock.

## What the exercise assumes

A trusted source supplies the current epoch, time and canonical checkpoint after checking continuity from a pinned anchor. It also supplies the sets of signers verified for the stated checkpoint. Missing history means no tip. The exercise checks eligibility only. It performs no signature checks, consensus, storage recovery or [Ethereum verification](hash-checkpoints.md). The outage and restart are separate calls with the same queued input.

Before adoption, decide who commits the retirement schedule and the replacement keys, how much enrolled TDH the next roster needs, and which services can tolerate a gap. This example leaves ordering and historical reads outside the identity policy. It gives a relay no way to lower the threshold or select a different policy during an outage.

## Reproduce offline

Run from the repository root with Python 3.12.

```sh
python -B -m tools.r19.migration_policy
python -B -m unittest tools.r19.migration_policy_test
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
