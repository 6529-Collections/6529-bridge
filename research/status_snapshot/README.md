# Read a historical Sepolia checkpoint in the SDK

This offline example answers two separate questions. Sepolia accepted the synthetic 6529chain block at height 1,855. Its October timestamp already exceeded the example's 30-minute age limit when the reader saw the December receipt. The [SDK](../../sdk/freshness.md) returns `stage: "host-finalized"` and `ready: false`.

## Reproduce the result

Use the [Python proof environment](../../README.md) and the [built SDK](../../sdk/README.md#run-the-example). Run from the repository root. Choose a new directory for each export. The emitter also works without Node. Its standard output lists the arguments for each reader.

The historical beacon root at slot 11,845,632 is a **host trust assumption**. Obtain it independently of the proof supplier. The [committee replay](../../ethproof/sepolia_rotation.py) documents the source of the fixture pin below. That root authorizes only this historical exercise. Replaying it cannot refresh a live checkpoint.

```sh
python -B -m unittest -v research.status_snapshot.test_snapshot
python -B -m research.status_snapshot --checkpoint 0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0 --out work/status-check --export-validator
node sdk/dist/cli.js freshness work/status-check/bundle.json 0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0 232 work/status-check/policy.json finalized work/status-check/observation.json work/status-check/snapshot.json 0x75a18c3751f4010fea752b91d50865a89d8933b04b88595319b5dd7bc118c58d
```

The [emitter](./__init__.py) reruns the [sealed Sepolia proof](../../ethproof/sepolia_status.py). It checks the transition between sync committees, the finality update with 461 participants, the execution headers, four transactions and receipts, the pinned contracts and their stored results. The historical verifier checked native votes and the record call used the same synthetic source block. The replay assumes valid Ethereum execution.

| Independent selection | Expected value |
| --- | --- |
| Sepolia chain ID | 11155111 |
| Finalized beacon slot | 11,859,616 |
| Execution block 12,397,772 | `0xd957334ebfca8cb732e7b5b147cbd4db1b4071efbf69430aa1876bd67f425593` |
| Verifier | `0xece6be5f0968ef4f3d585875b60f3118612406b9` |
| Verifier runtime Keccak | `0x92842d166409a9a6c2ca0a89490328c00327488490abe0d4b12fb80d7996db0c` |
| Native verifier bootstrap | `0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1` |

The nine verifier storage words at slots 22 through 30 reconstruct `latest.abi`, the exact 384-byte response from [`latest()`](../../test/r19/state/IStateBridge.sol). Its Keccak digest is `0x68321c35d6ee6f60da3cfee60eef3558462eb4406b13c9bf5c8953050e01960b`. This layout applies only to the selected runtime. The decoded state appears in `snapshot.json`. The last argument of the SDK command pins its exact SHA-256 digest. The 13 paths in `bundle.json` match the [SDK example](../../sdk/examples/prooflive.mjs) byte for byte.

## Distinguish chain time from reader time

The authenticated execution header gives 18:03:00 UTC on 23 December 2026. The [reader's report](../../docs/r19/native-status.md#timing-and-finality) supplies the two wall times. It saw the receipt at 17:58:48.617 and completed the receipt and state checks at 18:16:41.141. The reader matched the finalized execution hash earlier, at 18:16:17.743. The example evaluates freshness when the full checks finished. Neither chain certifies those observation times. The limits in `policy.json` belong to the example application.

## Optional research Validator comparison

The separate research Validator supports `chain sepolia-storage`. The maintenance .19 build lacks this command. The export above includes `validator-proof.json`. Pass the printed `validatorArgs` array as individual arguments to a locally trusted research Validator from the same working directory. Save its JSON response as UTF-8 in `work/storage.json`. The reader opens the same Sepolia account and slots using a historical clock at beacon slot 11,859,681. The [earlier storage examples](../../ethproof/sepolia_cli_storage.py) use a different block and contracts.

```sh
python -B -m research.status_snapshot --checkpoint 0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0 --out work/status-repeat --validator-report work/storage.json
```

Expect `validatorCompared: true` and five identical SDK files. The [comparison](validator.py) reruns the sealed proof before accepting the `verified-sepolia-storage-v1` data. It requires matching fields, types, contract, code hash and ordered storage entries. The report conveys no independent authority over finality and cannot authenticate the executable that wrote it. No command contacts an RPC service, sends a transaction or grants access.

[Application freshness](../continuity.md#application-freshness) · [Research index](../README.md)
