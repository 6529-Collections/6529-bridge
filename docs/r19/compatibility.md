# Rule Set 19 compatibility decisions

Use [r19-local-v1](../../r19/manifest.json) for offline fixtures only. No deployment or independent starting checkpoint exists here. A matching root establishes agreement on bytes. A consumer still needs authenticated finality and an explicit application policy before relying on a fact.

- [Reproduce the comparison](#reproduce-the-comparison)
- [Release and test rules](#release-and-test-rules)
- [Ethereum verification of native records](#ethereum-verification-of-native-records)
- [Contract choices for the local tests](#contract-choices-for-the-local-tests)

## Reproduce the comparison

From the bridge root, with Python 3.12 and a local checkout of the [public validator](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318) beside it named `validator`, run

```sh
python -B -m unittest r19.test_manifest
python -B r19/check_manifest.py --validator ../validator --fixtures
```

The checker decodes ScheduleFile v1 from `crates/chain-node/release/schedule.bin`. It checks the revision, file digest, activation slots, UTC dates, bridge parameters and empty listings. The fixture check compares selected domains, clocks, roots, roles and event boundaries. It does no consensus replay or signature verification. Omit either option to skip that comparison.

### Applicable version by rule

* The manifest pins the bridge at `c632e8f` and validator at `bd0c606`. Use the validator for native bytes, execution and settlement. All Rust paths below start under its `crates/` directory. Read `chain-tx/src/versions.rs` for the operation table and `chain-tx/src/network.rs` for the separate proposal action list.
* Both the archived validator at `69c24f4` and public validator identify chain-node as 0.31.18. The schedule binary, StateProof module, R19 action codec and handler, NETWORK operation handler and outbox settlement module matched byte for byte. Differences in the FFG, bridge, level, rating cap and transaction outbox modules disappeared after removing blank and full-line comment lines. This comparison covers selected files only.
* The archive's SPEC_PIN starts with `0cd69745`. That object was unavailable in the design checkout. Compare chain-spec 1.25–1.27 and tx-catalog N3 and N4 at `9af86e7` as design inputs. Neither supersedes the missing revision. Full design parity remains open.
* Decisions at `2508c37` inform TDH and Level exports. The earlier I6529State and TdhGate at `88a6efa` illustrate checking the sender, pinning a cycle and counting one use per consolidated account and action. A consolidated account ID cannot stand in for a principal ID. The public validator and these fixtures suffice to run the checks above.

## Release and test rules

The bundled release schedule has 19 entries. Rule 19 starts at slot 110880 on 22 December 2026 UTC. The slot lasts 30 seconds, an epoch takes eight slots and maxRosterKeys is 13,796. The release names Ethereum chain 1. Both register selectors are zero. All 32 Ethereum listing slots and all eight pairs of bridge parameters are empty. Capacity is three bridge lines with one contract each. These are file contents. They establish no live activation.

| Native surface | Selection and remaining requirement |
| --- | --- |
| LOCK, BURN and REFUND | The version 18 bridge operations persist in version 19. LOCK and BURN require a wallet with zero principal. A usable asset line and a LIVE closed register must exist. CLAIM (1303) remains reserved. |
| NETWORK | Proposal create, approve and execute use version 2. The joint rule can select CALL, VOID, LIMIT_LOWER, LINE_SET and LINE_MOVE v1 inside proposals. REGISTER_END has a handler but only the draft profile lists it among these actions. |
| Wave | The release sets deliveryOpen to 1. DECISION needs a LIVE open register. A Wave issuer cannot authorize a NETWORK call. |
| Other entries | RELEASE has a kind number and no path in this exercise. MIRROR_MINT needs the separate role 8 test profile. No Ethereum collection import or native stored Level proof is available. |

All fixture addresses in the manifest are test identities. The main fixture network repeats byte 07 thirty-two times. The earlier proposal to repeat `0x65` fails the draft profile in `chain-tx/src/rules/rule19.rs`. Local Ethereum execution uses chain 31337. The fixtures have separate histories even where addresses or heights coincide.

| Profile | Starting point and substitutions |
| --- | --- |
| Mapped history | The six-seat test starts on UTC day 20769 with one-hour slots and two slots per epoch. Both test entries start at slot zero. The schedule check reports an invalid rehearsal profile and 46 unset keys. |
| Checked schedule | A separate validator run uses all 19 entries, activating one per UTC day. It has no listed Ethereum lines. The contiguous replay starts at slot 432, height 8. |
| Checked NETWORK | A separate schedule lists open register 2. A signed Ethereum account proof and a NETWORK vote precede a single CALL. |
| Checked assets | A second Rule 19 entry at slot 456 introduces two asset lines. Signed transactions and synthetic Ethereum inputs produce a MINT and a WITHDRAW. |
| Identity API | The checked test schedule adds a draft entry one day after release entry 18. Each supplied header uses native time 1800000000000 plus 3600000 milliseconds per height. A head-only response can carry a valid proof. |
| Outbox | At height 100 and Unix second 1800000000 the handler test assumes NETWORK approval. Bridge line 1 locks currency and 2 represents escrowed ETH. Each uses 18 decimals, cap 1,000 and minimum one in base units. |
| NETWORK | This draft fixture starts at the outbox base time and height with a synthetic voter snapshot and an open register. Signed proposals and votes produce a different outbox. The seven-day native majority wait and the destination notice are independent. |
| Standing | Two supplied headers at heights 1 and 3 refer to cycles 1 and 2. The daily export domain differs from the chain network. Keep the day, rule and wallet or group scope together. |
| Wave | A direct handler call uses a seeded result and open register 2. A read-only consumer can observe a proved result. It cannot consume a delivery or spend funds. |
| Mirrors | Byte 01 repeated thirty-two times identifies a separate network. The role 6 register is line 1. Role 8 lines 2 and 3 use their number repeated over 20 address bytes. The fixture uses an 86,400 second window. NF6.13 proposes 604,800. |

### Mapped history with synthetic lines

The [mapped history](../../fixtures/r19/finality/history.json) uses a supplied roster and injects fixture state. The [asset proofs](../../fixtures/r19/finality/assets.json) open the same four entries at heights 2 and 4. Height 4 also includes identity and rating proofs. The checker compares their StateProof fields with the signed state words and the four entry IDs with the history. The bundled release does not authenticate that setup. NETWORK approval and line admission are assumptions.

The separate identity API fixture supplies its own header bindings. Require matching network, rule, schedule, height and block root before combining proofs. Neither a shared height nor a matching network ID joins histories.

### Checked schedule with signed transactions

The [identity history](../../fixtures/r19/checked-schedule/history.json) uses the validator's test clock and a separate synthetic genesis. The validator checks the full schedule. Its first slot starts on UTC day 20769. Each slot lasts an hour. Each epoch has two slots. The vote deadline is two minutes and the roster fixes at noon. Rule 19 starts on day 20787.

The checker compares the 19 declared rows against the ScheduleFile bytes, including parameters, activation times and program roots. It also checks the file digest, clock and line settings. The Ethereum input keeps chain ID 1 in this synthetic schedule. No Ethereum input, live listing, open register or asset route follows from that setting. The local EVM still runs on chain 31337.

Before the Rule 19 run, the validator builds a sparse history through height 7 at slot 120. Four synthetic daily TDH inputs and an empty identity import supply test data. The EVM replay begins after the gap. It relies on the pinned parent, randomness, prior justification, schedule and first roster. It cannot establish those inputs from the later signatures.

The test sets a 24-day activity window and a 30-day lease. All three daily rosters have the same six active entries and 540,000 total weight. Votes stop for slots 467 through 472. The announcement at slot 468 has yet to finalize at the next handover. Continuing with identical entries is a fixture assumption. It cannot justify accepting changed members or weights.

Two signed identity creations at slot 433 precede signed NIC and REP ratings at slots 434 and 435. A later update at 457 changes NIC from 31 to 30. The proofs at slots 456 and 458 refer to heights 32 and 34. Their first finalized observations occur at slots 464 and 466 respectively. The checker matches the transaction types, result codes and proof fields to those coordinates. Run the validator replay to establish execution.

The mapped and checked identity histories have different starting roots, schedules and execution assumptions. A signed identity or rating in this history gives no evidence for an asset line or NETWORK action in the mapped history. Keep both at fixture status.

### Checked NETWORK vote

The [NETWORK history](../../fixtures/r19/checked-network/history.json) shares the identity prelude, clock and roster. Its schedule changes three parameters. Entry 13 sets Ethereum chain ID 31337. Entry 18 lists role 6 at line 2 with rank one and share one. It also selects line 2 as the open register. The checker compares all parameter changes by entry and key.

At slot 436 the six test validators attest to synthetic Ethereum block 32. The test builds a state trie containing one account. At slot 437 a signed, fee-paying transaction submits its account proof. The registered code hash comes from the fixture. Neither the attestation nor the proof establishes Ethereum consensus.

At slots 440 through 442 the validator processes a proposal, six approvals in one transaction and execution. The outcome is one CALL with seven days of notice and a one-day window. The checker matches the register, proposal, votes and outbox entry proofs to the state at slot 442. The block at height 18 first appears as finalized at slot 450. The separate draft trace below uses its own proposal and clock.

### Checked asset lines

The [asset history](../../fixtures/r19/checked-assets/history.json) uses the same prelude. It has two schedule roots during replay. Entry 13 sets chain ID 31337. Entry 18 selects value register 1 and lists the register, gateway and escrow at Ethereum lines 1, 3 and 4. Each has rank one and share four. The test validators attest to synthetic Ethereum block 32 at slot 436. Three signed transactions pay to prove those accounts at slot 437.

The first schedule root applies through slot 455. At slot 456 the twentieth entry keeps version 19 and adds two bridge lines and their contracts. Each line has 18 decimals, a limit of 1,000 and a minimum of one. Line 1 names the gateway token and line 2 represents ETH. The checker compares the nine parameter changes with the identity schedule. The EVM fixture pins both roots.

A signed lock of 100 at slot 458 creates the first MINT. A separate deposit of 100 credits a native balance at slot 466. A signed transfer sends 40 at slot 467. At slot 468 a signed burn request sets aside 15 for withdrawal. The same block processes the MINT consumption and a gateway burn that returns 15 to a native holder.

The outbox at slot 472 retains the MINT leaf beside WITHDRAW. This checkpoint first appears as finalized at slot 480. At slot 482 consumption of WITHDRAW clears the hold and records 15 burned. The deposit balances end at 60 and 25. The last block at slot 490 finalizes the receipt at slot 482.

These events depend on the supplied synthetic Ethereum heads. The validator replay checks native execution. The EVM replay relies on the initial roster, prior justification and schedule pins.

## Ethereum verification of native records

The [legacy replay](../protocol.md) uses adjacent certificates, a control signature, and paired message and decision lists at nonce minus one. Its nonce and inclusive Unix deadline cannot encode a cumulative index, sequence, previous expiration, policy hash, register, typed issuer, notice, start or native proposal origin. Its account binds an expected return hash. The identity observation and synthetic asset model each use a separate transcript. Keep all three apart from the following proof paths.

1. **Checkpoint.** Follow `chain-exec/src/consensus/ffg.rs`. A target must exceed the configured fraction of the greater of X and the floor fraction of (W minus F). Epoch processing updates justification bits and applies four finalization rules to prior checkpoints. Inclusion or justification alone grants nothing. Use only the exact finalized block unless ancestry also has a proof. The initial anchor, roster weights, rules and validity of state transitions need independent authentication.
2. **State.** In `chain-state/src/commitment.rs`, State.v2 commits the network, rule, height, native milliseconds, epoch, application and registration roots, TDH commitments, Ethereum input, current and next roster, next roster height, cumulative outbox, transaction history and schedule. BlockRoot.v1 binds the header version, that commitment and the header fields hash. StateProof v1 (4114, version 1) carries the header binding, fields and tree opening. Verify the exact key and bytes against the accepted block. Unavailable evidence remains unknown.
3. **Identity.** Use `chain-state/src/keys.rs` and the account and rating codecs in `chain-exec/src/typed`. AddressBinding (0102, wallet) identifies the Principal (0101, ID). RatingTotal (0704) adds target kind, target ID, matter and category. For a person use target kind 1, NIC matter 2 with 32 zero bytes or REP matter 1 with 32 FF bytes for ALL. Preserve the signed 128-bit sum and unsigned 64-bit count. ALL can count two categories from the same rater. Distinguish absence from a present zero. Eligibility binds the caller and action to the same principal at the same root. No return event or authority over funds follows.
4. **Delivery.** The validator's `chain-tx/src/outbox.rs` defines OutboxEntry.v1. Hash the domain tag and ABI words in order. Each tag is Keccak-256 of its ASCII name. The entry fields are network, destination chain, zero-based index, issuer kind, issuer, policy hash, line address, sequence, kind, payload hash, notBefore, noticeSec, expiresAt, origin and register address. The cumulative OutboxRoot.v2 binds the count and tree top. Promote odd leaves unchanged. An empty list gives 32 zero bytes. Settlement can delete a pending record without removing its committed ID.
5. **Return.** A listed line reports an Ethereum log in the same transaction as the effect. Check address, topics, word widths and ordered coverage through the validator's Ethereum input. A direct handler invocation tests a later step. It supplies no independent Ethereum finality, receipt inclusion or proof of complete delivery.

| Record or payload | Source and destination | Native consequence |
| --- | --- | --- |
| CALL and VOID | NETWORK issues each entry with proposal ID as origin. OutboxCall.v1 binds from, target, code hash, value, zero mode, gas, calldata hash and previous expiry. OutboxVoid.v1 binds target index, sequence, ID and previous expiry. The account orders calls. | Role 6 Consumed names line, index, entry ID and relayer. The validator matches the issuing register and pending entry. |
| MINT and WITHDRAW | System issuer equals line ID. The transaction ID supplies origin. OutboxMint.v1 and OutboxWithdraw.v1 bind line ID, transfer number, recipient and amount. The gateway mints or escrow pays against the closed register. | Consumed ends the hold. A missing event allows expiry settlement only once delivered register coverage reaches the exclusive expiry. A changed register can leave value held. |
| Deposit and refund | Escrow role 4 reports Deposited with indexed sequence and five words for amount, recipient kind, recipient, deadline block and sender. DepositRefunded indexes the reference. | Credit once or store BridgeSkip. A matching refund retires the skip. |
| Return and destruction | Gateway role 5 reports Burned with indexed sequence and five words for action, amount, recipient kind, recipient and sender. | RETURN (2) credits the burner. DESTROY (3) has no beneficiary. Both asset roles report LimitSet with indexed limit and one value word. |
| Mirror and decision | The mirror path uses MIRROR_MINT, Consumed and role 8 NftBurned. DECISION binds a Wave, result and winners. W20 would require one use per result. | A burn enables native return under mirror rules. The Wave job can recognize delivery. Neither path uses the NETWORK account. |

The event wire format comes from `chain-tx/src/eth_lines.rs`. Consumed has one topic and four 32-byte data words. The other logs in the table have two topics. See `chain-exec/src/outbox.rs` for matching and coverage, `chain-exec/src/bridge.rs` for credits and holds and `chain-exec/src/jobs.rs` for Wave delivery.

## Contract choices for the local tests

The W numbers refer to chain-spec 1.27. E numbers refer to N3.5 and K numbers to N4.11. These choices define a test subset. Treat extensions as separate decisions.

| Requirement | Local interpretation | Difference or dependency |
| --- | --- | --- |
| W1–W4 | Use fixed code and limits. Emit exact ABI logs. Number deposits and burns from one without gaps. | K2 and K4 anticipate NETWORK changes and handovers. The local limits stay fixed. A synthetic listing cannot establish code provenance. |
| W5 and W19 | Require two Ethereum blocks between closed MINT or WITHDRAW events across all lines. Require four between open events. Use four for deposits or burns and eight for refunds. | E1 and K14 start at three closed consumptions per block. The fixture follows W5 instead. Open proofs add a local check beyond E1. |
| W6 and W7 | Credit the originating sender's address. DESTROY names nobody. Use a single transaction and exact receipt for the test ERC-20. | No standing approval, fee token, rebasing or NFT import. |
| W8 and W10 | Require proofs for BridgeContract (1603), BridgeLine (1601) and LIVE EthLine records (0E06). Enforce both starting blocks. The register uses the caller as line and records each line and index once. | E1, K16, K26 and K27 add successor mapping and two-register admission. Test only a first contract and its closed register. No successor or handover. |
| W9 | Verify destination, issuer, payload and register. Execute MINT or WITHDRAW in the half-open window. Consume atomically. Reserve refused ETH for the recipient. | With zero notice, the E3 condition adds no delay after acceptance. A failed token transfer must revert the consumption. |
| W11–W13 | Require cumulative mints at most native out minus refunded. The 18-decimal test wrapper has one minter. Separate return and destruction. | K11 adds a mint bucket. K9 also requests token permits. No wrapper permit claim here. |
| W14 and W15 | K15 agrees on a minimum of 50,400 Ethereum blocks from deposit. Refund the depositor once on a proven BridgeSkip (1606), or a head strictly above the deadline and seen sequence below the deposit. | Equality still permits credit. Missing evidence leaves the deposit pending. The native handler compares the EthInput (0E05) head against the emitted deadline. The escrow enforces the minimum offset. |
| W16 and W17 | Pay pro rata during shortfall, count nominal amounts and limit stock to five days of withdrawal capacity. | K18 and K19 agree. Multiple contracts sharing liabilities remain outside this profile. |
| W18 | Record finalAt as the Ethereum acceptance second for the exact root. Replays preserve it. A later root restarts notice. | The checkpoint interface requires proof of native finality for independent use. A supplied test time and header establish no such proof. |
| W20 | Reserve DECISION for a Wave result consumer. The W20 start is notBefore plus noticeSec. | N3 E3 counts notice from finalAt. Keep that rule for CALL. The local register for CALL and VOID grants no DECISION execution. |

### CALL timing and limits

The native validator floors block milliseconds to seconds. A NETWORK CALL requires at least 604,800 seconds of notice. Set expiry to the greater of the preceding expiry and `max(nativeSeconds, notBefore) + noticeSec + windowSec`. The destination checks both `now >= notBefore` and `now >= finalAt + noticeSec`. At expiry it refuses execution. VOID hashes the target index, sequence, entry ID and previous expiry. It inherits the target expiry and carries zero notice. E6 permits skipping an expired prefix or a contiguous cancelled sequence.

N3 and the public codec allow up to 2,500 inline bytes and 16 million gas. Empty inline data can leave the bytes to the relayer who must open the committed hash. The legacy account caps the payload at 4,096 bytes and gas at five million. The new fixture accepts a successful call with empty return data. Decide a token return policy before using it for token transfers.

### Remaining boundaries

* The published Ethereum input horizon is Unix second 1799971200. The later standalone fixtures can exercise handlers without fresh node attestations. The return-event test extends that horizon to 1801209600 and uses a two-block grid and one attestation interval. The release grid spans 32 blocks.
* The gateway and escrow tests supply independent admission proofs. The gateway uses a one-block grid. The escrow token variant replaces ETH with a six-decimal test token. A shared MINT ID, data hash or log can show agreement across tests. It cannot join two histories.
* Missing finality blocks every independent read and action. Missing line admission or ordered Ethereum delivery affects the corresponding return path. Missing principal TDH or stored Level affects only claims requiring those exports.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
