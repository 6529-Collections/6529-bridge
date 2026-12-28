# Rule Set 19 outbox fixtures

[These vectors](../fixtures/r19/outbox/vectors.json) test byte agreement at fixed roots. They cannot establish finality or authorize a payment. They use one cumulative outbox, separate from the paired lists in the [native replay](../replay/README.md).

## Reproduce

Run from the bridge root with the repository's Python requirements. The reader reconstructs every field from fixed inputs and compares the complete JSON bytes. It prints the decoded payloads in index order. Add `--full-block` to print all four proofs against the last root instead.

```sh
python -B -m outbox.reader
python -B -m unittest -v outbox.test_reader
```

For a fresh export use a clean, disposable checkout of the public 6529-validator at `bd0c6069bf03b4440a83034741d14a91654fd318`. Rust 1.96.0 and the locked dependencies must be available offline. Pass the checkout as the argument.

```sh
python -B outbox/rebuild.py "$VALIDATOR_SCRATCH"
```

The script temporarily adds two test modules to the checkout's `chain-exec` library. It runs the Rust assertions, compares the export with the fixture and restores the checkout. The optional `--write` flag replaces the fixture.

## What the test assumes

[The seed](bridge_seed.rs) uses `Rules::rule19_devnet` with network byte `07` repeated 32 times, Ethereum chain 31337 and source height 100 at 1800000000000 milliseconds. All four Ethereum lines start with synthetic LIVE records. The closed register, open register, gateway and escrow use bytes 01 through 04 respectively, each repeated 20 times. The validator checks both bridge settings with `make_line`. Each cap is 1,000 base units and each minimum is one.

The test calls rule handlers directly. It supplies wallet contexts, transaction IDs, approved proposal IDs, Ethereum heads and logs. It omits fee charging, signature checks, proposal voting, contract proofs and Ethereum consensus. The transfer of 40 uses the validator's balance helpers. The counter hash identifies the test runtime. The CALL carries the selector for `increment()` and no return hash.

## What the test checks

* Alice locks 100 test units. A separate deposit credits her with 100 escrow units. She transfers 40 to Bob, who burns 15 for withdrawal. The four entries in order are MINT, WITHDRAW, CALL and VOID. VOID names the CALL by index and ID.
* Each `payload` includes the tag and all words hashed into `dataHash`. The original call bytes appear in `callData`. Each proof opens the prefix ending with that entry. The CALL moves up unchanged at count three. The `later` proof opens it again at count four. Only the last root describes the full test block. The earlier prefixes have no separate block evidence.
* [The Rust test](vectors.rs) checks six event encodings through the handlers that process them. Each record contains the emitting address, topics, data, validator encoding and event leaf. Consumption settles each transfer once. A RETURN burn pays Bob 15 test units. The native lock and outstanding escrow credit each end at 85. A second deposit reaches the validator after its block deadline. Its refund removes the skip once.
* A separate branch assumes register coverage one second before expiry, then at expiry. The validator keeps both transfers pending at the first point and restores 100 and 15 units at the second. The test supplies the delivered timestamps directly.

## Ethereum receipt inclusion

[The receipt check](receipts.py) uses the two independent [Forge examples](../test/r19/ReturnEvents.t.sol). They each settle a single outbox entry at index zero. The escrow withdrawal therefore differs from the withdrawal at index one in the four-entry fixture above.

Run with the locked Python dependencies, Foundry 1.7.1 and a cached Solidity 0.8.37 compiler. The first command captures fresh logs. The unit tests use the [gateway](../fixtures/r19/return-events/logs.json) and [escrow](../fixtures/r19/return-events/escrow.json) captures. They restore [five other emissions](other_logs.json) to preserve the original positions without running Forge.

```sh
python -B -m outbox.receipts
python -B -m unittest -v outbox.test_receipts
```

The check groups Forge emissions by simulated block, in order. Each synthetic block has two type 2 receipts. Receipt zero has no logs. Receipt one contains every emission from the group. The receipt-local and block-wide log indices therefore agree. The check opens each of the 14 logs against its receipt trie, then compares the emitters, topics, data and positions of the nine logs from listed addresses with the validator captures.

| Example | Forge blocks | Logs from listed addresses | Separate beacon fixture blocks |
| --- | --- | --- | --- |
| Gateway | 100, 101, 102 | 2, 1, 1 | 101, 102, 103 |
| Escrow | 99, 100, 101, 102 | 2, 1, 0, 2 | 101, 102, 103, 104 |

The synthetic Osaka headers retain Forge heights and timestamps. The escrow trace fills its gap at block 101 with a synthetic block at Unix second 1800002000. Transaction envelopes, signatures, state roots and gas counts are placeholders. The header hashes at 102 pin these local examples. The gateway's earlier fixed proof used another header at 100. Replacing that header changes the Ethereum input and application roots even when the outbox entry stays the same.

The [beacon test](../ethproof/README.md) uses its own committee, clock and headers to verify the same receipt roots. It cannot finalize the Forge headers. A receipt opening proves inclusion relative to its root. It cannot establish that the source supplied every relevant log in a range. The local grouping assumes the captured calls were the only activity.
