# Direct SHS vote verification on a local Prague EVM

The EVM checked **7,093 signed votes** across three eight-slot synthetic epochs. The 4,096-key case took **390,912,040 gas** for 80 vote calls plus **25,106,283 gas** for setup. Each call fit the test limits. One source slot cost up to 48,882,080 gas across ten calls. It would take at least two otherwise empty 30 million gas destination blocks to carry that slot.

All vote receipts hit the Prague calldata floor exactly. With these same transaction inputs, reducing verifier computation alone would save no gas. The result covers direct signature checks and a weighted tally under specified inputs. It establishes neither source inclusion nor finality.

## Receipts

The original public-v2 run used a fresh chain 31337 per case. The block limit was 30,000,000 gas. The runner capped each transaction at 16,000,000 gas and 130,000 input bytes. The latter is a local convention. Sizes exclude signed transaction envelopes. All transactions succeeded. Each occupied its own local block, so these runs do not measure throughput.

| Keys | Signed | Active signers | Vote calls | Vote input bytes | Vote gas | Highest slot gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 999 | 906 | 24 | 2,394,368 | 95,461,190 | 11,945,950 |
| 2,000 | 1,999 | 1,810 | 40 | 4,789,824 | 190,842,300 | 23,869,530 |
| 4,096 | 4,095 | 3,712 | 80 | 9,811,936 | 390,912,040 | 48,882,080 |

Each vote record carries the original 2,352 bytes plus 32 bytes of key ID, 8 of weight and 1 of status. The meter verified every signature in the files. A full call carries 54 records in 129,380 bytes. A 55th would exceed the input limit. Each slot ends its own batch. The costliest call used 5,155,880 gas. The measured floor for each call equals `21,000 + 10 × (zero bytes + 4 × nonzero bytes)`.

| Keys | Setup calls | Setup input bytes | Setup gas | All calls | All input bytes | All gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 2 | 52,431 | 4,622,055 | 26 | 2,446,799 | 100,083,245 |
| 2,000 | 2 | 96,431 | 7,332,309 | 42 | 4,886,255 | 198,174,609 |
| 4,096 | 5 | 188,859 | 25,106,283 | 85 | 10,000,795 | 416,018,323 |

Setup includes deployment of the meter, the unchanged NativeShs wrapper and the pinned leanXMSS verifier, plus the full grant hash check and a cache for this one ordered assignment. For 4,096 keys, three calls each stage 600 grant hashes as 19,200 bytes behind a STOP opcode in a local contract. This costs 12,778,596 gas. The final setup call reads them, processes 122,756 more input bytes and costs 10,730,376 gas. The data contracts persist for the local run.

| Keys | Vote body gas | Of which NativeShs calls |
| ---: | ---: | ---: |
| 1,000 | 27,354,140 | 23,418,680 |
| 2,000 | 54,372,243 | 46,833,067 |
| 4,096 | 111,238,964 | 95,944,160 |

The last table uses `gasleft()` differences from a local `eth_call` immediately before each identical transaction. The body includes the checks, counters and instrumentation. The inner measurement includes argument preparation and external call overhead. Both exclude transaction overhead, initial dispatch and the final return. They are diagnostics within the receipt totals. Do not add them to the bill.

### Fresh export

A second set of public-v2 files used fresh synthetic signing material with the same roster, assignment and absence. All 7,093 signatures passed again. Counts, weights and input lengths matched the original run. The mix of zero and nonzero bytes changed. Each vote transaction again cost exactly the calldata floor.

| Keys | Setup gas | Vote gas | Combined gas | Highest slot gas |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 4,621,839 | 95,460,290 | 100,082,129 | 11,946,280 |
| 2,000 | 7,332,429 | 190,847,700 | 198,180,129 | 23,872,140 |
| 4,096 | 25,106,259 | 390,918,430 | 416,024,689 | 48,882,560 |

The generator's aggregate SHA-256 for those three manifests was `bf1864ebcefff1b2a9a88dc7778b2edc31803a8a0f9c115e1a2e6f754d7d2e44`. The corresponding receipt report had SHA-256 `413a4633e81ad2661e1575324a0789849a12d8e7953e5c512341ee97c32ad82d`.

## Tally against the native fixtures

| Keys | W | X | F | Absent position, slot, weight | Minimum | Timely | After late votes |
| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| 1,000 | 20,850,333 | 18,968,566 | 944,968 | 376, 3213, 1,051 | 12,645,711 | 16,716,831 | 18,967,515 |
| 2,000 | 42,128,407 | 38,219,930 | 1,742,229 | 740, 3213, 1,051 | 25,479,954 | 33,169,528 | 38,218,879 |
| 4,096 | 86,281,589 | 78,040,464 | 3,736,297 | 88, 3214, 1,003 | 52,026,977 | 68,448,712 | 78,039,461 |

