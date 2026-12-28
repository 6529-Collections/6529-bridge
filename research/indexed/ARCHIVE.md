# Read a checkpoint through two archives

An application can still read a published checkpoint when one archive goes offline. It needs another copy of the proof for the **same root and key**. A missing file tells the application nothing about whether a record exists.

Use the [local setup](README.md#run-locally) and run from the repository root.

```sh
python -B -m unittest -v research.indexed.test_archive
python -B -m research.indexed.archive choice
python -B -m research.indexed.archive cached
```

Each profile rebuilds eight contracts and publishes two checkpoints on a fresh local Anvil chain. The runner creates two separate temporary directories from the [synthetic openings](READ-PATHS.md#fixture-provenance). It checks each copy independently at heights 296 and 304. Each directory holds six proofs, covering a rating, a missing rating and a native finality record at each height.

The runner then checks fallback after an outage. It also gives the first archive an earlier proof for the same rating, a proof for a different key and an incomplete finality proof. The gate rejects each of them. The second archive supplies the correct bytes. When both copies fail, the application gets no answer. Look for `fallback and policy checks passed`.

## Use a local mirror

The application chooses a trusted local gate and supplies its own block root, native key, freshness policy and ordered list of mirror directories. Use [`lookup`](archive.py) with a local RPC connection on chain 31337. The directories must be ordinary local stores under the operator's control.

Each file contains one raw native state proof. Its name is the lowercase SHA-256 hex digest of the 32-byte block root followed by the exact key bytes, with `.proof` appended. The [helper](archive.py) calls this function `filename(root, key)`. The name only locates a candidate. The gate checks the proof under the published root and returns the record. The reader accepts files up to 16,384 bytes.

| Status | What the application knows |
| --- | --- |
| `present` | The gate returned the encoded record. Decode it under the applicable native rule. |
| `absent` | The gate authenticated absence for the requested key. The value is empty bytes. |
| `no-proof` | No mirror supplied a usable proof. The value is unknown. |
| `unpublished` | This gate has no publication for that root. |
| `superseded` | A newer root has replaced this one and the request requires the latest root. |
| `too-old` | The published native time precedes the application's minimum. |

The default `latest=True` stops a reader from silently using an older checkpoint. Use `latest=False` for an explicit historical read. `oldest_ms` is an inclusive native timestamp in milliseconds. The default zero imposes no age limit. At 304, a historical request for 296 still works at its exact timestamp. Raising the minimum by one millisecond rejects it.

On success the result includes the verified proof, the zero-based provider index and any earlier failures. Only the mirror can change during retry. The destination calls use one block number. The reader checks the head number and hash again before returning. A changed head, unexpected contract error or RPC failure stops the lookup. Start a new observation in that case.

## Limits

Both directories use the same public test fixtures on one host. This exercise demonstrates independent reads and fallback. It cannot establish live archive availability, independent failure domains or Ethereum finality. The [verifier assumptions](README.md#what-the-verifier-assumes) still apply. The publication gate and RPC must come from the caller's trusted local setup. A read grants no permission to execute or claim a reward.

[Research index](../README.md)
