# Relayer handoff during a 64-validator SHS update

**A second relay finished the signed synthetic update in Trial 04.** The Ethereum simulator accepted the finalized block at height 296 and the application read a direct NIC total of 36 from one rater. One participant missed its vote. Two unregistered senders used the same evidence, with a change of sender during the update.

The old [BLS window](../seats_prefix/README.md) starts at the preselected genesis. All 64 Trial 04 weights changed. The outgoing set finalized block 264 at 280 before the first SHS duty at 288. The incoming roster and the experimental role registration come from the earlier finalized state. Trust in that starting history still depends on BLS.

## Counted votes

The [role reader](../seats_roles/SeatsDuties.sol) authenticates the registered vote, proposal and randomness keys. Each signature must match its key, message, actual slot offset and role. A separate run verified all 401 signatures in the 41-block projection. The [selected link](../seats_link/SeatsLink.sol) checks nine blocks containing 71 votes, nine proposals and nine randomness signatures. It checks the signed sidecar commitments and recomputes the finality step before applying the late signatures in each boundary block.

| Operation | Weight counted before the boundary | Weight included at the boundary |
| --- | ---: | ---: |
| Slot 312 records 296 as final | 1,967,043 | 208,848 |
| Slot 320 checks support for 312 | 1,906,284 | 298,164 |

In both rows the threshold is strictly above 1,469,632 for this all-active roster with no first-day weight. The first row has 28,557 weight missing, index 1 at slot 311. The second accounts for all 2,204,448 after the late votes. Only block 296 becomes the accepted result. The application supplies an exact witness under its root. A later read verifies the same value independently.

The short path assumes sufficient honest native voting weight checks the executed state at the target and its ancestry. It uses a test registration, projected state, restricted timing, the primary proposer, a specific ordering and a known shape of missing participation. It neither runs full transaction execution nor demonstrates open-ended progress, production enrollment, real asset transfers or a live post-quantum network.

## Ethereum verification steps

All figures come from local receipts on a fresh Prague chain with ID 31337. Inputs include selectors, deployment arguments and padding. Every transaction used at most 16 million gas. The largest update call took 5,360,030 gas with 106,980 input bytes.

| Work | Calls | Gas | Input bytes |
| --- | ---: | ---: | ---: |
| Prior chain, both rosters and old authority | 30 | 344,505,386 | 814,162 |
| New role table, link verifier and readers | 4 | 22,822,847 | 81,265 |
| Update and NIC read in groups of four, four and one | 3 | 11,723,226 | 234,380 |
| Same result with one block per call | 9 | 16,754,817 | 234,980 |

The last two rows are alternatives. The four-block stages ended at 315 and 319. Both left the original checkpoint in place. Only after all duties through 320 and the application proof passed did the reader publish height 296.

Each delivery used a successful simulation from the other sender over identical calldata. Each run also mined 17 refusals, checked the exact rejection codes and checked storage before and after. Those include an unknown starting point, an incorrect history path, a repeated voter, altered signatures and proofs, incorrect order, early publication, a changed score or rater count and replay. The three-call run spent 22,914,127 additional gas on these deliberate tests. A single included duplicate of its final call cost 998,980 gas. Reverted transactions still consume gas.

## Reproduce privately

Use the pinned synthetic archive described by the [input reader](../seats_input/README.md), the [offline dependencies](../../requirements-ci.lock), Foundry 1.7.1 and cached Solidity 0.8.37. From the repository root, set `A` to the archive and `W` to a new empty directory outside the checkout and archive. The scripts start fresh loopback simulators. They take no RPC address, secrets or signer configuration.

```sh
python -B -m unittest -q research.seats_prefix.test_prefix research.seats_input.test_input
python -B -m research.seats_prefix "$A" "$W/prefix"
python -B -m research.seats_input "$A" "$W/encoder"
forge build --offline --no-cache -j 2 --out "$W/reader" --cache-path "$W/cache" research/seats_link/SeatsLink.sol research/shs_quorum/QuorumRead.sol
P="$W/prefix/work/foundry-out"
python -B -m research.seats_roles.checks "$A" "$P" "$W/reader" "$W/duties.json"
python -B -m research.seats_delivery "$A" "$P" "$W/reader" "$W/reader" "$W/reader" "$W/three" --controls
python -B -m research.seats_delivery "$A" "$P" "$W/reader" "$W/reader" "$W/reader" "$W/nine" --controls --single
```

Each delivery directory contains `result.json` with costs and receipt checks and `calls.jsonl` with unsigned transaction inputs and expected results. The two readers must agree on the block, commitment, accepted metadata and claim. The expected SHA-256 of the whole logical link is `b8baeb69e52ea3cef395b9c48ff57ffa3f397727cea11c7c8d96fa1cbee719cc`. The 233,216-byte link is split for transport. A hash identifies a test vector and confers no voting authority.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
