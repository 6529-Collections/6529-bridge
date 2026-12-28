# Reuse verified work after a competing publication

A relay prepared the first half of the final update. Someone else then published the already verified day change. A third caller finished the same update without repeating the earlier checks. In the signed 256-member test this saved **6,159,607 gas and 38,308 input bytes** on successful calls.

## What changed

The [V32 controller](carry.py) stores one tag per consensus input and stopping point. It binds the deployment, bootstrap, version, verified frontier, last support slot, day, authorized roster, ordered weights and complete proposed link. The tag also binds the exact bytes of the intermediate result. The contract computes that result itself and emits it for reuse. No relay can reserve the job.

Only the published application root has left this calculation. Publishing the current frontier changes what applications can read. It changes none of the native vote inputs. Publication still checks the live application root. If an earlier handover is published while work is in flight, the old catch-up proof fails. When the two roots now coincide, an ordinary advance can use the same intermediate result. A change to the verified frontier requires a fresh check.

A duplicate preparation for a known stopping point fails before row decoding or signature verification. Sending 38,308 bytes still costs 1,182,370 gas on this Prague trial even on refusal. Read the latest frontier, publication and progress together at a trusted destination block before sending. After a change, read them again.

## Local Prague results

| 256-member route | Accepted calls in final step | Gas in final step | Bytes in final step | Total accepted gas including setup |
| --- | ---: | ---: | ---: | ---: |
| V31 race | 4 | 17,886,492 | 119,152 | 313,646,598 |
| V32 race | 3 | 11,726,885 | 80,844 | 307,438,977 |
| V32 race with four parts | 5 | 13,303,500 | 163,476 | 341,938,429 |
| V32 without a race, split | 2 | 11,633,907 | 80,296 | 307,242,719 |
| V32 without a race, one call | 1 | 10,825,693 | 38,980 | 289,571,215 |

The race includes one successful publication of the prior fix. Each race starts the application at slot 264 and publishes 6024 then 6064. The two uncontested examples skip directly from genesis to 6064. They use the same 21 handovers. The trial has BLS signatures and a synthetic 300-second clock. The controller cannot verify an arbitrary live chain. Its earlier [assumptions and limits](README.md) still apply.

In the two-part V32 race the 17 extra refusal probes used 11,129,562 gas. The old direct path, a changed memo, changed weights and changed ancestry all failed after the competing publication. A different sender replayed the eventual successful update and failed too. The rehearsal checked the controller storage hash around every expected rejection.

## Reproduce

Use the [same closed inputs and commands](README.md#reproduction) with version 32, the [V32 build pins](carry.json) and new output directories. Run the race again with `--mode race --stops 2 4 6 8` for the four-part case. Include all four summary digests in the comparison. Run `python -B -m research.r20_catchup.observe RACE OUTPUT` on the race directory containing run.json to extract the prepared event, the stale and successful calls, and three Ethereum reads. The [observer](observe.py) checks the original 107 receipts on a disposable local chain. It compares the intermediate tag at blocks 118, 121 and 128. Local block hashes vary by launch.

The reference run SHA-256 is `670e5b9f8613be47a644414eede1b0532c22e913a74a72e62238edff556577e6`. The first observed transcript SHA-256 is `1d416ebc0888641a0058c36683ad5a7575c2e3173011b48425b9a479814b1b8a`. Both experiments use zero-value calls. No production route or actual sponsor was involved.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
