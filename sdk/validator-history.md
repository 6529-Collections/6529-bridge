# Read a Validator history proof

The [adapter](src/validator-history.ts) accepts parsed `history-proof-v1` JSON. It prepares read calls for the [history](../test/r19/state/NativeHistory.sol) and [transaction](../test/r19/state/NativeTransaction.sol) contracts. Preparing a call does not verify a proof.

Use one [pinned bridge snapshot](src/client.ts) for both reads. The host chooses the deployment, bootstrap, reader addresses and runtime hashes. Get `activationId` from the independently checked source configuration. The SDK compares this label with the CLI reply. The reader relies on its own bootstrap, and the label grants no authority.

For a transaction, choose the historical block root, height, zero-based index and native transaction ID independently of the proof supplier. Use the same plain finalized record that you gave the Validator's `history-proof` command. A verified state bundle also works.

```js
const end = snapshot.state;
const endpoint = { block: end, record: recordJson.record };
const request = { end, activationId, root, height, index, id };
const inclusion = await snapshot.read(validatorHistory.transaction(endpoint, request, transactionJson));
```

The inclusion proof starts with `0x0102`. A successful read returns `height`, `blockRoot`, `signaturesHash` and `result: null`. It proves the transaction belongs at that position. It establishes no execution outcome or settlement. The separate `history.transaction` API supports paired `0x0103` proofs when a native result is available.

An ancestry-only reply has `transaction: null`. It needs the end record and the host's earlier checkpoint. It needs no state paths.

```js
const endpoint = { block: snapshot.state, record: recordJson.record };
const pins = { end: snapshot.state, activationId, earlier };
const advanced = await snapshot.read(validatorHistory.ancestry(endpoint, pins, ancestryJson));
```

A strict successor returns `true`. Exact identity returns `false`. Invalid proofs fail the read. Ancestry authenticates the earlier height and root. It supplies no separate finality decision for that block.

## Reproduce the offline checks

From `sdk` after the [build](README.md#run-the-example), run the [tests](test/validator-history.test.mjs) with the existing synthetic fixtures. They use height 1,895 as the accepted end, height 1,847 for ancestry and height 1,867 for transaction index zero.

```sh
node test/validator-history.test.mjs
```

[Integration guide](../docs/integrators/README.md)
