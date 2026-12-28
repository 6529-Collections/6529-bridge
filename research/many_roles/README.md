# Larger role tables

[The generator](build.py) derives three local builds from the frozen [1,000-seat verifier](../thousand_roles/ThousandDuties.sol). It retains the native role digest, physical leaf check, proposal and reveal logic, full registration check and ordered key checks.

A native roster of 2,000 seats needs 128,000 bytes for the grant hashes and opening heads. At 4,096 seats these arrays need 262,144 bytes. Both exceed the 125,000-byte input limit.

[GrantArrays](GrantArrays.sol) lets anyone publish 300 rows at a time. A fragment consists of all the grant hashes in that range followed by all the opening heads. The final fragment can be shorter. The contract stores each fragment in immutable code and indexes it by its digest. Publishing a fragment grants no authority and reserves no position.

Any relayer can supply an ordered list of digests and the registration proof. The contract reads the fragments into two complete arrays. It checks the same native commitments and finalized state as the 1,000-seat verifier. A failed registration leaves the position open for another attempt. The first successful registration fixes every page hash. The role verifier stays unavailable until all the pages match, including every key and opening head.

| Seats | Fragments | Role pages | Last page | Eligible seats per slot |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 4 | 10 | 100 | 125 |
| 2,000 | 7 | 20 | 100 | 250 |
| 4,096 | 14 | 41 | 96 | 512 |

The role checker accepts separate batches of up to 48 signatures. The caller must verify the exact body, ascending indices across batches, first participation and finality. Use smaller batches when the rest of the block proof needs more space.

## Registration checks

[The regression](regression.py) reproduced the original manifest from the signed synthetic 1,000-seat predecessor through the new fragment path. It also checked the signed 2,000-seat predecessor through slot 287. The old electorate finalized the registration at slot 280.

The 2,000-seat run installed 6,000 role keys in 29 transactions after the 190 transactions for the predecessor. Registration on Prague used 259,005,643 gas and carried 517,285 bytes. The maximum gas per transaction was 11,238,486. The longest input was 19,268 bytes. All 23 refusal cases returned the expected errors, including a key repeated across pages and an attempt to use a partially installed manifest.

The signed 4,096-seat predecessor required 353 transactions. Its finalized registration authorized 12,288 role keys with a total active weight of 4,030,384,128. The 57 Prague enrollment transactions used 527,901,271 gas and carried 1,039,959 bytes. The most expensive transaction used 11,238,486 gas. The longest input was 19,268 bytes. The same 23 refusal checks passed. These measurements cover enrollment only.

## Reproducing the 2,000-seat duty checks

Run the [local checker](checks.py) as the Python module `research.many_roles.checks`. Supply the following arguments in order.

1. The closed Trial 06 archive.
2. The hash list for its 15 files. The checker pins the hash of this list.
3. The 2,000-seat BLS build output.
4. The 2,000-seat role verifier build output.
5. A new JSON receipt path.
6. The number `2000`.

The checker launches a fresh chain on loopback with chain ID 31337. It replays the predecessor and registration. It verifies the proposal, RANDAO opening and duty signatures against their exact messages. It compares each binary proposal, body and sidecar with the signed archive. The caller still needs the link verifier for state progression and finality.

The signed window spans slots 288 through 328. All 41 proposals, 41 RANDAO duties and 9,999 votes passed. The 240 vote batches held up to 46 signatures each. The checker measured 12 transactions for duties 311 and 312, with a Prague maximum of 4,235,490 gas and 109,284 bytes. It checked the other batches with local calls. All 42 refusal cases returned the expected errors.

| Boundary slot | Weight before transition | Previous epoch weight after inclusion |
| ---: | ---: | ---: |
| 296 | 861,155,442 | 980,745,000 |
| 304 | 860,390,538 | 980,745,000 |
| 312 | 855,247,218 | 980,086,245 |
| 320 | 859,684,509 | 980,745,000 |
| 328 | 864,833,481 | 980,745,000 |

Seat 14 missed its vote at slot 311. Its weight was 658,755. Slot 312 included the other 249 votes for that duty. The transition at slot 312 used the earlier weight of 855,247,218.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
