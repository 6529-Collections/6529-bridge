# TDH and Level at a checkpoint

**Fixture only.** The [Rust example](../../standing/standing_export.rs) checks synthetic state against its own app roots. The [daily reader](../../standing/daily.py) opens two wallet lists under fixed cycle roots. Neither establishes finality, daily agreement, the Ethereum cutoff, asset ownership or eligibility. The [reference file](../../fixtures/r19/standing/reference.json) contains no accepted block. Its snapshots stand apart from the identity replay.

Each entry in `proofs` contains two validator StateProof v1 encodings. The first entry covers the complete group at synthetic height 1. The second covers the rollover at height 3. For each entry, `metaProof` and `dayProof` verify against the same fixed blockRoot. The Rust example decodes both proofs, checks the state paths and rejects a changed tdhExportHash. The header fields hash is synthetic. Unused commitment fields, including the schedule root, are zero. These heights serve as test labels and establish no ancestry.

## Claims supported by the reader

Start from one accepted block. Check the source network, rule schedule, rule version, state height and native time in its StateCommitment v2. Bind all state proofs to that block root and the expected key. A current query also needs the latest acceptable finalized state, a maximum age and the expected applied cycle. A historical query names its own block and cycle.

| Claim | Evidence at that block |
| --- | --- |
| Applied day | Open Meta (0x0001) for tdhCycleCurrent, a u32. Zero means no applied day. Open TdhDay (0x0d03 followed by the day as big-endian u32) under the same app root to obtain the daily header. |
| Wallet TDH | Open the requested address in the daily wallet list. Use walletTDH, a u64. |
| Consolidated TDH | The same leaf gives the daily cluster ID (cid), identityTDH (u64) and cluster size (u8). Count the cluster once. A leaf alone says nothing about who controls the other wallets. |
| Principal TDH | The validator derives a u128 cap from the daily leaves and the complete current binding list below. Rule 19 has no state key for that result. This fixture provides no Ethereum proof of the calculation. |
| REP and NIC | Open RatingTotal (0x0704) for principal target kind 1, principal ID, matter and category. Aggregate REP uses matter 1 and 32 bytes of ff. NIC uses matter 2 and 32 zero bytes. |
| Level | The validator derives a u16 from aggregate REP and principal TDH. Rule 19 has no stored Level, Level rule or Level cycle to open. The API answer carries no proof of those fields. |

Keep the signed i128 sum and u64 count from the validator's RatingTotal. The draft export's i64 and u32 fields would truncate them. Aggregate REP counts ratings across categories, so one rater can appear more than once.

### Open a daily export

At [validator bd0c606](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318/crates), see chain-exec/src/daily.rs and tdh.rs, chain-block/src/frame/commit.rs, and chain-tx/src/hash.rs. The latest tdhExportHash commits to the applied cycle root. Before the first day it is zero. The accounting root stays zero. For an earlier day, prove the cycle root at its applied index under tdhExportAcc, the ordered list root tagged 6529.TdhCycleAcc.v1. The validator prunes old day records. A historical wallet opening alone cannot establish historical bindings, REP or Level.

Use Ethereum Keccak over static ABI words. The first word is Keccak of the ASCII tag. For 6529.TdhCycleRoot.v1 the next word is DAILY_NETWORK_ID, the daily validator network even on a different block network. Then encode these twelve fields in order.

```text
cycleDay u32       boundary u64       tdhRuleId bytes32
cutoffNumber u64   cutoffHash bytes32 cutoffTimestamp u64
walletRoot bytes32 walletCount u32    identityCount u32
totalTDH u64       tokenRoot bytes32  tokenCount u32
```

Boundary and cutoff time use seconds. TdhDay also stores roots and counts for changes, pairs and actors. Only the state record covers these extra fields. Check the requested day and TDH rule independently of the root.

Each 6529.TdhWalletLeaf.v1 hashes the address, cid (bytes32), identityTDH, walletTDH and cluster size in that order. Sort by ascending unique address. Hash adjacent pairs under 6529.MerkleNode.v1 and promote an odd last item unchanged. Hash the list length as u64 and the top under 6529.TdhWalletRoot.v1. The empty top is zero. Verify the length against the daily u32 count. This reader checks the whole list. A compact reader would need an indexed path and, for absence, adjacent ordered openings or the appropriate end of the list. Missing evidence stays unavailable.

### Follow the wallets

Open Principal (0x0101) for status and its u8 wallet count. Open each BoundAt (0x010a, principal ID, u8 index starting at zero). Match each AddressBinding (0x0102, address) back to the same principal and index. Reject repeats. The daily leaf supplies the cluster at that cycle. A binding's recorded cid can differ.

