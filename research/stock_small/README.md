# Stock checkpoints under a 16 million gas limit

The two signed, synthetic histories use the [existing stock verifier](../stock_link/README.md) and [recovery procedure](../stock_recovery/README.md). The original opening helper and nested verifier cost 16,146,909 and 66,392,775 gas to create under the pinned Amsterdam interpreter. This experiment splits installation into twelve transactions. The most expensive one uses **15,991,363 gas**, leaving **8,637 gas**. This narrow margin applies to the exact code, deployment order and gas schedule tested here.

The examples run on fresh local chains with ID 31337, zero value and no external RPC or keys. They publish a single synthetic checkpoint after each simulated outage. They do not release assets or establish that another network accepts the transactions.

## What changes

[The generator](build.py) first reproduces the original Y or Z sources and checks the [source pins](../stock_link/sources.json). It then derives eight modules with no storage or immutable parameters. The controller checks the ordered hashes of their deployed code before retaining their addresses as immutables. The modules communicate through read-only calls. Only the controller can change retained history, authorization or the published checkpoint.

| Deployment order | Runtime bytes | Purpose |
| --- | ---: | --- |
| Two inert fragments | 5,153 and 5,156 | Hold consecutive bytes of the original opening helper after a leading STOP |
| NativeBody | 6,307 | Bind the native body to its header |
| Signatures | 2,826 | Call the original BLS verification code |
| NativeEvidence | 7,915 | Check the original block and vote evidence |
| ListCheck | 6,458 | Verify roster entries, weights and proposer selection |
| PriorCheck | 4,562 | Check participation and map previous roster positions by key ID |
| FrameCheck | 9,130 | Check signed frames and first vote inclusion |
| Suffix | 6,994 | Apply the original finality rules before counting votes in a new epoch |
| Pipeline | 9,374 | Check the authorized day, ancestry and state openings, then verify the suffix |
| DelayOpenings | 10,307 | Read the exact original proof format |
| DelayedClock | 7,114 | Hold the original state, authorize successive rosters and publish the selected checkpoint |

[The creation program](creation.py) for DelayOpenings uses 112 bytes. It copies 5,152 and 5,155 bytes from the two fragment accounts, skips their STOP bytes and checks the Keccak hash of the entire result before returning it. Reversing the fragments fails. There is no factory, nested deployment, delegated execution or runtime replacement. The two fragments stay on the local chain and their full gas charges count toward setup.

A separate local sender creates the fragments and modules. This leaves the original sender's first two nonces for DelayOpenings and DelayedClock, so both addresses stay unchanged. The new constructor uses a 320-byte argument head followed by the original 1,792-byte start tuple. The extra 256 bytes identify the eight modules. Total controller input is 12,797 bytes. The protocol bootstrap still commits to the original tuple and the exact helper hash. Clients must also pin the new deployed controller code. The application entry points and event payloads are unchanged. The new internal module interfaces and additional read methods are specific to this variant.

## Authority and limits

The controller calls its own verification entry point and sends the same selector and inputs to the immutable Pipeline in a static call. The pipeline reads the controller's current checkpoint and authorized origins. The full current roster is checked on every proof. Same-day participation uses those verified IDs and older days use the retained IDs. The controller records new IDs and participation only after the entire check succeeds. It emits the original events in order.

The verifier still requires the selected checkpoint's exact epoch and root in realized finality, plus counted native support for that state under an independently authorized roster. Votes in a boundary block do not count toward the transition that preceded them. A preparation only establishes the next authority. Only a successful publication advances the public result.

This uses the same assumptions about native safety and at least one fully validating honest signer in each counted endorsement. The verifier does not execute the entire native state transition. The original limits remain in place, including 32 roster keys, 2 to 17 signed suffix frames, 2 to 3 boundary openings, 30-second slots, and the recovery driver's 130,000-byte input cap. The two histories test specific paths. They give no gas guarantee for other proofs or gas schedules.

