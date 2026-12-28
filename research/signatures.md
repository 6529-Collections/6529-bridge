# Hash-based validator signatures

The bridge has two ways to check validator signatures. A direct verifier checks each signature on Ethereum. In the second design, a fixed program checks the signatures off chain and Ethereum verifies a proof of that computation. Both approaches require an authenticated schedule, the correct signing key for each duty and a binding between the signer and the weight counted by the contract.

For the proposed design, start with the [cryptographic architecture](../docs/cryptography.md). For the measured update, see the [Keccak replay](indexed/README.md). The studies below explain how to compare those results with direct verification.

## Duty assignment and signing keys

An outgoing roster establishes authority for the incoming keys. A grant binds each key to a role and a range of slots. The position in a signature follows the duty slot even when the signature enters a later block.

| Step | Evidence |
| --- | --- |
| Establish the original grant | [Prior registration](../docs/r19/shs-registration.md) and [trial inputs](../fixtures/r19/shs/README.md) |
| Verify each assignment | [Ordered role keys](ordered_roles/README.md) and [delivery](ordered_delivery/README.md) |
| Reconstruct the frame | [Duty inputs](descriptor_keys/README.md) and [frame construction costs](descriptor_speed/README.md) |
| Check the public statement | [Registered six-seat example](registered_statement/README.md) and [descriptor check](descriptor_small/README.md) |
| Compare statement encodings | [Ethereum reconstruction](descriptor_statement/README.md) and [indexed votes](indexed_votes/README.md) |
| Rotate authorities | [Roster transition](../docs/r19/rotation-proof.md) and [vote carried across the boundary](../docs/r19/rotation-cost.md) |

## Direct verification

The [raw signature measurements](raw_signatures/README.md) isolate the cost of checking signatures. The [direct EVM implementation](indexed_evm/README.md) adds the voting context. The larger trials also measure the cost of installing keys and reconstructing the prior authority. Compare trials at the same point in that process.

| Seats | Predecessor and enrollment | Signed input | Delivery |
| --- | --- | --- | --- |
| 64 | [BLS predecessor](seats_prefix/README.md) | [Grouped duties](seats_input/README.md) | [Relay handoff](seats_delivery/README.md) |
| 1,000 | [Prior authority](thousand_prefix/README.md) and [role grants](thousand_roles/README.md) | [Vote groups](thousand_input/README.md) | [Finality checks](thousand_link/README.md) and [two relayers](thousand_delivery/README.md) |
| 2,000 and 4,096 | [Multi-committee predecessor](many_prefix/README.md) and [role tables](many_roles/README.md) | [Grouped inputs](many_input/README.md) | [Reader construction](many_link/README.md) and [larger installations](small_many/README.md) |

Each trial uses a synthetic history. The larger trials pair a signed predecessor with an experimental projection of the successor state. The [fixture inventory](../fixtures/r19/shs/README.md) records the applicable authority and slot ranges.

## Deployment and transaction limits

| Design choice | Comparisons |
| --- | --- |
| Reuse incumbent authority | [Short predecessor](short_prefix/README.md) and [unchanged members with new weights](reweight_prefix/README.md) |
| Split a deployment | [Reader modules](small_link/README.md), [program pages](small_pages/README.md) |
| Reduce predecessor cost | [1,000 seats](small_prefix/README.md) and [larger rosters](wide_small_prefix/README.md) |
| Separate state reads and updates | [StateFacts](small_facts/README.md) and [larger reader builds](small_many_link/README.md) |
| Split delivery | [Vote group continuation](slice_link/README.md) |

A smaller maximum transaction can make a route executable within a block limit while increasing total gas. Report the largest call, the sum of successful calls and the installation cost independently.

## Proof composition

The [single-duty Cairo proof](stone_duty/README.md) and [24-duty batch](stone_batch/README.md) measure different amounts of work. The [quorum comparison](shs_quorum/README.md) examines a registered update. Its [prover instructions](quorum_prover/README.md) identify the inputs, and the [rotation trial](quorum_rotation/README.md) follows a second authority.

For each measurement, identify whether Ethereum checks the assignment, the signature, the voting weight and the native finality record. The [voting-weight experiment](weights.md) is a useful control because it checks a polynomial statement about weights alone.

[Research index](README.md) · [Continuity and recovery](continuity.md)
