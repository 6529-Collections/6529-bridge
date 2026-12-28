# 6529chain state SDK

Ethereum applications can share one accepted 6529chain block. The SDK prepares a proof for the record an application needs, checks the publication it belongs to and helps the caller apply a freshness limit. Relayers can update the shared block independently of the applications that read it.

The unpublished TypeScript package and CLI use synthetic histories and local contracts. Supply your own connection for RPC examples. The package provides no signing service.

| Task | Guide |
| --- | --- |
| Verify a record locally | [Run the example](#run-the-example) or [read state from TypeScript](#read-state-from-typescript) |
| Choose a recent checkpoint | [Age at receipt and finality](freshness.md) and [age when the application acts](application-window.md) |
| Supply evidence | [Generate and serve proofs](#generate-and-serve-proofs) and [read Validator history](validator-history.md) |
| Check an authorization | [SetRecord](set-record-v27.md) and [destination snapshots](set-record-snapshots.md) |
| Read historical TDH | [Wallet export](wallet-export.md) |
| Submit an update | [Relay operations](#relay-operations) and [call planning for 256 or 1,024 members](continuation35.md) |
| Resume interrupted work | [V29](relay-v29.md), [V32 after a competing publication](continuation32.md) or [V34 with three frames left](continuation34.md) |
| Run the SDK checks | [Test guide](TESTING.md) |

Match the verifier version to the example. Each version specifies which evidence a caller can reuse.

In a separate [historical trial on Sepolia](../docs/r19/native-status.md), one transaction advanced a verifier from height 1,743 to 1,855 and recorded a synthetic wallet's standing. The public verifier accepted one predetermined endpoint. The observation says nothing about current standing and grants no access. The examples below run locally and require no connection to Sepolia.

## Run the example

Use Node 22.12 or later and npm. Run the first block from the bridge repository root in a shell that redirects output as UTF-8.

```sh
cd sdk
npm ci --ignore-scripts --no-audit --no-fund
npm run build
npm test
node examples/proofnic.mjs > dist/proof.json
node dist/cli.js verify dist/proof.json 0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b 0x43a24b25662f90fc07125a0a3a0643610de3f0c4918561766504401e10076092 237
```

The [fixture](../fixtures/r19/state/proofnic.pin.json) pins block 1,895 at slot 1,896, epoch 237, under rule 7. The command checks twelve paths across the application and registration trees. Try a specific claim from the same directory.

```sh
node dist/cli.js fact dist/proof.json 0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b 0x43a24b25662f90fc07125a0a3a0643610de3f0c4918561766504401e10076092 237 nic 0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204
node dist/cli.js --help
```

The NIC score is 36 with one rater. The CLI also prints calldata for [StateFacts](../test/r19/state/StateFacts.sol). The fixture wallet `0xb910b5df37cee0756d1bda90c3d4bc5b04f1103a` has wallet TDH and consolidated TDH of 24,540 in cycle 20,752. The aggregate REP and art REP records are both absent.

The CLI reads files up to 9 MiB. Use hex strings with a `0x` prefix for bytes. Use unsigned decimal strings for large numbers in JSON. TypeScript uses `bigint` for native times, heights, scores, balances and wei. `decimalJSON` preserves them in text.

## Check a local SetRecord authorization

The [Rule 20 example](examples/set-record.mjs) uses a fixed synthetic archive. It sends nothing, requires no RPC and establishes no activation or settlement. Run these commands from `sdk` after the build.

```sh
node examples/set-record.mjs evidence 0 > dist/record-proof.json
node examples/set-record.mjs pins 0 > dist/record-pins.json
node dist/cli.js set-record dist/record-proof.json dist/record-pins.json 0x388286353d121b2d395c7c665530372a6a308ddd2ea59e56b6a4e31b226b32e3 0x9a4ee0b3b3014bdb2de14884f35cb515bb214a08f441266cd5df7ca3da9785e8 1792546500
```

Supply the proposal ID, the expected 32-byte payload and the destination time in seconds. The command checks one native authorization against one archived block. The start time is inclusive and the end time is exclusive. Both are stored in milliseconds. The SDK adds no checkpoint age limit.

* The proof file contains only `observation` and `stateProof`. The first field holds the 480-byte ABI encoding of the [archive observation](../research/r20/FinalizedArchive.sol). The second holds the native proof for the exact `0x1608` key.
* The pin file contains `network`, `blockRoot`, `scheduleRoot`, `verifierVersion` and `commitment`. Obtain them independently of the proof supplier. The commitment is the trusted archive's `observation(blockRoot)` result. The host verifies the deployment, runtime, bootstrap and Ethereum block before supplying these pins.
* The [TypeScript functions](src/set-record.ts) derive the key with `setRecordKey`, encode the 280-byte value with `encodeSetRecord` and check the proof with `verifySetRecord`. The only destination is the local [receiver](../research/r20/RecordReceiver.sol) at `0x700b6a60ce7eaaea56f065753d8dcb9653dbad35` on chain 31337 with zero wei.

The result says `usage: "unknown"`. The host can use `inspectData` and `decodeSetRecordInspection(eventId, result)` to check prior use. The receiver checks again when it executes `consumeData`. In the [three examples](../research/r20/examples.json), the first and third proofs identify the same event at different roots. Both prove authorization. The receiver refuses a second delivery.

### Choose a verifier for Rule 20

The `set-record` command and `verifySetRecord` accept only verifier 20. For the local [pair verifier](../research/r20_reuse), call `verifySetRecordV24(context, pin, evidence, proposalId, payload, destinationSeconds)`. Both verifiers read native Rule 20. Neither function chooses a verifier based on the proof. Both return the same fields.

* Set `context` from the independently chosen `chainId` (31337), `network`, `scheduleRoot`, `verifierVersion` (24), `bootstrap`, `archive`, `receiver` and `ethereumBlock` hash. Each contract pin contains its `address` and `runtimeHash`, the Keccak hash of its deployed code including immutables.
* Supply the five ordinary pin fields plus `archive`, `receiver`, `bootstrap` and `ethereumBlock` in `pin`. Authenticate the deployment, receiver configuration and archive observation at that block independently of the proof provider. Use its timestamp in seconds for the snapshot check.
* Supply only `observation` and `stateProof` in `evidence`. The offline SDK checks that the two sets of pins agree and verifies the specific record. It cannot authenticate an Ethereum block or an RPC response. Rechecking a past authorization does not reserve delivery or establish current usability.

The optional [Validator component comparison](../research/r20_tx/README.md#compare-the-sealed-validator-component) checks a separate set of signed transactions and three state paths. It uses `openValue` to compare bytes under fixed test roots. The component has no signed blocks or archive observation and cannot authorize a delivery.

### Recheck the signed local trial

The [offline comparison](test/set-record-action-c.mjs) needs the sealed synthetic history and both original simulator reports outside the checkout. It runs separately from the ordinary SDK tests. Use the bridge Python dependencies and a built SDK. Set `SEALED` to the source directory and `PAIR` and `FULL` to the two reports. Set `WIRE` to a new file in a scratch directory only you can read. Run from the repository root.

```sh
python -B -m sdk.test.set_record_inputs "$SEALED" "$WIRE"
node sdk/test/set-record-action-c.mjs "$SEALED" "$WIRE" "$PAIR" "$FULL"
```

The [exporter](test/set_record_inputs.py) reuses the bridge's native history and body proof builders. The test checks the pinned files, four transaction IDs and signed encodings, six trial approvals in the approval transaction, and the exact authorization under both accepted roots. It checks the inputs and responses for 64 transaction queries. An inclusion-only response has no execution result. A paired response includes the charged, rejected repeat.

| Local session | Verifier | Source slot used for delivery | Transaction queries |
| --- | ---: | ---: | ---: |
| Direct | 24 | 5,776 | 24 |
| Advance and consume together | 24 | 5,776 | 24 |
| Full replay | 20 | 5,800 | 16 |

Each session has a fresh receiver. The two source slots prove the same event and the same 280-byte record. Both verifiers agree on the native blocks. Their observations carry different verifier versions and support slots. The test checks the reported refusals for duplicate delivery, invalid transaction reads and expiry. It matches the bundled call against the recorded attempts and compares the `Recorded` event with the accepted payload. It sends nothing and makes no claim about Ethereum finality.

See [destination snapshots and one-call publication](set-record-snapshots.md) to check stored values under a separate Ethereum state root or encode the optional local `PairRecord.publish` request.

The separate [V27 reader](set-record-v27.md) checks the split controller's storage and uses `set-record-v27` for a host-authenticated snapshot. Neither earlier reader accepts a V27 observation.

## Verify a qualifying Art rating

The separate [prooflive devnet](../fixtures/r19/state/prooflive.pin.json) has a different network ID, bootstrap and wallet. Its local history reached height 1,871 and finalized height 1,855 at epoch 232. These commands read the profile and prepare a call that advances the bridge and checks Art REP in one transaction. Run them from `sdk`.

```sh
node examples/prooflive.mjs > dist/positive.json
node examples/compact.mjs prooflive > dist/positive-update.json
node dist/cli.js profile dist/positive.json 0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0 232 0x940a0704c52a8f434ac3bf7fa23e2135d8747c59 Art 0xf3744651484906864a7fac966ae12a306c44e4ab6dd28b3342817e4cb1b92d7a
node dist/cli.js app dist/positive.json 0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0 232 enter 0x940a0704c52a8f434ac3bf7fa23e2135d8747c59 Art dist/positive-update.json
```

The wallet uses an active principal with NIC 36 and wallet TDH 24,540. Three independent records happen to contain 17.

| Record | Question it answers |
| --- | --- |
| Aggregate REP | What is the principal's combined reputation score? |
| Art REP total | Does the principal meet the Art threshold? |
| [Personal Art rating](../fixtures/r19/state/prooflive-art-rating.pin.json) | What did this rater give the principal? The record was updated at height 1,804. |

Only the Art total qualifies the principal for this gate. Omit the rater ID from `profile` to read the totals without a personal rating. Omit the update file from `app` to reuse an accepted block. The CLI emits calldata without sending it. The application checks the calling wallet. The atomic admission payload is 42,340 bytes. The ordinary admission payload is 3,076 bytes.

## What the proof establishes

1. Obtain the Ethereum chain ID, addresses, deployed runtime hashes, 6529chain network ID, bootstrap commitment and verifier version independently of the proof provider. The bootstrap must identify the intended starting point, network and rules. Each verifier defines its own commitment. Runtime hashes include constructor immutables.
2. Read [IStateBridge.latest](../test/r19/state/IStateBridge.sol) at an Ethereum block appropriate for the application. The pinned verifier checks native finality and roster changes. The SDK requires a trusted Ethereum provider. It does not run an Ethereum light client.
3. Request the exact key at that block root. The SDK reconstructs the native block and state commitments, then checks membership or absence. An untrusted data source can withhold evidence. It cannot supply an alternate root through the request API.
4. Apply the application's own age limit and eligibility policy. Use `nativeTimeMs` for the block time in milliseconds. Ethereum inclusion and Ethereum finality have separate times.

The CLI's `verify` and `fact` commands rely on the supplied network, block root and finalized epoch. The test pins above reproduce a fixture. In other settings obtain these values from the accepted checkpoint. Copying them from `inspect` only tests internal consistency. The block root excludes the proposal signature and the record's finalized epoch. A local export cannot establish native finality by itself.

The compact examples use conventional signatures. The separate SHS trial below changes the native signature scheme after an old-set registration. A native change requires a compatible verifier, a reviewed bootstrap and version, and updated readers for any new record encoding. The relay transports opaque evidence. It adds no committee, signatures or threshold. These examples establish no end-to-end post-quantum guarantee.

## Read state from TypeScript

[examples/client.ts](examples/client.ts) compiles with the SDK and runs against the test provider. It imports `@6529/bridge-state` from this checkout. Supply your own EIP-1193 provider and trusted deployment pins.

```ts
import { Bridge, facts, keys, retrieve } from "@6529/bridge-state"
import type { Deployment, Hex, ProofSource, Provider } from "@6529/bridge-state"

async function readNic(provider: Provider, pins: Deployment, source: ProofSource, principal: Hex) {
  const snapshot = await new Bridge(provider, pins).snapshot()
  const nic = { matter: "nic" } as const
  const key = keys.rating(principal, nic)
  const claims = await retrieve(snapshot.state, [key], source)
  return snapshot.read(facts.rating(claims, principal, nic))
}
```

`Deployment` requires `chainId`, `network`, `bootstrap`, `verifierVersion` and `bridge`. Each contract pin contains `address` and `runtimeHash`, the Keccak digest of its runtime bytecode. Pin the readers you use under `facts`, `packed`, `earlier`, `history`, and `transaction`. The packed reader also requires the facts pin.

`snapshot()` defaults to the Ethereum `finalized` tag. It uses EIP-1898 block hashes with `requireCanonical` for all code and contract reads. A provider that lacks the requested tag or hash support fails the read. Use `snapshot("latest")` for simulations when a tentative view is acceptable. Recheck freshness after Ethereum finality.

| Need | SDK call | Meaning |
| --- | --- | --- |
| General state | `facts.value`, `facts.values` | Returns native record bytes or `null` for proven absence. A missing or invalid path throws. |
| Smaller batch | `packedValues` | Reuses the common header and tree tops. The contract reconstructs every path and checks it. |
| Identity | `facts.identity` | Checks both wallet binding and active person. An unbound wallet returns `null`. An inactive person fails. |
| NIC or REP | `facts.rating` | Returns the signed principal total and count of raters. A stored zero remains a value. Use `categoryId("Art")` or `AGGREGATE_REP` for REP. |
| TDH | `facts.walletTdh` | Checks the applied day, daily export and wallet opening. Returns wallet and consolidation totals. |
| Other typed reads | `facts.mainStage`, `facts.outcome`, `facts.balance`, `facts.unit` | The reader enforces its supported native rules. A unit can be held, pending or burned. |
| Earlier state | `earlierValue` | Requires an observer's native Finality record and a separate path at the earlier block. A prior observer also requires a history witness. |
| Transaction | `history.transaction` | Checks inclusion under the accepted history. A result requires a paired proof. A recorded result alone cannot establish settlement. |

`boundPrincipal` checks a binding only. Use `activePrincipal` for the local equivalent of the active-person check. `ratingTotal`, `personalRating`, `categoryRecord`, `walletStanding` and `bundle.get(key)` read verified data locally. Their authority still comes from the supplied checkpoint. Separate tests read NIC values 31, 27 and 36 at native heights 1,863, 1,879 and 1,895.

## Generate and serve proofs

The [Validator history adapter](validator-history.md) reads an offline `history-proof-v1` reply for an earlier block or an included transaction. Both calls use the plain finalized record and an independently accepted checkpoint. Neither needs an application state proof.

The [proof API](src/proof.ts) takes a `ProofSource` callback. No hosted service is required. `proofRequest` constructs a version 1 request. A source returns an object with the [Validator export](../tools/r19/local_record.py) fields. The versioned form has this shape.

```ts
type Request = { version: 1, network: Hex, blockRoot: Hex, keys: Hex[] }
type Response = {
  version: 1,
  record: Hex,
  proofs: { key: Hex, stateProof: Hex, member: boolean }[]
}
```

- `record` contains the native finalized record in canonical encoding. `stateProof` contains a [StateProof v1](../src/r19/StateProof.sol) for the exact key. Raw Validator responses omit `version`. The SDK verifies the membership flag against the path.
- `retrieve` accepts 1 to 64 distinct keys. It asks for up to four at a time in order. All pages must carry byte-identical records. A changed head requires a new request or an archive that retained the requested root.
- An archive operator can use `verifyBundle(checkpoint, exportObject, expectedKeys)` and return `proofPage(archive, request)`. The reader verifies the archive response again. Use a bounded transport and return an error for unavailable data.
- `validatorArgs(directory, request)` builds arguments for the opt-in local Validator export. The caller supplies a separate test data directory and a trusted executable. The SDK starts no processes. Use a shared rate limit and deadlines as in [LocalReader](../tools/r19/local_record.py). This command reads the current finalized record only.
- `walletOpening(entries, wallet)` generates the additional TDH path from a complete, strictly address-ordered list. Each entry has `wallet` and `standing`. The latter contains `cid`, `identityTDH`, `walletTDH` and `walletCount`. The opening has `standing`, `index` and `siblings`. Supply it as `leaf` for CLI TDH reads. Verify it against the applied cycle with `walletStanding`.

The SDK uses the native canonical encoding (CE). The reader limits each state path to 24,000 bytes, a key to 128 bytes and a value to 4,096 bytes. `openValue(root, key, proof)` checks one path against a known block root. Its state epoch can precede the finalized epoch after a skipped boundary slot. `verifyPaths(checkpoint, proofs, expectedKeys)` lets a caller with an accepted checkpoint use typed fact readers without the full record. History readers also need the record's state fields.

## Application calls

Check [the application's time limits](application-window.md) at inclusion and again at use with `applicationWindow` or the offline `use-window` command. A receipt alone cannot tell an application how old the data is after waiting for destination finality.

The [Solidity examples](../test/r19/state/Examples.sol) own the eligibility rules. The SDK prepares calldata for the application address chosen by the caller. Encoding alone gives no assurance that a policy passes.

- `apps.mint(bundle, wallet, opening)` reuses an accepted root. Passing native evidence as a fourth argument asks the application to advance, verify TDH and mint atomically.
- `apps.enter(bundle, wallet, category)` supplies active identity and category-specific REP. `apps.advanceAndEnter(bundle, wallet, category, evidence)` also advances the bridge. The gate rejects the absent Art total in proofnic and accepts the score of 17 in prooflive at a threshold of 17.
- `apps.open(bundle, proposalId)` supplies a specific NETWORK decision. `node examples/decision.mjs` reproduces a separate rule 19 replay. The native decision authorized a pending call. This says nothing about execution on Ethereum.

## Relay operations

Use [the continuation planner](continuation35.md) to prepare or resume the terminal proof from an independent sender in the V35 through V39 lab. The local host selects the approved deployment and reads its state twice before sending.

A sender needs native verifier evidence for the intended transition. The local [compact builder](../tools/r19/compact.py) and [reference relay](../tools/r19/native_relay.py) use different formats. The reference verifier needs a processed history prefix. The compact example uses an explicitly pinned devnet profile. Neither format is interchangeable with a state path.

```sh
node examples/compact.mjs > dist/update.json
node dist/cli.js update dist/update.json
```

This prepares a zero-value direct call for the test transition from height 1,847 to 1,895. The calldata is 39,588 bytes. The CLI reads `{"evidence":"0x..."}` for a direct update. The emitted digest covers the calldata only.

1. Read the current accepted state and save its opaque `continuation`.
2. Use `Bridge.preview` with `operator`, `from`, `target`, `evidence`. Set `gasLimit`, `maxFeePerGas`, `maxPriorityFeePerGas` and `maxTotalFeeWei` explicitly. Preview checks pins, current state, simulated result and the gas budget. Include proof generation, other transactions and failed attempts separately in cost estimates.
3. Only an explicit `Bridge.submit` invokes the supplied wallet's `eth_sendTransaction` after a fresh simulation. The package stores no keys. The CLI never submits. A different sender can advance the bridge first. A quote reserves no payment, and a losing transaction can still consume gas.
4. Call `Bridge.receipt(hash, update)` with the original update. The SDK compares the exact transaction, canonical block hash, contract pins and bridge advancement. `gasCostWei` covers this Ethereum transaction only.

| Receipt status | Next step |
| --- | --- |
| `unseen` | Check for a pending, replaced or dropped transaction. |
| `reverted` | Account for gas. Inspect `finalized` and read the new starting state before retrying. |
| `included` | Wait for Ethereum finality. The result can still change. |
| `finalized` | Read `snapshot()` again to check the current target and its age. |

The receipt reader requires the provider's Ethereum `finalized` tag and canonical historical reads. It rejects a changed block hash. `currentAtBlockEnd` reports whether a later update in the same block superseded this one. Even a finalized relay receipt cannot establish that a fact remains current or useful for a specific application.

Use the [freshness check](freshness.md) to estimate the time left before submission and check the accepted state again when the application observes Ethereum finality. The application supplies the age limit and UTC day policy.

## Check an earlier finalized record

The [local operator](../tools/r19/clock_operator.py) relays the earlier of two consecutive records. The distinction matters when an application measures age. With 30-second slots and eight slots per epoch the operator sees four checkpoints.

| Role | Epoch | Slot | What the block supplies |
| --- | ---: | ---: | --- |
| E | 6 | 48 | The state the verifier can publish |
| C | 7 | 56 | The host's latest finalized record, pinned independently |
| T | 8 | 64 | Native Finality records E as final and C as justified |
| H | 9 | 72 | The signed history through H supports T. H records C as final |

Use `verifyClockPair(pin, pair, window)` with the host's network, C block root, C epoch and slot length in milliseconds. The [pair file](../tools/r19/clock_pair.py) supplies three hex strings. `earlier` and `current` hold native record bytes. The SDK uses `path` to open the next block after E in C's transaction history and check its parent root. To check exact archived bytes, including the proposal signatures outside the block roots, set `pin.recordSha256` to the independent `earlier` and `current` digests.

The optional window comes from the replay host. Use `nativeMs` for observed time and `tipSlot` for its tip, from H through H + 7 slots. Allow at least one epoch in `maxLagMs`. Set `maxSupportAgeMs` above zero and below one epoch. An application's optional `maxAgeMs` measures age from E. At one minute after H, support is one minute old and E is thirteen minutes old. The SDK reports both ages under `freshness`. Without a window, it returns `freshness: null`.

The pair alone establishes ancestry under C. The host must still execute the branch and observe both finalized records. [previewClockPair](examples/client.ts) uses the checked E as its exact simulation target on chain 31337. The [compact verifier](../test/r19/compact/ClockLink.sol) checks native finality separately. A sender cannot choose C by changing a quote.

The [example](examples/clock-pair.mjs) reads the checked 30-second archive and opens both native Finality records. Its `window` output reproduces the host clock for this test. For a new observation supply your own host time and C pin. Run these commands from `sdk` after building.

```sh
node examples/clock-pair.mjs
node examples/clock-pair.mjs pair > dist/clock-pair.json
node examples/clock-pair.mjs window > dist/clock-window.json
node dist/cli.js pair dist/clock-pair.json 0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e 0x0fdf65d58f08509a2611c674a4269853843928a14b79a75bfd940f5c387d9b09 7 30000 dist/clock-window.json
node examples/clock-pair.mjs direct > dist/clock-direct.json
node dist/cli.js update dist/clock-direct.json
```

The SDK encodes the direct call for E offline. Its transaction value is zero.

### Check a missed epoch boundary

This separate archive uses five-minute slots. Epoch 54 started at slot 432, height 379. Slot 440 was empty, so epoch 55 points to height 386 at slot 439. Its state still encodes epoch 54. The observed gap is 35 minutes and the required allowance remains 40 minutes. An earlier missing roster handover prevents a relay from genesis on this branch.

```sh
node dist/cli.js pair ../fixtures/r19/compact/empty-start.json 0xef72f355ca5fb2e91dfa29b59ddbf07b025fc90c0de8a77325918d5b3d4b2fb8 0xc47a7cd1d9242318f1ca4c67c8b53cfdd71eb2a72fd55bcd8d2d8acf3c47df46 55 300000
```

### Compare the Solidity readers

The optional tests compare seven pairs with both forms of [NativeHistoryReader](../test/r19/state/NativeHistory.sol) against a fixed C. Both reject the same proof against a verifier that holds only E. A separate local [publication test](test/SdkClockPair.t.sol) takes the 30-second evidence from genesis to E. It checks the direct calldata against Solidity, runs the direct call, compares the observed and published events and rejects replay.

```sh
node test/clock-pair.mjs
forge test --offline --root work/clock-pair -j 2 --match-contract SdkClockPair
```

## Follow a delayed endorsement

The [relay walkthrough](../docs/r19/delayed.md) follows the late fifth vote. The [ten delivery records](../fixtures/r19/compact/delayed-summary.json) include gas for both successful updates and losing duplicates.

The [delayed example](examples/delayed.mjs) uses a separate 30-second replay. It asks the local [DelayedClock verifier](../test/r19/compact/DelayedClock.sol) to advance from genesis to **height 688, epoch 86**. A later block at height 708 carries the native record that finalizes 688. The votes supporting that later block take two more epochs to reach the required weight.

| Height | Slot | Latest justified epoch | Latest finalized epoch |
| ---: | ---: | ---: | ---: |
| 708 | 712 | 87 | 86 |
| 714 | 720 | 88 | 86 |
| 722 | 728 | 89 | 87 |

At slot 720 only four of six equal-weight validators had votes counted for epoch 89. The fifth vote entered that block after its finality calculation. It first counted at slot 728. By then the state at height 688 was twenty minutes old. An application still needs its own age limit.

The proof ends at slot 728. It supports publication of height 688 alone. A separate replay through slot 900 showed that finality later moved from epoch 88 directly to 90 at slot 744. Epoch 89 became justified and never appeared as final in that replay.

Height 707, the parent of 708, had already dropped epoch 86 from its retained checkpoint list. The verifier checks two paths through transaction history, from genesis to 688 and from 688 to 707. This binds the earlier block to the same history as the signed blocks starting at 708.

Run the example from `sdk` after building. It checks the [evidence](../fixtures/r19/compact/delayed.abi) and [wallet opening](../fixtures/r19/compact/delayed-tdh.json) against independent file digests. It reports the bootstrap, selected root and three finality observations. The CLI prepares a 50,596-byte direct update and reads both wallet and identity TDH of 25,663 on day 20746.

```sh
node examples/delayed.mjs
node examples/delayed.mjs update > dist/delayed-update.json
node dist/cli.js update dist/delayed-update.json
node examples/delayed.mjs claim > dist/delayed-claim.json
node dist/cli.js fact dist/delayed-claim.json 0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e 0x64ea170e84b48a243d041b8c5587b810deb188ccd991de7a3c62aad3fd1c3e05 86 tdh 0x7a108fa28e2ed10e39fbee919b8a36d829026ebd
```

The optional [local test](test/SdkDelayed.t.sol) runs the verifier and reads the four state paths and wallet opening. It checks the native realization and endorsement events separately from the one `Advanced` event. The verifier rejects a changed roster weight, either altered ancestry path, a proof ending at slot 720 and replay. The reader rejects a premature read, a claim at height 708, a different wallet and a TDH amount raised by one.

```sh
node test/delayed.mjs
forge test --offline --root work/delayed -j 2 --match-contract SdkDelayed
```

## Follow a roster change and a later TDH update

The [handover example](examples/handover.mjs) uses the same `advance` and `walletTdh` calls for three checkpoints. The old day's finalized state authorizes the new roster for slot 2880. The same six synthetic keys remain, with total weight changing from 6 to 113,464. The wallet's TDH changes later.

| Height | Epoch | Roster day | Applied TDH day | Wallet TDH | Age at test time | Local mint decision |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2,477 | 354 | 20746 | 20746 | 25,663 | 21 minutes | Below minimum |
| 2,531 | 362 | 20747 | 20746 | 25,663 | 13 minutes | Previous TDH day |
| 2,741 | 391 | 20747 | 20747 | 26,444 | 17 minutes | Eligible |

The [test application](../test/r19/state/Examples.sol) requires wallet TDH of at least 26,000, the same TDH day as the selected block, a fixed TDH rule and a checkpoint at most 25 minutes old. The test evaluates each checkpoint one minute after its supporting block. These choices belong to the application.

The roster change alone tells the application nothing about a wallet's new TDH. Height 2,531 requires a fresh proof of 25,663 even though the value is unchanged. The proof from height 2,477 works only at its original root.

Run these commands from `sdk` after building. The last two commands ask for exactly the same wallet at different roots. The CLI checks the supplied proofs offline. An application must obtain the accepted root independently from the pinned verifier.

```sh
node examples/handover.mjs
node examples/handover.mjs update 391 > dist/handover-update.json
node dist/cli.js update dist/handover-update.json
node dist/cli.js fact fixtures/handover/362.json 0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e 0xc5eff004323d37c1c5fdbe2632a2e7e6139f7b6c34fcf42c1ae17614482b57f5 362 tdh 0x7a108fa28e2ed10e39fbee919b8a36d829026ebd
node dist/cli.js fact fixtures/handover/391.json 0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e 0x35f96f94510609bcd2903381ff3d04fe4f96b28ee8aa196b9f53e5523bb76c18 391 tdh 0x7a108fa28e2ed10e39fbee919b8a36d829026ebd
```

The optional [local comparison](test/SdkHandover.t.sol) starts at genesis. A second sender continues from height 2,477 using the same evidence the first sender prepared. Late duplicates fail. Each advance checks an ancestry path, a native endorsement and the exact published state. The test rejects an unauthorized list, a weight from the previous day, stale claims, a substituted root or wallet and a second mint. Only the eligible synthetic wallet receives a local test token.

```sh
node test/handover.mjs
forge test --offline --root work/handover -j 2 --match-contract SdkHandover
```

The closed replay reached slot 3201. Its original route reached height 2,741 from 2,711. The [direct proof](fixtures/handover/391.abi) starts at 2,531 and reuses the roster installed there. Its 33,060 bytes of calldata differ from the original route's last call. Both routes reach the same root. All three TDH reads match the original observer's calls byte for byte.

The [fixture builder](examples/handover_inputs.py) compares the saved files with the replay export, native openings, observer samples and daily wallet lists. It also reproduces the [old-day proof](../fixtures/r19/compact/delay-predecessor-354.abi) and [handover](../fixtures/r19/compact/delay-pair-362.abi). The checked examples above need only the saved fixtures.

## Read an SHS trial checkpoint

[Registered trial 02](../test/r19/shs/RegisteredLink.t.sol) uses the previous validator set's finality to authorize the incoming keys. The old state at height 264 contains separate proofs of registration and the incoming roster. The native Finality record at height 280 reports height 264 as finalized. The local [ShsLink](../test/r19/shs/ShsLink.sol) verifier uses version 3 of the same bridge interface. The SDK carries `advance(bytes)` unchanged. It treats the verifier's continuation as opaque. This fixture assumes a fixed schedule, a conventional starting history and a synthetic run without missed slots.

Run these commands from `sdk` after building. The [example](examples/registered.mjs) projects the expected checkpoints from checked local fixture files. It reports the initial and final roots, the raw record and calldata digests. The CLI uses the same `update` command and general state reader as other verifier versions.

```sh
node examples/registered.mjs
node examples/registered.mjs update > dist/registered-update.json
node dist/cli.js update dist/registered-update.json
node examples/registered.mjs latest > dist/registered-latest.hex
node examples/registered.mjs proof > dist/registered-proof.json
node dist/cli.js path dist/registered-proof.json dist/registered-latest.hex 0x070401c08bd623d2be33093dad3e6b4c9a76ae507231fe4d9c50a3b42930cf3aae5d9c020000000000000000000000000000000000000000000000000000000000000000
```

The direct call is 78,500 bytes. It selects height 296, epoch 37, from height 264, epoch 33. The 1,028-byte `StateFacts.value` call opens the exact `0x0704` NIC total with score 36 and one rater. The example decodes the synthetic record's fields. The typed rating reader still requires rules 6 through 19. This fixture uses rule 2.

The `path` command expects one JSON proof row with `key`, `stateProof` and `member`. It checks that row against the exact key and supplied `latest()` hex result. For an application, obtain that result from the pinned verifier independently of the proof service. A projected fixture alone cannot establish finality.

The optional local Forge test checks the transition itself. Use the same cached compiler as the other EVM tests.

```sh
node test/registered.mjs
forge test --offline --root work/registered -j 2 --match-contract SdkRegistered
```

[SdkRegistered](test/SdkRegistered.t.sol) uses the existing native enrollment fixture. It checks the registration and roster through `StateFacts.values` before advancing. It compares both checkpoints, SDK calldata, return bytes and the emitted `Advanced` event. The NIC proof fails before advancement and replay fails afterward. The SDK receipt test uses a simulated Ethereum provider. The event comparison covers the topics and data. No Ethereum transaction was broadcast.

## Follow a registered roster change

[Trial 03](examples/rotation.mjs) uses [RotationLink](../test/r19/shs/RotationLink.sol), version 5 of the same interface. On local chain 31337, the old roster finalizes the block that commits to its successor. The first two checkpoints used to authorize daily registrations are heights 264 and 552. The reader checks separate roster and registration proofs under each of these roots. The verifier reconstructs the lists and checks native duties.

| Accepted heights | Validators at destination | Total weight | Direct call | NIC proof |
| --- | ---: | ---: | ---: | --- |
| 264 → 552 | 6 | 106,500 | 73,348 bytes | 36 from one rater |
| 552 → 584 | 5 | 90,000 | 95,972 bytes | 36 from one rater |
| 584 → 592 | 5 | 90,000 | 83,460 bytes | Unavailable |

Run these commands from `sdk` after building. The first prints all three projected updates. The remaining commands prepare the middle update and open the new NIC record offline.

```sh
node examples/rotation.mjs
node examples/rotation.mjs update 584 > dist/rotation-update.json
node dist/cli.js update dist/rotation-update.json
node examples/rotation.mjs latest 584 > dist/rotation-latest.hex
node examples/rotation.mjs proof 584 > dist/rotation-proof.json
node dist/cli.js path dist/rotation-proof.json dist/rotation-latest.hex 0x070401c08bd623d2be33093dad3e6b4c9a76ae507231fe4d9c50a3b42930cf3aae5d9c020000000000000000000000000000000000000000000000000000000000000000
```

Select height 552 to read the earlier score. Both proofs use the same key and return the same value, but each opens only at its own root. Height 592 has an update and a checkpoint. It has no NIC proof in this fixture. These synthetic rule 2 and 3 records use the raw state reader. Applications must obtain the accepted checkpoint independently.

The optional [Solidity test](test/SdkRotation.t.sol) exercises the whole sequence on one local instance. Run all four commands together. The second command builds the two helper contracts. The third derives the bootstrap from the registered plan and their compiled runtime bytes. The test compares both hashes with the deployed code and checks that the verifier accepted that bootstrap.

```sh
node test/rotation.mjs
forge build --offline --root work/rotation -j 2
node test/rotation.mjs --pin
forge test --offline --root work/rotation -j 2 --match-contract SdkRotation
```

The first simulated relayer has too little gas. A second retries the identical bytes. The test compares all three SDK calls, replies and `Advanced` events, then checks replay refusal and stale reads. Receipts use an in-memory provider. The gas figure covers setup, native history and multiple calls. This trial assumes a fixed schedule and no skipped slots.

## Resume recovery after an outage

[RecoveryLink](../test/r19/compact/RecoveryLink.sol) lets several operators recover a long gap while applications keep reading the last published checkpoint. In the [local example](examples/recovery.mjs), three callers take turns. The first two calls check the required roster changes. Only the third call publishes a new block.

| Operation | Work checked | Height returned by `latest()` afterward | Call size |
| --- | --- | ---: | ---: |
| Prepare day 20,747 | Epoch 33, height 264 | 0 | 36,996 bytes |
| Prepare day 20,748 | Epoch 69, height 552 | 0 | 34,468 bytes |
| Advance | Epoch 72, height 576 | 576 | 36,260 bytes |

The [TypeScript example](examples/client.ts) accepts the independently chosen origin and destination roots, the ordinary compact `links` bytes, and `slotMs`. The signed prooflive history uses 300,000 ms. The separate RecoveryClock profile uses 30,000 ms. Only its origin is covered here.

```ts
const route = recoveryRoute({ origin, destination, links, slotMs: 300000 })
const status = await bridge.recovery(route.days)
const action = route.next(status)
```

Run these reads again after each call. Any operator with the public evidence can resume. The SDK needs no key or record from the previous sender. The planner returns one of three results.

- `prepare` encodes one handover. It carries no application checkpoint.
- `advance` supplies the final evidence and requested target for a normal bridge preview. The scope precedes a single ABI-encoded link array.
- `complete` means the pinned instance reports the destination at the queried Ethereum block. Application reads use `bridge.snapshot("finalized")` and check the accepted root separately.

The [SDK](src/recovery.ts) reads the same canonical Ethereum block for all getters. It checks the scope against chain 31337, instance address, bootstrap and full published state. `progress` records a checked predecessor in that scope. `installed` records cached list data. Only `authorized` and `publishedThrough` describe published roster authority. A `Prepared` event cannot satisfy a publication receipt.

If another caller publishes a shorter endpoint, the scope changes. Cached lists can remain available. The planner omits those lists and requests any handover that still needs verification. It stops if the new checkpoint falls outside the supplied path.

Run this offline example from `sdk` after building. The literal scope below belongs to the local test instance. For a different instance, read its current scope. The final command checks the raw `0x0c1a` Finality record against the projected endpoint.

```sh
node examples/recovery.mjs
node examples/recovery.mjs 1 > dist/recovery-1.json
node dist/cli.js recover dist/recovery-1.json 0x7a5a391a0c0be8979efd9a9cea4f313f16bfe55b0fc6a52c93a15501c7e54927 prepare
node examples/recovery.mjs 2 > dist/recovery-2.json
node dist/cli.js recover dist/recovery-2.json 0x7a5a391a0c0be8979efd9a9cea4f313f16bfe55b0fc6a52c93a15501c7e54927 prepare
node examples/recovery.mjs 3 > dist/recovery-3.json
node dist/cli.js recover dist/recovery-3.json 0x7a5a391a0c0be8979efd9a9cea4f313f16bfe55b0fc6a52c93a15501c7e54927 advance
node examples/recovery.mjs latest > dist/recovery-latest.hex
node examples/recovery.mjs proof > dist/recovery-proof.json
node dist/cli.js path dist/recovery-proof.json dist/recovery-latest.hex 0x0c1a
```

The CLI only encodes the chosen operation. The planner checks the route and chooses when to publish. The optional [Solidity tests](test/SdkRecovery.t.sol) compare the SDK calls, events and snapshots to the contracts. They also show that the final read fails before publication and that an old scope cannot resume after a competing publication.

```sh
node test/recovery.mjs
forge test --offline --root work/recovery -j 2 --match-contract SdkRecovery
```

## Recheck the ABI

After compiling the contracts, pass the Foundry output directory to `node test/abi.mjs` from `sdk`. The check compares the [SDK ABI](src/abi.ts) against the Solidity functions, outputs, mutability and event fields. The test suite also checks direct relay calldata, application calls and the atomic mint against independent fixture digests. The provider tests run in memory.

To include both recovery profiles, pass `work/recovery/work/foundry-out` as a second directory after the optional recovery tests.

For a direct check against the EVM, run these optional commands from `sdk` after the build. Install Solidity 0.8.37 in Foundry's compiler cache first.

```sh
node test/interop.mjs
forge test --offline --root work/interop -j 2 --match-contract SdkInterop
```

The generator copies the compiler profile, contracts and local test inputs into `sdk/work/interop`. The [two tests](test/SdkInterop.t.sol) exercise different boundaries.

- `testSdkBatch` compares the expected bytes for 28 Solidity reads at fixed endpoints. These cover the rule 7 history and separate rule 19 record vectors.
- `testSdkArtGate` executes the SDK's atomic admission call against the local [CompactLink](../test/r19/compact/CompactLink.sol) verifier. The test starts from the [pinned height 1,743](../test/r19/state/StateFactLink.sol). It checks the resulting height 1,855 checkpoint and admitted principal, then compares 20 reads at this accepted endpoint.

Both test gas figures include setup and multiple calls. Use individual application measurements for a transaction estimate.

[Integration guide](../docs/integrators/README.md)
