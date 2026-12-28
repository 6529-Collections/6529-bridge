# Destination evidence for action-c

The six captures exercise a signed synthetic history on separate local Prague chains with chain ID 31337. Each compares two archived observations at native slots 5776 and 5800 with the receiver's one record. The sender uses unlocked fixture accounts and transfers no value.

A verifier must already trust the expected destination headers. The capture pins describe these local runs. They convey no Ethereum consensus or finality. Obtaining the evidence and its anchor from the same untrusted provider would give only an internal consistency check.

## Checking a capture offline

Use the checkout dependencies, including `rlp`, `trie`, `eth_abi` and `eth_hash`. From the checkout root, provide the evidence file first and a separately trusted pin file second.

```sh
python -B -m research.r20_destination.verify "$OUTPUT/direct.json" "$PINS/direct.pin.json"
python -B -m research.r20_destination.controls "$OUTPUT"
```

The second command expects all six pairs of files in the local lab directory. It exercises the positive cases and changes individual fields or proofs in memory. For SDK use, pass decoded objects to `research.r20_destination.verify.verify(evidence, pin)` and treat any exception as a failed check. The verifier reads no live source.

The following SHA-256 digests identify the original pins independently of the evidence files. Each pin identifies the exact four block hashes and state roots for its own run.

| Pin | SHA-256 |
| --- | --- |
| `direct.pin.json` | `38ac0e1d551251f16e3ad051a816fc2a8ca226e7587fd1f535d2a8b5789ea9bd` |
| `bundle.pin.json` | `b4f313fbe25c6033a9490a8a489df8a4773fdb7be5f49a028db6e22cbd84910a` |
| `single.pin.json` | `f572a12eff78dd6a21a14a2c7f285c00af4b805326ed3a9652be8f1f69ca44a6` |
| `ready.pin.json` | `bc9de89091547e9b109d1574bd63cb96df93093da65ab5ca608ca5a02430041d` |
| `published.pin.json` | `87e73865a6efebc45543cdcd5d5b382c81567468b6bd61280da3a12de9dc7c01` |
| `full.pin.json` | `211176871d36754d8f5ba6075f5bfe83c3ac1107e64da988df63e1f8fb238de9` |

The [storage checker](storage.py) uses the raw EIP-1186 account and storage responses from the same block for each checkpoint. The compiled storage layouts identify `observation` and `records` as `mapping(bytes32 => bytes32)` at base slot 0, byte offset 0. The mapping slot is Keccak-256 of the 32-byte identifier followed by 32 zero bytes. Its Keccak-256 digest is the storage trie path. An account proof binds the storage root and the runtime code hash to the header's state root. A missing record requires an absence proof. The initial receiver has an empty storage trie, for which this Anvil build returns `["0x80"]`.

The application record key uses the event ID. Its value after delivery is 32 bytes of `01`. The archive keys use the native block roots. Each archive value is the Keccak-256 digest of a 480-byte ABI observation. V20 uses the realization slot as its support endpoint. V24 covers seven additional slots. The [offline verifier](verify.py) checks the ordered preimages and the exact reference results for each mode.

## Format and timing

Each `MODE.json` includes `mode`, `chainId`, `code`, `observations`, `blocks` and `transactions`. Its top-level `header`, `archive` and `receiver` describe the last usable second. Nested `before`, `after` and `expired` objects each hold the same three fields. The four corresponding fields in `MODE.pin.json` contain the expected header number, hash, timestamp and state root as RPC hex strings. The pin also specifies both contract addresses and runtime hashes, the event ID, the payload and the SHA-256 digest of the prior rehearsal report.

| Mode | Verifier | Observations before | Observations after | Blocks | Receipts | Rejected |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| direct | V24 | 1 | 1 | 12 | 9 | 6 |
| bundle | V24 | 0 | 1 | 17 | 12 | 10 |
| single | V24 | 0 | 1 | 16 | 11 | 9 |
| ready | V24 | 0 | 1 | 10 | 7 | 4 |
| published | V24 | 1 | 1 | 10 | 7 | 4 |
| full | V20 | 2 | 2 | 10 | 8 | 6 |

The first two checkpoints bracket the successful transaction in adjacent blocks. At the last usable second, both observations and the receiver record are present in every mode. All three remain after the expired attempt reverts. The successful V20 record uses the later native block. The other five use the earlier one. Each run has exactly one matching `Recorded` log.

Each capture spans the block before the first receiver attempt through the transaction rejected after expiry. It includes intervening blocks. The checker re-encodes Prague headers and checks the parent chain to the pinned tip. Some local blocks share a timestamp. The capture includes the raw type-2 transactions and RPC receipts. These blocks contain zero or one transaction each. For each occupied block, the checker reconstructs the transaction and receipt tries at index zero. Status, cumulative gas, bloom and logs are included in the receipt. Rejected transactions have status zero and no logs. Revert names come from the rehearsal's simulated call and are matched to the pinned reference. Receipt inclusion alone does not prove those names. Sender labels are also compared with that reference.

V24 records both `Remembered` events in the captured interval. In the full replay both observations already exist when the capture starts. Their membership follows from the storage evidence. This checker does not independently replay native signatures, transaction execution or the earlier destination blocks.

## Capturing fresh local runs

Use a fresh output directory and the pinned action-c source, existing report directory, and the matching local artifacts. Supply the V24 archive to the first invocation and V20 archive to the second.

```sh
python -B -m research.r20_destination.capture "$ACTION_C" --archive "$PAIR" --artifacts "$ARTIFACTS" --readers "$READERS" --helpers "$HELPERS" --references "$REPORTS" --output "$NEW" --modes direct bundle single ready published
python -B -m research.r20_destination.capture "$ACTION_C" --archive "$FULL" --artifacts "$ARTIFACTS" --readers "$READERS" --helpers "$HELPERS" --references "$REPORTS" --output "$NEW" --modes full
```

The [capture program](capture.py) temporarily substitutes a local Lab subclass. It runs [delivery](../r20_reuse/deliver.py) or the [one-call path](../r20_reuse/one_call.py). It opens no configurable RPC. The final expiry refusal triggers read-only proof requests against the same disposable node before teardown. The script checks the signed source, compares results with the pinned reports and refuses to overwrite evidence. Fresh blocks have different hashes. Keep each run's pins separate and verify them independently.

[Applications](../rule20.md#applications) · [Research index](../README.md)
