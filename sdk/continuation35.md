# Plan a relay call for the 256 and 1,024 member trials

## Choose the expected version before opening an offer

Use `planContinuation(version, pin, input)` for V35 through V39. The operator chooses the approved verifier version. Never take that choice from the incoming evidence. The same controller code appears on all five deployments. The ordered set of dependencies and its digest change. Recompute that digest at the pinned addresses before trusting a job, even when the public controller address and code match.

```ts
import { planContinuation, type ContinuationPin } from "@6529/bridge-state"

const expected = 39 as const
const pin: ContinuationPin<typeof expected> = localPolicy
const job = planContinuation(expected, pin, input)
const first = await readCurrent(job.query)
const result = await job.plan(first, readCurrent, ancestry)
```

The caller supplies `localPolicy`, the initial proof or public preparation evidence, the authenticated reader and any required ancestry. After a competitor publishes the verified frontier, the planner can switch to an ordinary advance. The deployment check applies again at both reads. Never combine preparation logs or progress tags from different versions. See [the measured handoffs](../research/r20_tail35/README.md#five-verifier-versions).

## Original V35 interface

Use `continuation35` to start or resume the last proof in the 256-seat and 1,024-seat Rule 20 trials. Any caller can take the next step. A replacement needs the public preparation calls and events, plus fresh reads of the destination. The former relay does not have to stay online.

This [TypeScript module](src/continuation35.ts) targets local chain 31337. It never signs, broadcasts, connects to a node or promises finality. The controller checks the native proof. The [V34 helper](continuation34.md) continues to use its own pins and API.

## Choose the deployment and schedule

The host must authenticate the deployment, call history and destination blocks independently. V34 and V35 have the same controller runtime hash. Check the version and all 13 dependencies at their approved addresses. For `modules`, hash the concatenated runtime hashes with Keccak in constructor order. Both V35 seat counts share that digest. They have different bootstrap pins, roots and weight arrays.

Supply a `Continuation35Pin` with the following fields.

| Fields | Expected input |
| --- | --- |
| `chainId`, `verifierVersion`, `seats` | 31337, 35 and either 256 or 1024 |
| `controller`, `modules`, `bootstrap` | Controller address and runtime hash, dependency digest and independently approved bootstrap |
| `network`, `scheduleRoot` | Source network and Rule 20 schedule prefix |
| `previousHeight`, `previousRoot` | Earlier application publication at genesis, 264 or 5736 |
| `frontierRoot`, `selectedRoot` | Verified native root at 6024 and independently selected target at 6064 |
| `operator` | Address of the next caller |
| `stops` | One schedule from the table below |

Each stop counts from the beginning of the proof. The last value 8 tells the planner to finish at the actual end. These histories reached native support after seven frames, through slot 6086. The final call therefore ends at 7. A schedule cannot skip a previous preparation.

| Stops | Frames processed by each call on these histories |
| --- | --- |
| `[8]` | 7 |
| `[4,8]` | 4, 3 |
| `[1,3,5,8]` | 1, 2, 2, 2 |
| `[2,4,6,8]` | 2, 2, 2, 1 |
| `[1,2,3,4,5,6,8]` | 1, 1, 1, 1, 1, 1, 1 |

## Start or resume

For a new proof supply `{fullLink, rows}`. Encode `fullLink` as the full one-element `Link[]` with the original ancestry, proofs and signed frames. Use the ordered daily weights in `rows`, nine bytes per seat.

For resumption supply a single `Continuation35Preparation` or an ordered array of every successful preparation for this proof. Each contains the controller `to`, zero `value`, complete `data` and one `event` with `address`, ordered `topics` and `data`. Authenticate each call and its own receipt. The helper rebuilds every intermediate call and checks its event. The scope commits to the entire original link. Each progress tag binds the absolute stop, memo, both points, terminal opening and the ordered remaining frames. See the [native projection](../research/r20_frames/wire.py).

After [building the SDK](README.md), use your own authenticated reader. This example plans a single call.

```ts
import { continuation35 } from "@6529/bridge-state"

const job = continuation35(pin, input)
const first = await readCurrent(job.query)
const decision = await job.plan(first, readCurrent, optionalPath)
```

## Check both reads

Each `Continuation35Read` must describe one authenticated destination block. Include the block hash as `ethereumBlock`, `blockNumber`, both deployment code pins, chain ID, verifier version, source network and bootstrap. Verify every read against that block.

| Read field | Controller getter or query |
| --- | --- |
| `publishedRoot` | `latest().blockRoot` |
| `frontierRoot` | `frontier().blockRoot` |
| `supportedSlot` | `supportedSlot()` |
| `authorized`, `weightsHash` | `authorized(20767)`, `weightsHash(20767)` |
| `scope`, `stop` | `job.query.scope`, `job.query.stop` |
| `progress` | `progress(scope, stop)`, zero at the start |
| `nextProgress` | `progress(scope, job.query.nextStop)` when the next call is another preparation |

The query includes encoded getter calls in `progressData` and, when needed, `nextProgressData`. The callback must repeat the checks before handoff. If the second block is newer, authenticate its descent from the first. The SDK checks block number and hash consistency. It cannot authenticate these reads, choose a freshness policy or prevent another transaction landing after the second read.

* An intermediate step returns a `prepare` candidate only when the next progress word is zero in both reads.
* The final step returns an `advance` candidate if the published root equals the verified frontier at 6024 with support through 6046. Otherwise it requires the successor path from the pinned earlier publication to 6064. Missing bytes return `need-ancestry`. A valid path gives a `catchUp` candidate.
* A completed publication, missing prior progress or an occupied next stop returns `suppressed`. Only `candidate` includes calldata. Unknown roots, conflicting snapshots, wrong progress tags and invalid required paths throw.

## Reproduce the checks

Run from the repository root. The [portable tests](test/continuation35.test.mjs) use synthetic frames for all five schedules. The [archived comparisons](test/continuation35-archive.mjs) also require retained local trials. Supply each archive directory, its seat count, an independently captured observation file, that file's lowercase SHA-256 and the corresponding build manifest.

```sh
node sdk/test/continuation35.test.mjs
node sdk/test/continuation35-archive.mjs ARCHIVE256 256 CAPTURE256 SHA256 BUILD256
node sdk/test/continuation35-archive.mjs ARCHIVE1024 1024 CAPTURE1024 SHA1024 BUILD1024
```

The [offline test driver](test/continuation35-host.mjs) reads a single JSON object from standard input with `pin`, `preparation` (the input above), `initial`, `recheck` and optional `path`. It replays supplied reads. A file by itself cannot establish that a read is current.

## What the replay demonstrated

Another relay published slot 6024 between the first caller's preparation and the last caller's handoff. Independent local reads showed that the verified frontier stayed at 6024 and the current progress tag survived. The SDK reproduced the accepted `advance` from the preparation and those reads, then suppressed a repeat once both roots reached 6064.

| Seats | Local blocks for prepare, publication and advance | Advance input | Advance gas |
| ---: | --- | ---: | ---: |
| 256 | 118, 121, 137 | 15,780 bytes | 3,718,929 |
| 1,024 | 142, 145, 161 | 26,340 bytes | 7,147,667 |

Across the 17 recorded routes, the comparison checked 39 calls on the last link and 22 preparation logs. For the archive-only checks it reconstructed memo bytes from the following call and checked the log hash against the preceding receipt. Those reconstructions test byte compatibility. Only the separately captured reads exercise independent handoff. These measurements cover one local simulator and exclude prior roster installation, handovers and destination finality.

[Integration guide](../docs/integrators/README.md)
