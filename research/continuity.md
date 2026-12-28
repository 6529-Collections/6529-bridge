# Checkpoint continuity and recovery

The verifier can accept a new checkpoint when it has evidence linking that checkpoint to the authority it already trusts. During an outage, the operator needs the history that connects the last accepted checkpoint to the new one. A change in voting authority adds a separate requirement. The previous electorate must authenticate its successor before the bridge can use the new votes.

The experiments below use several native clocks and verifier versions. Their recovery intervals apply to those histories. [GAP-2](../docs/spec/README.md#open-qualification-gaps) tracks the broader requirement for the Keccak verifier.

## Evidence selection

| Situation | Study | Result to inspect |
| --- | --- | --- |
| The latest finalized block lacks enough subsequent evidence | [Earlier records](earlier_clock/README.md) | Which earlier target has the required support? |
| Votes arrive in the next epoch | [Available windows](delay_windows/README.md) and [delayed costs](delayed_costs/README.md) | Which weights were available before the epoch transition? |
| A window crosses midnight | [Delayed rollover](delayed_costs/rollover.md) and [daily handovers](stock_windows/README.md) | Which roster authorized the new one? |
| The operator restarts | [History capture](maintenance_pages/README.md) and [operator recovery](resume_operator/README.md) | Which retained records are sufficient to resume? |
| An application needs historical data | [Block index](stock_index/README.md) and [later wallet proof](stock_consumer/README.md) | Which accepted root authenticates the older record? |

## Long interruptions

A verifier can retain evidence for intermediate handovers without publishing every intermediate checkpoint to applications. A relayer that resumes work must first check the actual published predecessor and which earlier work still applies.

| Comparison | Studies |
| --- | --- |
| Reconstruct the input history | [Archive reproduction](long_history/README.md) and [independent native import](long_reader/README.md) |
| Store the whole roster or reopen it later | [Long recovery](long_link/README.md) and [roster openings](long_slim/README.md) |
| Resume after another relayer advances the head | [Reusing prior handovers](long_reuse/README.md) |
| Prepare daily authority separately | [Daily links](stock_link/README.md) and [transaction limits](stock_small/README.md) |
| Process a change in membership | [Recovery exercise](stock_recovery/README.md) and [inactive voter removal](stock_recovery/roster-change.md) |
| Select a recent checkpoint after catching up | [Final selection](stock_refresh/README.md) and [prepared history](stock_warm/README.md) |
| Continue publishing after recovery | [Additional updates](stock_series/README.md) and [appending three checkpoints](stock_tail/README.md) |

## Validator set costs

These studies measure the BLS predecessor and earlier native designs. Keep them separate from the [hash-based signature studies](signatures.md).

| Cost | Measurement |
| --- | --- |
| Assemble a committee and select a proposer | [Weighted draw](scale_draw/README.md) and [rolling window](window/README.md) |
| Store and reuse membership | [Roster lists](cache/README.md) and [public keys](scale_cached/README.md) |
| Reuse checked curve points | [Vote verification](scale_points/README.md) and [point addition](scale_fast/README.md) |
| Estimate costs at larger populations | [Roster size](../docs/r19/population.md), [native votes](../docs/r19/population-votes.md) and the [cost model](population_budget/README.md) |

## Application freshness

The [historical Sepolia snapshot](status_snapshot/README.md) records the facts available to a reader at a particular Ethereum block. [Local proof checks](ready_snapshot/README.md) measure verification with the inputs already available. The [transport comparison](ready_transport/README.md) includes fetching the evidence. Applications need to account for both when setting a maximum age.

[Research index](README.md) · [Rule 20 studies](rule20.md)
