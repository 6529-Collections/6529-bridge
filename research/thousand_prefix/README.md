# Trial 05 weighted BLS handover

This local Prague experiment replays a synthetic eight-slot consensus prefix of 1,000 active seats. A prior-authorized roster determines every proposer and committee. The signed day-one fix at slot 264 announces the next list. The old electorate must finalize that checkpoint before anyone can open the new list. The replay continues to the exact parent at slot 287.

## Reproduction

Use the [repository Python dependencies](../../requirements-ci.lock), Foundry 1.7.1 and cached Solidity 0.8.37. Run offline from the repository root. Point `ARCHIVE` to the approved synthetic prefix and choose a fresh `WORK` outside the checkout and input archive.

```sh
python -B -m unittest research.thousand_prefix.test_pages
python -B -m research.thousand_prefix "$ARCHIVE" "$WORK"
python -B -m research.thousand_prefix.unit "$WORK/work/foundry-out"
```

The full run writes `summary.json`, `receipts.json` and `prefix-05.abi` in the new directory. It creates a fresh chain 31337, uses Anvil development accounts for zero-value calls, then stops that process. There is no endpoint or signing option.

The last command separately verifies the repository's [unit-weight fixture](../../fixtures/r19/compact/scale-1000.abi). It exercises nine signed votes with one omitted participant, checking all nine native draws and the committee positions used by each aggregate. This sample uses its own genesis and provides no authority for Trial 05.

In Python, `package(archive)` returns the [old prefix components](../../tools/r19/shs_prefix.py) in ABI order. The [input pins](pins.json) identify the genesis profile retained before voting and the resulting public observations. Package decoding alone confers no authority. Pass the artifact path from `build(work)` to a fresh [Lab](../../tools/r19/shs_cost.py). Then call `install(lab, archive)`. Its result contains byte strings `plan`, `head`, `anchor` and `roster` plus 1,000 incoming integer `weights` in native order. The lab retains the addresses and ABIs of BlsWindow and SeatBook.

## Verification and storage

The [builder](build.py) checks [source hashes](sources.json) after normalizing CRLF to LF. It derives the adapted reader in the new directory and checks [compiler outputs](build.json). The original sources stay unchanged.

* **Bound helper creation.** Any caller can submit the exact pinned SeatBook creation program once. The window checks its hash, creates the helper itself and permanently binds its address. The helper accepts appends only through that window. No external account has an enrollment role.
* **Public page preparation.** Eight calls open each list in native key order. Each of the first seven calls carries 128 seats. The last carries 104. The [page encoder](pages.py) supplies native entry bytes and affine public points. The verifier checks every public key, point, ID, flag and weight, including the ordering boundary between pages.
* **Weighted paths.** Each page opens to the independently authorized day and roster root. The proof supplies active and first totals followed by three sibling digests and weights. Unpaired nodes carry forward. The final page closes the scan only when all accumulated totals match. Partial lists cannot serve duties. The old and incoming rosters are checked separately even where every ordered key ID survives.
* **Read-only lookup.** The [page store](SeatBook.sol) writes checked IDs, weights, active flags and padded G1 points to immutable STOP-prefixed code. The full page occupies 21,633 bytes. It draws the primary using total weight and the native network, slot and seed. It computes the canonical permutation and returns 125 positions for each native duty.
* **Grouped votes.** Positive counts retain their full BLS multiplicity. A 125-position mask identifies participants within each committee. The relay maps those positions into four 256-bit words for each vote epoch. A key contributes its active weight once. The replay checks the full 1,000-bit native participation and its high positions separately. It preserves the original FFG ordering, processing an epoch transition before admitting the arriving block's votes.

The generated window uses the registered mode with a zero external enrollment pin. It retains the published roster reads and adds `bitmap(epoch)`, `idsRange(day,start,count)` and `activeWeights(day)`. The last returns 1,000 big-endian eight-byte weights. Partial work is resumable by a different caller. The read methods for subsequent duties require the complete handover.

## Measured predecessor

The [replay](replay.py) checks the full participant bitmaps and native finality fields at heights 263, 264, 268, 272, 276, 279, 280, 284 and 287. It also checks each identifier after opening and reads every active weight. At 279, 875 positions in epoch 34 contributed 232,932,500 of 266,250,000. The transition at 280 finalized 264 before counting the arriving votes. All 1,000 weights changed for the next roster. Their new total is 254,872,500.

| Local Prague operation | Receipts | Input bytes | Gas charged |
| --- | ---: | ---: | ---: |
| Window deployment | 1 | 39,019 | 8,066,595 |
| SeatBook creation | 1 | 7,140 | 1,602,708 |
| Initial list | 8 | 220,864 | 58,498,134 |
| Old blocks, up to four per call | 74 | 776,008 | 609,706,827 |
| Incoming list | 8 | 220,864 | 58,498,242 |
| Total | 92 | 1,263,895 | 736,372,506 |

The largest receipt charged 8,591,489 gas. All calls fit under the local 16,000,000 gas and 125,000-byte limits. Two fresh local runs agreed on each action, calldata hash, event, gas charge and status. The billed calls exclude readbacks and refusal simulations for a different or duplicate creation program, stale page, changed proof, premature list, and old list or weights under the incoming root. The [submission code](window.py) sends no failed transaction for these controls.

The prefix ABI has SHA-256 `29b2fc767dc754d6b62f53f79dbff82f333f1f9a0efcbf3d1ce268a09d9c10d7`. The prior finalized root is `0xddda8d8b55c1091f9fe5c72c23c18d152698bd0ea857bd3fcee838c305cc6167`. The later parent is `0x3ce724ee1ca7f3ac14043633a608e851a59925e940bbab585d0492d41b6ff0bb`.

The window checks a single branch. Native block execution, scheduling and key possession remain source obligations. Finalizing the old roster commitment supplies no authorization for subsequent grants on its own. This report excludes subsequent signatures and settlement. Results apply only to the pinned size and old rules 1 and 2.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
