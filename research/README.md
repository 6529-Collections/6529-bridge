# Bridge research

The proposed bridge uses a Keccak verifier on Ethereum and pays for checkpoint publication on 6529chain. Start with the [protocol architecture](../docs/architecture.md) for the verification rules or the [reward protocol](paid_relay/README.md) for the payment rules. The directories here contain the implementations, measurements and alternative designs behind those choices.

## Checkpoint publication

| Question | Implementation | Evidence |
| --- | --- | --- |
| Which validator keys have authority? | [Roster and grant reader](indexed/RosterLite.sol) | [Initial checkpoint and handover assumptions](../docs/architecture.md#the-trusted-first-checkpoint) |
| Which signatures does the proof cover? | [Consensus reader](indexed/Trial.sol) | [Public statement and witness](../docs/cryptography.md#public-statement-and-witness) |
| What changes on Ethereum? | [Publication contract](indexed/Burst.sol) | [Keccak verifier replay](indexed/README.md) |
| Can a second relayer finish an update? | [Publication state machine](indexed/STATE-MACHINE.md) | [Competing deliveries](../docs/audit/community-review.md#follow-competing-deliveries) |
| Can an application choose its own key and checkpoint? | [State reads](indexed/READ-PATHS.md) | [Independent archives](indexed/ARCHIVE.md) |
| How much evidence can the next update reuse? | [Continuation reader](paid_relay/carry21.py) | [One-call measurements](../docs/results/continuation.md) |

The local Keccak replay verifies existing proofs. It starts with trusted authority for a bounded history. The [evidence inventory](../docs/audit/disclosure.md) identifies which inputs a fresh prover still needs.

## Proving and delivery

| Question | Experiment | Interpretation |
| --- | --- | --- |
| Who pays? | [Reserve and user deposits](paid_relay/NETWORK.md) | Compare the six daily budgets with an earlier update paid for by users. |
| Who earns the fees? | [Auction and bond](paid_relay/BONDED.md) | Distinguish the winning prover, the successful relayer and the submitters of evidence after a missed delivery. |
| Can each worker spend the proceeds? | [Native balance tests](paid_relay/PAYOUTS.md) | A separate Validator build credits synthetic $6529 balances and processes transfers. |
| Do all the balances reconcile? | [Settlement](paid_relay/SETTLED.md) | Follow one job through funding, execution, refunds and the two recipients' balances. |
| Is the deadline feasible? | [Cold proof generation](paid_relay/STOPWATCH.md) | Compare the measured duration with the [auction opening time](../docs/results/continuation.md#when-can-the-auction-start). |

## Comparative studies

The studies below change one or more of the signature scheme, source history, clock, verifier program and destination rules. Their results apply to the stated configuration.

| Research question | Where to start |
| --- | --- |
| How much signature data must Ethereum process? | [Hash-based signatures](signatures.md) covers key registration, direct verification, batching and proof composition. |
| Can an operator recover after a long absence? | [Continuity and recovery](continuity.md) covers late votes, daily changes of authority, archives and restarts. |
| Which parts of a validator set can Ethereum reuse? | [Rule 20 studies](rule20.md) compare roster commitments, weight updates, handovers and application reads on synthetic BLS histories. |
| What can an Ethereum application verify about an identity or asset? | [Rule Set 19 studies](../docs/r19/README.md) cover state reads, identity, governance and custody. |
| What does a polynomial check alone establish? | [Public voting weights](weights.md) separates the FRI computation from signature and finality verification. |

## Comparing results

Record the input history, initial authority, target block, verifier version and destination rules. Then compare the final state and the work charged to each participant. Count installation, checkpoint publication, application reads and failed transactions separately. A per-update figure assumes the named predecessor and any previously installed data.

For timing, distinguish elapsed time for generating a new proof from the time to submit a saved one. For the scope of each run, see [test results](../docs/results/README.md). To reproduce a result or contribute a new comparison, use the [inference guide](../docs/inference.md).

[Documentation index](../docs/README.md)
