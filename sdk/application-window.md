# Check freshness at inclusion and use

A checkpoint can remain valid long after it becomes too old for a particular action. Check the application's time limits at inclusion and again when using the result. The relay's payment policy has a separate clock.

## Try the two clocks

Build the SDK, then run this command from the SDK directory.

```sh
node dist/cli.js use-window examples/use-window.json
```

The [sample](examples/use-window.json) uses the [1,024-member TDH rehearsal](../research/r20_claim35/ATOMIC.md). Its read time adds an illustrative delay of 1,049.743 seconds to the destination block timestamp. The sample combines a local rehearsal with a delay seen in a separate test. It makes no prediction about the next block.

| Limit | At inclusion | At the later read |
| --- | ---: | ---: |
| Checkpoint age at most 7,200 seconds | 6,661 s | 7,710.743 s |
| Export age at most 98,100 seconds | 97,861 s | 98,910.743 s |
| Time left under the tighter limit | 239 s | −810.743 s |

At inclusion both checks pass. At the later read both fail. A permanent historical record of an earlier success can still exist. Check current eligibility separately.

## Use authenticated inputs

```ts
import { applicationWindow } from "@6529/bridge-state";

const result = applicationWindow({
  nativeTimeMs: checkpoint.nativeTimeMs,
  maxBlockAgeMs: 7_200_000n,
  exportCycle: verifiedCycle,
  maxExportAgeMs: 98_100_000n,
}, {
  inclusionSeconds: publicationBlock.timestamp,
  readAtMs: BigInt(Date.now()),
});

if (!result.read.withinWindow) {
  console.log(result.read.failures);
}
```

The caller supplies a verified checkpoint, the authenticated TDH cycle, the independently confirmed publication block timestamp in seconds and a trusted read clock in milliseconds. The cycle is a UTC day number. Keep both age limits in milliseconds. Both permit equality. For a time-limited action, set `validFromMs` to the later of issuance and the start of validity. The end `validUntilMs` is exclusive.

The output uses milliseconds. A negative margin is the elapsed time since the last acceptable millisecond. A positive margin can also precede the start of a window. Use `withinWindow` for the time decision. `hasWindow` is false when the constraints never overlap. For an unrestricted historical query, omit the age limits, cycle and action dates. Then `lastMs` and `marginMs` are null.

The command labels its result `time-only`. It reads no network and cannot establish finality, prove a claim or authorize an action. After waiting for destination finality, authenticate the canonical block and any required state again. Recheck the policy with the actual use time. A forecast alone cannot settle a payment or grant access.

[SDK guide](README.md) · [Integration guide](../docs/integrators/README.md)
