# Redeem a NETWORK record through two V39 observations

This local test checks whether an application can use an earlier publication after a later one arrives. The signed `action-c` history authorizes one 32-byte record on chain 31337. The six synthetic validators change weight at the last handover. No member leaves in this history.

[The source loader](../r20_reuse/outbound.py) checks the closed archive, the four native transactions and the authorization at every slot from 5768 to 5840. The proof shows absence at 5768 and 5769. Execution at 5770 creates the record. The native repeat at 5771 fails with code 8712.

[The reader](proofs.py) derives an observation and a state path for each publication. Both open the same 280-byte value at `0x1608 || eventId`. The event ID binds the network, NETWORK account and proposal. The source rule is 20 and the verifier version is 39. The locally pinned verifier checks native finality under its experimental assumptions. The receiver adds no signing group. The lab transfers no assets.

| Selected slot | Realized at | Last support slot | Vote weight | W | X | F |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 5776 | 5792 | 5799 | 118,040 | 138,648 | 138,648 | 0 |
| 5800 | 5816 | 5823 | 115,040 | 138,648 | 138,648 | 0 |

## Replay

Use the bridge Python environment and Anvil with Prague support. Supply the closed synthetic source directory, the six-seat build manifest, the directory containing the pinned run and request files, the existing [RecordReceiver](../r20/RecordReceiver.sol) artifact and a fresh output directory. [The replay](replay.py) and [the reader](proofs.py) pin the inputs. The receiver artifact includes the storage layout and immutable references.

```sh
python -B -m research.r20_action39 "$SOURCE" "$BUILD" "$RUN" "$RECEIVER" "$OUTPUT"
python -B -m research.r20_action39 "$SOURCE" "$BUILD" "$RUN" "$RECEIVER" "$OUTPUT" --recheck "$REPORT_SHA256"
```

The first command starts a fresh loopback simulator and replays 72 requests. It checks the deployed code, bootstrap, transaction IDs, logs and gas. The receiver uses simulator account 9 at nonce zero to reach the exact address in the signed action. Each test branch starts with the record unused.

The second command reads the closed files without starting Anvil. Supply the SHA-256 digest of `report.json` from a trusted capture. Each fresh run has its own block hashes. The report binds those checkpoints. The verifier checks the transaction and receipt tries for both publications and the application attempts. It follows each local branch through expiry and checks the account and storage proofs for both archive entries and the record. Error names and previews come from the replay. Receipts prove status, gas and logs. These local block hashes do not establish Ethereum finality.

## Observed costs

Each row gives one transaction. The separate branches show alternative first uses of the same event. Both direct calls follow publication of slot 5800.

| Request | Gas | Input bytes |
| --- | ---: | ---: |
| Deploy the receiver | 1,850,021 | 9,182 |
| Publish 5776 after the handovers | 6,049,331 | 33,860 |
| Publish 5800 from 5776 | 5,942,369 | 33,220 |
| Deliver from 5776 | 93,794 | 1,700 |
| Deliver from 5800 | 94,572 | 1,732 |
| Publish 5800 and deliver together | 6,028,489 | 34,948 |
| Reject a different payload during the combined call | 6,003,378 | 34,948 |
| Reject an expired first use during the combined call | 6,004,079 | 34,948 |

Combining publication and delivery saves 8,452 gas against separate calls for 5800. A failed combined call can still cost nearly the full amount. The receiver refuses a second delivery from either root. It also refuses an earlier verifier version, a different proposal and a path from the other root. The receiver and archive keep their storage on failure.

The exclusive deadline is 1,794,444,600,107 milliseconds. The unchanged combined request passes a read-only preview at second 1,794,444,600. In a separate branch its first inclusion at 1,794,444,601 fails. The later publication and record both remain absent. This test uses a synthetic clock and makes no timing promise.

[Applications](../rule20.md#applications) · [Research index](../README.md)
