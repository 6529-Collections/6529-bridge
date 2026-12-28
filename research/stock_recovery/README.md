# Rehearse a stock-clock checkpoint recovery

This local benchmark starts a fresh Prague Anvil chain for each closed stock6529y prefix. It measures one public checkpoint update after a delay. The relays prepare daily voting authorities under the old roster, then publish exactly once. No native signer or external RPC endpoint is needed. The [separate stock6529z comparison](roster-change.md) covers an actual roster removal and a missed support slot.

## Run locally

Use the [pinned Python dependencies](../../requirements-ci.lock) and Anvil 1.7.1. Build the [stock verifier](../stock_link/README.md) first. From the checkout root set `PUBLIC` to the synthetic stock6529y export and `OUT` to the build's `work/foundry-out` directory. Choose a fresh `WORK` outside the archive and checkout. The first two commands reproduce the first handover and compare the complete delivery sequence to [the retained measurements](results.json).

```sh
python -B -m research.stock_recovery "$WORK" --public "$PUBLIC" --artifacts "$OUT" --days 1 --tip 2952 dc97459cd91fb93263d9f6114dfc6bba29ab6932e016760c08d88a7b839d550b
python -B -m research.stock_recovery.audit "$WORK/check.json" "$WORK" --compare research/stock_recovery/results.json
python -B -m unittest -v research.stock_recovery.test_recovery
```

To repeat another row, use its `days`, `slot` and `tipSha256` in the first command. The optional `--epoch 6` requests the second short window. The default selects the earliest supported publication. The tip hash must be independently trusted. A matching prefix remains usable after later appends. Reuse `--index FILE SHA256` only with the digest from a trusted prior scan of the same prefix. The [index](../stock_index/README.md) otherwise scans the signed blocks and creates a new `index.bin`.

Each audit accepts multiple work directories and writes a new summary. Omit `--compare` for an unmeasured prefix. Comparison checks every supplied row against the reference, including the ordered receipt hashes. It omits only timings and the digest of the report containing those timings.

## Measured Prague receipts

Each row counts successful preparations and one publication. Their gas and input bytes exclude both setup transactions and every rejected transaction. Publication gas is already included. The duplicate column shows the extra gas for one failed replay of every delivery. Each fresh deployment costs 11,879,126 gas and 55,951 input bytes. Wall time covers the archive scan, selection, local deployment, takeover, delivery, duplicate attempts and shutdown. It excludes native block generation and separate refusal runs.

| Days | Epoch | Slot | Calls | Gas | Bytes | Publication gas | Duplicate gas | Wall ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 2 | 16 | 1 | 6,014,641 | 35,012 | 6,014,641 | 1,005,080 | 1,085 |
| 0 | 6 | 48 | 1 | 6,019,776 | 35,108 | 6,019,776 | 1,010,270 | 1,050 |
| 1 | 360 | 2,880 | 2 | 12,277,056 | 73,448 | 6,125,883 | 2,217,740 | 1,951 |
| 7 | 2,520 | 20,160 | 8 | 55,187,874 | 350,368 | 6,311,208 | 10,773,130 | 5,957 |
| 13 | 4,680 | 37,440 | 14 | 92,469,470 | 604,120 | 6,093,645 | 18,669,850 | 8,078 |
| 17 | 6,120 | 48,960 | 18 | 117,786,856 | 774,792 | 6,309,528 | 24,056,130 | 8,732 |
| 18 | 6,480 | 51,840 | 19 | 124,102,704 | 817,100 | 6,304,734 | 25,388,240 | 10,424 |
| 19 | 6,840 | 54,720 | 20 | 130,449,263 | 860,048 | 6,322,173 | 26,747,900 | 9,474 |
| 30 | 10,800 | 86,400 | 31 | 199,733,135 | 1,329,148 | 6,113,859 | 41,571,160 | 15,133 |
| 90 | 32,400 | 259,200 | 91 | 578,303,732 | 3,891,212 | 6,324,783 | 122,608,280 | 40,684 |
| 180 | 64,800 | 518,400 | 181 | 1,146,422,219 | 7,740,372 | 6,326,311 | 244,432,590 | 95,971 |
| 270 | 97,200 | 777,600 | 271 | 1,714,141,974 | 11,595,836 | 6,332,151 | 366,693,500 | 132,585 |
| 365 | 131,400 | 1,051,200 | 366 | 2,313,577,843 | 15,668,728 | 6,325,621 | 495,879,880 | 167,452 |
| 366 | 131,760 | 1,054,080 | 367 | 2,319,910,958 | 15,711,484 | 6,322,247 | 497,234,590 | 172,624 |

