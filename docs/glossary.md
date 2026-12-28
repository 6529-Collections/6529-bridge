# Bridge glossary

A checkpoint identifies a block the Ethereum verifier has accepted. An application uses that block's root to check a particular record. The [Keccak trial](architecture.md) checks these two steps separately.

## Native authority

| Term | Meaning |
| --- | --- |
| Native | On 6529chain, the source of the checkpoint. Ethereum is the destination in this trial. |
| Native finality | The source consensus has finalized a block. Publication on Ethereum can happen later. |
| Publication | The Ethereum verifier accepts a checkpoint and records its commitment. A receiving application can then verify individual claims against it. |
| Anchor | The independently trusted starting point. The trial assumes the old validators finalized block 264 and that role enrollment was valid. |
| Slot | A scheduled opportunity to produce a block. A slot can pass without a block. |
| Height | A block's position in the chain. Height counts produced blocks, so it can diverge from the slot number. |
| Epoch | A group of slots used for voting. The Keccak trial groups eight slots per epoch. |
| Roster | The ordered list of validators with their voting weights and eligibility for a period. A seat is a position in that list. |
| Duty | A validator's assignment to vote, propose a block or authenticate a randomness reveal. A block can carry a vote from an earlier slot. |
| Grant | An assignment of a signing key to one validator for one role and a range of duty slots. |
| Synchronized hash signature (SHS) | A stateful hash-based signature. The trial selects a signing position, or leaf, by subtracting the grant's first slot from the duty slot. A signer must never reuse a leaf for a different message. |
| Handover | A change in the roster or its grants. The verifier needs evidence from the prior authority before relying on the new one. |
| Native rule | The source rule in force for a duty or record. The destination's verifier version identifies which evidence the contract can check. |

The [key rotation test](r19/shs-registration.md) illustrates why the duty slot matters. A vote from slot 575 arrives in slot 576 after the roster changes. Its signer has a different position on the new list. The vote retains the position and weight from 575.

## Claims and reads

| Term | Meaning |
| --- | --- |
| Commitment | A digest that lets a verifier check evidence about a set of data. A reader still needs a source for the data. |
| Keccak | The hash function the trial uses to bind data to digests. The verifier also checks the native evidence and a proof of the signed duties. |
| Gate | The Ethereum contract that checks updates and records accepted checkpoints. The [local gate](../research/indexed/Burst.sol) also checks application proofs. |
| Claim | A proposed checkpoint update with evidence tied to the previous accepted state. On the two-call route, a prepared claim waits for confirmation. |
| Verifier domain | A digest that identifies the gate's chain, contract address and proof configuration. The gate includes it in each claim identifier. |
| Accepted identifier | The identifier the gate records for a successful claim. It binds the verifier domain, the preceding identifier and the claim. |
| Block root | The digest that binds the block header fields and the state commitment. Pass this root to `open`. |
| State root | The digest of the native state fields committed inside the block. It differs from both the block root and the accepted identifier. |
| Head | The latest checkpoint this gate has published. The source chain can be further ahead. |
| Opening | A proof that links a record or its absence to a particular commitment. A missing proof leaves the value unknown. |

## Four times to keep separate

| Time | Meaning for a reader |
| --- | --- |
| Native block time | `nativeTimeMs` gives the observation time in milliseconds. The application's minimum acceptable time is inclusive. |
| Native finality | A later native state records the selected block as final. In the trial, block 320 records finality for 304. |
| Destination inclusion | An Ethereum block includes the call that publishes the checkpoint. The delivery contract records the block timestamp in seconds. The native payout rules use it to check the deadline. |
| Destination finality | Ethereum finalizes the block containing the publication. Check the observation's age again at use. |

## Application records

A principal is the 6529chain identity a wallet can be bound to. A wallet address and a principal identifier select different records.

| Record | What it tells an application |
| --- | --- |
| NIC total | The signed sum of NIC ratings for a principal and the number of raters. The [read test](../research/indexed/READ-PATHS.md) returns 36 from one rater. |
| REP | Reputation. A total for one category and an aggregate across categories use different keys. |
| TDH | A daily holding measure. The applied day and wallet proof distinguish the direct wallet total from the consolidated total for a group of wallets. |

The [software development kit](../sdk/README.md#read-state-from-typescript) describes the evidence for each supported record. A personal rating from one rater and the stored total for a principal are separate records even when their scores match.

## Work and payment

| Term | Meaning |
| --- | --- |
| Prover | The party that produces the proof for a checkpoint claim. The [local replay](../research/indexed/README.md) uses existing proofs. |
| Relayer | Anyone who submits evidence on Ethereum. Different senders can prepare and confirm one update. Neither decides native finality. |
| Courier | The relayer who delivers the selected proof in the [native payment model](../research/paid_relay/NETWORK.md). A replacement can deliver without changing the prover's price. |
| Reserve | Funds set aside from settled issuance for scheduled publications in the native model. Earlier publication requests use separate user deposits. |
| Bond | A prover's own funds at risk in the [bonded trial](../research/paid_relay/BONDED.md). A proved delivery failure can pay evidence submitters from this amount. |
| Requester | A user who deposits $6529 for an earlier checkpoint. Several requesters can share the cost of a single update. |
| Delivery record | The Ethereum contract records the accepted statement, a hash of the prover's output, the relayer's address and the delivery time. The [native payout model](../research/paid_relay/PAYOUTS.md) checks this evidence before paying either worker. |

[Documentation index](README.md)
