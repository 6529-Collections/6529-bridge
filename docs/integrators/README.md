# Read a checkpoint from an application

The local Keccak gate and the SDK examples share a record format but use different submission calls. All data in these examples is synthetic. For a first run, use the [quickstart](../quickstart.md).

## Choose an interface

| Task | Interface | What to pin independently |
| --- | --- | --- |
| Read the local Keccak gate | [Burst](../../research/indexed/Burst.sol) or [cached Burst](../../research/indexed/cached/Burst.sol) | Chain, exact gate address and code, verifier domain, initial authority, program and modules for that profile |
| Read an SDK example | [Bridge](../../sdk/src/client.ts) and [deployment fields](../../sdk/README.md#read-state-from-typescript) | Chain, network, verifier address and runtime hash, bootstrap, version and each reader used |
| Observe a checkpoint delivery | [Publication](../../research/paid_relay/Publication.sol) or [NativeGate](../../research/paid_relay/NativeGate.sol) | Ethereum chain, contract address, runtime hash and job statement |

The [state structure](../../test/r19/state/IStateBridge.sol) is shared. The Keccak gate's `advance` stages a continuation. It does not implement the single-argument `IStateBridge.advance(bytes)` call. Do not send calldata from the SDK's compact example to this gate.

## Read a record from the gate

1. Read `latest()` at a specific destination block. It reverts before the first publication. Check the network, schedule, rule and verifier version against the profile your application understands.
2. Retain `blockRoot`, `height` and `nativeTimeMs` with that destination block hash. Use `blockRoot` for the proof. The accepted identifier, transaction hash and state root are different values.
3. Derive the expected key from the question your application asks. Request the proof for that exact key and block root. An untrusted provider can withhold the proof. It must never choose your trusted root or subject.
4. Call `open(root, key, proof, oldest, requireLatest)`. Set `oldest` to the earliest acceptable native time in **milliseconds**, inclusive. With `requireLatest` true, the block must be the current head. With it false, the block must still have been published by this gate.
5. Decode the returned bytes under the selected rule. Enforce your own policy at the time of use. If several facts drive one decision, bind them to the same block. Restart if the required head has moved.

For a read at time 120,000 ms with a maximum age of 30,000 ms, use 90,000 as the lower bound. A checkpoint at 90,000 qualifies at that instant. If the app uses it one second later, the lower bound becomes 91,000. Reject a future native timestamp independently. The gate's `oldest` check alone supplies no upper bound.

### Interpret the response

| Result | Application behavior |
| --- | --- |
| Nonempty record | Verify the expected family and schema. A stored value of zero is a value. |
| Empty bytes from a successful proof | The key is absent at that root. Apply the documented empty case for that type. |
| Invalid path, unknown rule or failed read | Return an error or defer the decision. Do not treat it as absence. |
| Valid proof at a stale checkpoint | Request an eligible checkpoint and a new proof. |

[StateProof.verify](../../src/r19/StateProof.sol) reconstructs the block commitment and checks the exact key. Registration keys begin with `0x0c`. Other keys use application state. A key can have a valid proof even when your app has no decoder for its record.

## Try a typed read with the SDK

Follow the [offline CLI example](../../sdk/README.md#run-the-example) for a separate pinned history. For a wallet-based NIC check, first verify the wallet binding and the principal's active status. Then use the resulting principal to derive the rating total key. A personal rating from one rater answers a different question. The [key helpers](../../sdk/src/facts.ts) also distinguish aggregate REP from a single category.

For transaction history, require an execution result if success matters. Inclusion proves the transaction was present. Neither inclusion nor a successful result grants general permission to act on Ethereum.

The SDK client defaults to the Ethereum `finalized` tag and reads contracts by block hash. It relies on the provider for Ethereum's view of finality. The disposable Anvil demo checks local receipts and state only.

## Index a delivery

Read logs from pinned contracts only. Keep chain ID, contract, destination block hash, transaction hash and log index together. Roll back observations from blocks that leave the canonical chain.

| Event | What you can infer |
| --- | --- |
| Gate `Prepared` | Candidate identifier and preparer. The claim still needs confirmation. |
| Gate `Finalized` | An accepted native checkpoint in that destination block. Index its block root and state root separately. Ethereum finality still needs confirmation. |
| Delivery contract `Delivered` | The accepted statement, output hash, Ethereum sender and delivery time. |

Check the delivery record against the finalized Ethereum block. To track worker payments, read the [settlement result](../../research/paid_relay/SETTLED.md) on 6529chain.

[Documentation index](../README.md) · [Operator guide](../operations/README.md)
