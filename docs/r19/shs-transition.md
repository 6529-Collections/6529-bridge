# Moving native duties from BLS to synchronized hash signatures

A vote signed in slot 287 arrives in slot 288. The vote keeps its BLS key, roster and weight. Under the proposed switch, the proposer at slot 288 uses a synchronized hash signature (SHS). Both pieces of evidence can therefore appear in the same block. Each duty has exactly one signature scheme.

The [offline adapter](../../tools/r19/shs_transition.py) follows the native Validator candidate. It leaves the [released BLS verification path](state-migration.md) intact. The switch applies only to the test network. Anyone can relay the evidence. The bridge requires no extra signatures, signer group or threshold.

The other [signed history](../../fixtures/r19/native-votes.abi) keeps BLS on both sides of its first rule change. The adapter checks the original proposal and RANDAO signatures there. A change in the native rule number alone never activates SHS.

## What the historical evidence establishes

The [proofnic prefix](../../fixtures/r19/shs/prefix.abi) ends at height and slot 287. The [reference replay](../../tools/r19/shs_prefix.py) observed height 264 finalized at height 280. The finalized state authorized the roster for day 20747. Its first slot is 288.

The [control](../../fixtures/r19/shs/bls-control.abi) also contains a later BLS block from the original branch. The [test](../../tools/r19/shs_transition_test.py) extracts only the older vote, recomputes the native digest and verifies its BLS signature with the key at roster index 4. It uses the earlier draw and participation bits as inputs. The source and target roots come from the prefix. These are conditional results for the historical vote. The separate short SHS history admits only votes from slot 288 onward. It never appends the control block or counts this vote.

| Observation | Result |
| --- | --- |
| Prior participation for epoch 35 | Indices 0, 1, 2, 3 and 5 |
| Vote from slot 287 included at 288 | Adds index 4 and one unit of previous-epoch weight |
| Same duty at slot 295 | Last possible inclusion under the two-epoch window |
| Same duty at slot 296 | Too late |
| New proposal and RANDAO authentication at 288 | Require two different SHS keys |

The adapter takes the vote window from the block that includes the vote. A test with three inclusion epochs keeps a valid older participation bit but awards zero finality weight outside the current and previous epochs. Only the first inclusion of an index per epoch counts, even if that vote earns zero. A larger BLS multiplicity affects the signature check only. An inactive or first-day key adds zero finality weight. These tests check individual contributions. The native finality rules still apply.

## What happened after slot 287

The [Ethereum fixture](../../fixtures/r19/shs/duties.abi) holds 111 signatures from the synthetic history. Both the [Solidity tests](../../test/r19/shs/NativeVectors.t.sol) and the Python adapter read the same bytes. The Python reference verified all 41 proposals, 41 RANDAO authentications and 29 votes. These signatures cover 41 blocks at slots 288 through 328. The fixture alone omits the block bodies and state proofs needed to check finality and NIC.

The [block bundle](../../fixtures/r19/shs/suffix-01.abi) carries the signatures in block order, finality proofs and one NIC proof for slot 296. The Python test uses each state, header hash and finality record to derive the duty inputs. It compares every signature, role and message against the first fixture. It checks the NIC proof at 296 and reads the later finality records at 312 and 328. Those records need independent consensus verification.

