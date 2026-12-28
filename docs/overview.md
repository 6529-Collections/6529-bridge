# Checkpoints and state proofs

An Ethereum application needs two facts to read 6529chain state. First, the block it relies on reached finality under the authorized validator set. Second, the requested record had a particular value at that block. The bridge checks the first fact once and publishes a [block root](glossary.md). Each application checks the second fact against that root.

For example, a public goods fund can check that a reviewer belonged to an eligible group when a vote took place. A separate contract can verify the outcome of the vote at the same checkpoint. Each specifies its own record key and interprets the result under its own rules.

## A complete state read

The [local example](../research/indexed/READ-PATHS.md) opens a NIC rating at block 304. The same procedure applies to any supported record. The heights and signing window below belong to the synthetic history.

### Evidence for block 304

The [Keccak trial](architecture.md) uses a synthetic 6529chain history with 4,096 validator seats. The verifier starts with the root of block 264. The trial assumes the previous validators finalized that block and the network enrolled the signing keys correctly.

1. Block 264 commits to the next roster and its signing grants. The [roster reader](../research/indexed/RosterLite.sol) checks both records under that root. The grants cover slots 288 through 351. Each validator has separate keys for votes, proposals and randomness. The duty slot selects the signing position for each synchronized hash signature.
2. The native state at block 320 records block 304 as final. The [native reader](../research/indexed/Trial.sol) checks evidence through slot 328 for votes supporting the target at 320. At each epoch boundary it applies the transition before counting votes first included in the boundary block.
3. A prover supplies a compressed proof for the signed duties. Anyone can submit it. On the two-call route one relayer prepares the claim and another can finish it. The [gate](../research/indexed/Burst.sol) checks the proof against the claim and the current predecessor before publishing block 304. Preparation alone leaves the accepted head unchanged.

The published root belongs to 304. The later blocks supply evidence about that earlier state. The gate relies on enough honest native voters executing the target state correctly. It checks selected transitions and does not replay every native transaction. No extra bridge committee signs the result.

### Record authentication

The [test application](../research/indexed/read_paths.py) starts with the identifier of a principal, the identity being rated. It builds the exact key for that principal's NIC total. A rating from an individual rater and a reputation score have different keys.

The application passes the block root, key and proof to `open`, along with its freshness requirements. The gate checks the path against the published root. The application interprets the returned bytes under the native rule.

| Outcome | Decision |
| --- | --- |
| The record contains 36 and a count of one | Use those values for that principal at 304. A stored score of zero would also be a value. |
| A successful proof returns empty bytes for another principal | That key is absent at this root. Apply the rule for an absent record. |
| The archive has no proof, or the gate rejects the path | The answer is unknown. Try [another archive](../research/indexed/ARCHIVE.md) for the same root and key or defer the decision. |

An application starting with a wallet also needs evidence that the wallet belongs to the principal and that the principal is active. Check all those facts at the same root. The [integrator guide](integrators/README.md) describes the read policy. The [TypeScript examples](../sdk/README.md#read-state-from-typescript) use separate histories for wallet bindings, balances and voting outcomes.

A transaction inclusion proof identifies a transaction in a block. To check that it succeeded, ask for its execution result. A checkpoint alone gives no permission to spend, mint or release assets on Ethereum.

## Blocks available to applications

The [local replay](../research/indexed/README.md#read-the-result) compares two routes after Ethereum has accepted 288. One publishes 296 and then 304. The other goes directly to 304. Only the first route lets an application open a record at 296 through the gate. Even though the NIC total matches at both heights, a proof for 296 fails against the root of 304.

A reader can require the latest published root and a minimum native block time. The latest publication can still be stale. An application also needs to decide when the Ethereum block containing that publication is final. A local transaction receipt cannot establish Ethereum finality.

The skipped publication covers one specific gap. Missing source blocks and changes of authority require their own evidence. In a [separate key rotation test](r19/shs-registration.md), the old roster finalized its successor before the switch. A vote arriving in the first new block kept its old key and weight. If evidence of the handover is missing, stop at the last authenticated checkpoint.

## Funding checkpoint publication

The relayer pays Ethereum gas in ETH, even if the transaction fails. In the [local demo](quickstart.md), a simulated 6529chain ledger pays the prover 200 $6529 and the successful relayer 180 $6529 for an on-time delivery. The [cryptography guide](cryptography.md) explains how the ledger can verify the result using an Ethereum receipt or storage proof.

The [native payment model](../research/paid_relay/NETWORK.md) funds scheduled checkpoints from a reserve of settled issuance. Users can pool deposits for earlier updates. The [bonded auction](../research/paid_relay/BONDED.md) puts the winning prover's own funds at risk if nobody delivers the proof on time.

The demo checks existing proofs. In a [separate timing run](results/continuation.md#how-long-the-proof-took), generating a fresh proof for 304 took about 80 minutes. The [auction schedule](results/continuation.md#when-can-the-auction-start) determines how much of the four-hour window the prover has left after selection.

[Documentation index](README.md)
