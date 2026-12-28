# Stable membership with new weights

This offline comparison uses the same signed predecessors, exact genesis pins and height 279 proofs as [the direct link](../short_prefix/README.md). The full 7,096 pairs across trials 05, 06 and 07 match by native position, account, key ID, compressed key, affine coordinates and both membership flags. Every incoming weight differs from its predecessor.

## Authority and scope

The [derivation](derive.py) applies only to the weighted roster helper. It preserves native key and point verification, initial roster checks, weighted path verification and the [direct verifier](../short_prefix/WindowMethods.sol.in). The [builder](build.py) compares the complete bytecodes for NativeEvidence, NativeBody and ShortProofs with the reference. The BlsWindow change binds the new SeatBook creation program.

This experiment requires stable membership, positive weights, every member active and no first-time member. The genesis parser enforces those conditions, including the exact flags. A weight update cannot add an account, change an ID or choose a different point or either flag. These narrower assumptions exclude legitimate native changes. Such changes require the original list verifier.

Only the original electorate finalizes the checkpoint at 264. Each replacement page independently opens into the resulting authorized root for day 20747. It reconstructs every native leaf from the authenticated old ID, account, fixed flags and the submitted weight. The same Merkle-sum function checks the sibling digests and weights. The final page must reproduce W, X and F as well as the seat count. Until then no new duties become available. The next offset is public, and callers switch after each page.

## Data layout and API

The ABI stays the same. For day 20746, submit the ordinary 218-byte rows. For day 20747 call `openRoster(uint32 day, uint32 offset, bytes rows, bytes proof)` with consecutive big-endian uint64 weights in native order. Each page carries 128 weights, except the final remainder. The [encoder](pages.py) supplies the original successor path with the two uint64 totals X and F, then each 32-byte sibling and its uint64 sum.

The old code pages retain a leading STOP byte. Each 169-byte old row stores 32 bytes of ID, eight of weight, one active flag, 32 of account and two 48-byte affine coordinates. The old point check still validates the full padded G1 encoding. Removing the two 16-byte zero runs makes room for the account. Returned G1 values restore those zeros. A new page contains one STOP byte and its packed weights. This layout requires a separate adapter for readers such as `descriptor_speed` that directly inspect the earlier code pages. Ordinary getter callers need no layout access.

The harness checks both list orders, all active weights, both days' duty assignments and every returned point. It checks the weighted primary in eight slots per list. Negative controls cover changed account and flags, key order, an unrelated native membership path, a different successor weight, changed proof sums, missing bytes, skipped or duplicate pages, stale replay and premature publication. The original 287 tip and all incoming weights agree with the reference.

## Local Prague receipts

Both sets of measurements include the creation and installation of every required helper. Successor rows compare the final page calls alone. Callers alternate in reverse order for the replacement pages. The 16,000,000 gas and 125,000-byte transaction limits apply to this local Prague comparison only.

| Seats | Reference successor gas | Replacement gas | Reduction | Reference bytes | Replacement bytes |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 58,498,393 | 5,538,903 | 90.53% | 220,864 | 10,848 |
| 2,000 | 116,947,684 | 11,025,342 | 90.57% | 442,208 | 22,208 |
| 4,096 | 239,441,915 | 22,453,586 | 90.62% | 906,368 | 46,208 |

| Seats | Calls | Reference total gas | New total gas | Net reduction | Largest charge | Total bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 21 | 149,811,862 | 97,568,760 | 34.87% | 10,319,160 | 333,729 |
| 2,000 | 39 | 281,204,540 | 176,494,317 | 37.24% | 10,314,383 | 573,617 |
| 4,096 | 75 | 557,319,282 | 342,568,057 | 38.53% | 12,484,351 | 1,078,939 |

Helper deployment, initial list processing and the old link cost more with the new point layout. At 4,096 seats these charges rise by 197,989, 386,784 and 1,652,331 gas respectively. The quoted net reduction includes those increases.

## Reproduction

Use the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1 and cached Solidity 0.8.37. Use the corresponding frozen predecessor and opening files, and fresh work directories outside the repository and inputs.

```sh
python -B -m unittest research.reweight_prefix.test_pages
python -B -m research.reweight_prefix "$ARCHIVE05" "$COMPANION05" "$WORK05" 1000
python -B -m research.reweight_prefix "$ARCHIVE06" "$COMPANION06" "$WORK06" 2000
python -B -m research.reweight_prefix "$ARCHIVE07" "$COMPANION07" "$WORK07" 4096
```

Each run produces `summary.json` and `receipts.json`. The ABI is in `WORK/work/foundry-out/BlsWindow.sol/BlsWindow.json`. The following example uses a new local chain 31337 and zero-value development calls, with the same inputs and a separate fresh work directory.

```python
from research.reweight_prefix import build, install
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import Lab

out = build(work, seats=1000)
with chain() as rpc:
    lab = Lab(rpc, out)
    result = install(lab, archive, companion, seats=1000)
```

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
