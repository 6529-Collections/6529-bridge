# Identity proofs at fixed test roots

[The Rust test](main.rs) sends 12 requests per snapshot through the validator's in-process `/v1/proof/{key}?at=finalized&height=H` route. It opens no socket. The [vectors](../../fixtures/r19/identity/vectors.json) contain 60 StateProof v1 encodings and the Rust answers. These are fixed-root tests. The test supplies each header hash and marks a synthetic view finalized. An independent checkpoint verifier must authenticate the block root before a real read. Binding shows association and grants no signing or spending authority.

## Reproduce the bytes

Use a scratch copy of the public validator at `bd0c6069bf03b4440a83034741d14a91654fd318` with its locked dependencies already cached. In that copy create `crates/chain-api/tests/bridge_identity/`. Copy [main.rs](main.rs) and [state.rs](state.rs) there. Set `R19_IDENTITY_EXPECTED` to the absolute path of the bridge's `fixtures/r19/identity/vectors.json`. From the validator root run

```sh
cargo +1.96.0 test --offline --locked -j 2 -p chain-api --test bridge_identity
```

The test compares every byte. To export a new file instead, set `R19_IDENTITY_OUTPUT` to an unused absolute filename. The example uses a 32-byte network ID of repeated `07`. The validator checks its first 18 release entries plus the test-only `Rules::draft_entry()` one day after entry 18 under `Schedule::rule19_devnet`. The time in milliseconds is `1800000000000 + height * 3600000`. Each snapshot records its slot, rule, schedule root, block root and state commitment. The outbox is empty.

## Read a snapshot

Wallet labels A through D use 20 copies of hex byte `11`, `22`, `33` and `44`, respectively. Principal A uses 32 copies of `aa` and principal B uses 32 copies of `bb`. The fixture calls the native binding and rating update functions directly. It assumes the inputs and skips transaction admission, fees and consensus.

| Snapshot | Height | Expected result |
| --- | ---: | --- |
| initial | 4 | A and B share active principal A. C belongs to active principal B. D has no binding. |
| changed | 6 | Principal A's NIC falls from 100 to −1. |
| removed | 8 | Wallet B has no binding. |
| rebound | 10 | Wallet B now belongs to principal B. |
| limits | 12 | Synthetic width tests set A's NIC to the signed 128-bit maximum and REP to the minimum, both with the unsigned 64-bit maximum count. A has a version 2 founder flag. B is merging. |

The last row tests the codec separately. Its totals need not follow from the preceding ratings. For every row, match the requested key and height, check the network and verify the full `stateProof` against the trusted block root before reading `answer`. The test compares decoded bytes with the route's encoded value and fields. Never combine snapshots.

* `bindingA` through `bindingD` use AddressBinding (`0102`). `principalA` and `principalB` use Principal (`0101`). The binding's `boundCycle` dates that association. It gives no rating or TDH cycle.
* RatingTotal (`0704`) keys use target kind 1 and the principal ID. NIC uses matter 2 with 32 zero bytes. REP uses matter 1 with 32 `ff` bytes for ALL. The category examples use 32 `cc` bytes. Decimal strings preserve the signed sum and unsigned count.
* In the first four rows one rater gives 125 and 75 across two REP categories. `categoryA` counts one rating and `repA` counts two. `nicB` has two opposite ratings and a recorded sum of zero. `repB` proves absence and has a null answer.

## Missing evidence

The `failures` object tests three responses for the same NIC key.

* `missingHeader` returns a tree proof and a null state proof. Without the header binding this response cannot establish the block.
* `unavailable` returns HTTP 409 and `height_gone`. The node lacks the requested view. There is no answer.
* `headOnly` demonstrates that `pinned_views` in the validator's `chain-api/src/api_mode/routes.rs` can return the head despite `at=finalized`. The proof verifies at the newer head and fails against the earlier finalized root. Reject a head stamp and independently check finality even when the stamp says finalized.
