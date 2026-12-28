# Ethereum checkpoint verifier

The verifier publishes a 6529chain block root after two computations agree on the same ordered validator duties. The consensus reader determines who was eligible, what each participant had to sign and how much weight arrived in time. The proof verifier checks that the authorized keys signed those messages.

A publication gives applications a new root to use alongside previously published roots. A state read checks a record under an already published root. Delivery for a reward adds a record of the accepted output and the transaction sender.

| Operation | Contract | Result |
| --- | --- | --- |
| Authenticate the roster and read consensus evidence | [RosterLite](../research/indexed/RosterLite.sol) and [Trial](../research/indexed/Trial.sol) | The reader returns a candidate for verification. |
| Verify the proof and publish | [Burst](../research/indexed/Burst.sol) | The verifier records the accepted checkpoint and its native time. |
| Authenticate a record | [StateProof](../src/r19/StateProof.sol) | The calling application decides how to use the result. |
| Record a paid delivery | [Publication](../research/paid_relay/Publication.sol) or [NativeGate](../research/paid_relay/NativeGate.sol) | An event and a storage commitment identify the output, relayer and time. |

The implementation runs on a local Ethereum chain with ID 31337. The `choice` and [cached](../research/indexed/cached/Burst.sol) profiles install different amounts of fixed program data. The [cryptographic architecture](cryptography.md) explains how the signature proof binds to the voting calculation.

## The trusted first checkpoint

The bridge starts from a trusted checkpoint. The choice of network and finalized block root determines which history the Ethereum verifier follows. The verifier checks subsequent updates relative to that root. A relayer can supply the next proof but cannot replace the starting root.

For a deployment, publish the source network, block height, block root, rule version and destination verifier address. An operator can compare the root with a locally verified finalized record and check the verifier code and deployment parameters before adopting it. Who selects the first live checkpoint and how the network announces it remain open for review.

In the synthetic trial, the previous validators fix the next roster and role grants in block 264. They finalize 264 at 280, before the new grants start at 288. The contract takes finality at 264 and correct key enrollment as assumptions. Its first task is to authenticate the roster and grants under that root.

## Evidence and deployment parameters

The prior state authenticates the roster and signing grants. The reader checks committee assignments, the randomness used for each draw and each validator's first participation. [Body](../research/indexed/Body.sol) reconstructs the ordered block contents. Changing a duty changes the public input the proof must satisfy.

The deployment fixes the program commitments, module code and reader contracts. The [build driver](../research/indexed/compile_lab.py) compiles the pinned inputs. The [replay](../research/indexed/replay.py) installs the program data and checks existing proof packets. Generating a fresh proof requires [additional inputs](audit/disclosure.md#limits-on-reproduction).

## Trace the update to 304

In this gapless history, height equals slot. One epoch has eight slots. The trial uses distinct stateful hash-based signing keys for votes, proposals and randomness duties. The expected leaf position comes from the duty slot relative to the start of the key grant. Inclusion can happen later. The randomness mix uses a committed reveal.

| Slot | What the verifier needs |
| ---: | --- |
| 264 | The pinned block commits to the next roster and role grants. |
| 288 | The grants start. The verifier binds the first new block to its parent and the prior history. |
| 304 | The block whose commitment an application wants to use. |
| 320 | A later target includes the realized native finality record for 304. |
| 328 | The verifier finishes checking support for that target. The published checkpoint is still 304. |

[Trial.preview](../research/indexed/Trial.sol) checks the selected state and the nine frames from 320 through 328 for this update. At an epoch boundary it runs the native transition before counting votes included in that frame. A vote first carried in 328 cannot help the transition at 328. Counting that vote early changes the input to the finality rule.

The gate also checks the destination clock. At 300 seconds per slot, the 24-slot interval from 304 to 328 is two hours. An earlier destination timestamp cannot pass the gate's time check for 304. This is a condition of the synthetic test calendar. It does not predict production latency.

The trial relies on sufficient honest native voters having executed the target. Solidity checks a bounded projection of the state transition. The verifier does not execute every source transaction, choose among arbitrary forks or authenticate a replacement roster from the votes of that roster alone.

## Publication and state changes

| Call | Effect on the two-call route |
| --- | --- |
| `inspect` or `follow` | Returns a candidate for the first update or a continuation. No publication. |
| `prepare` or `advance` | Records a pending identifier and emits `Prepared`. The accepted block stays unchanged. |
| `confirm` | Requires the matching pending claim for the current predecessor and a valid proof. Stores the head, records its native time under the block root and emits `Finalized`. |
| `latest` or `open` | Reads a checkpoint or checks a record under a published block. Neither method advances the chain. |

A second sender can confirm a prepared claim. The identifier includes the verifier domain and the previous accepted identifier. If another update wins, an old pending flag alone gives no right to confirm against the new head. The contract also exposes `advanceOnce` for a single-call continuation and `confirmAndOpen` for atomic confirmation and a checked state read. The two-call gas figures do not measure these alternatives.

## Checkpoint rewards

The winning prover commits to the proof output on 6529chain. The relayer submits that output to the Ethereum contract selected for the job. With [Publication](../research/paid_relay/Publication.sol), the contract calls a separate verifier. With [NativeGate](../research/paid_relay/NativeGate.sol), the same contract checks the proof and records delivery.

Once Ethereum finalizes the record, anyone can prove it to Validator. The [native settlement rules](../research/paid_relay/SETTLED.md) credit the selected prover and the sender recorded by Ethereum in $6529. The [operator guide](operations/README.md) describes competing deliveries, missed deadlines and evidence recovery.

[Documentation index](README.md) · [Read a checkpoint](integrators/README.md)
