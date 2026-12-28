# Import a continuous year with the native Validator

The [signed history](../long_history/README.md) spans a month and a year on one synthetic network. The same chain produced blocks while the bridge was idle. This importer checks the original signed block bytes with the native Validator, exports the state openings again and compares them with the smaller files used by the [Ethereum replay](../long_link/README.md).

## Repeat the check

Use Python 3.12 with the repository dependencies, the Rust 1.96.0 toolchain with cached dependencies and a Validator checkout containing commit `756669ad3bce2bfc89af45da0f9fca295fac6674`. The scripts build from a Git archive. They do not change the Validator checkout or read an operating node's database. The tests run without either long archive.

```sh
python -B -m unittest -v research.long_reader.test_reader
```

From the bridge root, set `ARCHIVE` to the closed input directory with `BOOTSTRAP.json`, the genesis files, all 367 day inputs, the initial profile and the month or year subdirectory. Set `VALIDATOR` to the local checkout. Choose fresh directories outside both repositories and the archive. The full run expands the signed stream into individual files.

```sh
python -B -m research.long_reader "$ARCHIVE" "$VALIDATOR" "$MONTH_WORK" month
python -B -m research.long_reader "$ARCHIVE" "$VALIDATOR" "$YEAR_WORK" year
```

The command writes `verified.json` after checking the native output. The snapshot directory includes the expanded archive, signed rows, state openings and reconstructed transaction history leaves. It also retains the observations needed to distinguish native finality from the last signed block.

## Results

| Observation | 31-day input | 366-day input |
| --- | ---: | ---: |
| Signed blocks | 8,952 | 105,432 |
| Last finalized height | 8,936 | 105,416 |
| Last finalized epoch | 1,117 | 13,177 |
| Durable finalization records | 1,116 | 13,176 |
| Identical files out of the sampled rows and proofs | 592 / 593 | 5,982 / 5,983 |
| Reader elapsed seconds, including output | 84.828 | 1,135.375 |
| Native elapsed seconds in the resulting summary | 78.610 | 1,047.062 |

The only differing file in each comparison was `rows/profile.json`. One writer prefixes the release digest with `0x`. The importer compares the decoded profiles after removing that prefix from the digest field. Every other sampled file must match byte for byte. The year also reproduces the first 8,952 signed blocks as an exact prefix. Timings exclude the offline build and the Python archive checks. They do not predict proof generation on a different machine or Ethereum transaction latency.

The initial [commitments](../long_history/anchor.json) have SHA-256 `398767a94ba2d41dd4c096618b34bfafbaec128f585b7df17ef4dd6ef42cb2ab`. The annual signed stream, including each eight-byte big-endian length, has SHA-256 `92718c0cb60437cf7d1c00fcabc5c5d85e5cebee46caf5c51e7c8dd3c064b549`. The finalization list has SHA-256 `323cf6127a3fa732eb4bfa23a3e0d5c7486a614e208277aeccc33329b3789df0`.

The replay checks each day's roster. These six accounts keep the same keys and weights, vote through the year and use five-minute slots. Rule 18 continues after the last scheduled change. This exercise assumes access to an authenticated starting point, the correct signed history and the day files. It gives no new rule for choosing a branch or renewing an expired Validator trust anchor.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
