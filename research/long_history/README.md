# Reproduce a long native history

This offline experiment follows a dormant bridge reader while the source chain keeps producing blocks. It uses a single synthetic network, `long6529a`, and six equal-weight validators. The public test data cannot authorize a transfer or establish live finality.

The [starting commitments](anchor.json) fix the network, genesis, release, first roster, daily inputs and test verifier before the first block. The [archive checks](audit.py) pin the signed history, leaf stream, finalized record list and stable contents of each snapshot. The signed histories stay outside Git. Obtain the public synthetic archive from the experiment owner and keep it separate from any node directory.

## Check an existing archive

Run from the bridge root with the bridge Python environment. In these examples `archive` is the directory containing `BOOTSTRAP.json`, `genesis`, `days`, `rows/profile.json` and the chosen snapshot. The checker reads files only. The small tests also run without any archive.

```sh
python -B -m unittest -v research.long_history.test_history
python -B -m research.long_history.audit archive month
python -B -m research.long_history.audit archive year
```

The checker verifies every signed block's recorded bytes against the history pin. It recomputes header roots, parent links, slot times and transaction history leaves. It checks each day's roster against the first six accounts and keys. It matches votes to the prior slot, head, target and roster, TDH applications to the public day files and finalized records to the selected blocks.

The checker also compares every sampled prefix with its digest. The year check includes a separate check of the entire month as a prefix. The snapshot digest covers all names and file hashes, including roster lists and state proofs. The checker serializes tip JSON with sorted keys and compact separators after removing the measured runtime and peak memory. It relies on independent native execution and the destination verifier for signature, state and proof validity.

## Repeat the native computation

The explicit generation command also requires the original packed `blocks.bin`. Its checksum is fixed in both Python and Rust. This fixture uses a public test label to derive six disposable BLS keys and six test wallets. A replacement network, new campaign or changed duty needs a different test label and separate authorization. Never fund these accounts.

Use Python 3.12, local Git history with Validator revision `756669ad3bce2bfc89af45da0f9fca295fac6674`, Rust 1.96.0 and the locked dependencies already available offline. Set `validator` to the local repository and choose a new output directory. The command builds a temporary copy and removes its synthetic duty records with the temporary directory. It never starts a node or imports credentials.

```sh
python -B -m research.long_history.run --synthetic-long6529a --validator validator --reference archive/month/blocks.bin --snapshot month --output regenerated
python -B -m research.long_history.audit regenerated month
```

For the longer run, select `--snapshot year`, provide `archive/year/blocks.bin` and use a separate new output directory.

Before signing, the generator reads the exact archive into memory and checks its hash. It recreates the network-bound test authorizations and possession proofs, checks the bootstrap, then compares every assigned proposer, RANDAO epoch, vote, daily attestation and proposal root with the original messages before the corresponding duty. Each regenerated signed block must equal its archived bytes. The Validator checks that block through its engine and fork choice. The generator publishes only the public files after the archive check passes.

## Observed history

The original run generated one continuous history and saved the month as a prefix. The portable generator reproduced all 8,952 month blocks byte for byte. Both snapshots passed the read-only checks. The year has had no second signing run.

| Observation | Month | Year |
| --- | ---: | ---: |
| Complete days before the extra 24 slots | 31 | 366 |
| Signed blocks | 8,952 | 105,432 |
| Last finalized height | 8,936 | 105,416 |
| Finalized records from epoch 2 | 1,116 | 13,176 |
| Votes | 6,714 | 79,074 |
| Daily rosters including the starting day | 32 | 367 |
| TDH applications | 31 | 366 |
| Aggregate attestations | 27 | 362 |
| Sampled tips | 37 | 374 |
| Full rows | 440 | 4,482 |
| State openings | 148 | 1,496 |
| Packed signed bytes | 7,404,128 | 87,210,508 |
| Elapsed seconds from first generation | 189.526 | 2,353.714 |
| Peak working set in bytes | 36,728,832 | 223,948,800 |

The original process measured time and memory up to each terminal block. Time includes native execution, file writes for signing duties and evidence generation. The year also includes closing the month. These measurements exclude initial setup, the independent replay and any destination work.

## What the dates mean

Rule 1 starts on protocol day 20,746. A new rule activates at each midnight through rule 18 on day 20,763. The native schedule retains the last entry afterward. The source uses 300-second slots, eight slots per epoch and 288 slots per day. The roster fix begins at slot 264. A vote updates validator activity and renews the lease. These unbound wallets have one day of activity and seven days of lease. There are no rating transactions.

Each synthetic daily TDH input gives all six wallets one unit each. At slot 52 of the day the block applies that input. From rule 5 onward the block also carries the native aggregate attestation. The identity import is empty. The Ethereum starting point and day cutoffs are synthetic. There is no evidence of Ethereum finality here.

For a selected checkpoint at epoch E, the block starting E+2 records E as finalized. The signed block starting E+3 completes the evidence and at that point E+1 is finalized. Each endpoint therefore needs 24 more slots. The last blocks remain tentative. Each snapshot keeps every signed block, the native history leaves, all roster lists and finalized records, and a subset of full rows and openings for the sampled transitions.

A native node taking a release checkpoint still needs a checkpoint younger than six days on this profile. The reader experiment measures the work of following intervening transitions. It cannot justify a Validator restart from a stale checkpoint or a new trust decision.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
