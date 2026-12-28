# Quorum proof costs for a six-to-five handover

The [direct Trial 03 verifier](../../test/r19/shs/RotationLink.sol) used **13,962,890 gas** across three advances. Requiring four additional arithmetic proofs brought the total to **31,004,967 gas**. Both paths checked the same signed frames and returned the same three checkpoints. This experiment measures the extra cost of checking the arithmetic twice. It leaves signature compression and larger electorates open.

## What the verifier checks

The old BLS electorate finalized the initial SHS grant at height 264. Both local replays checked the same 287 BLS blocks. The six old SHS validators then controlled the change to five. Their authenticated fixing state at 552 commits to the incoming roster and its grants. The link checks the new assignments when it accepts the next checkpoint at 584. A failed advance rolls back that installation.

[The local build](build.py) checks the direct source digest, copies the dependencies into a fresh directory and adds [proof checks](Arithmetic.sol) to the copy. The generated 64-row verifier has runtime Keccak `7a6680374afe150b5b2ef9bb2916b1bfaa9e298ef29846d3169de50b8c3df320`. It uses the [same constraints](../quorum_prover/air.rs) as Trial 02b. Each of three tallies must exceed two thirds of W. This profile assumes all seats are active, X equals W and F is zero.

Anyone can submit a proof. A successful call stores one boolean under `keccak256(abi.encode(words))` for a dynamic array of 17 integers. The [public inputs](../quorum_prover/rotation.py) contain six weights, W, X, F, four participation masks and four tallies. The fifth and final voter on day two has index 4. The weight at index 5 is zero and every mask must exclude bit 5. The link reconstructs each array from the authenticated roster, parent openings and signed frame transitions. Matching arithmetic can serve multiple histories. The cache has no power to choose a history.

| Required proof | W | Previous | Current | Timely | After carry | Proof bytes | Transaction gas |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 552 through slot 575 | 106,500 | 106,500 | 89,000 | 90,000 | 90,000 | 65,232 | 4,223,260 |
| Old vote included at 576 | 106,500 | 106,500 | 89,000 | 90,000 | 106,500 | 65,272 | 4,128,675 |
| 584 through slot 608 | 90,000 | 90,000 | 73,500 | 73,500 | 90,000 | 68,432 | 4,303,364 |
| 592 through slot 616 | 90,000 | 90,000 | 73,500 | 71,500 | 90,000 | 65,552 | 4,221,463 |

The vote from slot 575 kept its old index 3 and weight 16,500. The new list places that validator at index 2. The first proof stops before inclusion. The second proof uses the same saved old inputs and adds the vote only after the boundary transition. The new list removes one key and adds 2,500 weight to another.

## What the receipts show

| Operation | Direct gas | With proofs |
| --- | ---: | ---: |
| Advance to 552 | 3,681,630 | 3,751,919 |
| Rotate and advance to 584 | 6,907,437 | 6,978,045 |
| Advance to 592 | 3,373,823 | 3,398,241 |
| Four proof submissions | 0 | 16,876,762 |
| All successful transactions including setup, old history and two NIC reads | 227,879,882 | 250,669,518 |

Update calldata rose from 252,780 to 520,028 bytes. The largest call used 95,972 bytes. The verifier runtime occupied 22,188 bytes and the modified link occupied 22,484. Its creation input including arguments used 46,101 bytes. Each path checked 73 SHS signatures across 27 frame occurrences, including slot 608 twice. Both reads returned the preloaded NIC score of 36 from one rater.

Each update had one account simulate the bytes, a second submit them and the first retry after acceptance. The retry reverted. The controls also cover invalid proofs, an altered vote signature, an unused seat, the wrong carry index, missing proofs and a stale NIC opening. The second run stages valid day-two and carry proofs early. Neither can authorize 552. The totals above exclude deliberate failures. The report records their receipts separately.

## Repeat the comparison

Use Foundry 1.7.1, Solidity 0.8.37 and the [project dependencies](../../requirements.txt). Keep the frozen synthetic [Trial 03 archive](../../tools/r19/rotation_frames.py) with its [BLS inputs](../../tools/r19/rotation_prefix.py). Use a local copy of the [prover build](../quorum_prover/README.md) and its four rotation proofs. Replace APP with the build directory, PROOFS with its rotation directory, ARCHIVE with the original rotate-03 directory and SOLC with the compiler path. Use a fresh external directory BUILD and new result paths.

```sh
python -B -m research.quorum_rotation.build BUILD APP SOLC
python -B -m research.quorum_rotation ARCHIVE PROOFS BUILD ordered.json
python -B -m research.quorum_rotation ARCHIVE PROOFS BUILD early.json --prestage
```

The runner starts separate ephemeral Prague chains with ID 31337, using Anvil's built-in accounts and zero-value calls. It compares transaction inputs, authenticated roots, history, weights, events and NIC readings. Compare the two reports' successful gas totals. Block hashes and timings can vary.

The [direct replay assumptions](../../docs/r19/rotation-cost.md) still apply. The trial uses a pinned synthetic bootstrap, a scripted roster change, idle transactions and honest voting weight validating the skipped history. The arithmetic proofs establish none of those assumptions. Both routes remain local test software with no authority over assets.

[Proof composition](../signatures.md#proof-composition) · [Research index](../README.md)
