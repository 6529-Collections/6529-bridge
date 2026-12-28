# Resume a V32 proof after another relay publishes

A second relay can finish the last four frames from the public `prepare(bytes)` call and its `Prepared` log. First check what the controller has verified and what applications can see. Those two roots can differ.

The [SDK helper](src/continuation32.ts) covers the 256-seat Rule 20 trial on local chain 31337. It returns at most one zero-value candidate. It never sends a transaction, signs or repeats preparation. There is no RPC client or new CLI command.

## Choose trusted inputs

The host authenticates the successful call, its log and the deployment independently of the relay. Supply `Continuation32Pin` with the controller address and runtime hash, chain ID, verifier version 32, bootstrap, source network, schedule root and expected roots at slots 264, 6024 and 6064. These are `previousRoot`, `frontierRoot` and `selectedRoot`, respectively. Choose the next caller in `operator`. Any caller can finish the work.

Check the code at all 13 dependency addresses against the approved build. Pass `modules` as the Keccak hash of their concatenated runtime hashes in deployment order. A matching digest in a file cannot authenticate deployed code. The host must also decide whether a destination block is canonical, fresh enough and finalized for its use.

The public input contains `to`, `value`, `data` and one `event` with `address`, ordered `topics` and `data`. The helper checks both ABI layers, the selected state and block roots, the 6024 to 6064 history path, the position of the saved work and the event. The V32 progress key binds the verified frontier, supported slot, controller, bootstrap, version, day, authorized roster, weight bytes and link. A change to the publication alone leaves that key intact.

## Recheck before handoff

After [building the SDK](README.md), use your own authenticated reader for both reads. In this example `readCurrent` returns a `Continuation32Read`.

```ts
import { continuation32 } from "@6529/bridge-state"

const job = continuation32(pin, preparation)
const initial = await readCurrent(job.query)
const decision = await job.plan(initial, readCurrent, optionalPath)
```

Read all fields of each snapshot at one authenticated block. Include its hash and number, chain ID, controller address and runtime hash, version, `network()`, `bootstrap()`, `latest().blockRoot` as `publishedRoot`, `frontier().blockRoot` as `frontierRoot` and `supportedSlot()`. Read `authorized(20767)`, `weightsHash(20767)` and `progress(job.query.scope, 4)`. The query supplies the encoded progress call, scope, stop and day. Include the scope and stop in the read.

The callback must independently repeat the reads before handoff. If the second block differs, verify it descends from the first. The SDK checks height and hash consistency. Only the host can establish ancestry between destination blocks. Run the checks again if the destination changes before submission.

| Published slot | Verified slot | Supported through | Decision with matching progress |
| --- | --- | --- | --- |
| 264 | 6024 | 6047 | Return `need-ancestry` until the caller supplies the 264 to 6064 successor path. Check it against the selected transaction history before returning `catchUp`. |
| 6024 | 6024 | 6047 | Return `advance` with the same evidence bytes. Discard the obsolete extra path. |
| 6064 | 6064 | 6087 | Return `suppressed` even though the preparation tag still exists. |

A zero progress word with otherwise consistent reads suppresses sending. Conflicting reads, an unknown publication, changed authority, a different tag or an invalid required path throw. Only `candidate` includes calldata. Its `from` is the host's chosen caller. It conveys no guarantee of inclusion, success or finality. The controller verifies native evidence.

## Reproduce the comparison

Run these commands from the repository root. The first test uses synthetic paths and unsigned frame markers. The second uses separately retained [local runs](../research/r20_progress_meter/README.md) and a pinned [observation file](../research/r20_catchup/observe.py). Give it a directory containing `c32/build.json`, `race31/race` and `race32/race`. Each race directory contains `run.json` and its numbered calldata files. Supply the independently retained observation SHA-256 as 64 lowercase hex digits.

```sh
node sdk/test/continuation32.test.mjs
node sdk/test/continuation32-race.mjs ARCHIVE OBSERVATIONS.json SHA256
```

On the original local Prague runs, block 118 prepared four frames. Block 121 published slot 6024 while the verified frontier stayed at 6024. V31 needed a second preparation of 38,308 bytes at 6,157,006 gas. V32 reused the first preparation. The SDK reconstructed the 41,316-byte `advance` accepted at block 128 for 5,404,827 gas. The obsolete 41,988-byte `catchUp` deliberately submitted at block 123 failed. These receipts measure one local race. Other gas schedules and network fees can differ.

[Integration guide](../docs/integrators/README.md)