The validator's ratings/cap.rs visits each distinct cluster once. For up to 16 members require exactly the declared number of distinct leaves for that cid with consistent totals. A full group contributes identityTDH. A partial group contributes the lesser of its own wallet sum and `floor(identityTDH × own / all)`, where all sums every wallet in the group. A zero denominator contributes zero. Keep the product wide. Above 16 members each bound wallet contributes only its own walletTDH. A wallet proven absent contributes zero. Never add a consolidated total to a cap.

| Synthetic state | Principal A cap | Principal B cap | A Level | B Level |
| --- | ---: | ---: | ---: | ---: |
| A holds 60 and 40 together, with REP 200. B holds a separate 12 | 91 | 12 | 4 | 0 |
| A receives a new aggregate REP of −55 | 91 | 12 | 1 | 0 |
| The wallet with 40 leaves A | 54 | 12 | 0 | 0 |
| That wallet joins B | 54 | 48 | 0 | 1 |
| Day 2 raises the cluster to 125. Each share stops at its wallet sum | 60 | 52 | 0 | 2 |

The split assigns 54 and 36 of 91. Rounding leaves one unit unused. B has no REP record. Only proven absence lets the validator use zero for the Level input. In levels.rs, inputs_now reads the active day. Calling inputs_on_day against later state still uses the later bindings and REP. The validator converts TDH to i128 with saturation and saturates the sum. A negative score gives Level 0. Scores 24,999,999 and 25,000,000 give 99 and 100. Scores 25,999,999 and 26,000,000 give 100 and 101.

## Proposed Level export v1

Reserve a new app-state family keyed by the 32-byte principal ID. The family number and activation height remain open. After the native family and schema header, encode three big-endian fields in ten bytes. The fixture's proposedPayloadV1 illustrates only these bytes.

| Field | Width | Meaning |
| --- | --- | --- |
| level | u16 | Validator result after all relevant writes |
| levelRule | u32 | Version of the Level function, with 1 a fixture placeholder distinct from the block version and TDH rule ID |
| levelCycle | u32 | Applied day used for the calculation |

Keep TDH in the daily export. A compact principal cap would require a separate decision on proving the validator calculation. Keep ratings in their native records. A consumer must require a proof for this new key, a supported rule, the expected cycle and a separate active status proof. Reject stale, absent and unknown records. Never infer a stored zero.

* For REP writes, reductions, binding changes or merges, update each affected principal in the same block or delete its old record before deferring work. Include both sides of a move. Deduplicate pending work and recompute from the latest state when processing it.
* On day rollover or a Level rule change, reject old tags immediately. Scan principals in deterministic order with a committed cursor and a bounded work budget. A new rollover supersedes old queued calculations. Before the first applied day, leave the record unavailable.
* Before activation, replay the last old block and first new block. Check unchanged preactivation roots, missing records during backfill, restart from the cursor, repeated changes during scans, rule and cycle mismatches, merges, removal and the score boundaries above. Compare every new record with the validator at the same state.
* Measure writes, tree growth, proof bytes and work per block at maximum binding count and under sustained rating changes. Existing cap reads charge 1,000 work units per bound wallet in rating paths. Price this new work separately, including invalidations. Require the measured queue to drain within the agreed cycle budget before activation. No such budget or activation test result exists here.

## Reproduce offline

Run `python -B -m unittest -v standing.test_standing` at the bridge root with the repository dependencies. The tests check the two fixed roots, their accumulator, split arithmetic, rejected inputs and Rust answers.

For a byte comparison use a disposable copy of the pinned validator with its locked dependencies cached. Copy standing/standing_export.rs into crates/chain-exec/examples/. Set BRIDGE to the bridge checkout. From the validator checkout run the following commands. The example reads the file by default. Append `--write` only to regenerate it.

```sh
cargo +1.96.0 run --offline --locked -j 2 -p chain-exec --example standing_export -- "$BRIDGE/fixtures/r19/standing/reference.json"
cargo +1.96.0 test --offline --locked -j 2 -p chain-exec --lib -- levels::tests ratings::cap::tests
```

The exporter selects the local Rule 19 profile with network byte 07 repeated 32 times. It seeds day records and rating totals directly, runs native binding helpers and checks each input TreeProof against the snapshot's app root. The cutoff, token root, cluster IDs and lists are synthetic. The example skips block production and attestation. The JSON uses decimal strings for 64-bit and wider amounts and daily timestamps. The proof metadata uses small integers for height and nativeTime in milliseconds. Its storedLevel and principalTDHCommitment fields remain null.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
