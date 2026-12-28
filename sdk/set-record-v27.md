# Read a local SetRecord with verifier 27

This optional [reader](src/set-record-v27.ts) supports the [split controller](../research/r20_small64/README.md) on chain 31337. The native source still uses Rule 20. The earlier `set-record` command and the [V20 and V24 readers](set-record-snapshots.md) reject V27. These checks run offline and submit nothing.

## Choose the source and destination

Supply `SetRecordV27Context` independently of the proof service.

* Pin `chainId` 31337, `verifierVersion` 27, the native `network`, `scheduleRoot` and `bootstrap`. The same controller code runs with different starting states.
* Pin the `archive` and `receiver` contracts. Each needs an `address` and deployed `runtimeHash`, including any immutable values. Check the receiver's origin and the controller's helper bindings independently.
* Pin the Ethereum `header` using its `number`, `hash`, `stateRoot` and `timestamp` in RPC hex. Authenticate those fields together. Supply two distinct `blockRoots` in the requested order, `proposalId` and the intended 32-byte `payload`.

Call `readSetRecordSnapshotV27(context, proof, verifyTrie)`. The proof contains the header and two EIP-1186 responses named `archive` and `receiver`. It can also include `chainId`. Supply a host [trie verifier](set-record-snapshots.md#read-a-trusted-snapshot) that checks each path against its root. It must throw on inconclusive evidence and return `null` only for proven absence.

| Storage proof order | Meaning |
| --- | --- |
| Archive 1 and 2 | Observation commitments for the two native roots in the mapping at slot zero |
| Archive 3 and 4 | Bootstrap in slot 2 and network in slot 3 |
| Archive 5 and 6 | Rule 20 schedule in slot 23 and latest root in slot 28 |
| Receiver 1 | Previously recorded payload for this event in the mapping at slot zero |

The SDK derives the native key as `0x1608` followed by the event ID. That ID binds the source network, NETWORK authority and proposal. It stays constant when another root contains the same record. The two contract accounts, four direct slots and three mapping entries all use the chosen Ethereum header.

## Inspect or prepare a call

The [TypeScript example](examples/set-record-v27.ts) accepts evidence with only `observation` and `stateProof`. Both readers check the exact observation commitment and 280-byte record. This profile uses 300-second slots and requires realization 16 slots after selection and support through slot 23 after selection. The receiver checks a start time inclusive and an end time exclusive.

* `inspectSetRecordV27(context, snapshot, root, evidence)` returns the record, inspection calldata and prior use at that block.
* `verifySetRecordV27(context, snapshot, root, evidence)` also prepares zero-value delivery calldata if the receiver slot was empty. A second root cannot renew a consumed event. After expiry, the snapshot still shows the stored payload but both authorization checks refuse it.

An older native root can still serve a valid claim in a fresh Ethereum snapshot. A different Ethereum header requires a new authenticated snapshot. The host chooses the evaluation block and decides how recent it must be. Another caller can consume the event before execution.

The command takes `set-record-v27 FILE CONTEXT SNAPSHOT SHA256 ROOT`. Use JSON for the evidence, context and snapshot files. Export the snapshot with `decimalJSON` as UTF-8 without a byte order mark. Supply its exact SHA-256 as 32 bytes with a `0x` prefix, obtained independently from the host that verified the paths. Select the native root explicitly. The command compares that digest and reads the saved result. It cannot authenticate an arbitrary JSON file or establish Ethereum finality. The only status it returns is `Matches host snapshot only`.

## Optional one-call candidate

Use `encodeCheckedPairRecordV27(context, snapshot, request, evidence)` before the selected root reaches the archive. Supply trusted `previous` and `selected` roots, `publisher` and `delivery` contract pins and `linkHash`, the Keccak digest of the intended compact link. Authenticate both helpers and their immutable wiring separately. The evidence adds `plan`, `roster`, `weights` and `link` to the ordinary two proof fields.

The encoder checks the previous root against the latest stored root, the prior state openings and the candidate record. It refuses a published target or consumed event. Only the destination verifier can check native finality and execute the update and effect together. The result carries `Candidate only`.

## Repeat the checks

Use the [built SDK](README.md#run-the-example), Node 22.12 or later and the repository's Python proof environment. Run from the repository root. The first test uses synthetic data. The second needs the local synthetic [sealed inputs and wire](README.md#recheck-the-signed-local-trial). Set `CAPTURES` to the parent of `pchecked` and `pdirect`. Set `CHECKED_PIN` and `DIRECT_PIN` to the independently retained SHA-256 digests of their respective `pin.json` files in lowercase hex without a prefix. Keep these inputs outside the checkout. For a separate rehearsal with directories named `newchecked` and `newdirect`, pass `--prefix new` and the two independent pins from that rehearsal.

```sh
node sdk/test/set-record-v27.test.mjs
python -B -m sdk.test.set_record_v27 "$SEALED" "$WIRE" "$CAPTURES" "$CHECKED_PIN" "$DIRECT_PIN"
```

The [Python check](test/set_record_v27.py) verifies the trie paths and passes each request and verified reply to the [SDK comparison](test/set-record-v27-captures.mjs). The two runs cover eight headers, 16 accounts and 56 storage paths. The checked run published and consumed at native slot 5,776 in one 37,092-byte call. The direct run consumed at 5,800 in 1,732 bytes. The SDK reproduced both calls byte for byte. These results concern local simulator history only.

[Integration guide](../docs/integrators/README.md)
