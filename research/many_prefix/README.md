# Multi-committee BLS predecessors

These two offline synthetic trials use the [Trial 05 reader](../thousand_prefix/README.md) with the same weighted list and finality rules. The [derivation](build.py) checks the earlier source pins with CRLF normalized to LF and generates Solidity only in a new external directory. It checks the bytecode hashes for [2,000 seats](build-2000.json) and [4,096 seats](build-4096.json). The [archive loader](source.py) checks the independent pre-vote profile digest before using any signed data.

## Scope

Each old electorate is active for eight-slot epochs. For a list of size `N`, the native number of committees per slot is `k = min(16, max(1, ceil(N / 1600)))`. At relative slot `j`, committee `c` has ordinal `q = j*k+c`. It occupies the permutation from `floor(N*q/(8*k))` up to but excluding `floor(N*(q+1)/(8*k))`. Adjacent cuts share a boundary, so their union in order is the single slot slice.

| Profile | Committees per slot | Aggregate mask | Count vector | Roster pages | Last page |
| --- | --- | ---: | ---: | ---: | ---: |
| [06](pins-2000.json) | 125, 125 | 3 | 250 | 16 | 80 |
| [07](pins-4096.json) | 170, 171, 171 | 7 | 512 | 32 | 128 |

Slot zero casts no vote. In these fixtures each subsequent duty has one aggregate covering every group, with one occurrence of every assigned position. The signature covers the same vote digest across its groups. The verifier retains the repeated-digest refusal. This bounded reader rejects partial masks and non-unit counts. It authenticates the complete ordered aggregate and maps its two words of duty positions into eight or sixteen words of electorate participation. Other native patterns require a different reader.

Each page proves 128 entries or the final remainder under an already authorized weighted root. Callers alternate. The helper checks every point, flag, identifier and weight. The roster remains unavailable until the last page closes its totals. Replay starts from the genesis electorate. The next roster must agree with the old finalized commitment at 264. The [replay](replay.py) checks native finality and participation for every block from 263 through 287. The transition at 280 occurs before counting its vote. The accepted tip at 287 is a signed parent, while the finalized block is 264.

## Reproduction

Use the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1 and cached Solidity 0.8.37. Run from the repository root. Supply the matching frozen synthetic archives and fresh work directories outside the repository and input archives. All receipts come from zero-value calls on a new local Prague chain 31337.

```sh
python -B -m unittest research.many_prefix.test_shape
python -B -m research.many_prefix "$ARCHIVE06" "$WORK06" 2000
python -B -m research.many_prefix.baseline "$ARCHIVE06/profile.json" "$WORK06/work/foundry-out" 2000
python -B -m research.many_prefix "$ARCHIVE07" "$WORK07" 4096
python -B -m research.many_prefix.baseline "$ARCHIVE07/profile.json" "$WORK07/work/foundry-out" 4096
```

The full run writes `summary.json` and `receipts.json`. It records the hash of the ABI encoding without retaining a second copy. The [genesis baseline](baseline.py) verifies all ordered points and weights with a deterministic test seed. It makes no claim about signed progression. The genesis file commitment comes from the independently pinned profile. Reconstructing it from raw native genesis files is outside this reader.

In Python call `package(archive, size)` for the four prefix components in [ABI order](../../tools/r19/shs_prefix.py). Use `build(work, size)` to get an artifact directory. Pass it to a fresh [Lab](../../tools/r19/shs_cost.py), then call `install(lab, archive, size)` for verified results. The returned fields are `plan`, `head`, `anchor`, `roster` and the ordered incoming `weights`. The retained BlsWindow getters include `idsRange`, `activeWeights`, `proposerAt` and `committeeAt`. The helper returns all active weights as big-endian eight-byte values in roster order.

## Trial 06 measurements

At 279 the epoch 34 tally was 912,845,000 of 1,032,500,000 with 1,750 participants. The 2,000 incoming weights summed to 980,745,000. Two full runs matched every receipt's calldata hash, events, gas and sender. The largest call used 8,132,577 gas and 39,323 input bytes.

| Prague operation | Receipts | Input bytes | Gas |
| --- | ---: | ---: | ---: |
| Deployment | 1 | 39,323 | 8,132,577 |
| SeatBook creation | 1 | 7,140 | 1,602,730 |
| Old list | 16 | 442,208 | 116,948,224 |
| Old blocks | 156 | 854,800 | 1,063,780,827 |
| Incoming list | 16 | 442,208 | 116,948,524 |
| Total | 190 | 1,785,679 | 1,307,412,882 |

## Trial 07 measurements

At 279, 3,584 positions contributed 3,727,487,500 of 4,260,864,000. The incoming 4,096 weights summed to 4,030,384,128. Every old block was submitted separately. Two full runs matched every receipt's calldata hash, events, gas and sender. The maximum charge was 8,134,379 gas and the largest submission carried 39,332 bytes.

| Prague operation | Receipts | Input bytes | Gas |
| --- | ---: | ---: | ---: |
| Deployment | 1 | 39,332 | 8,134,379 |
| SeatBook creation | 1 | 7,172 | 1,604,497 |
| Old list | 32 | 906,368 | 239,444,809 |
| Old blocks | 287 | 1,010,140 | 2,048,360,197 |
| Incoming list | 32 | 906,368 | 239,445,133 |
| Total | 353 | 2,869,380 | 2,536,989,015 |

The 16,000,000 gas and 125,000 input byte limits apply per transaction in this Prague rehearsal. These receipts give no deployment or transaction budget guarantee under other gas schedules.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