## Prague measurements

| Metric | Y, 30 days | Z, 13 days |
| --- | ---: | ---: |
| Final epoch and height | 10,800 and 86,400 | 4,680 and 37,438 |
| Original setup gas | 11,879,126 | 11,879,138 |
| Split setup gas | 18,831,122 | 18,831,134 |
| Original successful delivery gas | 199,733,135 | 97,510,707 |
| Split successful delivery gas | 217,989,324 | 106,343,650 |
| Largest split delivery | 11,589,185 | 11,805,276 |
| Setup plus successful delivery | 236,820,446 | 125,174,784 |
| One rejected duplicate per success | 41,571,160 | 19,302,710 |
| Two separate missing authority cases | 2,458,310 | 2,452,080 |

Splitting trades higher total cost for smaller individual deployments. Each recovery uses two senders. A new reader rebuilds the next payload from the sealed source at takeover. Each duplicate comes from the other sender. The two missing authority calls use a fresh chain per profile. The table excludes those extra setup costs from the main recovery.

[The comparison](compare.py) matched all 94 application inputs byte for byte, including 45 successes, 45 duplicates and four separate missing authority calls. The sender, nonce, 135 application logs, return bytes, rejection selectors and all 49 storage checks matched. The ten read-only controls in each history also passed. The client rejected both the previous controller code and the other profile. The constructor rejected a mismatched start, a fragment substituted for the helper and a different module order.

## Amsterdam installation

A separate offline run used Ethereum execution specifications commit `16898000911c1e3caa57be08509536c10ae92d3e`, with 1,530 gas per new state byte. Starting from an empty deployment, all twelve creations fit the original 16 million gas limit. Total setup cost 131,379,870 gas for Y and 131,379,882 for Z. The helper join accounts for 15,953,310 state gas and 38,053 execution gas. These calculations include the two inert fragments as separate deployments.

## Pins

Use SHA-256 for files and Keccak-256 for runtime code and protocol commitments. The controller runtime includes the actual immutable addresses. The build manifest also records the compiler template before address substitution.

| Pin | Y | Z |
| --- | --- | --- |
| Original recovery report | `06a72ee029aab786f8ff8c7a2343ec9f89061363727369d4f2f3e9a12ba950cd` | `0e36f6236f45ea939b3bc98b5892332ea145400067f0b3014a7bda8bc56165ae` |
| Source tip | `db14ee3d3c6313fe4063fd298209966cf39cade5dec18552dd4d9bb976478259` | `671481eba5dcf2446d439a1611e0320eb8e00cbd1d5d1d5da28ee6ba2f2de46a` |
| Bootstrap | `ddd84e671dd9ae4addc66f1dd762304253b7a95970c887a79d640e3b33ceeb3d` | `694d92781982514ab158299e93f2163fab58f8eb53fb66eae8bcb8467e76bb45` |
| Build manifest | `5a560bf08131ba122737c18da8c4f312321f1fb9a737e014f2cc39ae7d372dd6` | `e64182e2e7a2f6bea852280ae70b3c0f87ddf4a9398153630249f5711feaec5a` |
| Deployed controller | `03333fedd03d6fa6770e4bf5ac06e01255fb0bf5dc5d7fc3a1ea9b3de3e74707` | `9f59b4ea8097e1f6ae5f341df79c09ae9b46c430403cc27036159efb22e97bfa` |
| Ordered receipt digest | `7345a23522eb533e5c0a1e32823250b5c14985729d7a9fe753947ecc2b17b182` | `4d5fe4f4674987021e6c042832006c4f9fce13607d754fbcfffec20690061fee` |

The helper hash is `3b6ac74cbdeff22eb07b11d37ed08725ecd77b5f69d1f8211ddc5583fe77b890`. The ordered module commitment is `7c1bc7b71cd688ee0de5e92bf56a453c0288c80971ac344500ef4de82d90090a`. It hashes the eight code hashes as a fixed array of 32-byte words.

