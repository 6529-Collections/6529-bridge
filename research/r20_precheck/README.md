# Checking a proposed action before publishing it

In this local action-c trial a wrong payload cost 6,470,251 gas when the valid publication had to roll back. The optional [CheckedPairRecord](CheckedPairRecord.sol) failed the same request at 1,154,970 gas. A successful transaction cost 12,586 gas more. The 36.2 KiB input was identical.

The early check asks the fixed receiver for the proposal's event ID. It uses [StateProof](../../src/r19/StateProof.sol) to open the `1608 || eventId` key against the proposed block root, checks the 280-byte record's tag, proposal and payload hash, and compares the proposed time and record window with the local block clock. The caller still supplies that root. Passing these checks grants no authority.

[PairDelivery](../r20_reuse/PairDelivery.sol) still has to publish the requested checkpoint. The helper compares every returned field with the submitted observation. The unchanged [receiver](../r20/RecordReceiver.sol) then checks the archived observation, opens the proof again and applies its complete policy, including the once-only record. A failure rolls back the transaction. A caller can always use the original verifier and receiver directly.

## Local Prague measurements

Each row reports receipt gas for one transaction including calldata. The helper variants use the same `publish` ABI and request in each pair. Deployment measurements cover only the respective helper, separate from the other setup costs.

| Operation | PairRecord | CheckedPairRecord | Calldata bytes |
| --- | ---: | ---: | ---: |
| Create helper | 466,759 | 1,074,590 | 2,854 / 5,675 |
| Publish and consume | 6,495,613 | 6,508,199 | 37,092 |
| Publish after another caller installed weights | 6,195,517 | 6,208,103 | 37,092 |
| Wrong payload | 6,470,251 | 1,154,970 | 37,092 |
| Wrong proposal | 6,458,911 | 1,154,970 | 37,092 |
| Proof from a later block | 6,458,010 | 1,156,280 | 37,124 |
| Truncated proof | 6,461,677 | 1,154,940 | 37,092 |
| Too early | 6,470,925 | 1,154,970 | 37,092 |
| Expired with no prior effect | 6,470,981 | 1,154,970 | 37,092 |
| Stale update | 1,154,970 | 1,154,970 | 37,092 |
| Wrong weights | 1,154,940 | 1,154,940 | 37,092 |
| Wrong support endpoint | 6,455,940 | 6,468,526 | 37,092 |

The helper's deployed code grows from 1,796 to 4,610 bytes. Its creation code grows from 2,790 to 5,611 bytes before the 64-byte constructor arguments. The wrong-payload call contains 25,435 nonzero bytes. The new receipt matches the Prague calldata floor of `21000 + 10 * (37092 + 3 * 25435)`. One such rejected submission saves 5,315,281 gas, enough to cover the incremental cost of 422 successful checks, or 374 after including the 607,831-gas deployment difference. This arithmetic assumes one helper deployed from scratch. The trial does not estimate how often callers submit malformed requests.

The check helps when the candidate action, opening or time is wrong. A valid opening paired with the wrong support endpoint still reaches the receiver after publication and costs more. Stale requests and wrong weights already hit the calldata floor. The timing of a revert can change which error is seen if several fields are wrong.

## Reproduction

Use the checkout configuration and offline dependencies. Use a fresh output directory and set `ACTION_C` to the sealed archive, `ARCHIVE` to the V24 archive artifacts, `RECEIVER` to the receiver artifacts and `BASE` to the original `ac-one01.json`. These are all local inputs. The [runner](replay.py) pins the reference SHA-256 `235442fa1b4384092a29c043faa4a396b8fc089611c8d1de69d3545188f688b0`. It uses the [signed source reader](../r20_reuse/outbound.py), which checks the source seal `5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0`.

```sh
forge build --offline -j 2 research/r20_precheck/CheckedPairRecord.sol --out "$WORK/out" --cache-path "$WORK/cache"
python -B -m research.r20_precheck.replay "$ACTION_C" --archive "$ARCHIVE" --artifacts "$RECEIVER" --helpers "$WORK/out" --reference "$BASE" --output "$WORK/run.json"
```

The runner uses the original [one-call rehearsal](../r20_reuse/one_call.py) on six fresh loopback chains with chain ID 31337. Within each mode the helper occupies the same address on both chains. The runner checks all other runtime hashes, receiver and archive addresses, request hashes, outcomes, successful events and archived observations against the reference. The preview and winning transaction use different callers.

Another caller can install the table first. Once someone has published the checkpoint, the helper rejects a stale publication and the receiver can consume directly for 91,345 gas. After consumption both native openings report the record and both repeated calls revert. Every rejected publication or consumption leaves the deployed contracts' storage hashes unchanged and emits no logs.

A seventh fresh chain compares both helpers on the same pending state with a different proposal, truncated proof and expired request. These controls preserve an empty table, no new observation and no effect. No live network, external signer or production authorization is involved.

[Applications](../rule20.md#applications) · [Research index](../README.md)
