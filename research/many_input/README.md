# Grouped voting inputs across roster sizes

This offline Python encoder uses the [sealed prefix reader](../many_prefix/source.py) and the [Trial 05 ABI and projection helpers](../thousand_input/README.md). The 1,000-seat control uses the original Trial 05 prefix. Each larger population has separate [frozen profile commitments](source.py). Only a closed input set with matching digests can produce a witness.

Use the [repository Python dependencies](../../requirements-ci.lock). Set `ARCHIVE` to a sealed directory, `SIZE` to its seat count and `WORK` to a fresh directory outside both the checkout and archive. Run from the repository root.

```sh
python -B -m unittest -v research.many_input.test_input
python -B -m research.many_input "$ARCHIVE" "$WORK" --size "$SIZE"
```

The output includes one file per staged ABI payload, the combined `evidence.abi`, the slot 264 `prior.abi`, the separate slot 296 NIC proof `claim.bin` and a deterministic `summary.json`. The command checks the expected summary hash before writing. For 1,000 seats it also reproduces the original Trial 05 summary with 42 signatures per page.

Python callers can import `package` and `payloads` from `research.many_input`. `package(archive, size)` takes the roster size. `payloads(data, size=32)` takes the maximum signatures in one page and yields method, slot and calldata. The initial `begin` payload and the nine `openFrame` payloads are separate from the vote signature pages.

## Scope

One SHV2 item records all voters for a given ChainVote. Each vote page carries the complete voter indices and signature hashes with a slice of the signatures. A full page of 32 signatures occupies 260 bytes of fixed ABI overhead, plus 64 bytes per voter and 2,336 bytes per signature. The prior duty at slot 311 omits the lowest assigned index. Its vote pages therefore each contain one fewer index and hash.

## Sealed results

| Seats | Last archive slot | Archive votes | Link votes | Calls | Total call bytes | Largest call |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 320 | 3,999 | 1,124 | 46 | 3,060,312 | 83,012 |
| 2,000 | 328 | 9,999 | 2,249 | 82 | 6,633,672 | 91,012 |
| 4,096 | 328 | 20,479 | 4,607 | 154 | 15,878,184 | 107,780 |

The [2,000-seat](pins-2000.json) and [4,096-seat](pins-4096.json) pins cover the suffix and three raw streams. The predecessor pins for [Trial 06](../many_prefix/pins-2000.json) and [Trial 07](../many_prefix/pins-4096.json) cover the other eleven files. The staged link only uses the selected nine frames at slots 312 through 320. Extra signed successors in a longer archive remain part of the offline checks.

| Seats | Roster weight | Missing seat | Weight before 312 | Arrived at 312 | Weight before 320 | Arrived at 320 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 254,872,500 | 0 | 223,339,605 | 31,332,894 | 224,152,080 | 30,720,420 |
| 2,000 | 980,745,000 | 14 | 855,247,218 | 124,839,027 | 859,684,509 | 121,060,491 |
| 4,096 | 4,030,384,128 | 7 | 3,553,660,605 | 475,476,960 | 3,536,549,646 | 493,834,482 |

The encoder compares raw body, proposal and sidecar bytes, the slot history, parent openings, duty metadata, actual participation masks, weights and selected state roots. It reports the signatures arriving after each transition separately. Payload size establishes neither execution gas nor acceptance. The validator and destination retain responsibility for signatures, grant enrollment, consensus and publication. All inputs are synthetic.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
