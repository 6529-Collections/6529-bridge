# Second reader for the Keccak checkpoints

This reader rebuilds the statement behind the checkpoints at 288, 296 and 304 from the saved calldata. It is written in Python and shares no code with the contracts or the test tools. All nine saved updates give the same claim as the one the verifier accepted.

It answers one part of the first question in the [inference guide](../../docs/inference.md#1-independent-checkpoint-reconstruction). It replays the public inputs of saved proofs. It does not verify a proof or a signature and it does not generate a new proof.

## Run it

Use Python 3.10 or later with `pycryptodome` from the [locked packages](../../requirements-ci.lock). No compiler, node or network is needed. Run from the repository root.

```sh
python -B research/second_reader/compare.py
python -B -m unittest research.second_reader.test_reader
```

The first command compares 26 fields of each claim and the published root. For 304 it also compares the two public inputs with the ones the prover recorded in [range_cost.json](../paid_relay/range_cost.json). It exits with 1 if anything differs.

| Height | Signed duties | First public input | Second public input |
| ---: | ---: | --- | --- |
| 288 | 4,625 | `a0d3b57075f66f33ea3b3c0578990631` | `2669db071d2030c49ed7cf9e87bbe362` |
| 296 | 4,625 | `332dcd142feb46ec3b7a4926ad3a0a6b` | `556979008bf4753172275038a7937d64` |
| 304 | 4,626 | `a96943f0d508db7f56536e4804afbae0` | `407daa5b540cdeb6fd1edfdeb0599b6b` |

The repository records the public inputs for 304 only. The values for 288 and 296 follow from joint roots that match the accepted claims.

## What it computes

1. **Enrollment.** It opens the roster and the grants under block 264, then rebuilds the stake tree, the seat table and the 34 enrollment statements.
2. **Committees.** It draws the committees with the native shuffle from the randomness records and compares every mask and weight with the packet. The contract takes the mask hashes from the packet and leaves the shuffle to the proof.
3. **Proposers.** It draws each proposer from the seed and the published cumulative weights.
4. **Blocks.** It rebuilds the vote section with its bitmap, the body, the header, the history and the block root of nine blocks.
5. **Finality.** It processes each epoch, counts the votes and compares the finality record of every block.
6. **Statement.** It derives the vote and proposal duties, folds them in order and computes the joint root and the two public inputs.

One seat did not vote in slot 311. The packet names it as seat 7. The reader confirms this with the vote bitmap that block 312 commits to and, at 304, with the participation record of epoch 38.

## Inputs an independent operator still needs

The reader takes these values from the packet. The contract does the same and relies on the proof for them.

| Input | Where it is first used | What is missing |
| --- | --- | --- |
| Two words at the start of each assignment sheet | `Trial._assignment`, as `draws` and `order` | Their encoding. The repository has no description of how they follow from the shuffle. |
| Second word in `nodes` of each frame | `Trial._duties`, in `6529.AzItem.v1` | The format of the statement for one group of signatures. |
| `proposal` of each frame | `Trial._duties`, in `6529.AzItem.v1` | What it commits to. The block root does not cover it. |
| First word in `nodes` of each frame | `Body._descriptor` | The signatures below it. The format is in [NativeShsPieces](../../test/r19/shs/NativeShsPieces.sol). |
| Seat, grant and opening lists of the 32 groups | `RosterLite._groups` | The 4,096 key IDs, role keys and opening heads. Without them the proposer ID of a block cannot be tied to its seat. |
| Finality of block 264 | `RosterLite.authority` | A separately authenticated Validator record, as listed in [GAP-1](../../docs/spec/README.md#open-qualification-gaps). |

The encodings of the other statements appear only in [Trial.sol](../indexed/Trial.sol) and [RosterLite.sol](../indexed/RosterLite.sol). A written description would let somebody build a reader without the contracts. We had to read them for the field order.

## Limits

The reader covers the same bounded history as the contract, with one block per slot and seats that are all active. It assumes 264 is final and the keys were enrolled correctly. The tests change 200 random bytes in each packet and require a refusal or a different claim. The first two mismatches we saw were mistakes in our reader.

[Research index](../README.md)
