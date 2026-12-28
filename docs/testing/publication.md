# Test checkpoint publication

The [publication test](../../research/indexed/publication_mutation.py) checks what applications read and what the final transaction emits after the verifier accepts a proof. It catches mistakes such as leaving a stale checkpoint in storage or telling an indexer the wrong sender.

Use the [local verifier prerequisites](../../research/indexed/README.md#run-locally). Run these commands from the repository root.

```sh
python -B -m unittest -v research.indexed.test_publication_mutation
python -B -m research.indexed.publication_mutation choice
python -B -m research.indexed.publication_mutation cached
```

The runner rebuilds the original contracts and checks the expected hashes, gas and state. A second unmodified run checks the final receipt and public reads. It then builds ten separate copies of the gate in memory. Each copy changes one write or event field at height 304. The runner starts a fresh Anvil chain for every copy and submits the same synthetic proof packets for heights 296 and 304. One account prepares each update and another confirms it.

| Observation | Deliberate mistake |
| --- | --- |
| Update count | Keep the previous depth |
| Pending claim | Leave the completed claim pending |
| Historical publication time | Omit the latest entry |
| Slot and native time | Retain the old slot or the old time in separate runs |
| Rule and verifier version | Store zero in one field at a time |
| State root | Retain the previous state root |
| Final event | Report the previous height or the gate as the sender in separate runs |

Only the expected change in the final readout or event after two successful deliveries counts as a detection. A compiler error, timeout, failed transaction, unrelated mismatch or missing result fails the run. A difference in gas or bytecode alone earns no credit.

The runner fails if either profile misses any of the ten mistakes. The score measures these specific publication checks. The test keeps the original proof logic, grants and authorization rules intact. It gives no score for cryptographic correctness, other source changes or other histories.

[Documentation](../README.md)
