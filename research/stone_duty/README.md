# Verify one hash signature inside a Cairo proof

One local Ethereum trial uses the [registered 02b evidence](../../docs/r19/shs-registration.md). It asks for a specific NIC total of 36 from one rater in block 296. The old BLS history authorizes a short range of experimental SHS keys and carries the predecessor through block 287. The successor is a synthetic projection. The selected window uses 24 SHS signatures. The [trial reader](build.py) checks 23 directly and requires a [receipt](DutyReceipt.sol) for the vote at slot 313.

The Cairo program verifies the exact signature, including the physical leaf 25 for the role key starting at slot 288. Its seven outputs bind the key, message, result and signature digest. The EVM checks a pinned Stone verifier, program, parameters and public memory. The reader independently constructs the expected vote, key and digest, requires the recorded statement, and applies the ordinary voting and finality checks. A receipt for a different statement cannot complete the update. The second caller submits the same application input that failed before the proof arrived.

## Comparable costs

| Method | Calls after setup | Gas | Ethereum input bytes |
| --- | ---: | ---: | ---: |
| Check all 24 signatures directly | 1 | 3,182,959 | 79,396 |
| One proof with split data | 3 | 13,055,830 | 207,301 |
| One proof with [packed data](packing.py) | 2 | 10,562,200 | 178,696 |

The packed proof record used 7,209,849 gas. The remaining call used 3,352,351. Packing removes redundant transport bytes without changing the proof. The packed run rejected 14 inputs or repeat calls. The old history cost 193,444,663 gas in 27 calls. Direct setup added 14,437,129 gas. Proof and bridge setup added 47,142,235 gas for the packed comparison. No operator received a reward. The measurement uses a disposable, zero-value Prague chain with ID 31337.

## Replay from the checkout root

Use the project Python environment, Foundry 1.7.1, cached Solidity 0.8.37 and the fixed 02b inputs. Use a noninteractive launcher and capture output locally. Choose fresh output directories. The `KIT` directory must contain the archived layout 4 verifier artifacts, the pinned proof and a zero-proof control. This harness cannot create those artifacts. The [adapter](wire.py) verifies the expected digests. For the signed slot-313 vote the SHA-256 of `KIT/seven/wire.json` is `d0586d87aae327951173afac18c5f7cae0d1fb51200654380b80ee17624078a6`.

```text
forge build --offline -j 2 --out DIRECT --cache-path CACHE research/shs_quorum/QuorumRead.sol research/shs_quorum/QuorumLink.sol research/shs_quorum/PacketRead.sol test/r19/shs/ShsLink.sol test/r19/state/StateFacts.sol
python -B -m research.stone_duty.build DIRECT READER
python -B -m unittest -v research.stone_duty.test_packing
python -B -m research.stone_duty.rehearse EMPTY DIRECT READER KIT --empty --packed
python -B -m research.stone_duty.rehearse SPLIT DIRECT READER KIT --wire-sha256 PIN
python -B -m research.stone_duty.rehearse PACKED DIRECT READER KIT --wire-sha256 PIN --packed
```

`PIN` is the digest above. The harness compares the accepted root and application output with the direct reader. The [multi-proof trial](../stone_batch/README.md) uses the same state and duties. The accepted vote is one part of a native evidence check. It confers no separate bridge authority. This test gives no privacy or production security guarantee.

[Proof composition](../signatures.md#proof-composition) · [Research index](../README.md)
