# One visible checkpoint after an outage

After **365 missed days**, both contracts reached the same checkpoint using the same evidence. Recording the extent of a verified path once kept publication within a 16 million gas limit. Revisiting every day at publication exceeded that limit. Daily preparation still consumed 3,077,235,632 gas in either case.

This local experiment uses synthetic native blocks on a 300-second calendar. It confers no authority over assets. It assumes an independently chosen genesis, the 18 activated schedule roots and correct native key registration. It also assumes native finality safety and at least one honest validating participant in each counted endorsement. A long gap does not renew any expired trust assumption.

## Local Prague receipts

Two operators alternated, with the other account previewing each call. All successful paths start from genesis. One transaction prepares each day. The endpoint transaction publishes exactly once. The table includes intrinsic gas and calldata. The input column counts transaction data without signed envelopes. Deployments and unsuccessful transactions are separate.

| Days | Height | Calls | Input bytes | Loop gas | Marker gas | Loop final gas | Marker final gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 288 | 2 | 68,264 | 14,478,340 | 14,499,718 | 5,833,216 | 5,854,594 |
| 7 | 2,016 | 8 | 304,288 | 64,903,649 | 64,765,541 | 6,757,116 | 6,619,008 |
| 30 | 8,640 | 31 | 1,208,988 | 259,481,933 | 258,732,462 | 7,359,431 | 6,609,960 |
| 31 | 8,928 | 32 | 1,248,672 | 267,960,492 | 267,184,440 | 7,400,715 | 6,624,663 |
| 365 | 105,120 | 366 | 14,377,528 | 3,093,508,888 | 3,083,854,782 | 16,273,256 | 6,619,150 |
| 366 | 105,408 | 367 | 14,416,796 | 3,101,973,664 | 3,092,292,977 | 16,303,077 | 6,622,390 |

[Month evidence](month.json) records endpoint and state roots and the transaction hashes and receipt digests for the two approaches. At 30 days the largest successful call used 8,645,124 gas. Repeating each successful transaction once from the losing account cost another 37,304,280 gas. All duplicates reverted without logs. The loop cost 11,630,680 gas to deploy and the marker cost 11,635,446, each including its own opening helper and evidence checker.

[Year evidence](year.json) includes receipt digests for the gas limit comparison. At a 16,000,000 gas limit the loop publication reverted after consuming 15,757,860 gas on day 365 and 15,757,853 gas on day 366. Neither refusal emitted logs or changed the published checkpoint and scope. Both retries succeeded with the same sender and input at a limit of 16,777,216. The marker published at the lower limit on its first attempt in both cases. The collector only tried the higher limit after a refusal. A rejected duplicate for every successful call added 447,645,880 gas at 365 days and 448,871,780 at 366 for either variant.

The two local chains reuse addresses and nonces. In both year cases the loop refusal and marker success have the same transaction hash. Use the contract runtime and receipt digest to distinguish the outcomes.

The first 18 days activate rules 1 through 18 in order. After the last activation the test uses rule 18. The month export has 32 distinct daily roots and the year export has 367. The six keys and weights remain identical in every list. All counted endorsements had weight 5, total and active weights 6, and first-day weight 0. These cases measure real daily authorizations on that synthetic history. They do not exercise changes of membership, a full production roster or the loss of a signing quorum.

## What changes at publication

[The build](build.py) checks the [input file hashes](sources.json) and edits only scratch copies. Both variants use the same compiled-in RealizedLink pin. It commits to the native bootstrap, exact initial point and helper runtime. The constructor also requires genesis and local chain 31337. A caller recomputing a matching pin for a different schedule cannot select it. The calendar ends before slot 105,696, after 367 native days starting at day 20746.

Both variants retain the checks in [CompactLink](../../test/r19/compact/CompactLink.sol). To close day `i`, the builder selects epoch `36i + 33`, at 22:00 UTC. It opens the old checkpoint in native transaction history. It proves finality fields at the parent of the target two epochs later, checks the realized record at the target and verifies the signed suffix and old-roster votes through the next epoch boundary. Only the independently verified predecessor can supply authority for a new roster. The endpoint itself is at epoch `36 × days`. Its signed suffix extends another 24 slots. This supports the regular finality paths of these fixtures. It does not execute every intervening block or application transition in the EVM.

