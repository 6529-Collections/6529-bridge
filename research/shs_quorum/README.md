# Cost of a voting proof for registered SHS keys

For this small synthetic case, **checking the votes directly is cheaper**. A transparent proof of the arithmetic reached the same answer in a disposable Ethereum environment. Both routes still check all 24 selected synchronized hash signatures (SHS).

The test asks whether an enrolled validator set finalized block 296 and whether a specific principal had NIC 36 from one rater there. The application reads that historical result in the same transaction that accepts the block. The chain ID is 31337. No production contract, asset or real validator participates.

## What Ethereum authenticates

* The [earlier native BLS trial](../../docs/r19/shs-registration.md) supplies the explicit bootstrap. It processes 287 signed blocks and authenticates the experimental registration in the state finalized at 264. The old set authorizes the SHS keys. There is no bridge vote.
* The [direct verifier](../../test/r19/shs/ShsLink.sol) and [proof experiment](QuorumLink.sol) start with that authority. They check the selected block, its history and the earlier participation, finality and randomness records. They check nine proposals, nine randomness duties and six votes from slots 312 through 320. Each signature has to match the assigned role, message and physical leaf number.
* The vote due at slot 311 is absent. At 312 the state records 296 as final. Eligible support was 89,000 of 106,500. The target at 312 received 87,500 before the next boundary. The 19,000 included at 320 counts only after that decision. The bridge publishes 296. Neither 312 nor 320 becomes a new anchor.
* The [reader](QuorumRead.sol) derives the key for this principal's NIC total. It checks the state path, record type, signed score and number of raters. A mismatch rolls back the update. The application sets no freshness limit in this historical trial.

The [prover](../quorum_prover/README.md) uses Plonky3 with FRI and Keccak. Its 17 public inputs describe six active weights, three roster totals, four masks and four tallies. Solidity derives those inputs from the evidence. The proof checks the weighted sums, three strict thresholds and the separation of a late vote. Solidity reconstructs the native transitions for the specific case in which all three thresholds pass. It also checks the actual finality records. The contract pins the generated verifier's runtime hash.

Neither a valid arithmetic proof nor the mere execution of a later block establishes native finality. This case assumes enough honest native voting weight validates the signed target and its ancestors. It uses consecutive slots, a projected SHS state, short key ranges, all active seats and no first-day weight. The registration rule is experimental. The BLS bootstrap still requires conventional cryptography. The fixed seeds support reproduction. They offer no confidentiality guarantee.

## What it costs

These are **mined local transactions** on Prague. Input bytes include the function selector, ABI and constructor arguments. Both paths share the same first 28 transactions. Each total charges those transactions once, then only the setup and delivery for that route.

| Step using the fixed packet | Calls | Gas | Input bytes |
| --- | ---: | ---: | ---: |
| Shared bootstrap, BLS replay and enrollment | 28 | 199,939,813 | 741,677 |
| Direct contracts | 4 | 8,660,483 | 43,121 |
| Direct update and NIC read | 1 | 3,148,723 | 59,396 |
| Direct total | 33 | 211,749,019 | 844,194 |
| Proof route contracts | 5 | 13,686,546 | 66,852 |
| Update and NIC read with a 64-row proof | 1 | 8,185,551 | 124,932 |
| Proof route total | 34 | 221,811,910 | 933,461 |

The [packet](../link_packing/LinkPacket.sol) reproduces 78,432 evidence bytes and 740 claim bytes from 59,176 literal bytes. Its 268 fixed copy instructions omit only repeated bytes. All 54,336 signature bytes travel unchanged. This encoding requires exact lengths and equalities. Branches with other lengths or repeated fields need their own encoding. The original ABI remains usable for comparison.

| Original ABI with no packet | Gas for update and read | Input bytes |
| --- | ---: | ---: |
| Direct | 3,182,959 | 79,396 |
| With a 64-row proof | 7,954,109 | 144,996 |
| With a 1,024-row proof | 10,021,414 | 188,068 |

The packet reduces bytes on both paths. Its decoding and extra call cost more than the calldata saving on the proof route. A separate [rotation experiment](../quorum_rotation/README.md) checks a change of membership with the same arithmetic verifier.

### Rejections and replacement

Two unrelated simulator accounts preview the same transaction before one delivers it. The proof route and direct route use different senders. An identical redelivery by the other account fails. The failed packed delivery costs 4,990,560 gas when deliberately mined. Check the accepted head before submitting.

With the 64-row proof, 17 packed and 27 original-ABI [disagreement cases](controls.py) failed before acceptance. They include a valid proof for different weights, an incorrect leaf, wrong role and incorrect state read. The full ABI also allows changes to the anchor, openings, slots and carry. Each failure emitted no logs and left the accepted record and storage hash unchanged. The deliberate failures and duplicates are excluded from successful totals.

## Reproduce locally

Use the [offline prover build](../quorum_prover/README.md) for `APP`. Use Foundry 1.7.1 with a cached Solidity 0.8.37 compiler, a matching standalone `SOLC` executable and the [Python dependencies](../../requirements.txt). Run from the bridge checkout. Replace the capitalized paths. Choose new work directories for each rehearsal. The harness creates a disposable loopback chain and stops it on exit.

```sh
python -B -m unittest -v research.link_packing.test_packet research.shs_quorum.test_inputs
forge build --offline -j 2 --out OUT --cache-path CACHE research/shs_quorum/QuorumRead.sol research/shs_quorum/QuorumLink.sol research/shs_quorum/PacketRead.sol
python -B -m research.shs_quorum.rehearse PACKED APP OUT SOLC --profile tiny --packed --controls
python -B -m research.shs_quorum.rehearse FULL APP OUT SOLC --profile tiny --controls
python -B -m research.shs_quorum.rehearse LARGE APP OUT SOLC --profile test
python -B -m research.shs_quorum.report PACKED FULL LARGE
```

The [receipt report](report.py) checks the recorded call sequence, sender switch, transaction inputs, proof identity, event agreement and per-route sums. It uses the local receipts as evidence of cost. Only running the underlying verifiers checks the actual signatures and proof. Keep the generated synthetic history in the local lab.

[Proof composition](../signatures.md#proof-composition) · [Research index](../README.md)
