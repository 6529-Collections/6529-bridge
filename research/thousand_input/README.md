# Trial 05 grouped SHS inputs

This offline encoder reconstructs the selected link in the closed synthetic 1,000-seat archive. It uses the [prefix reader](../thousand_prefix/source.py) for the first 287 blocks and a [separate SHA-256 pin](source.py) for the 33 signed successors through slot 320. The archive stops at that slot because the coordinator's storage limit stopped the planned 41-slot run. Only that exact suffix uses the larger JSON bound. The reader checks every record of `bodies.bin`, `proposals.bin` and `sidecars.bin` against the corresponding projection in `suffix.json`, including its four-byte big-endian length. It rejects extra data and checks the complete SHA-256 digest of each binary file.

Use the [repository Python dependencies](../../requirements-ci.lock). Set `ARCHIVE` to the sealed `seats-05-through-320` directory and `WORK` to a fresh directory outside the checkout and the archive. Run from the repository root.

```sh
python -B -m unittest -v research.thousand_input.test_input
python -B -m research.thousand_input "$ARCHIVE" "$WORK"
```

The command checks [the summary hash](__main__.py) before writing any output. The summary includes each payload's filename, byte count, SHA-256 and Keccak-256. The 37 numbered binary files each contain a complete ABI call including the four-byte selector. The encoder makes no calls.

The sealed inputs produce 2,986,036 bytes across those 37 files. The combined metadata and frames occupy 137,280 bytes without the detached vote signatures. This exceeds the single-call limit.

## What each file contains

- `prior.abi` contains the slot 264 Prior. The selected state E is at 296. The four paths open slots 264 and 287 in E, then E and 304 in parent P at 311. Six membership proofs bind P's finality record, participation in epochs 37 and 38, and three RANDAO mixes.
- `evidence.abi` combines the metadata and nine frames for slots 312 through 320. It contains each proposal and RANDAO signature, plus the ordered voter indices and vote signature hashes. The staged [reader](../thousand_link/ThousandLink.sol) consumes the metadata in `begin` and individual frames in `openFrame`.
- Each frame has three `votes` calls. Every page repeats the whole list of indices and hashes. Only the raw signature array is sliced. The first frame uses 42, 42 and 40 signatures. Each remaining frame uses 42, 42 and 41. A page for 42 signatures and 125 indices occupies 106,372 bytes, within the 125,000-byte limit.
- `claim.bin` opens the separate synthetic NIC value `int128(36), uint64(1)` in E. The proof alone conveys no authority.

Python consumers can call `package(archive)` from `research.thousand_input`. Use `meta`, `frames`, `votes[slot]`, `roots[height]`, `prior` and `claim` for the staged inputs. `payloads(data)` yields triples of method name, slot and calldata. `readback(method, raw)` checks the selector and canonical ABI. `LINK` names the combined offline layout and `META`, `FRAME` and `PRIOR` name the individual types.

## Evidence boundary

Each signed SHV2 body commits to one exact 152-byte ChainVote and a 125-byte native bitmap. Seat zero is the low bit of the first byte. The context-only body at slot 288 is the sole exception. The Python [codec](codec.py) also tests the sparse form and ordering across statements. This trial only exercises the single-statement bitmap form on the destination. The sidecar starts with RANDAO, followed by the duty's signatures in increasing roster order.

The summary prints 1,000-bit integer masks in hexadecimal. The prior mask for epoch 37 covers the entire roster. The timely masks for epochs 38 and 39 each cover 875 seats. The remaining signatures included at the boundary increase recorded participation after the epoch tick. The encoder reports their weights separately.

| Epoch | Seats before the transition | Timely weight | Boundary slot | Additional weight |
| ---: | ---: | ---: | ---: | ---: |
| 38 | 875 | 223,339,605 | 312 | 31,332,894 |
| 39 | 875 | 224,152,080 | 320 | 30,720,420 |

Seat 0 missed its slot 311 duty. Its weight of 200,001 accounts for the gap to the full roster weight of 254,872,500 at 312. The archive contains 3,999 votes and 66 proposer and RANDAO signatures. The staged link uses 1,124 votes across nine frames.

The encoder checks byte commitments, duty metadata, physical leaves, messages, history paths and membership proofs. Signature verification, enrollment, consensus and publication remain separate steps. No gas, liveness or authority claim follows from the input sizes.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
