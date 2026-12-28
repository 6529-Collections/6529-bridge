# Trial 04 grouped SHS inputs

This offline encoder reconstructs the selected native link from the closed 64-seat synthetic archive. It reuses the [prefix reader](../seats_prefix/source.py) and [archive pins](../seats_prefix/pins.json). The [suffix hash](source.py) is fixed separately. The only retained outputs in this directory are the [expected digests and measurements](expected.json).

Use the [repository Python dependencies](../../requirements-ci.lock). Set `ARCHIVE` to the closed Trial 04 directory and `WORK` to a fresh directory outside the checkout and archive. Run from the checkout root.

```sh
python -B -m unittest -v research.seats_input.test_input
python -B -m research.seats_input "$ARCHIVE" "$WORK"
```

The command checks the expected bytes and hashes before writing `prior.abi`, `evidence.abi`, `claim.bin` and `summary.json`. The first three hold the slot 264 Prior, the entire Link and the separate NIC membership opening. Consumers can also call `package(archive)` from `research.seats_input` and use the `prior`, `link`, `evidence`, `claim` and `roots` keys directly. The package exports the ABI type strings `PRIOR`, `FRAME` and `LINK`.

## Evidence and limits

The selected checkpoint E is at slot 296. The four history paths prove the prior checkpoint and slot 287 in E, then E and slot 304 in parent P at 311. The encoder checks the parent state openings and reproduces the signed frames from T at 312 through H at 320. Each frame includes parallel arrays of strictly increasing voter indices and full signatures. The body has one SHV1 item per voter. The sidecar commits to the RANDAO signature first and then the vote signatures in body order.

| Transition | Prior epoch | Timely seats | Timely weight | Weight included after the transition |
| --- | ---: | ---: | ---: | ---: |
| 312 | 38 | 56 | 1,967,043 | 208,848 |
| 320 | 39 | 56 | 1,906,284 | 298,164 |

Index 1 missed the duty at 311. Seven votes arrived at 312 and eight in each subsequent frame, totaling 71. Native participation has an eight-byte bitmap, with index zero in the low bit of the first byte. The summary prints integer masks in hexadecimal. It reports the previous epoch's complete weight of 2,204,448 separately from both timely tallies.

The 233,216-byte Link exceeds the 125,000-byte per-call bound of the [staged reader](../seats_link/SeatsLink.sol). The summary includes hashes for a one-frame `begin` and eight one-frame `resume` payloads. The first is 31,236 bytes. Each continuation is 25,348 bytes. These are computed input sizes. The encoder neither sends calls nor measures execution gas.

The archived bytes bind the signature inputs, duty indices, physical leaves, openings, history commitments and state proofs. The separate validator and destination verifier remain responsible for consensus, signature verification and grant authorization. The NIC proof opens the synthetic pair `int128(36), uint64(1)`. It conveys no authority by itself.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
