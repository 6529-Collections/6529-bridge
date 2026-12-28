# Indexed duty inputs

[DescriptorKeys](DescriptorKeys.sol) constructs the expected public digest for one signed frame in the local trials. It checks the weighted primary draw, committee membership, order, omission pattern and active weight. It verifies neither signatures nor proofs. The original signed replay remains mandatory for acceptance.

## Source of each input

[The builder](build.py) adds one view getter to a separate copy of the registered duties contract. The getter returns the grant commitment and immutable table locations only once all registration pages pass. No extra key storage is needed. The caller must check deployment code and constructor arguments independently. The getter changes the duties code hash, so the link constructor needs a new bootstrap pin in any trial using this copy.

The caller supplies the signed frame context and exact voter indices. It must derive both seeds from trusted history and check the opening chain, mix, source, target and roots. The reader uses the proposal slot to select the proposer and RANDAO keys. Votes use the previous slot, including its seed and source when a boundary falls between the duty and its inclusion. The trial omits the lowest selected index at duty 311 only.

Each registered row already matches the ordered native ID. For each duty the reader fetches its role key, derives the native digest and constructs the 40-byte duty message. It writes the second half of the public key, the first half, the message, the four-byte big-endian leaf and twelve zero bytes. The leaf equals the duty slot minus 288.

The digest covers the domain hash, the 32-byte count and each 96-byte record in order. The proposer comes first, followed by RANDAO and then the voters in increasing index order. Changing a root changes the digest. The reader alone cannot tell which root is authoritative.

## Reproduction

Build with `research.descriptor_keys.build.build(work, size)` in a fresh external directory. The [local checks](checks.py) take the closed archive, BLS build output, reader build output, reference profile, new receipt file and seat count in that order. They replay the signed predecessor, install the registered roles and compare the indexed digest and summed weights for every frame from slot 312 through 320.

| Seats | Frames | Largest input | Peak gas | Gas over nine calls |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 9 | 4,356 bytes | 1,396,826 | 12,394,385 |
| 2,000 | 9 | 8,356 bytes | 2,718,524 | 24,342,371 |

Each measurement includes the standalone transaction and its calldata. The totals exclude enrollment, proof verification and the signed link. Both runs matched the reference digest for every frame. Each profile passed 14 refusal checks and four checks for a changed digest.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
