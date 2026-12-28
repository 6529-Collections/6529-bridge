# Require proofs for the 24 selected duties

The [first trial](../stone_duty/README.md) verifies one vote inside a proof. This experiment replaces the other raw signatures as well. It keeps every vote, proposal and reveal in the selected 02b window. Slots 312 through 320 supply nine proposals, nine randomness duties and six votes. All 24 bind the exact role key, 40-byte message, physical signature index and 32-byte digest of the signature in the native evidence. The bridge still checks the prior authorization, voting rules, finality and specific NIC total.

A caller records a proved statement without reserving it. The [one-duty table](ProofTable.sol) accepts one proof at a time. The [three-duty table](TripleTable.sol) accepts a single execution covering three distinct statements. The two modes pin different programs and public inputs. Each mode requires all 24 statements. Recording a statement changes no published checkpoint and earns no payment. A failed publication can be retried by another sender as soon as the missing proofs arrive.

## Acceptance conditions

With an incomplete set, the rehearsal must reject the publication and keep block 264. With a complete set it must publish the exact native root at 296, match the direct reader's events and return NIC 36 from one rater. The caller of the last proof differs from the caller of the accepted update. Repeating the publication must fail.

The adapter checks sealed input manifests, duty order and proof files before making any local calls. It distinguishes proof transport, deployment, application calls and refusals. A set of Cairo traces or an unverified proof file does not count as Ethereum acceptance.

## Reproduce with sealed inputs

Use the same direct build and project environment as the [single-vote experiment](../stone_duty/README.md#replay-from-the-checkout-root). The paths below denote the direct artifacts, new reader builds, the ordered 24-duty manifest, the archived proof kit, an independently pinned index and a fresh output directory. Set `PIN` to the SHA-256 of the exact index. The [reader](inputs.py) also checks each referenced artifact. Never use an arbitrary manifest as proof authority.

```text
python -B -m research.stone_batch.build DIRECT SINGLES
python -B -m research.stone_batch.build DIRECT TRIPLES --triple
python -B -m research.stone_batch.rehearse DIRECT SINGLES MANIFEST KIT INDEX RESULT --sha256 PIN --partial
python -B -m research.stone_batch.rehearse DIRECT TRIPLES MANIFEST KIT INDEX RESULT --sha256 PIN --triple --partial
```

Use the matching index and a new result path for each invocation. Use `--partial` only for a strict subset. Omit that flag for the complete set. Repeat with `--reverse` and a separate output to compare submission order. The [triple adapter](triples.py) also accepts a dedicated empty refusal case. Neither mode introduces a committee or permits a proof service to supply the roster. The historical BLS bootstrap and experimental SHS projection remain the same as in the single-vote test.

[Proof composition](../signatures.md#proof-composition) · [Research index](../README.md)
