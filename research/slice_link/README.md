# Sending a signed vote group in smaller calls

This local experiment changes how a relay delivers signatures to the [1,000-seat reader](../thousand_link/README.md) and the [larger readers](../many_link/README.md). It preserves the source blocks, duty signatures and finality checks. It uses synthetic inputs on chain 31337.

## How each page binds to the signed block

The signed header commits to the voter bitmap and the ordered signature hashes. `openFrame` checks those commitments against the full ordered lists. [Slices](Slices.sol) divides the lists at fixed intervals of 32 voters. For each interval it hashes the ABI encoding of the voter indices and signature hashes as `(uint32[], bytes32[])`. The reader stores one Keccak hash of the ABI encoding of the resulting `bytes32[]` for that head.

The relay calls `votes(bytes32 head, uint32 start, bytes32[] pages, bytes payload)`. The offset counts voters. For example, the second page starts at 32. Each payload entry contains a two-byte big-endian roster index followed by the complete 2,264-byte signature. Only the final page can be shorter than 32 entries.

The reader checks the page list against its stored hash and the current payload against the digest at the expected position. It then checks each signature under the registered key and physical leaf for the native duty. A failed check reverts the call. Anyone can read `progress(head)` and resume at the next unverified position. No page alone authorizes a state.

The last slice at slot 320 can also travel through `advance` as the ABI encoding of the four arguments without the selector. Only the completed link can publish the selected state at slot 296. A separate application checks any claim under that state. The same [assumptions](../thousand_link/README.md#assumptions) about source execution and projected state apply.

## Build and check offline

Use the [repository setup](../../docs/testing/approach.md#reproduce). From the repository root, call `research.slice_link.build.build(work, size)` in Python. Supply a fresh directory outside the checkout for each size. The generator returns the directory containing `SliceLink.sol/SliceLink.json`. Use the matching enrollment and prefix verifiers and the bootstrap domain `6529.SliceLink.v1`.

| Seats | Reader version | Page digests per frame |
| ---: | ---: | ---: |
| 1,000 | 12 | 4 |
| 2,000 | 13 | 8 |
| 4,096 | 14 | 16 |

Run the byte layout tests in a POSIX shell. The test strings have no signing authority.

```sh
python -B -m unittest -v research.slice_link.test_wire
FOUNDRY_SRC=research/slice_link FOUNDRY_TEST=research/slice_link forge test --offline --no-cache -j 2 --fuzz-seed 0x6529 --match-contract SliceWireTest
```

For an offline comparison, pass a matching [input package](../many_input/README.md) and seat count to `research.slice_link.check.compare(data, size)`. It expands every compact vote page and compares it with the original call using the same 32-signature limit. Its gas figures are calldata floors for direct vote calls. Execution, application checks and installation costs require separate receipts.

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