The two short runs use slot 72. The first checkpoint produced identical receipts from slot 2,952. Reopening a saved index also reproduced all day 1 receipts. Each later run starts from the same genesis. Rule 18 applies at day 17 and remains active through day 366.

The year trials use separate prefixes of one signed history. The 365-day prefix ends at slot 1,051,272. Its last call publishes slot 1,051,200, supported by slot 1,051,224. The 366-day prefix ends at 1,054,152 and publishes 1,054,080, supported by 1,054,104. Each publication needs 12 minutes of later native evidence. The 72 extra slots in the archive provide 36 minutes in total. Local execution time does not measure the time to include 366 or 367 calls on Ethereum.

Only the last transaction changes the application checkpoint. Each preceding transaction authenticates the next day's authority, even if the same people keep voting. The cost therefore grows with the number of days. Reusing already verified days avoids paying that part again.

Active weight drops from six to five while membership stays at six. From day 20,758 the test wallet identifiers yield an empty election. The protocol keeps the previous roster with its activity flags. This happens 355 times through the 366-day prefix. The [other history](roster-change.md) uses the canonical single-wallet identifiers and exercises removal.

The seventh handover realized epoch 2,490 at 2,493 and needed a second endorsement boundary at epoch 2,495. Its 17 signed frames used 10,623,660 gas and 62,148 input bytes. The next roster had five active units of six. Block height and slot matched throughout these runs. The code uses actual heights for history and actual slot time for elapsed time. These runs give no measured cost for skipped slots.

## What the measurements cover

The [reader and selector](../stock_windows/README.md) reconstruct each daily handover from native records. The [encoder](builder.py) hashes the ordered inventory of state proofs against the closed tip. It builds history proofs by actual height. Selected E descends from published A and separately from the origin of E's roster. E must be an ancestor of P, the actual parent of the block T that first realizes E. If A is the roster origin, the extra origin path is empty. The verifier checks the signed suffix from T through the first supported endorsement boundary H on the same day.

The relay program starts at genesis. It records the current roster and the next day's authority without moving `latest()`. At the halfway point a second local sender takes over. A new reader in the same process opens the pinned index, reconstructs the route and rebuilds the next payload from the on-chain origin. The program checks byte equality before delivery. This demonstrates a change of sender and reader. It does not simulate a process crash. The last call publishes the only checkpoint.

For every successful call the other sender resubmits the same bytes. Automatic tests also send an unprepared publication and, where possible, a second preparation without the first. Those two tests use a separate fresh instance. A failed delivery must revert with the expected selector in preview, mine with status zero, emit no events and leave both the query results and verifier storage root unchanged. The sender pays gas and uses a nonce. Read-only tests cover missing ancestry, a changed authority path, absent old rosters, unauthorized entry points and invalid call modes.

Each directory keeps `run.json` and the exact mined inputs under `transactions/N.bin`. The first two inputs are the constructors. Success and duplicate inputs alternate after setup. The separate refusals are in `negative/`. Each entry records the sender, nonce, destination, timestamp, input hashes, byte counts, raw log fields, gas and receipt fingerprint. The successful calls include the preview result. Failed calls include the expected revert selector. These are local receipts on chain 31337, with a 30 million block gas limit and 16 million per transaction.

The [audit](audit.py) decodes and canonically re-encodes the retained inputs. It checks state and block roots, histories, suffix continuity, roster commitments and totals, strict support threshold, event contents and delivery order. Signature and witness validation occur in the EVM. The local receipt report alone supplies no finality. The benchmark assumes native finality safety, an independently checked genesis and a validating honest signer among those counted for each endorsement. It does not execute the entire native state transition. It measures neither data availability nor the period for which a checkpoint remains trustworthy.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
