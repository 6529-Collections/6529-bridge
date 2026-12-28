# V31 single publication across 21 handovers

This offline comparison covers one sealed 256-member workload. The source advances its roster frontier 21 times. Applications receive one new checkpoint, from genesis to slot 6064. Each window has two senders. The first supplies four supporting frames and the second resumes from the emitted state.

## Conditional Amsterdam result

All 14 deployments and all 75 subsequent accepted calls fit the original transaction limits. The largest charge was 15,674,281 gas for Sign, leaving 325,719 gas. After setup the peak was 6,329,726 gas for terminal preparation. The largest input used 41,988 of 125,000 bytes. These measurements apply to the pinned interpreter revision and the synthetic chain described below.

| V31 phase | Calls | Input bytes | Prague gas | Amsterdam before refund | Amsterdam charged |
| --- | ---: | ---: | ---: | ---: | ---: |
| Deployments | 14 | 108,314 | 23,676,036 | 164,028,262 | 164,028,262 |
| Initial table setup | 10 | 69,160 | 15,476,041 | 73,578,771 | 73,578,771 |
| Handovers including table updates | 63 | 1,711,548 | 256,506,749 | 281,037,649 | 281,037,649 |
| Terminal preparation | 1 | 38,308 | 6,157,006 | 6,329,726 | 6,329,726 |
| Terminal catchUp | 1 | 41,988 | 5,479,414 | 6,244,754 | 6,244,754 |
| Accepted total | 89 | 1,969,318 | 307,295,246 | 531,219,162 | 531,219,162 |
| Additional refusal probes | 13 | 293,556 | 22,024,044 | 19,648,023 | 27,466,115 |

The 65 accepted calls after setup consumed 293,612,129 gas versus 268,143,169 on Prague. Persistent state accounted for 250,936,830 gas across all successes, including 228,121,470 during setup. No transaction earned a refund. The calldata floor added 7,818,092 gas to the refusals. Each refusal returned the expected selector without logs, contract creation or storage writes.

At destination block 123 the interpreter also evaluated the final proof from the alternate caller 300 seconds later, starting at the same pre-publication state. Its output, logs, storage writes, gas and contract effects matched. The interpreter discarded that preview. Only the winning transaction counts in the table. The subsequent duplicate failed with `BadSequence()` at 2,702,232 gas.

## What changed from V30

V31 moves publication processing into the pinned Registry and the additional application history check into Tables. The [V30 controller](../r20_catchup_meter/README.md) exhausted the 16,000,000 gas limit on deployment. V31 initialized the same 39 nonzero slots. With 4,825 runtime bytes its controller consumed 11,384,730 gas for persistent state and 748,616 more for deployment, a total of 12,133,346. The remaining transaction budget was 3,866,654.

| Component | V30 runtime bytes | V31 runtime bytes | V30 Amsterdam deployment | V31 Amsterdam deployment |
| --- | ---: | ---: | ---: | ---: |
| Tables | 3,893 | 6,800 | 6,227,768 | 10,722,844 |
| Registry | 3,805 | 8,475 | 6,091,688 | 13,313,148 |
| Controller | 9,634 | 4,825 | Out of gas | 12,133,346 |

PairPermit, Checks, Resume and Route also changed bytecode without changing length or deployment gas. Only 13 module deployments have successful Amsterdam results on both versions. There is no end-to-end V30 Amsterdam figure.

[The independent comparison](comparison.py) checks each pinned Prague transaction pair. All 88 calls after deployment have identical input bytes, senders, previews, nonces, verdicts and refusal selectors. The differences include seven constructor inputs, 22 version-bound preparation logs, and the final output and publication logs. The final observation changes from `0xf968505ebf4d6092c02146149c534bce34623947e1f8c0194439b3ecdf177147` to `0x8ed819ff281ac45e5d881240c60a5e3a53c134619064859a23055d4ea2fb877e`. All 22 native checkpoint selections, support roots and tallies match. The last selected root is `0x053f748aca1af1542b131c10a4c1ced2530b75d37bc0b650468d6c21b2c2c7f6`.

