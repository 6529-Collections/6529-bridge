# Finish a prepared proof with three remaining frames

In the 256-seat V34 trial, one relay checked four of seven signed frames. A different relay finished the proof with a 15,780-byte call. It recovered the work from the public preparation and its log, with no message from the first relay. The [offline helper](src/continuation34.ts) covers this Rule 20 case on local chain 31337.

## Authenticate the inputs

The host must authenticate the successful `prepare(bytes)` call and `Prepared` log, the deployment and both destination reads. Never take a relay's file as proof of the current state.

* Supply `Continuation34Pin` with `chainId`, `verifierVersion` 34, `controller` address and runtime hash, `bootstrap`, `network` and `scheduleRoot`. Authenticate all 13 dependency contracts. Set `modules` to the Keccak hash of their concatenated runtime hashes in deployment order.
* Pin `previousRoot`, `frontierRoot` and `selectedRoot` independently for native slots 264, 6024 and 6064. Choose the replacement caller in `operator`. Any caller can finish this proof.
* Supply the public `to`, zero `value`, complete preparation calldata in `data` and one `event` with its `address`, ordered `topics` and `data`.

After [building the SDK](README.md), import the separate module directly from the local SDK directory. The example assumes that the host supplies an authenticated `readCurrent` function.

```ts
import { continuation34 } from "./dist/continuation34.js"

const job = continuation34(pin, preparation)
const initial = await readCurrent(job.query)
const decision = await job.plan(initial, readCurrent, optionalPath)
```

For each `Continuation34Read`, authenticate the deployment at one block. Include its hash and number, chain ID, verifier version, controller address and code hash, network and bootstrap. Read the following fields at that same block.

| SDK field | Controller view |
| --- | --- |
| `publishedRoot` | `latest().blockRoot` |
| `frontierRoot` | `frontier().blockRoot` |
| `supportedSlot` | `supportedSlot()` |
| `authorized` | `authorized(20767)` |
| `weightsHash` | `weightsHash(20767)` |
| `progress` | `progress(job.query.scope, 4)` |

Include the query's scope and stop in each read. The query includes the encoded progress call. Repeat every check immediately before handoff. If the destination block changes, establish that it descends from the first block. The SDK checks hash and number consistency. Only the host can verify the chain, freshness and destination finality.

## Decide which call is usable

At block 118 the controller had verified native slot 6024 with support through 6046. Applications still saw only slot 264. At block 121 another relay published slot 6024. V34 binds progress to verified work, so this publication left the preparation usable.

| Published slot | Verified slot | Decision |
| --- | --- | --- |
| 264 | 6024 | Return `need-ancestry` unless the caller supplies the path from 264 to 6064. Check the path before returning a `catchUp` candidate. |
| 6024 | 6024 | Drop any obsolete extra path. Return an `advance` candidate. |
| 6064 | 6064 | With support through 6086, return `suppressed` even if the old progress tag remains. |

A zero progress word suppresses the candidate. Conflicting reads, unknown roots, changed authority or an invalid required path throw. Only a `candidate` includes calldata. It carries zero value and identifies the host's chosen caller. The SDK never signs, sends, repeats preparation or claims that a candidate has succeeded.

## Check the two commitments

The helper first checks the native path from 6024 to 6064 and reconstructs `job.linkHash` from the original ABI-encoded link array. The scope binds that digest to the controller, bootstrap, version, verified frontier, supported slot, roster day, authorized roster and weights.

The [V34 controller](../research/r20_frames/compact.py) also binds the remaining work. The helper hashes each of the last three frames in order, including its signed bytes, post-state and vote evidence. It derives `job.tail` from both original points, the terminal opening at index 8 and the ordered frame hashes. It checks `job.tag` against the event and both progress reads. The tag commits to the scope, stop, memo hash and tail. The [continuation](../research/r20_frames/wire.py) carries both points, the original digest, empty roster lists, that single opening and frames 4 through 6. The controller verifies the native evidence.

## Reproduce locally

Run the portable test from the repository root. The second command also requires the retained trial directory with `w1/build.json`, `race34/summary.json`, `race34/race/run.json` and numbered calldata files. Pass a separately authenticated observation file and its SHA-256 as 64 lowercase hex digits.

```sh
node sdk/test/continuation34.test.mjs
node sdk/test/continuation34-race.mjs ARCHIVE OBSERVATIONS.json SHA256
```

The [comparison](test/continuation34-race.mjs) reads the public preparation and snapshots at blocks 118, 121 and 137. It derives the call before opening the recorded continuation. The [test driver](test/continuation34-host.mjs) accepts one JSON object on standard input with `pin`, `preparation`, `initial`, `recheck` and an optional `path`. The host supplies those reads. The driver only replays them.

On the local Prague run, the accepted call at block 137 used 3,913,049 gas. The rejected full-link call at block 136 carried 38,820 bytes, a difference of 23,040 bytes. The comparison reproduces all 12 rejected continuations at blocks 125 through 136. These are observations from one simulated chain.

[Integration guide](../docs/integrators/README.md)