## Reproduce

Run the commands from the checkout root with the repository Python dependencies, Foundry 1.7.1 and cached Solidity 0.8.37. The generator uses the original Prague compiler settings, IR and 200 optimizer runs. Use a noninteractive runner with two jobs and keep the logs local. The local layout needs an empty sibling output directory `../finality/stock-small`, both original recovery archives under `../finality/stock-recovery/{day30,z13}` and the sealed source exports under `../finality/stock6529{y,z}/public`. The source runs read the pinned tips at slots 86,472 and 37,512. The generator refuses to replace existing build directories.

To separate immutable inputs from new builds, set `STOCK_SMALL_INPUTS` to the directory containing `stock-recovery` and the source exports. Set `STOCK_SMALL_WORK` to a fresh directory and use that same directory in place of `../finality/stock-small` in all output arguments below. The test harness checks the scratch directory against a 105 MiB budget and requires over 19 GiB of free space on the test volume.

```sh
python -B -m research.stock_small.build ../finality/stock-small/Y y
python -B -m research.stock_small.build ../finality/stock-small/Z z
python -B -m research.stock_small.run y y30
python -B -m research.stock_small.run z z13
python -B -m research.stock_small.compare y30 z13 comparison.json
```

[The archive replay](archive.py) takes an independently pinned original recovery report and its raw transaction files. It rebuilds the ABI from those bytes and repeats the checks on a fresh local chain. It uses the source identifiers and chosen route from that report. It cannot independently select the route or validate the original archive inventory. The two existing recovery reports and constructor inputs are still needed. The archive run and the source run produced identical ordered receipts in both profiles. Wall time in `run.json` varies.

```sh
python -B -m research.stock_small.archive --profile y --days 30 --reference ../finality/stock-recovery/day30/run.json --sha256 06a72ee029aab786f8ff8c7a2343ec9f89061363727369d4f2f3e9a12ba950cd --work ../finality/stock-small/y30-archive
python -B -m research.stock_small.archive --profile z --days 13 --reference ../finality/stock-recovery/z13/run.json --sha256 0e36f6236f45ea939b3bc98b5892332ea145400067f0b3014a7bda8bc56165ae --work ../finality/stock-small/z13-archive
python -B -m research.stock_small.compare y30-archive z13-archive archive-comparison.json
```

Both paths write the transactions and a separate `negative/run.json` for independent pricing. Only the local interpreter can establish costs under its selected gas rules. The measured totals exclude proof construction and off-chain services.

## One year from the Y transaction archive

A separate Prague run took the [original ABI replay](archive.py) through all 365 daily handovers and one publication. It reached epoch 131,400 at height 1,051,200. The selected checkpoint root is `1635e78f20f1e5e583c65b4628198824a3a05ac2fbea97ba5efe1db8132eba6c`. The second sender took over after 183 successes.

The comparison matched 734 application inputs, 1,098 logs and 368 storage checks. These include 366 successful deliveries, 366 rejected duplicates and two separate missing authority failures. The 366 successes used 15,668,728 input bytes and 2,524,966,120 gas. The original verifier used 2,313,577,843 gas for the same inputs. The largest split delivery used 11,589,185 gas. With setup, the split recovery used 2,543,797,242 gas. Duplicate attempts separately used 495,879,880 gas. The two other failures used 2,469,770 gas.

This test reuses the route from the original transaction archive. It does not independently rescan a year of native blocks or establish a year of Amsterdam execution. The ordered receipt digest is `912b89e4ee8e296f8f853dc47274a3e5a573a2f28baac404b0e9e58df58f9498`.

```sh
python -B -m research.stock_small.archive --profile y --days 365 --reference ../finality/stock-recovery/day365/run.json --sha256 3454f98344215055b6c7779c334363656896391c774090ecd97f88b94acaaef8 --work ../finality/stock-small/y365
python -B -m research.stock_small.compare --year y365 year-comparison.json
```

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
