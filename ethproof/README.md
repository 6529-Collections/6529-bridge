# Ethereum finalized log verifier

This offline Python implementation checks a real historical Ethereum log and synthetic bridge events through the same verification function. It authenticates the Ethereum source under Ethereum's BLS12-381 sync committee assumption. **It provides no post-quantum guarantee for Ethereum consensus.** It cannot move funds or authenticate live bridge traffic.

The [checkpoint payment model](../research/paid_relay/PAYOUTS.md) needs a finalized Ethereum header before 6529chain can check a delivery. The historical log here demonstrates the header and receipt checks on a different event. The local payment demo supplies its own test header.

## Reproduce

Use Python 3.12 with [these dependencies](requirements.txt) in a virtual environment. Run from the bridge directory. The basic replay uses [bundled public beacon data](beacon-26193566.json.gz). The optional extended command compares the bundle to a local checkout of [6529 Validator at bd0c6069](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318). Set `$validatorCheckout` to that directory. Use Git with support for `--no-lazy-fetch`. The checker reads the pinned objects offline. It can also read the original 0.31.11 revision if the public commit is absent. Both revisions contain identical JSON fixtures in the two directories below.

```powershell
python -B -m unittest -v ethproof.test_ethproof
python -B -m ethproof.historical
python -B -m ethproof.historical $validatorCheckout
```

All 12 unit tests passed. Both historical commands passed. The optional `--finalized-only` flag skips the five additional receipt tries and does not require the trie package.

## What the historical test established

[The historical checker](historical.py) pins a beacon root at slot 15,409,152 and Ethereum's genesis validators root from the [validator fixtures](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318/crates/lightclient/tests/fixtures). It replays three updates across committee periods and a finality update. Skipping either required transition fails. All times below are UTC in 2026.

| Observation | Result |
| --- | --- |
| Pinned checkpoint | Oct 11, 15:50:47 |
| Historical local clock | Oct 14, 22:11:47 at slot 15,432,657 |
| Finalized beacon slot | 15,432,576 at Oct 14, 21:55:35 |
| Finalized execution block | [26,193,566](https://etherscan.io/block/26193566) |
| Receipts root | `0x9411adf00e9c5376833260350299463453289e2215213e15768888a88ce18cd2` |
| Successful type 2 receipt | Transaction index 405, receipt-local log 5, both zero-based |
| First rejected clock under the pinned age limit | Oct 27, 08:41:59. The Dec 11 stale-anchor check passed. |

A read-only `eth_getBlockReceipts` query to the [public dRPC endpoint](https://eth.drpc.org) supplied 411 receipts for that block. Rebuilding the trie produced the receipts root authenticated by the beacon proof. The retained [4,312-byte witness](receipt-26193566.json) includes only six trie nodes and two indices. Its event has a numerical indexed argument of 56 and empty data. The checker verifies the log digest against a fixed expectation. This is an unrelated public event, independent of any 6529 bridge deployment. The historical trust anchor comes from a pinned reference fixture. Its original selection is an external assumption.

In a separate check the script rebuilds five historical tries from the validator's [execution fixtures](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318/crates/ethverify/tests/fixtures). All 776 receipt encodings across legacy and types 1 to 4 reproduce the recorded roots. Inclusion and log extraction match 2,697 logs across 475 log-bearing receipts. These five roots are comparison vectors only.

## Verification contract

1. Supply `verify(proof, anchor, current_slot)` with a locally pinned `Anchor` and trusted clock. The proof supplies neither. The external encoding is UTF-8 JSON bytes capped at 2 MB with duplicate-key rejection. A dictionary input exists for in-process tests. Malformed witnesses raise `ValueError`.
2. [Beacon verification](beacon.py) reconstructs the bootstrap header and authenticates 512 committee seats at SSZ generalized index 86. It requires at least 342 participating seats, a valid aggregate BLS signature over the fork and genesis domain, a finalized checkpoint at index 169 and the execution payload at index 25. Committee rotation requires a prior authenticated next committee at index 87. No optimistic or forced updates. See the [Altair protocol](https://ethereum.github.io/consensus-specs/specs/altair/light-client/sync-protocol/). See also the [Deneb execution checks](https://ethereum.github.io/consensus-specs/specs/deneb/light-client/sync-protocol/) and [Electra generalized indices](https://ethereum.github.io/consensus-specs/specs/electra/light-client/sync-protocol/).
3. Optional intermediate headers walk backward from the finalized block. Each step checks the beacon parent root, execution parent hash, adjacent execution number, decreasing slot and execution SSZ opening.
4. [Receipt verification](receipts.py) opens the [Merkle Patricia trie](https://ethereum.org/developers/docs/data-structures-and-encoding/patricia-merkle-trie/) at RLP(transaction index). It checks the successful [typed or legacy receipt](https://eips.ethereum.org/EIPS/eip-2718) and returns the exact emitter, topics, data, location and finality identifiers. The [native model](../native/ledger.py) separately pins emitters, event format, domain, checkpoint and replay state. Log inclusion alone grants no credit.

## Scope and remaining work

The verifier follows a bounded Fulu profile, with epoch range [411392, 502988) frozen to the [Validator configuration](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/lightclient/src/config.rs). A bootstrap older than 3,532 epochs fails even if intermediate updates are available. That fixed [weak-subjectivity](https://ethereum.github.io/consensus-specs/specs/electra/weak-subjectivity/) bound assumes at least 8,388,608 ETH active. The code cannot measure active balance. It supports up to 16 updates, 128 ancestors and 64 KiB per trie node. It rejects some valid boundary-straddling committee updates and large receipts. These limits can prevent delivery.

The trust model includes an independently selected recent checkpoint, a reliable clock, Ethereum's honest sync committee assumption, validator key registration and execution validity. The code checks finalized headers under that model without replaying the Ethereum state transition or verifying every validator vote. SHA-256 SSZ branches and Keccak receipt proofs do not protect against a forged BLS finality claim. Production would need persistent consensus-owned light-client state, a reviewed fork schedule, freshness and conflict rules, tested resource limits, durable replay protection and a decision on Ethereum signature risk. There is no operator-supplied recovery root in the ledger.

[Fixture generation](fixtures.py) uses a separate genesis domain and 512 publicly reproducible dummy keys. It creates signed header and trie witnesses, including multiple event blocks under one finality update. Synthetic header fields and execution hashes stand in for a chain and are unsuitable for real value. The native model exclusively accepts this test profile. Historical verification is a separate read-only command.
