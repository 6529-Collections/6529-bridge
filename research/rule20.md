# Rule 20 experiments

These studies test two independent operations on synthetic native histories. A validator handover changes which keys and weights can authorize the next checkpoint. A NETWORK instruction authorizes a particular action on Ethereum. Success in the first operation gives an application a root against which it can verify the second.

**Rule 20** identifies a source protocol experiment. **V25 through V39** identify destination verifier designs. The signed histories in this series use BLS. For the Keccak verifier and hash-based roles, see the [signature studies](signatures.md).

## Source records and authority

| Record or transition | Evidence |
| --- | --- |
| Signed source history | [Native replay](r20_native/README.md), [weight change](r20_native/day2.md) and [departure](r20_native/turn.md) |
| Ordered members | [List commitment](r20_list/README.md) and [key and account binding](r20_bindings/README.md) |
| Weight changes | [Weight tables](r20_weights/README.md) and [unchanged membership](r20_reuse/README.md) |
| Two consecutive handovers | [Verified pairs](r20_pairs/README.md) and [proposer accounts](r20_account_cost/README.md) |
| Proposer assignments | [Weighted selection](r20_draw/README.md) and [historical openings](r20_history_index/README.md) |
| Vote timing | [Late inclusion](r20_late/README.md) and [delayed finality](r20_delayed/README.md) |
| Evidence for early completion | [Signed histories](r20_early_input/README.md) and [threshold check](r20_catchup/early.md) |

For an unchanged member list, compare the ordered key and account commitment before reusing it. Use the effective day's weights. A change in membership requires fresh evidence for the new list.

## Destination verifiers

The version numbers track alternative implementations. Before comparing costs, match the roster, terminal block, number of handovers and accepted output. A route that reuses state installed by a previous call has a different initial cost from one starting with an empty contract.

| Design | Evidence and comparison |
| --- | --- |
| Initial readers | [Full replay](r20_native/README.md) and [compact handover](r20_compact/README.md) |
| V25 | [Compact BLS verifier](r20_medium/README.md) and [64-member comparison](r20_turn64/README.md) |
| V26 and V27 | [Committee costs](r20_fast64/README.md) and [smaller deployment](r20_small64/README.md) |
| V28 | [64- and 256-member histories](r20_wide_input/README.md) and [larger verifier](r20_wide/README.md) |
| V29 | [Inputs](r20_large_input/README.md) and [identity pages](r20_large_roster/README.md). Compare the [resumable verifier](r20_large/README.md) with its [relay handoff](r20_resume/README.md). |
| V31 and V32 | [Catch-up publication](r20_catchup/README.md) and [reuse after competing publication](r20_catchup/carry.md) |
| V33 and V34 | [Seven-frame measurement](r20_early_meter/README.md), [split verification](r20_frames/README.md) and [restart](r20_tail_resume/README.md) |
| V35 | [Proposer and eligibility checks](r20_pick/README.md) and [interrupted update](r20_tail35/README.md) |
| V36 | [Two signed histories](r20_unit/README.md) and [routine updates](r20_routine/README.md) |
| V37 and V38 | [Committee lookup](r20_directory/README.md) and [first-inclusion accounting](r20_tally/README.md) |
| V39 | [Daily list installation](r20_page_fold/README.md) and [small roster changes](r20_small39/README.md) |

The [weight transport comparison](r20_vote_only/README.md) varies how often the verifier reads a table. A design with a larger installation cost recovers it only if enough later calls use that installation.

### Conditional gas schedules

These estimates apply an alternative execution cost schedule to recorded inputs. Compare them with one another under the named interpreter. Use receipts under the target fork for deployment estimates.

| Inputs | Conditional cost study |
| --- | --- |
| V29 and V30 | [Large roster](r20_large_meter/README.md) and [controller deployment](r20_catchup_meter/README.md) |
| V31 and V32 | [Single publication](r20_modules_meter/README.md) and [competing publication](r20_progress_meter/README.md) |
| V34 | [Continuation after another caller advances](r20_frames_meter/README.md) |

## Applications

The [one-way NETWORK action](r20/README.md) records a value under a narrow authorization. The [native execution](r20_native/action.md) and [transaction commitments](r20_tx/README.md) establish which action the source approved. Compare the [destination evidence](r20_destination/README.md) with the [prepublication check](r20_precheck/README.md).

Follow the same instruction through [V27](r20_action27/README.md) and [V39](r20_action39/README.md). The [bound variant](r20_action39_bound/README.md) checks the instruction during publication. A later checkpoint can retain an earlier authorization. The receiver must enforce single use across both roots.

Wallet reads exercise a different application. Start with [two wallets under V31](r20_wallet31/README.md). Compare [V35 reads](r20_claim35/README.md) with an [atomic publication and read](r20_claim35/ATOMIC.md). Check the resulting fields in the [V36 export](r20_claim35/V36.md).

[Research index](README.md) · [SDK guide](../sdk/README.md)
