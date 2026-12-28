# Use a TDH proof in the publication transaction

**A caller can publish a checkpoint and record that a named wallet met a TDH threshold in one transaction.** The [local example](ExportEligibility.sol) records the checkpoint root once per wallet. Anyone can submit the proof. The wallet receives no token, balance, permission or identity. A successful record is historical. Use `preview` again to check the current policy.

## What the application requires

Each instance fixes the reader and its code hash, the daily TDH rule and cycle, a wallet minimum and two time limits. The [test harness](atomic.py) also pins the controller address, runtime, bootstrap, module set, native source and observation. The reader checks the actual publication and wallet opening. The threshold uses wallet TDH alone. All groups here have one wallet.

After replaying the approved local history, the harness returns to the block before the last direct update. It tests publication by another relay, publication with a checked read and publication with the eligibility decision. Each branch produces the same controller storage as its own original direct update. Failed transactions preserve controller and application storage and emit no logs.

| Synthetic history | Wallet minimum | Below | Equal | Above |
| --- | ---: | ---: | ---: | ---: |
| 1,024 seats, V36 through V38 | 324,640 | 304 | 1 | 719 |
| 256 seats, V37 and V38 | 236,640 | 216 | 1 | 39 |

The first wallet in each fixture set the example minimum so the run covers equality. Every wallet was checked against the accepted root at slot 6064. The older unpublished slot 6024 carried the same export and failed. The wrong verifier version failed too.

## Check two clocks

The export cycle began 91,200 seconds before the native checkpoint. At four original local receipts the checkpoint was 6,661 seconds old and the export boundary was 97,861 seconds old. The 256-seat V38 receipt came one synthetic second earlier, giving one more second in each window below. These are synthetic clocks. A local receipt supplies no evidence of public Ethereum finality.

| Example policy | Block limit | Export limit | Remaining block time | Remaining export time | Earlier deadline |
| --- | ---: | ---: | ---: | ---: | ---: |
| Short | 7,200 s | 98,100 s | 539 s | 239 s | 239 s |
| Long | 7,200 s | 100,800 s | 539 s | 2,939 s | 539 s |

The application tests start at a checkpoint age of 6,700 seconds. Both deadlines allow equality. One second past the short export limit the long instance still passes. One second past the block limit the long instance fails. Historical wallet reads remain available. Any further wait for independent finality consumes time from both limits. Neither a successful receipt nor a positive clock margin alone establishes readiness.

## Gas on local Prague

Each number includes the transaction and input costs. The table excludes deployment, earlier handovers and rejected attempts. The reader cost 1,969,426 gas to deploy. The short policy cost 1,096,375 gas for the 1,024-seat history and 1,096,363 for 256 seats.

| Version | Seats | Publish | Publish and read | Publish and record |
| --- | ---: | ---: | ---: | ---: |
| V36 | 1,024 | 12,774,649 | 12,836,242 | 12,881,826 |
| V37 | 1,024 | 10,451,147 | 10,512,740 | 10,558,324 |
| V38 | 1,024 | 9,458,940 | 9,520,533 | 9,566,117 |
| V37 | 256 | 6,981,508 | 7,037,845 | 7,080,096 |
| V38 | 256 | 6,726,000 | 6,782,337 | 6,824,588 |

At each size the cost of using the checkpoint stayed the same across the measured versions. An application can use a local call for a read without paying transaction gas. The table below gives the cost of mined calls.

| Operation | 1,024 seats | 256 seats |
| --- | ---: | ---: |
| Checked read after publication | 88,130 | 86,051 |
| Extra gas to combine the checked read with publication | 61,593 | 56,337 |
| Record after publication | 121,549 | 119,458 |
| Extra gas to combine the record with publication | 107,177 | 98,588 |
| Gas saved by combining publication and record | 14,372 | 20,870 |

For 1,024 seats the combined application input was 47,748 bytes. For 256 it was 38,372 bytes. When another relay had already published, a repeated update failed. Retrying with empty evidence and an empty ancestry path used 2,084 or 2,020 bytes respectively. A different wallet qualified at the same root. Repeating a recorded wallet failed.

Check the destination state and simulate before sending. A declared stale source or low TDH can stop the combined call before expensive verification. These early refusals say nothing about the true score. A changed amount or timestamp still failed full verification and rolled back publication. A failed V37 call with a changed amount cost 10,528,434 gas at 1,024 seats. Even rejecting a declared low value early cost 1,416,120 gas.

## Reproduce privately

Use the locked environment, offline Solidity 0.8.37, local Anvil 1.7.1 and a hidden noninteractive launcher. The [profiles](atomic_build.py) accept only the five tested pairs of version and seat count. Supply each sealed source, its version directory containing the build and direct runs, and fresh output paths. The [source adapter](atomic_source.py) verifies the manifest and every wallet opening. No existing node, key or external endpoint is required.

```text
python -B -m unittest -v research.r20_claim35.atomic_test research.r20_claim35.native_test
python -B -m research.r20_claim35.atomic SOURCE1024 UNIT36 RESULT1 --version 36 --seats 1024
python -B -m research.r20_claim35.atomic SOURCE1024 DIRECT37 RESULT2 --version 37 --seats 1024
python -B -m research.r20_claim35.atomic SOURCE256 DIRECT37 RESULT3 --version 37 --seats 256
python -B -m research.r20_claim35.atomic SOURCE1024 TALLY38 RESULT4 --version 38 --seats 1024
python -B -m research.r20_claim35.atomic SOURCE256 TALLY38 RESULT5 --version 38 --seats 256
```

Each report includes the original publication, deployed code hashes, measured calls, refusal reasons and digest of the wallet decisions. Each profile tests 31 cases with 20 expected refusals. The 17 mined examples include failed transactions. The remaining cases use local calls. Block identifiers and wall times can vary between runs.

[Applications](../rule20.md#applications) · [Research index](../README.md)
