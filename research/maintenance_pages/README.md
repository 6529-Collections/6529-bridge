# Resume a local history capture

This offline consumer covers two sealed synthetic Proofnic histories. They span native rules 1 through 18 on the 300-second clock. No command calls a Validator or a network. The test runner reads recorded responses through a callback and simulates the clock.

## What the consumer checks

The [consumer](__init__.py) pins the network, genesis, each record, each signed block stream and the two support streams independently of the transport. Each stream digest uses SHA-256 over each block's four-byte big-endian length followed by its original bytes, in order. A block root binds the header fields. The stream digest also covers the signatures and body bytes.

The consumer checks every parent link, block height, increasing slot, rule, context and header framing. At each endpoint it checks the complete signed header, state hash and block root against the frozen record. `check_ancestor` checks height 1895 in the later capture even though the page covering that height reports the local record at 4911. It never rewrites that page to report 1895.

The first archive ends at 1895. Its support extends through 1911. The second archive ends at 4911. Its support extends through 4930. The consumer checks both continuations separately and never copies old support into the finalized pages. The 19 newer support blocks remain in two separate responses. The consumer does not verify BLS, run native consensus or establish remote finality. A native verifier still needs to check the resulting evidence.

## Replay the sealed responses

Run from the repository root with the project Python environment. On Windows use the verified hidden launcher and capture both streams. Set `CAPTURES` to the external directory containing `nic-04` and `proofnic-01`. Each contains `record.json`, `pages.jsonl` and `support.jsonl`. Use fresh external output directories on a volume with more than 19.75 GiB free.

```text
python -B -m research.maintenance_pages.test_consumer CAPTURES
python -B -m research.maintenance_pages.rehearse CAPTURES ALIGNED_OUT
```

The first 118 old pages contain 1888 blocks. The next old page has seven blocks. The newer capture has a full page at 1889. The aligned replay checks all seven overlapping blocks byte for byte and uses that new page in full. It retains 118 pages and reads 189 more.

For a resume starting at height 1896, supply an independent sealed `RESUMED` file containing all 119 original lines followed by the fresh responses. `SHA256` covers the entire resumed file. The code does not synthesize the first missing response by splitting an overlapping page.

```text
python -B -m research.maintenance_pages.test_consumer CAPTURES RESUMED SHA256
python -B -m research.maintenance_pages.rehearse CAPTURES RESUME_OUT --extra RESUMED --digest SHA256
```

The outputs keep the record and JSONL lines byte for byte. `summary.json` reports retained, fetched and support counts separately. The runner publishes a complete directory only after all checks pass.

## Measured capture sizes

Both paths request 189 history pages and two support pages. Starting at 1896 saves seven block transfers and 12591 bytes without reducing the number of commands. The older retained data and every fresh response keep their original record and tip fields.

| First new height | Old lines | Old bytes | Fresh blocks | Fresh bytes |
| --- | ---: | ---: | ---: | ---: |
| 1889 | 118 | 3371962 | 3023 | 5404912 |
| 1896 | 119 | 3386862 | 3016 | 5392321 |

The sealed resume file for the second row has SHA-256 `1c99368cf2fe6c4be866a8cae0a1248880cc8c5d00686994255e641aaf5ff340`. The rehearsal reads the target record and the two separate support responses from the pinned `proofnic-01` capture. Only the history lines come from the resumed file. The simulated duration assumes 25 milliseconds per response.

## Callback contract

Pass `Reader(fetch, deadline)` and the original archive to `resume(previous, target_record, reader)`. The target is the original JSON record in bytes. Both the overall deadline and the callback deadline use the same monotonic clock. The callback receives `fetch(first_height, count, deadline)` and must enforce its own time limit. It returns one complete JSONL line in bytes, including the newline. Each request asks for at most 16 blocks. The reader gives a command at most ten seconds and rejects late results.

The first request waits at least 1.09 seconds after reader creation. Every later request waits at least 1.09 seconds after the last command finishes. Only `TemporaryUnavailable` permits a retry. The default permits one retry and the maximum is two. Start with a fresh reader after the preceding operation finishes. The consumer tracks attempts, retries and progress in `reader.status`. It returns no partial archive on failure.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
