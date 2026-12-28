# Recover an update after a relay exits

## Five verifier versions

A fresh offline SDK process planned each request. The [host](host.py) checked both destination reads. The [archive adapter](archive.py) pinned every profile independently. The [replay](../r20_resume/host.py) checked the transaction in the specific mined block at the receipt height. It required one transaction, the matching block and transaction hashes, the original bytes, sender, nonce, gas, status and log digest. A separate transaction lookup can briefly show a pending row after a local receipt is available.

| Version | Local chains | Archived calls | SDK calls | Replacement gas at 256 | Replacement gas at 1,024 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 35 | 16 | 1,870 | 33 | 3,718,929 | 7,147,667 |
| 36 | 19 | 2,074 | 30 | 3,088,020 | 5,008,622 |
| 37 | 19 | 2,074 | 30 | 2,848,901 | 4,013,158 |
| 38 | 19 | 2,074 | 30 | 2,733,328 | 3,561,315 |
| 39 | 19 | 2,074 | 30 | 2,733,328 | 3,561,315 |

The 92 local chains included 61 SDK preparation calls and 92 SDK publications. The 153 SDK calls are included in the 10,166 archived calls. A stale recheck and a restarted process each suppressed a second send after every successful SDK step. A forced repeat of the replacement transaction cost 440,250 gas at 256 seats and 757,740 gas at 1,024. These trials used two senders on disposable Prague chains. They assume an authenticated local record of both configurations, all successful preparation logs and a trusted local RPC. They cannot establish public destination finality.

The three later single-call profiles use the same approved weights and inputs as V36. The 256-member trials omit the four-call extra comparison for V36 through V39. V35 has a different mix of step counts. Compare the replacement column for the same race on each version.

To reproduce V36 through V39, set `$Runs` to the corresponding signed trial output root, including `evidence-pins.json`, and use the matching population's native input and oracle. Pick the version and seat count independently of the offer. The [source pins](links.json) bind the derived links. Run once per profile with new output locations.

```powershell
python ../run.py $py -B -m research.r20_tail35.native $Runs $Signed $Oracle $Inputs --version 39 --seats 1024
python ../run.py $py -B -m research.r20_tail35 $Runs $Inputs $Sdk $Output --version 39 --seats 1024
```

## Original V35 comparison

This lab ran 16 independent local chains against two signed synthetic histories. A fresh SDK process reconstructed each of 33 requests. All 17 preparations and 16 publications matched both the recorded bytes and the host's independent reconstruction. The sender nonce increased once per request. After each mined step, a recheck from the earlier view and a separate process restart both suppressed another submission.

| Validators | Runs | Recorded requests replayed | SDK requests | Preparation steps | Publications |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | 10 | 990 | 17 | 7 | 10 |
| 1,024 | 6 | 880 | 16 | 10 | 6 |

## When a competitor publishes

The first relay prepares four of the seven frames and exits. Applications can still read slot 264. The controller has already verified slot 6024. A competitor publishes that checkpoint while the preparation remains recorded. The SDK initially requests a separate ancestry proof. On seeing slot 6024 published, it selects `advance`. A new process starting after the competitor produces the same bytes. The other sender finishes the last three frames and publishes slot 6064, with support through slot 6086.

| Validators | Preparation block | Competitor block | Replacement block | Replacement bytes | Replacement gas | Forced replay gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | 118 | 121 | 137 | 15,780 | 3,718,929 | 440,250 |
| 1,024 | 142 | 145 | 161 | 26,340 | 7,147,667 | 757,740 |

The replacement gas excludes preparation, the competitor's call, deployment and refusal controls. The test host forces the final duplicate from the original account. That request reverts without changing controller storage. The SDK also checks missing progress, a backward read and nine mismatched fields or block views.

## Cost of more steps

Each comparison holds the starting publication and roster reuse policy fixed. Totals cover only the successful SDK transactions for slot 6064. Splitting this work reduces the gas needed for the last transaction and increases the total gas and input bytes.

| Validators | Transactions | Total input bytes | Total Prague gas | Last transaction gas |
| ---: | ---: | ---: | ---: | ---: |
| 256 | 1 | 36,484 | 9,015,316 | 9,015,316 |
| 256 | 2 | 52,264 | 9,442,495 | 3,793,203 |
| 256 | 4 | 90,800 | 10,313,199 | 2,705,396 |
| 1,024 | 2 | 72,136 | 18,456,511 | 7,221,967 |
| 1,024 | 7 | 209,852 | 21,849,518 | 2,969,408 |

## What the host checks

The [source reader](native.py) checks both sealed histories against their own bootstrap and reference. It reconstructs 22 selected links per history, the daily weights and the required ancestry openings from the native transaction history. The [archive pins](archive.py) cover the builds and all included run summaries. The controller has the same runtime hash as V34. The host also checks the ordered bundle of 13 helper runtimes, the version and the bootstrap.

The [host](host.py) retrieves the public preparation calls and logs and checks their order, scope and progress at a fixed destination block. It rereads the block hash, verifies the current checkpoint and published root, and checks the current and next progress entries as needed. The [SDK adapter](relay.py) passes only the selected context, two authenticated host reads and the required public inputs to a fresh Node process. For a new request it supplies the native link and weights. For a restart it supplies the public preparations. A catch-up call also needs the relevant ancestry opening.

The host knows the expected archive. The SDK receives no archive path, endpoint, key or original relay state. The host compares the SDK output, simulates it and repeats the state read before sending. It requires a successful receipt and matching contract state before reporting publication. The runner checks that preparation alone leaves the application observations and verified checkpoint unchanged.

The lab trusts the local chain 31337 RPC and the pinned synthetic history. It tests single-transaction blocks in the supplied order. It does not independently prove destination finality, long-term availability of logs, source fork choice or operator economics. The transactions use zero value on disposable Anvil instances.

## Reproduce

Use the offline Python environment, Node 22.12.0, Anvil 1.7.1 and the matching built SDK. Use the verified hidden launcher with task-only temporary storage, noninteractive input and captured logs. Run from the project root. Select fresh output names under an existing lab directory.

- `$Runs256` contains `s35`, `direct35`, `split35`, `four35` and `race35`.
- `$Runs1024` contains `split35`, `smallsteps35` and `race35`. Supply the separate `s35big` build directory as `$Build1024`.
- `$Signed256` and `$Signed1024` contain the respective closed 256f and 1024g histories. The two oracle files contain the pinned V33 support observations.
- `$Sdk` contains the compiled SDK, its dependencies and [test driver](../../sdk/test/continuation35-host.mjs). Use the same SDK build throughout.

```powershell
$py = '../.venv/Scripts/python.exe'
python ../run.py $py -B -m research.r20_tail35.native $Runs256 $Signed256 $Oracle256 $Inputs256
python ../run.py $py -B -m research.r20_tail35.native $Runs1024 $Signed1024 $Oracle1024 $Inputs1024 --large-build $Build1024
python ../run.py $py -B -m research.r20_tail35 $Runs256 $Inputs256 $Sdk $Output256
python ../run.py $py -B -m research.r20_tail35 $Runs1024 $Inputs1024 $Sdk $Output1024 --large-build $Build1024
```

The two input files have SHA-256 digests `4a02f46dd1a487cbbd00924275102408174bf3be1e16555e861735a82bf5afc5` and `ff2f9c79f60b308a6f10bc9e64af5677436ebd280adfa2f9a10ebfceb4302f5a`. Each output directory contains a report, per-case results and the race offer and observations. Keep these files in the lab. Block hashes and report digests vary across fresh runs.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
