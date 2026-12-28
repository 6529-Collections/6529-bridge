# Indexed frame construction

[DescriptorKeys](DescriptorKeys.sol) reconstructs the same public inputs as the [original reader](../descriptor_keys/README.md). The signed replay remains mandatory. This experiment neither accepts proofs nor changes finality.

## How it reads weights

During setup the reader calls `activeWeights(20747)` on the authenticated prefix. It compares every entry with the active flag and weight on the existing SeatBook pages. It also checks their lengths and leading STOP byte. CREATE nonces locate the pages. The full comparison authenticates them.

This layout assumes two days of immutable pages in order, with 128 entries per page except at each day's end. Each entry occupies 169 bytes. The trials require all entries to be active and none to be on their first day. A different layout or eligibility model needs a separate review.

Each frame uses the original proposer and committee draws. The reader checks the selected indices against a bitmap, reads the selected weights and pulls each voter's ID and role key in one copy. It reuses the eight words of the original duty message, replacing the ID for each vote.

## Local results

| Seats | Setup | Nine calls | Peak call | Total | Original total |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 1,607,997 | 6,001,062 | 685,869 | 7,609,059 | 13,539,880 |
| 2,000 | 2,243,189 | 11,316,194 | 1,275,404 | 13,559,383 | 25,542,588 |

Gas includes the reader deployment and nine standalone transactions. It excludes the shared prefix, enrollment, signed replay and any proof. Both runs matched the role deployments, senders, calldata, openings, digests and weights. Each passed 14 refusals and four changed digests.

## Reproduction

Run `research.descriptor_speed.build` with the frozen reader build directory and a fresh external work directory. It compiles only this reader and copies both role artifacts unchanged. Use the resulting directory with the [original checks](../descriptor_keys/checks.py) and both signed archives. Name the new receipts `replay05.json` and `replay06.json`.

Run `research.descriptor_speed.compare` with the frozen directory, new artifact directory, receipt directory and a new output file in that order. The [comparison](compare.py) checks the frozen input hashes and reader ABI.

A separate build with `--probe` adds a test subclass. Its constructor compares the internal weight helper with the complete active weight table. Exclude the extra checks from deployment measurements. In a subclass, pass only the result of `_weightPages(count)` to `_weight`. Bind the ID from `_validateFrame` to the registered proposal row and bind all context fields and voters to the signed frame before using the result.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
