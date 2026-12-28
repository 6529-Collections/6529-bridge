# Rule 20 NETWORK transaction commitments

The [signed replay](../r20_native/README.md) calls [R20Tx.leaf](R20Tx.sol) for each NETWORK transaction in the local trial. It supplies the complete encoded transaction, the block's rule and network, the transaction ID and the encoded signature list. The library reconstructs the EIP-712 ID from the header and typed body. It checks the ID and the exact bytes of the signature list before returning the transaction leaf.

The caller must match the resulting section and body roots to the signed header and establish native finality. The Validator checks wallet signatures, proposal permissions, votes, fees, deadlines and execution. An execute transaction can start a wait. Only the [receiver](../r20/RecordReceiver.sol) checks the separate authorization record and consumes the source event.

## Accepted forms

The trial requires rule 20, one ordinary wallet signature, no signature proof and no optional header references. All integers in the transaction use big-endian byte order. The first 181 bytes include the schema, network, header, operation and version. The final 79 bytes encode the signature list.

| Operation and version | Body |
| --- | --- |
| `0108 0002` | `ProposalCreate2OutboundBody` for NETWORK, with nested `0d20 0001` and 1–64 creator indices |
| `0109 0002` | `ProposalApprove2Body` with a proposal ID and 1–8 approval entries |
| `010c 0002` | `ProposalExecute2Body` with exactly one 32-byte proposal ID |

The nested action occupies 108 bytes. It commits the destination chain ID, receiver, action type, payload hash and two times in milliseconds. The receiver enforces its own destination, permission and validity window. The trial rejects a standalone outbound action.

Each index set uses strictly increasing 32-bit integers. An approval transaction can include up to 64 indices and 16 proofs across all entries. A direct proof occupies 65 bytes. A delegate proof appends a nonzero 20-byte wallet address. The library binds these bytes to the transaction ID. It never assigns voting weight.

## Offline tests

Run from the checkout root with Foundry 1.7.1 and Solidity 0.8.37. Set `OUT` and `CACHE` to two separate scratch directories.

```sh
forge test --root research/r20_tx --offline -j 2 --via-ir --use 0.8.37 --optimize --evm-version prague --out "$OUT" --cache-path "$CACHE" --fuzz-seed 0x6529
```

The [tests](test/R20Tx.t.sol) use inert bytes in every signature field. They compare locally encoded transactions with independently calculated IDs and leaves. They cover direct and delegated approvals, aggregate limits, strict ordering, unsupported operations and changed fields. These examples establish no rule activation or authority over assets.

## Compare the sealed Validator component

The optional [component test](component.py) accepts only the local synthetic fixture with SHA-256 `ee3163c1d6b04b947c1794ddebeecab2e7183d38dd7511f8ad5ccc7233171f27`. Keep it outside the checkout. Set `FIXTURE` to its path and `SCRATCH` to a new directory under a folder only you can read. Run from the checkout root with the bridge Python dependencies and a built SDK.

```sh
python -B -m research.r20_tx.component "$FIXTURE" "$SCRATCH"
node sdk/test/set-record-component.mjs "$FIXTURE"
```

Python checks the four wallet signatures and the direct approval signature. It passes the unmodified signed bytes to a [Solidity test](Component.t.sol.inc). The separate SDK comparison reconstructs the EIP-712 IDs, action, signature lists, full transaction bytes and state paths. Both commands require the same 2,976-byte Solidity input with SHA-256 `45f2fb37c71948860b1f77eb3a6a94a00d37bbbbe0bcae79d300b020d8bef00f`.

| Height | Operation | Native result | Recorded charge in base units |
| --- | --- | --- | ---: |
| 10 | Create | Success | 414160000000000000 |
| 11 | Approve | Success | 432172800000000000 |
| 12 | Execute | Success | 283680000000000000 |
| 13 | Execute again with nonce 3 | `0x2208` | 218560000000000000 |

The fourth signature covers a fresh transaction for the same proposal. The component reported zero bytes written for that attempt. The application root changed, while the 280-byte authorization at the same event ID stayed identical. At height 11 the key was absent. The commands compare the recorded charges to the signed limits. They do not run the native fee engine.

This fixture uses a mock two-entry roster and header fields hash. Its epoch and schedule root are zero. The transaction commitments and state paths establish no signed block history, finality or destination acceptance.

[Applications](../rule20.md#applications) · [Research index](../README.md)
