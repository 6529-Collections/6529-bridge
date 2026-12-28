# Action-c through the split V27 verifier

This local reproduction uses the previously signed six-member action-c history and fresh local Prague sessions on chain 31337. A direct receiver accepted the event under the second source root. In a separate session an optional pair of helpers published the first root and delivered the same event in one transaction. Neither route grants the helper or the submitter authority to approve a record.

The local clocks and pinned simulator headers are test assumptions. This proves interoperability for the closed profile only. It makes no claim about Ethereum finality, live availability, fees, or any other network.

## Fixed inputs

- The source seal is `5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0`. The [existing loader](../r20_reuse/outbound.py) checks the genesis, activated schedule, public blocks, four transaction results and event openings. Proposal, approval and execution succeeded. The repeat returned 8712. No new signatures are needed.
- The compile-time bootstrap is `0x425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a`. [The builder](build.py) copies individually pinned inputs from the closed V27 small profile and changes one 32-byte constructor constant. All eleven archive and module runtime templates match those of that profile exactly.
- Local account zero deploys the ten modules, followed by `R20Medium` at nonce 10. The archive is `0x610178da211fef7d417bc0e6fed39f05609ad788` with runtime Keccak `0x2be26a649feb475f93f9e6099d4dc6a16452ce2b8c5a890d78715a13f65a9f37`. The archive admits one page of six identity rows. Daily transitions still require the verified roster history.
- Local account nine creates the original `RecordReceiver` at nonce zero. The fixed address is `0x700b6a60ce7eaaea56f065753d8dcb9653dbad35`. The receiver artifact SHA-256 is `ba911fa159288f9c7921aca3d7f151ee84cb7065256bd65733452a0c567effae`. With its immutable V27 origin populated the runtime Keccak is `0x94e9d3bc510980c2f3eb300b7e132ad20b820a44d0af076311c49c4a924d0c97`.
- Only the checked route deploys the optional helpers. Both require version 27 in this build. Compared with version 24 the byte changed from 24 to 27 at zero-based creation offset 1201 and runtime offset 759 in `PairDelivery`, and at creation offset 247 in `CheckedPairRecord`. The latter runtime template is unchanged. The original `PairRecord` is never used on the V27 route.

The [audit](audit.py) reconstructs V24 and V27 runtimes with their respective compiler-reported immutable references and checks them against measured hashes. It records byte differences as ordered triples of offset, old byte and new byte. This includes the source files, compiled creation and runtime templates, deployed receiver and helper runtimes, and separate raw compiler metadata. The source hash change in the archive compilation unit alters 166 metadata bytes each for Tables, Sign, Window, Checks and R20Medium. PairDelivery and CheckedPairRecord differ by 160 and 324 metadata bytes respectively. Source metadata hashes are omitted from the executable by the pinned Foundry configuration.

## What the two sessions check

Both [replays](replay.py) start at genesis and accept 20 daily checkpoints through slot 5736. Slot 5776 has supporting weight 118,040 through slot 5799. Slot 5800 has 115,040 through 5823. The totals at both are W = X = 138,648 and F = 0. The observed states match the V24 reference apart from the destination verifier version. This changes their stored commitments.

| Selected slot | Native block root | V27 observation commitment |
| --- | --- | --- |
| 5776 | `0x51d97ac3d3d2a28a966b4925c9c0d9f5a01ee5579c70ad5f185d80778265b17a` | `0x2d8e43a51ab14e45ab03df86ee845f85a2d2873f563beaf8071a8930090725be` |
| 5800 | `0xd1a1ed60af2339bb8eae902ebd8f08abded0d8703b8b37acdabc45a2adadce31` | `0xf9607b2b2beb8a4fa659c303799747fd5164da722c4d32f64f6d0db45c05a2cc` |

The receiving account records a single 32-byte payload of repeated 01 for event `0x79e5bb0a10422ec1f229fd8116a0c5d210cb17a18ef18ec2d79091f40b2285f5`. Account one previews the successful call. Account two wins with identical bytes. Repeats under both roots fail, and the expired call fails after the final usable second. The checked route also submits early, wrong-payload, wrong-weight, inconsistent support, wrong-block and stale requests. Each fails without changing the visible archive, table or record.

The offline audit opens the same 280-byte native record from both receiver proof arguments. It checks transaction and receipt inclusion in the captured effect window, header continuity and recorded logs. It checks four local EIP-1186 snapshots against the supplied independent pin, including the absence of the record before the effect. The archive proof includes both observation mapping leaves, then slots 2, 3, 23 and 28 for bootstrap, network, rule 20 schedule digest and latest block root. In the checked route the before and after snapshots have zero and one of these two observations. In the direct route both are present before delivery. The direct receipt window starts with the second publication. The first is already authenticated by storage. A mismatched bootstrap value fails the offline check.

## Measured Prague costs

Every transaction uses a 16,000,000 gas limit. The block limit is 30,000,000. Inputs stay below 125,000 bytes. The largest was 37,124 bytes and peak gas was 6,131,789. The V24 columns use the independently pinned previous trial.

| Operation | V24 PairRecord | V24 CheckedPairRecord | V27 CheckedPairRecord |
| --- | ---: | ---: | ---: |
| Publish and consume, 37,092 input bytes | 6,495,613 | 6,508,199 | 6,131,245 |
| Wrong payload | 6,470,251 | 1,154,970 | 1,154,970 |
| Inconsistent support | 6,455,940 | 6,468,526 | 6,091,572 |
| Invalid weights | 1,154,940 | 1,154,940 | 1,154,940 |
| Wrong proof block | 6,458,010 | 1,156,280 | 1,156,280 |