We separately replayed the consensus calculations against the [original signed block export](../../fixtures/r19/shs/README.md#signed-native-duties). We checked the assignments, randomness openings, typed digests and first votes. Finality rules 2 and 4 ran in order at each epoch boundary. All 41 finality records matched their state proofs.

| Slot | Observation in the signed block export |
| --- | --- |
| 311 | Roster index 3 omitted its vote, leaving out 16,715 units of weight. |
| 312 | The remaining 96,749 of 113,464 justified epoch 38. Epoch 37 became final. |
| 320 | Epoch 38 became final. A late vote brought epoch 39 to full participation. |
| 328 | The block at slot 312 became final. Its NIC total was 36 from one rater. |

The same NIC value appeared in all 41 state proofs. This exercise checked a fixed value in idle blocks. It did not execute a new rating transaction or relay the result to a public network.

## How the switch is bound

The client supplies the authenticated network, genesis activation, schedule, roster commitments, full ordered lists, duty assignments and prior participation. The prototype uses a constant clock. Each block must match its active schedule prefix. The test configuration binds the full schedule, including future entries, and chooses a cutover at both the start of an epoch and UTC midnight. The same native rule number can span a parameter change. The adapter checks the activated root as well.

The test uses domain version 1 and suite ID 1. It refuses the live network ID. The [configuration and grants](../../test/r19/shs/NativeDuty.sol) use Keccak-256 over ABI words. Each tag below enters the encoding as the Keccak-256 digest of its exact ASCII bytes.

| Tag | Fields after the tag |
| --- | --- |
| `6529.NativeShsConfig.v1` | Network, activation, full schedule root, cutover slot, domain version, suite ID |
| `6529.NativeShsGrant.v1` | Native key ID, first slot, slot count, then the hashes of the vote, proposal and RANDAO public keys |
| `6529.NativeShsDay.v1` | Configuration hash, day, authenticated roster root, ordered array of grant hashes |
| `6529.NativeDuty.v1` | Configuration hash, day grant hash, role, duty slot, native key ID, leaf index, native digest |

Trial 01 pins the configuration and day grant independently. The later registered trials use the previously finalized native state to authorize the incoming grant against the pinned configuration. A grant gives an existing native roster position three role keys. It cannot create voting weight. The day carries zero grants before the switch and one per native entry afterward. Within the supplied days the same public key must retain its owner, role and absolute range. The resolver uses the duty day's grant, including across a later key rotation.

The [trial enrollment](../../fixtures/r19/shs/trial-01.abi) covers the six entries of the incoming roster. Each has three distinct keys with 64 positions for slots 288 through 351. The first slot uses position 0, the last uses 63 and a new duty at 352 fails. This limit on new signatures leaves evidence of earlier duties readable. The [manifest](../../tools/r19/shs_fixture.py) also binds six separate commitments to randomness openings for epochs 36 through 43 and the exact parent at slot 287.

The 40-byte message starts with the eight bytes `6529SHS1` followed by the 32-byte duty hash. Role 1 signs the existing native vote digest, role 2 signs the proposal digest and role 3 authenticates RANDAO. The inner RANDAO digest uses the epoch. The outer message and key position use the physical duty slot. Never use signature bytes as randomness. A separate native commitment and opening must establish that value.

The candidate uses [leanXMSS from leanVM bindings v0.26.0](https://github.com/leanEthereum/leanVM/blob/bindings-v0.26.0/bindings/python/README.md). The [implementation](https://github.com/leanEthereum/leanVM/blob/5693a0f899bf77f02e59c567e88c8ac22302555a/crates/lean_xmss/src/lib.rs) uses Keccak-256 and [derives key material with SHAKE256](https://github.com/leanEthereum/leanVM/blob/5693a0f899bf77f02e59c567e88c8ac22302555a/crates/lean_xmss/src/hash.rs). Each role key is 40 bytes. A raw signature is 2,264 bytes. The first four bytes, an unsigned big-endian integer, must equal `dutySlot - firstSlot` and fall below `slotCount`. A [claim over key and message alone](https://github.com/leanEthereum/leanVM/blob/5693a0f899bf77f02e59c567e88c8ac22302555a/crates/claims/src/lib.rs) omits this physical index check. Missing keys, exhausted ranges or failed verification stop processing. There is no retry with BLS.

## Remaining requirements

The adapter relies on native verification for the draw, complete block, membership, enrollment, weights, settlement and earlier history. The test pins stand in for authenticated enrollment. A live migration needs durable one-use signing records, recovery and key retirement, an authenticated randomness rule and full block execution across the switch. The application must still verify its specific state claim. A raw duty signature alone proves none of these.

Use `prepare` on typed native fields. `for_digest` compares bytes when the caller already has an independently verified digest. A relayer's choice of digest is insufficient. `include` projects contributions from checked votes in body order. It does no signature verification itself.

## Repeat the checks

Run the offline tests from the repository root with the Python dependencies installed. These check the BLS signatures and the inputs to the SHS verifier.

```sh
python -B -m unittest tools.r19.shs_transition_test
```

To verify all 111 SHS signatures, give the module a local copy of the [pinned Python reference](https://github.com/ethereum/lean-xmss/blob/85ea0cc29991a8fd3a25fc9ccba0f1282253f468/evm/xmss.py). The [loader](../../tools/r19/sync_signer.py) checks its SHA-256 before use. The example assumes an adjacent checkout named `lean` with LF line endings.

```sh
python -B -m tools.r19.shs_transition_test ../lean/evm/xmss.py
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
