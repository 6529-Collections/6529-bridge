# Destination snapshots and one-call publication

This local trial uses chain 31337 and synthetic native Rule 20 data. The SDK accepts no default Ethereum header, RPC endpoint or signing key. An archive observation can survive many deliveries. A recorded event can outlast the interval when the receiver would accept it.

## Read a trusted snapshot

Call [`readSetRecordSnapshot`](src/set-record-snapshot.ts) with three independent inputs.

1. Supply `SetRecordSnapshotPin` from your own trusted sources. Authenticate the Ethereum block hash, number, timestamp and execution state root together. The header uses RPC hex strings. Choose verifier 20 or 24 explicitly. Pin the source network, schedule, bootstrap, both contracts, two distinct native block roots, proposal ID and expected payload.
2. Supply the untrusted proof object with `header`, `archive` and `receiver`. Each contract entry is an EIP-1186 response. Request archive slots in the order of `blockRoots`. Request one receiver slot for the event ID.
3. Provide a host function implementing `SetRecordTrieVerifier`. It takes `{ root, keyHash, nodes }` and authenticates that Ethereum trie path. Use the supplied key hash directly. Return the raw RLP value in hex or `null` for proven absence. Throw on incomplete, invalid or inconclusive evidence. A callback that echoes an RPC value provides no proof.

The SDK derives the account path from the 20-byte contract address. In these deployments both mappings start at storage slot zero. For each 32-byte key the SDK computes `slot = keccak256(key || bytes32(0))` and `keyHash = keccak256(slot)`. It checks the RLP account fields, deployed runtime hash, storage root and exact storage values against the host's verified replies.

The two runtime hashes must include the deployed immutables. Authenticate the bootstrap and receiver configuration when choosing the deployment. The SDK does not read immutables from bytecode or verify Ethereum consensus. The header pin must come from outside the proof service.

```ts
const snapshot = await readSetRecordSnapshot(pin, proof, verifyTrie)
const earlier = snapshot.observations[0]
if (earlier?.commitment) {
  const authorization = snapshot.authorize(earlier.blockRoot, evidence)
  console.log(authorization.eventId, snapshot.used)
}
```

`snapshot.stored` is the expected payload or `null` for a proven empty receiver slot. `snapshot.authorize` separately checks the canonical observation and the exact native record at the pinned block time. A missing observation or expired authorization throws. The ordinary authorization object still carries `usage: "unknown"`. Read `snapshot.used` for prior use at this specific Ethereum block. A subsequent transaction can change it.

## Prepare the optional publication

[`encodePairRecordPublication`](src/set-record.ts) returns calldata for [`PairRecord.publish`](../research/r20_reuse/PairRecord.sol). The host must authenticate the wrapper, delivery contract, archive and receiver separately. Use zero wei. The function performs no submission.

Supply the trusted previous root and intended candidate root with the network, schedule, chain 31337 and verifier 24. The evidence includes the two prior state paths for the day, packed weights, a compact link, candidate observation and record proof. Also supply the expected proposal ID, payload and time in seconds. The SDK checks the prior proofs, weight digest, candidate record and time. The verifier still has to authenticate the complete roster transition and native finality. Encoded calldata establishes no accepted observation.

In the signed trial the same 37,092 bytes worked both before and after a different caller installed the day's weights. If a caller has already published the target, the combined request is stale. Obtain an authenticated snapshot and check the receiver's record before considering the separate 1,700-byte `consume` request. Only the receiver can enforce single use when the call executes.

## Repeat the offline checks

Use the built SDK and bridge Python dependencies from the repository root. Use the `SEALED` and `WIRE` inputs from the [signed trial](README.md#recheck-the-signed-local-trial). Set `ONE` to the one-call report. Set `CAPTURES` to the directory of six simulator captures and their separate pin files. Keep these synthetic inputs outside the checkout.

```sh
node sdk/test/set-record-publish.mjs "$SEALED" "$WIRE" "$ONE"
python -B -m sdk.test.set_record_snapshots "$SEALED" "$CAPTURES"
```

The [publication check](test/set-record-publish.mjs) derives the request from sealed native data before reading the report. It compares lengths, calldata hashes and delivery outcomes across three runs. The [snapshot check](test/set_record_snapshots.py) uses the existing [py-trie reader](../research/r20_destination/storage.py) and independently retained pin digests. A pipe passes each verified path and value to the [SDK test](test/set-record-snapshots.mjs). A fresh simulator run needs new independently authenticated headers.

The six runs cover 24 headers, 48 accounts and 72 storage paths. Each run shows an empty receiver slot before delivery and a populated one immediately after it. The same payload persists through the last usable second and after expiry. The archived observations still open after expiry. A new authorization fails the time check.

[Integration guide](../docs/integrators/README.md)