* **Loop.** The publication step in [RecoveryLink](../../test/r19/compact/RecoveryLink.sol) checks every intermediate scope again and writes each prior roster authorization.
* **Marker.** The prepared step for each day stores its scope, predecessor and roster. Scope binds chain ID, contract, bootstrap and the complete previously published state. Preparing day D requires its exact prior step from that scope or authority already published. A second step for the same day and scope fails. Successful endpoint verification records the last committed day for that scope. The public getter exposes a historical roster only within the published range and its own committed scope. Published entries cannot be overwritten. The unchanged internal checks still read direct authority. Cached rosters alone never activate a path. An earlier publication closes only the shorter prefix, even if later preparations exist.

The marker retains per-day storage and trades a final scan for one extra write. It costs more after one missed day. The scope and caller checks do not establish external finality or authorize a relayer.

## Controls

[The collector](meter.py) checks incorrect constructor inputs including a replacement helper, a wrong chain and caller-recomputed pins. For every horizon it rejects malformed batches, a skipped predecessor, a wrong scope, direct verification, corrupted ancestry, another rule root, a repeated old roster position and an incorrect terminal opening. It compares preview results with mined logs and independently checks the native threshold and all published daily roots. A second reader starts with an empty cache partway through and rebuilds the identical next input.

In the [interruption drill](run.py), an operator prepared 30 days and published only day 7. Days 8 through 30 remained cached but carried no authority. Both the old day-30 evidence and a copy with the new scope failed. A fresh reader prepared another 23 changes from day 7 and published the same day-30 endpoint. All prior authorizations survived. These two publications together used 407,110,004 gas for the loop and 406,408,492 gas for the marker, each with 2,084,636 input bytes.

## Reproduction

Run from the repository root in the project's Python environment with Foundry 1.7.1 and a cached solc 0.8.37. Use a fresh directory outside the checkout for `WORK`. The lab compiles offline with two jobs. It starts temporary, local-only Anvil instances with a 30 million block gas limit. No wallet, fork, provider URL or live service is required.

Supply the checked `START` directory containing `anchor.json` and `start.abi`. Both independent reader exports, `MONTH` and `YEAR`, need `tip.json`, `archive/blocks/N.bin`, `rows`, `openings` and `leaves.bin`. [The input reader](archive.py) checks the preselected bootstrap and schedule, hashes all signed blocks with eight-byte big-endian length prefixes, and pins the history leaves, roster file and finality records. It accepts the two exported spellings of the release digest, with or without the hexadecimal prefix. Each used block must match its signed bytes and native history leaf. The lab reads the external data in place.

```sh
python -B -m unittest -v research.long_link.test_link
python -B -m research.long_link "$WORK" --start "$START" --month "$MONTH" --year "$YEAR"
```

Omit either archive flag to run the other set alone. The month set includes the interruption drill. The year set uses a single history through height 105,432. Its two runs publish at heights 105,120 and 105,408, checking signed blocks through 105,144 and 105,432 respectively. Each run begins at genesis with its own fresh contracts. The reader restarts after 182 and 183 daily preparations respectively.

The [summary](evidence.py) records SHA-256 of each terminal transaction receipt and of the ordered list of receipt SHA-256 values. Each digest uses compact JSON, sorted object keys and UTF-8. The list follows local block numbers and includes both deployments and all failed deliveries. The separate update hash list covers the Keccak-256 hashes of successful inputs, excluding deployment. For each approach, see `WORK/loop/run-DAYS.json` or `WORK/marker/run-DAYS.json` for the full per-transaction report. The fields `receipts`, `losses` and `limitProbe` separate successful calls, rejected duplicates and the failed gas probe. Compare `WORK/month.json` and `WORK/year.json` against the summaries here. Full reports include local timings and differ between runs. Local transaction and block hashes check reproducibility on a specific toolchain.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