| V27 component | Direct gas | Checked gas |
| --- | ---: | ---: |
| Archive, modules, page, receiver and applicable helpers | 20,816,075 | 22,502,820 |
| First 20 checkpoint transactions | 121,972,959 | 121,972,959 |
| Advance to 5776, including delivery in checked | 6,090,573 | 6,131,245 |
| Advance to 5800 | 5,625,225 | 5,628,479 |
| Separate consumption at 5800, 1,732 bytes | 94,220 | None |
| Total accepted transactions including setup | 154,599,052 | 156,235,503 |
| Additional refusal probes | 225,250 | 12,092,952 |

The checked route used 50,294 less gas on the successful post-prefix operations. It paid 1,686,745 more gas at setup. The two routes differ in delivery slot and roster installation. Their difference does not isolate a single optimization.

## Conditional Amsterdam execution

The offline interpreter at revision `16898000911c1e3caa57be08509536c10ae92d3e` reproduced all 46 checked-route transactions from empty contract state. Peak gas before refunds was 15,762,529 for the Checks deployment, leaving 237,471. The largest successful call after setup used 7,725,329. All nine expected refusals had the same output and log hashes as Prague and no surviving writes. The separate direct route was evaluated only on Prague.

| Checked route | Amsterdam gas |
| --- | ---: |
| Setup including helper deployment and page | 155,629,730 |
| First 20 checkpoint transactions | 153,337,559 |
| Publish 5776 and consume | 7,711,985 |
| Advance to 5800 | 6,054,859 |
| All 37 successful transactions | 322,734,133 |
| Nine refusal probes | 18,339,556 |
| Wrong payload, included in refusal probes | 2,388,888 |
| Inconsistent support, included in refusal probes | 6,017,572 |

## Offline reproduction

Run from the lab checkout in the verified hidden runner with noninteractive input and captured pipes. The task shell sets child-only TEMP and TMP to the designated short directory and RAYON_NUM_THREADS to 1. Leave over 19.75 GiB free and keep this workspace under 100 MiB. Required existing inputs include the closed V27 small build, the prior precheck build and run02 report, the receiver artifact in work/r20-out, and the sealed action-c directory supplied as `$Source`. The output directory defaults to `../finality/r20-action27`. Use fresh names. An extracted tree can point `R20_LAB_ROOT` at the reference directory, `R20_V27_OUTPUT` at its checked V27 small run and `R20_ACTION27_READERS` at the pinned receiver build. Set `R20_ACTION27_OUTPUT` to a new empty directory for the action trial. The same checks on all pinned inputs still apply. The checked and direct folders take the specified prefix.

```powershell
$Low = "import ctypes,runpy,sys; assert ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1),0x4000); sys.argv.pop(0); runpy.run_module(sys.argv[0],run_name='__main__',alter_sys=True)"
python ../run.py ../.venv/Scripts/python.exe -B -c $Low research.r20_action27.build fresh
python ../run.py ../.venv/Scripts/python.exe -B -c $Low research.r20_action27.replay $Source fresh new
python ../run.py ../.venv/Scripts/python.exe -B -c $Low research.r20_action27.audit fresh new-audit.json newchecked $CheckedPin newdirect $DirectPin
python ../run.py ../.venv/Scripts/python.exe -B -c $Low research.r20_action27.meter newchecked $CheckedRun newmeter
```

Use the fresh printed SHA-256 digests of pin.json for `$CheckedPin` and `$DirectPin`, and the SHA-256 of the checked run.json for `$CheckedRun`. Keep them separate from submitted evidence. A fresh rehearsal reproduced the full set of 85 calls, results and gas. Block timestamps and hashes can vary.

| Retained local file | SHA-256 |
| --- | --- |
| build02/manifest.json | `ec0848af266263142c3c9a57dfd9a96ec5e5e8657265d8b2b565aa95e65eb738` |
| pchecked/run.json | `0d84f57867eb0052b497752313803e34967369f0455d22b10fb24616333586e5` |
| pchecked/pin.json | `d7d23fd04c0f60a4c01b3aa29cdbc8c17f2ba7a5c694487d052a8aebbd65b1ef` |
| pdirect/run.json | `7b1ab38279bf8b897c53466512d5fd963acf217d5a69703dd874136fb77ad3a7` |
| pdirect/pin.json | `9d471fccc2b90402ab4814e7454292c122786a1dd8ec8345b68704a37e130f78` |
| audit.json | `469d267153cfa8ce6ea68bbc77d7a833e3ce04d51c3b8ff4287d839430adce74` |
| amcheck/result.json | `fdd88df63837b8aeee84b042d5636108928fd3713f7640e4b3310cd82377066b` |

Each run folder also holds numbered calldata files and evidence.json. The optional [Amsterdam meter](meter.py) needs the pinned offline fork-model environment. It starts with an empty contract state and replays the exact Prague calls with the same block and transaction gas limits, checking nonces, addresses, outputs, logs, rollback and gas before refunds. This conditional interpreter experiment omits sender recovery, fee settlement and chain consensus.

[Applications](../rule20.md#applications) · [Research index](../README.md)