| Prague phase | Calls | V30 gas | V31 gas | Difference |
| --- | ---: | ---: | ---: | ---: |
| Accepted setup through installation | 24 | 38,500,564 | 39,152,077 | +651,513 |
| Handovers including table updates | 63 | 255,866,022 | 256,506,749 | +640,727 |
| Terminal preparation | 1 | 6,157,006 | 6,157,006 | 0 |
| Terminal catchUp | 1 | 5,455,628 | 5,479,414 | +23,786 |
| Accepted total | 89 | 305,979,220 | 307,295,246 | +1,316,026 |
| Additional refusal probes | 13 | 21,963,018 | 22,024,044 | +61,026 |

Both Prague trials peak at 6,167,402 gas. A total of 62 charged amounts differ. Twelve timestamps differ by one second. Transaction and block identifiers can also differ. The comparison includes per-call differences keyed by destination block number.

## Checks and scope

[The runner](meter.py) binds the V31 inputs and output directory to the frozen V30 interpreter driver within its own process. The driver checks the pinned EELS revision `16898000911c1e3caa57be08509536c10ae92d3e` and harness digests. The model starts with synthetic actors and empty contract state on chain 31337. It uses the same 30,000,000 block limit, 16,000,000 per transaction and 125,000-byte input ceiling. The 22 empty clock blocks, every caller, calldata, destination and recorded timestamp are preserved. This is conditional execution with zero value and no RPC, live transactions, fee payment or sender recovery.

The [audit](audit.py) checks numbered bills, raw outputs, RLP log hashes, refusal selectors, bytecode pages, native identity order, daily sum-tree roots and state growth. The separate history decoder checks the successor proofs against the selected native history accumulators. The terminal state has a 519-byte path from the last handover and an additional 583-byte path from genesis. The latter protects the public checkpoint's ancestry. These checks rely on the sealed branch and pinned verifier for consensus. They do not establish live validator availability, Ethereum finality or a general timing guarantee.

## Reproduction

Set `R20_REVIEW_ROOT` to the local review archive. It defaults to `review` under the lab's finality directory. Keep the original `direct30` and `meter30-first` subtrees there. The primary output directory is `meter31-first` under this root. The fallback defaults to `meter31-replay1` under the finality directory. Set `R20_MODULES_FALLBACK` to a separate directory to override that location. Both roots are local directories. The code checks the same input digests independently of their location.

Use the existing lab checkout with the verified hidden launcher, noninteractive input, captured output and child-only short temporary directory. Use one low-priority CPU. The input directory is fixed to direct30/trial31/reuse, with the corresponding build in direct30/mod2. The comparison uses the original V30 inputs and stopped execution for reference. Run the meter only once in a fresh directory. Take the SHA-256 of result.json from the completion line as `$Digest`. To audit an existing execution, use only the last command with the retained digest and a fresh comparison filename.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_modules_meter.comparison
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_modules_meter.meter complete
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_modules_meter.audit complete $Digest comparison.json
```

The first streaming run stopped after destination block 63 when the free-space guard tripped. The 54 numbered receipts in `meter31-first/jump` were preserved. To recover from that specific interruption, the [buffered runner](buffered.py) replaced the middle command with `python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_modules_meter.buffered complete`. It reruns the same transactions in memory from genesis, matches all 54 files byte for byte and checks the storage reserve before saving to `meter31-first` or the separate fallback `meter31-replay1`. Neither replay depends on an intermediate state snapshot. The audit independently checks the first 54 receipts in destination-block order against the digest below.

| Input | SHA-256 |
| --- | --- |
| V31 run.json | `a48c70cb6bc62003f9190b6c2bf7fb5c852d3eb5a7c4f01e157ef16c91ebaa64` |
| V31 build.json | `41b13731d2d78c4e06e7f578fa1679317368319e30e12f32e10af9f958da2d53` |
| V30 run.json | `c259bb0851aec9b7def12db92c5f0ac9c470f82aea625214cc815bc924a21a83` |
| First 54 receipts concatenated | `ddb0af3986ff9f7f2e3c1ce19d07f233d111f0744c946aa985add5bd741a01d9` |
| meter31-first/complete/result.json | `76ff431be8943dff438ffff4e6fed50d6461737de3b5d62f3afa819e0a68dbeb` |
| meter31-first/comparison.json | `50a612b3cb72c77589a111a448af2a1620c0322f729698a5500bc416aa7967b3` |

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
