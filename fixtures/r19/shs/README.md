# Native synchronized signature trials

The [local verifier](../../../test/r19/shs/NativeShs.sol) checks a single leanXMSS signature against the expected public key, exact message and physical leaf index. It runs only on chain ID 31337. A valid signature alone says nothing about membership, weight or finality.

## Signed native duties

[duties.abi](duties.abi) contains all 111 signatures from slots 288 through 328 of the first synthetic transition. The 41 proposal and 41 RANDAO signatures correspond to 41 blocks. The remaining 29 signatures are votes. Six approved test identities each have a separate public key for each role. They retain their native weights. The old roster authorized the incoming roster before slot 288. This experiment pins the new keys externally. It does not establish their enrollment through native consensus.

The [encoder](../../../tools/r19/shs_duty_fixture.py) checks the frozen manifest and signed export. It reconstructs the original proposal, vote and RANDAO digests. It sorts the records by duty slot, role and roster index, then encodes the configuration, daily lists and duty records as three ABI arguments. [NativeVectorsTest](../../../test/r19/shs/NativeVectors.t.sol) reads the file, checks the configuration and list pins, derives the expected message and checks every signature by both lookup methods. It opens the slot 289 vote under the slot 290 block's original sidecar commitment, checks the returned signature and rejects a changed sibling. This example takes the block commitment as a test input.

The [configuration and grant types](../../../test/r19/shs/NativeDuty.sol) follow the synthetic native schedule. The 40-byte message starts with the eight ASCII bytes `6529SHS1` followed by Keccak-256 over the ABI words below.

| Field | Type |
| --- | --- |
| Keccak-256 of `6529.NativeDuty.v1` | `bytes32` |
| Configuration commitment | `bytes32` |
| Daily assignment commitment | `bytes32` |
| Role, 1 for vote, 2 for proposal or 3 for RANDAO | `uint8` |
| Physical duty slot | `uint64` |
| Native roster key ID | `bytes32` |
| Leaf index, duty slot minus the key's first slot | `uint32` |
| Native digest for the role | `bytes32` |

The inclusion slot determines whether a block can include a vote. It stays outside the signed message. The key window runs from slot 288 through slot 351 inclusive. The file covers only duty authentication. The consensus verifier must separately check the actual block, proposer and voter assignments, inclusion, first participation, weight and finality.

| File | SHA-256 |
| --- | --- |
| Native enrollment export `trial-01.json` | `0bc3bb963ec6eabce29aa6775412cd2eaf4a0604d00fbfd1cac8dbe1db699744` |
| Signed block export `suffix-01.json` | `892106e730185abaa0ef91647db43c2a716e3b10970abbb42959fa2d27041ea1` |
| Solidity sample `duties.abi` | `2549f2f33bf3daf1e85ae616cab6f8ad7bd2dd7e631c05aecc81c68cf235f12e` |

The two original JSON exports stay outside this repository. With both files available, the following command checks the existing fixture byte for byte.

```sh
python -B -m tools.r19.shs_duty_fixture trial-01.json suffix-01.json fixtures/r19/shs/duties.abi
```

## Registration under the previous day's finality

The separate [enrollment verifier](../../../test/r19/shs/NativeEnrollment.sol) requires a finalized old-day block from slots 264 through 287. The caller supplies that trusted root, its slot, its active schedule prefix and the authorized incoming roster. The verifier checks the next roster and slot 288 in the same block that carries the registration. It also checks the network, block time, epoch and active rule. The configuration commitment covers the full pinned schedule.

The registration key is `0x0c28` followed by day 20747 as a big-endian four-byte integer. The 152-byte value starts with `0x0c280001`, followed by four 32-byte commitments to the configuration, roster, grants and RANDAO opening heads. A four-byte row count and two eight-byte slot numbers follow. The first slot is 288 and the exclusive end is 352. The verifier rejects absence and unknown record versions. The caller must still bind the returned assignment to the ordered roster IDs and preserve the earlier key assignments.

The [unit tests](../../../test/r19/shs/NativeEnrollment.t.sol) put the first trial's public keys into synthetic registration trees. These cases check the wire format independently of the native finality trial.

