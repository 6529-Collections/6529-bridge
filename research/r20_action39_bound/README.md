# Check the action before publishing the root

The [baseline](../r20_action39/README.md) spends almost six million gas when the first delivery of the NETWORK record misses its deadline. [BoundRecord](BoundRecord.sol) offers an optional entry point for this one synthetic event. It checks the time, proposal and hash of the payload before asking the original receiver to verify and publish slot 5800. It also checks the deployed receiver code, prior use and prior publication.

Only the signed destination can save the record. The receiver still checks the native proof, exact action, origin, destination, time and prior use. Anyone can call the receiver directly. The extra contract has no state, signers or fee mechanism.

## Paired measurements

Each pair starts at the same local block hash and uses the same sender and request bytes. The relay changes only the target. The tests keep the original receiver and archive. They use snapshots on a fresh Prague simulator with chain ID 31337.

| Attempt | Input bytes | Receiver gas | Forwarder gas |
| --- | ---: | ---: | ---: |
| Valid request | 34,948 | 6,028,489 | 6,044,848 |
| Last valid second | 34,948 | 6,028,489 | 6,044,848 |
| First use after expiry | 34,948 | 6,004,079 | 1,081,930 |
| Wrong payload | 34,948 | 6,003,378 | 1,081,930 |
| Wrong proposal | 34,948 | 5,992,010 | 1,081,930 |
| Path from slot 5776 | 34,916 | 5,990,085 | 6,008,216 |
| Another relay already published slot 5800 | 34,948 | 1,081,930 | 1,081,930 |
| Same request after delivery | 34,948 | 1,081,930 | 1,081,930 |

The deadline excludes 1,794,444,600,107 milliseconds and all later times. Both targets accepted delivery in second 1,794,444,600 on independent branches. Both also passed a preview in that second and then refused the first inclusion one second later. No contract kept a change on failure. Using the other root's path still incurred the full verification cost. The original receiver refused it with `WrongBlock` on both routes.

### What the relay pays

The forwarder costs 385,958 gas to deploy. Counting that once, one successful delivery costs 402,317 extra gas. An expired first attempt saves 4,536,191 gas including deployment. A wrong payload followed by a valid delivery would save 4,519,131 gas under the same prices. These scenarios use the signed example's bytes. They imply no frequency of failure or market price.

On this simulator, even the earliest refusal pays the Prague input floor of 21,000 plus 10 per zero byte and 40 per nonzero byte. Check the public root and record before sending. When another relay had already published slot 5800 and the event remained unused, `consume` alone used 94,572 gas and 1,732 bytes. A preview cannot reserve that state.

## Reproduce

Use the [baseline inputs](../r20_action39/README.md#replay), Solidity 0.8.37 and a new output directory. The compiler runs locally and checks the forwarder source, creation bytes and runtime against [the pins](build.py).

```sh
python -B -m research.r20_action39_bound "$SOURCE" "$BUILD" "$RUN" "$RECEIVER" "$OUTPUT"
python -B -m research.r20_action39_bound "$SOURCE" "$BUILD" "$RUN" "$RECEIVER" "$OUTPUT" --recheck "$REPORT_SHA256"
```

The first command replays the source and all 72 archived requests, then checks 16 paired attempts and the independent fallback. Supply the trusted SHA-256 of `report.json` to the second command. It reads the local files and checks the header links, transaction and receipt roots, code hashes, account paths, observations and record storage in `receipts.json`. It does not start Anvil. The local replay supplies the preview and error names. These block hashes establish no public Ethereum finality.

[Applications](../rule20.md#applications) · [Research index](../README.md)
