# Conditional Amsterdam costs for V29

This offline experiment takes two closed Prague transcripts as inputs. The 1,024-member trace ends after the initial roster installation. The 256-member trace follows the split path through slot 6064 and reuses the identity list twice. They measure different workloads.

The [runner](meter.py) requires the SHA-256 values below before execution. It opens only the corresponding run.json and the numbered calldata files it names under the existing large29-first lab directory. It verifies both SHA-256 and Keccak for each call. The V27 loader checks the two offline execution harness files and requires EELS revision `16898000911c1e3caa57be08509536c10ae92d3e`.

| Workload | Source under large29-first | SHA-256 of run.json |
| --- | --- | --- |
| genesis | gen1024/genesis | `febdaa00200510cc29cf1ec37163e19ac917ba79067ec2d41e252a82a08430e4` |
| split | s256/reuse-16 | `53acf16f8770c4e6223d048b181039779c9031be3d810d597501ab423d2e0329` |

## Boundaries

Each workload begins with empty contract state and three synthetic actors on chain 31337. The interpreter processes zero-value messages using a 30,000,000 block gas limit, 16,000,000 transaction gas limit and a maximum input length of 125,000 bytes. No diagnostic increases these limits. There are no RPC calls, signatures, fee payments or live transactions in this runner. The model excludes sender recovery and external consensus.

The harness preserves the recorded block numbers and timestamps, including a single empty clock block before each of 23 preparation calls. It checks creation addresses and runtimes from all 14 constructors, caller nonces, return and log hashes, revert selectors, and absence of surviving contract writes on declined calls. Only the final caller's transaction counts toward the total.

The [independent comparison](compare.py) checks the original Prague receipts and every Amsterdam bill. Amsterdam gas before refunds is the amount consumed before the refund and calldata floor. The final charge is the larger of that amount less the refund and the calldata floor. The original Prague receipts supply charged gas only. Estimates of Prague gas before refunds are omitted.

[Evidence reconstruction](evidence.py) checks the deployed identity pages, account order and directory against the calldata. It rebuilds the native sum tree from the supplied key, account and weight columns. For each checkpoint it independently reconstructs the preparation scope, event and continuation bytes. A different actor submits the continuation. The checker compares the selected and supporting block roots, vote weights and all publication event bytes with the recorded log hash and the interpreter. It relies on the pinned verifier and supplied branch for the consensus decisions. It does not independently execute a validator or establish network finality.

The discarded replacement probes use the same prestate and input, an alternate sender and a timestamp 300 seconds later. They cover registration and installation at 1,024, and registration plus the final preparation and publication at 256. They compare charged and pre-refund gas, output hashes, log hashes, storage-write counts and deployed code. These paired probes test one delay per call. They do not establish a general timing guarantee or operator availability.

## Genesis results

| Stage | Calls | Prague gas | Amsterdam gas |
| --- | ---: | ---: | ---: |
| Deploy | 14 | 21,964,957 | 152,234,473 |
| Stage pages | 32 | 55,020,176 | 280,873,488 |
| Register | 1 | 2,996,530 | 6,719,090 |
| Install | 1 | 3,515,401 | 4,171,001 |
| Accepted total | 48 | 83,497,064 | 443,998,052 |
| Additional refusal probes | 5 | 9,857,636 | 17,432,928 |

The accepted calls used 376,766 bytes and the largest input was 84,100 bytes. Their Amsterdam total before refunds also came to 443,998,052. The five refusals used 5,613,684 before refunds. The calldata floor added 11,819,244. Peak gas was 15,674,281 on Sign deployment, leaving 325,719.

## Split results for 256 members

The 23 windows reached slot 6064 and block root `0x053f748aca1af1542b131c10a4c1ced2530b75d37bc0b650468d6c21b2c2c7f6`. Each window had 224 participants. The 22 installed daily roots matched the previous authority. The first came from the constructor. The two reused lists retained their identities and changed weights.

| Stage | Calls | Prague gas | Amsterdam gas |
| --- | ---: | ---: | ---: |
| Accepted setup through initial installation | 24 | 37,386,087 | 225,758,333 |
| Subsequent successful calls | 67 | 279,369,683 | 307,402,063 |
| Accepted total | 91 | 316,755,770 | 533,160,396 |
| Additional refusal probes | 28 | 19,048,725 | 31,607,139 |

The successful calls used 2,041,002 input bytes. The largest input was 41,572 bytes. Peak gas was 15,674,281 for Sign deployment and 6,327,875 after setup. Successful pre-refund costs matched charged costs. Refusal probes used 13,668,057 before refunds, with a further 17,939,082 from calldata floors. No refusal left contract writes. The source report groups the first 28 transactions as deployment, including five refused probes and excluding the initial installation. The comparison retains both definitions separately.

| Slot transition | Reuse, prepare and advance | Including the preceding prepare and advance |
| --- | ---: | ---: |
| 5736 to 5776 | 12,972,238 | 25,072,597 |
| 6024 to 6064 | 13,069,817 | 25,158,039 |

The transition figures are sums over three and five Amsterdam transactions respectively. The last preparation used 6,327,875 gas and a different actor completed the publication for 5,902,184. The alternate caller and time probes matched both results. No direct 256-member or post-genesis 1,024-member execution is claimed.

## Offline reproduction

Set `R20_REVIEW_ROOT` to the external directory holding the synthetic comparison files. Place the approved releases of the local benchmark under `large29-first` and the meter output under `meter29-first`. The default is the `review` subdirectory of the `R20_LAB_ROOT` evidence directory.

Use the existing lab checkout, the verified hidden Windows launcher, task-only TEMP and TMP, noninteractive stdin and captured output. Run one case at a time on one low-priority CPU. The commands below use fresh output names. All outputs remain under the fixed meter29-first scratch directory. Use the result.json SHA-256 printed by each completed case as the corresponding digest argument.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_meter.controls
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_meter.meter genesis gen1
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_meter.compare genesis gen1 $GenesisDigest genesis.json
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_meter.meter split s1
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_meter.compare split s1 $SplitDigest split.json
```

The [offline controls](controls.py) require all 23 windows to match and reject a changed observation, vote mask, caller transition, resume payload or log hash. The runner writes each Amsterdam bill as a numbered JSON file. The comparison records phase totals, individual handovers and reconstructed commitments.

| Retained output | SHA-256 |
| --- | --- |
| gen1/result.json | `d0bbf8fbf72109273d04d6a8563b0ddab518a3752ae5ff46db51626287c1f9aa` |
| genesis.json | `0e18cc16affed5d77e95fb65c35af8ed7ff6cc3110c3eea4300cc88b165a0c9d` |
| s1/result.json | `a41eecc7fe8371354924ec740a1d79ef390b6ad6f5ddab44cdb42658201c6a28` |
| split.json | `b78e0d4dfccf8b4c842570ac979d068eae02c1cc3ff8ff556011c14a2a0d4694` |

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