W sums all weights, X active weights and F first-day weights. The minimum is `floor(max(2X, W − F) / 3) + 1`. All three sets reached it before slot 3216. Each roster index appears once in the assignment. The fixture leaves out the lowest-weight active signer from the first seven slots, breaking ties by index. The EVM checks the full permutation and accounts for the absent weight separately. Every included record needs a valid signature, including inactive and first-day entries. Only active entries receive weight, once per index. The last slot, 3215, contributes a group of late votes at inclusion slot 3216. Its weight enters only the final column. All eight slot counts, weights and running totals matched the native outputs for each case.

## Inputs and limits

* [The runner](replay.py) checks the three public-v2 manifests by SHA-256, all signed files, the prior grants and the population exports. It uses the existing stock population checker offline to rebuild the roster sum tree, weight flags, positions, proposer and committee draws. It checks the ordered key IDs and unique vote public keys against the grants, including the absent entry. The EVM trusts the roster root, the digest of the ordered assignment projection, the grant pin and the selected absence. Each 12-byte assignment records leaf, big-endian 16-bit position, big-endian 64-bit weight and status.
* [The meter](Indexed.sol) recomputes the synthetic configuration with NativeDuty.configPin. It verifies the complete day-20747 ABI commitment to all grant hashes before processing votes. The cache groups these authenticated hashes and assignment descriptors in order. The next call must reproduce its entire group from signed rows before any tally changes. This is a fixture-specific cache. It assumes the exact schedule and participation pattern in advance.
* Each grant contains the synthetic signer's vote public key. Proposal and RANDAO fields contain the generator's deterministic withheld-role hashes. The synthetic grant spans eight slots. This case cannot exercise full three-key enrollment or NativeDuty.bindIndexedDay. Source blocks, activation and schedule are synthetic. The EVM reconstructs the ChainVote digest from the network, roster and synthetic roots for source epoch 400, target epoch 401 and the duty head. It uses vote role 1 in NativeDuty.message and checks the signed 40-byte message. NativeShs.verify checks the physical leaf prefix of each 2,264-byte signature and calls the pinned leanXMSS runtime. Expected leaves are exactly slots 3208 through 3215 minus 3208. Inclusion is fixed at duty plus one. The run creates no new SHS keys or signatures.
* Twelve local refusal checks per population cover the wrong grant, assignment, inclusion, index, claimed leaf, signed message, physical leaf, weight, status and another signer's signature, plus a duplicate signer and a replayed batch. These read-only simulations are outside the receipt totals.
* For scale, the [independent population receipts](../../docs/r19/population.md) at the same roots charged 3,798,620, 7,663,127 and 15,658,627 gas to open the full rosters. This excludes committee computation. Sixteen additional signatures for proposals and randomness would alone add 36,224 raw bytes at the same signature length. Neither comparison is part of this run. It leaves the cost of registration, authenticated source blocks, proof of inclusion, finality and application execution unmeasured. It does not establish that these vote sets fit source blocks.

## Reproduction

From the repository root, use the project's Python environment with `pyblst`, `eth-abi` and `eth-hash`, Foundry 1.7.1 and a cached solc 0.8.37. The [indexed votes experiment](../indexed_votes/) writes synthetic public records to `public-v2`. Set `VOTES` to the **parent** of that directory and `POPULATION` to the [stock population export](../../docs/r19/population.md) containing the JSON, binary and position files. Keep inputs and scratch work outside the checkout. Set `WORK` to a directory that does not exist.

For a fresh set, use the three lowercase SHA-256 values of `public-v2/SIZE/manifest.json` recorded separately at generation time. The program cannot establish the provenance of caller-supplied pins. It ignores any adjacent summary. Check the generator and independent record before accepting them.

```sh
python -B -m unittest -v research.indexed_evm.test_replay
python -B -m research.indexed_evm "$WORK" --votes "$VOTES" --population "$POPULATION" \
  --pin "1000=$SHA1000" --pin "2000=$SHA2000" --pin "4096=$SHA4096"
```

For the original signed files only, omit all three `--pin` options. This selects the exact historical digests in [replay.py](replay.py). The historical files are external inputs. Regenerating signatures changes the pins and can change gas costs.

```sh
python -B -m research.indexed_evm "$WORK" --votes "$VOTES" --population "$POPULATION"
```

The [shared preflight](../indexed_votes/__init__.py) checks all inputs before the local EVM starts. The runner stages the meter alongside [NativeDuty](../../test/r19/shs/NativeDuty.sol) and [NativeShs](../../test/r19/shs/NativeShs.sol). It copies only the verifier interface and library from [SynchronizedStanding](../../test/r19/sepolia/SynchronizedStanding.sol). It builds offline with two jobs, Prague, the IR pipeline and 200 optimizer runs. It checks the compiled creation code before running [the receipt collector](meter.py). The existing Anvil helper supplies local test accounts. There is no remote endpoint, fork or live submission. The pinned leanXMSS creation binary corresponds to upstream `85ea0cc29991a8fd3a25fc9ccba0f1282253f468`. The output `WORK/receipts.json` records input hashes, counts, controls and gas. For historical inputs the runner also enforces the original output SHA-256 `c04adbc123eb9fbb1f8865381672e17eae2adac54ef6c04cd2fe4518b952d6d3`.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
