# Check claim age at receipt and finality

Age starts at the selected 6529chain block. A later vote, receipt or finality observation never resets it. Use [the SDK](src/freshness.ts) to estimate whether a claim fits an application's time limit. Check again when the application can read an authenticated finalized Ethereum block.

## Choose an explicit policy

Both calls require a separate `pin` with the source `network`, `blockRoot` and finalized `epoch`. The SDK checks the native record and all supplied state paths in the [proof bundle](README.md#what-the-proof-establishes). Use the same time base for all inputs. Times and durations use unsigned milliseconds, with timestamps measured from the Unix epoch. The SDK never reads the system clock.

- `maxAgeMs` includes the last millisecond. A limit of zero allows only the block timestamp.
- `sameUtcDay` must be `true` or `false`. When true, the block and the observation must fall on the same UTC day. Midnight starts a new day.
- Supply `tdhWallet` to verify that wallet's opening and applied TDH day. The bundle must include `leaf` and both daily proofs. With `sameUtcDay: true`, a previous day's cycle means this block never qualifies and `lastEligibleMs` is `null`. Without a wallet the check covers only the block's age and day.

The result concerns time alone. Check the required fact, wallet control, TDH rule and any other eligibility conditions separately. Block age does not date the last change to an individual fact.

## Estimate the remaining wait

`quoteFreshness(pin, bundle, policy, clock)` always returns `stage: "advisory"` and `ready: false`. Supply `observedAtMs` and `remainingBudgetMs`, the additional wait you expect from that instant. An optional `receiptAtMs` records when the application saw a receipt. It supplies no proof of success. Compare `observed`, `receipt` and `projected`. Each available reading reports age, freshness and remaining milliseconds. At the exact limit `fresh` is true with zero time left.

Try the [30-second replay](examples/handover.mjs) after the [build](README.md#run-the-example). Save this illustrative policy as `policy.json` under `sdk`.

```json
{"maxAgeMs":"1800000","sameUtcDay":true,"tdhWallet":"0x7a108fa28e2ed10e39fbee919b8a36d829026ebd"}
```

Save the following scenario as `clock.json`. It assumes inclusion and receipt observation exactly 60 seconds after the supporting block.

```json
{"observedAtMs":"1792549260000","receiptAtMs":"1792549260000","remainingBudgetMs":"1049743"}
```

Run from `sdk`.

```sh
node dist/cli.js freshness fixtures/handover/391.json 0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e 0x35f96f94510609bcd2903381ff3d04fe4f96b28ee8aa196b9f53e5523bb76c18 391 policy.json quote clock.json
node test/freshness.test.mjs
```

At this receipt the block is 17 minutes old. Its 30-minute limit leaves 13 minutes. The projected age reaches 34 minutes and 29.743 seconds. The extra interval comes from a separate [historical Sepolia observation](../docs/r19/native-status.md#timing-and-finality). There, 1,049.743 seconds elapsed from the execution block timestamp until the reader matched the finalized execution hash. The 8.352 seconds from submission to receipt measured a different interval. Neither predicts the next relay.

## Check the accepted state after finality

Call `finalizedFreshness(pin, bundle, policy, clock, trusted)`. The host must authenticate the **entire** `trusted` snapshot independently of the proof supplier. It must check Ethereum finality, the pinned bridge deployment and the accepted state at that exact execution block. An RPC label or receipt alone cannot establish these facts. The offline SDK does not verify Ethereum consensus or storage proofs.

| Input | Required fields |
| --- | --- |
| Application clock | `observedAtMs`, expected Ethereum `chainId`, `bridge` address and finalized `ethereumBlock` hash. Optional `receiptAtMs`. |
| Trusted snapshot | Matching `chainId`, `bridge`, `ethereumBlock`, block timestamp `ethereumTimeMs`, time the host completed verification `verifiedAtMs` and full decoded `state` from `latest()`. |

Supply the current observation time even when reusing an older snapshot. The check requires the native timestamp, Ethereum timestamp, verification and observation in that order. Equal times are valid. Ethereum timestamps must be whole seconds expressed in milliseconds. The local receipt observation can precede or follow verification. It must fall between the native timestamp and the observation.

The result reports `stage: "host-finalized"`. Compare `verified` with `observed`. Only `observed.fresh` controls `ready`. A different accepted block fails the check. A newer finalized head requires a new reading.

For the CLI, replace `quote clock.json` with `finalized observation.json snapshot.json SHA256`. Give the snapshot's independently trusted SHA-256 digest as a `0x` string. It covers the entire UTF-8 JSON text after removal of an optional leading byte order mark, including any trailing newline. A digest from the proof supplier cannot authenticate the file. The [tests](test/freshness.test.mjs) exercise both calls with offline fixtures and simulated clocks.

[Integration guide](../docs/integrators/README.md)