## Public example

[answer.bin](answer.bin) concatenates a 40-byte public key, a 40-byte message and a 2,264-byte signature. The public key and signature come from [leanVM's known answer](https://github.com/leanEthereum/leanVM/blob/5693a0f899bf77f02e59c567e88c8ac22302555a/crates/lean_xmss/tests/lean_xmss/known_answer.hex) under the [MIT license](LICENSE-MIT). Use the two decoded hex lines in order and insert the message between them. Byte `i` of the message is `(7 * i + 3) % 256`, starting at zero. The signature starts with the big-endian leaf index `a5c37e19`.

The SHA-256 of the 2,344 bytes is `3f4aec735f75052f1cb11bac421b7dc1f7fbfb635f86a470c8ba6c2f9dc76d19`. The [upstream test](https://github.com/leanEthereum/leanVM/blob/5693a0f899bf77f02e59c567e88c8ac22302555a/crates/lean_xmss/src/scheme.rs) uses a synthetic level of the tree. This checks verification at a large index without constructing the entire tree.

## Verifier code

The contract uses the [pinned creation bytes](../lean-xmss/README.md) from Ethereum's [leanXMSS assembly](https://github.com/ethereum/lean-xmss/tree/85ea0cc29991a8fd3a25fc9ccba0f1282253f468/evm/asm). It uses the deployment and code checks in [TrialXmss](../../../test/r19/sepolia/SynchronizedStanding.sol). It never calls the separate signing group in that experiment.

| Bytes | Length | Keccak-256 |
| --- | ---: | --- |
| Creation | 798 | `8f05c61bdba488aaf6f4ba20e9956463425bf0d4bd4f3947b3fcde1daea00089` |
| Runtime | 780 | `d3ac6a26159bcd73f8cca31bc226f7d03d16c3ade23630c7f7f2073e1a85a560` |

We checked the decoded bytes of the pinned upstream artifacts. The separate [draft comparison](../../../tools/r19/draft_verifier.py) uses a different 908-byte runtime. The local contract rejects that substitution. The [upstream authors](https://github.com/ethereum/lean-xmss/blob/85ea0cc29991a8fd3a25fc9ccba0f1282253f468/README.md) advise against production use.

## What the checks cover

[NativeDuty](../../../test/r19/shs/NativeDuty.sol) selects a separate public key for voting, proposing or authenticating randomness. The native duty slot chooses the key and leaf even if another day has begun by inclusion. An assignment covers exactly `slotCount` slots from `firstSlot`. The verifier checks the leaf index inside the signature. A compressed proof must also check that index. The signer must preserve its used positions across restarts and recovery.

The caller obtains the complete schedule and assignment pins independently. It supplies the roster from authenticated native state and derives the selected key and message digest from the duty. The fixture assumes a midnight start and fixed slots per day and epoch. The including block sets the vote inclusion window.

`bindDay` checks each key assignment in roster order. A later `verifyDuty` reconstructs the complete daily commitment. The alternative `bindIndexedDay` stores an additional hash for each assignment after the same checks. A later `verifyIndexedDuty` derives the day from the duty slot and checks the row at the expected roster position. Both paths require the same native signature. Neither path permits a physical key to change its owner, duty type or slot range.

[NativeShsPieces](../../../test/r19/shs/NativeShsPieces.sol) checks an ordered list of detached signatures or an individual opening. The list starts with the RANDAO authentication and continues with vote signatures. The proposal signature sits outside it. The signature bytes provide no randomness. The [transport examples](../../../test/r19/shs/NativeShsPieces.t.sol) use markers, each a four-byte big-endian index followed by 2,260 bytes of `2a`, under a 32-byte context of `07`. The caller must verify every required duty independently.

Run the local examples from the repository root.

```sh
python -B -m unittest -v tools.r19.shs_duty_fixture_test
forge test --offline -j 2 --fuzz-seed 0x6529 --match-contract '^(NativeShsTest|NativeDutyTest|NativeShsPiecesTest|NativeVectorsTest|NativeEnrollmentTest)$'
```
