# NFT custody and return under Rule Set 19

## Decision on Ethereum collections

Keep imports closed. The [validator at bd0c606](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-tx/src/r19_bridge.rs) defines native export, return, reclaim and opening a bridge. No operation here imports an Ethereum collection. The design at 9af86e7 (NF6.12) reserves 0x1462 and 0x1463. The following proposal needs owner decisions and validator rules before any collection can enter custody.

### Eligibility and rights

* Start with synthetic contracts on chain 31337. Admit a collection only by explicit chain, contract, code, standard, token scope, vault and policy version. Require exact transfers in both directions. Reject unknown code changes, unsupported callbacks, unsolicited deposits and ambiguous batch items. An ERC interface or matching artwork alone gives no eligibility.
* Index each original by chain, contract and the full 256-bit token ID. Preserve that provenance across repeated deposits. Bind a single work and class to that key while any quantity remains outstanding. Preserve the link through retirement and permit exits. Refuse and refund incompatible new deposits. A unique ERC-721 has quantity one. Track ERC-1155 quantities by deposit and acquisition lot without inventing serials.
* Commit to the origin pointer and record the observed metadata digest, URI and observation block separately. Mark mutable media as such. Never confer native authorship, minting power, copyright, licensing, voting, redemption or royalty claims by custody. The proposal limits the holder to transferring or releasing the credited quantity. Any additional right needs a collection decision. An ERC-2981 quote alone cannot establish a claim, split, payee authority or exit.
* The validator needs an imported work type, issuance and fee rules, recipient acceptance, a policy for gifts and sales without a split, and a ban on native destruction and re-export of the claim. Define who pays for permanent records. Keep TDH-earning collections excluded until every calculator can apply the same adopted rule.

### Evidence and time

An import needs a listed vault, custody and release events, a final record of line admission and ordered log coverage. Commit the deposit sequence, Ethereum block hash, transaction and log position, batch item, depositor, intended recipient, asset key, quantity and deadline. Match the vault's actual balance change. Consume each item once. Keep unclaimed deposits pending until recipient acceptance or a proven refund to the depositor. A refund requires an explicit skip or past-deadline coverage proving the item can no longer receive credit. Missing evidence proves neither. Set limits for deposits and refunds. The vault must serve every pending claim before it can close.

A release would mark the quantity away and keep its history. Never burn it. Bind the release ID, recipient, quantity, deadline, register and backing deposit lots. Require proof of Ethereum execution before closing the native claim. Restore it only after proof of nonexecution through the deadline. Delayed acknowledgments leave the quantity unavailable.

For a daily calculation the validator would have to commit both chain boundaries, the rule version, cycle, identity bindings, accepted holdings, pending quantities and the last covered events. Assign a transfer at its executing chain's finalized position and time. Use transaction and event order for ties. Record the later confirmation separately. Never use relay time as acquisition time. Preserve age for a proven continuous owner, including a move between that owner's wallets. A new beneficial owner starts a new interval. The validator must decide lot allocation, identity changes, missing boundaries and treatment of incomplete days. The bridge cannot issue TDH.

### A synthetic edition

Consider three copies of a fictional ERC-1155 card, ID 71. Alice has held all three since day 1. The table records beneficial ownership at successive boundaries. The two copies deposited share an acquisition date. The vault always earns zero.

| Boundary | Ethereum outside custody | Native holders | Unsettled | In vault |
| --- | --- | --- | --- | --- |
| Before deposit | Alice 3 | None | 0 | 0 |
| Vault received two | Alice 1 | None | 2 | 2 |
| Alice accepted | Alice 1 | Alice 2 | 0 | 2 |
| Alice transferred one on day 5 | Alice 1 | Alice 1, Bob 1 | 0 | 2 |
| Bob requested release | Alice 1 | Alice 1 | 1 | 2 |
| Release observed, confirmation missing | Alice 1 | Alice 1 | 1 | 1 |
| Bob's release settled | Alice 1, Bob 1 | Alice 1 | 0 | 1 |

At the penultimate boundary Ethereum already records Bob as the owner of the returned copy. Its attribution waits for matching coverage on both sides. Each row counts three copies across the two holder columns and unsettled units. The custody column is a cross-check. Adding it to the total would count copies twice. A proposed daily rule would carry Alice's day 1 age and Bob's day 5 age through their own settled moves. Give nobody credit for the unsettled portion. Without covered inputs, report the result as unavailable. A synthetic vault test cannot establish any collection's eligibility.

## Native mirrors

The [native handler](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-exec/src/handlers/r19_bridge/nft.rs) and [event selection](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-tx/src/eth_lines.rs) define the fixture boundary. Role 8 requires seeded test lines. This history is separate from the fungible examples.

* The test clock uses the validator's NFT test setup with network byte 01 repeated 32 times, rule version 19, held money and operation version 1 for OPEN, EXPORT, RETURN and RECLAIM. The extension sets destination chain 31337. Register 1 has role 6. Lines 2 and 3 have role 8 for numbered and pooled assets. Addresses repeat the line byte 20 times. Bridge 1 has a window of 86,400 seconds. NF6.13 proposes 604,800 seconds. Use the actual fixture window.
* EXPORT removes available quantity and increases excluded quantity. A numbered unit keeps its serial and basis in native state. Serial zero names a pool. Its basis abroad starts at the holder's average times quantity. MIRROR_MINT is system kind 7 with sequence zero. Its payload binds issuer, transit number, slot, asset ID, quantity, Ethereum recipient, work, class, serial, manifest hash, rate and zero royalty address. A matching Consumed event moves the pending mint into the minted balance.
* A transfer between Ethereum wallets has no native holder update. The listed mirror reports NftBurned with indexed sequence and five data words for asset ID, quantity, recipient kind, recipient and burner. RETURN needs both the arrival and sufficient minted quantity. A partial return takes the floor of average pooled basis subject to the signed minimum. The pool loses the proportional basis share rounded down. A successful return records the current native time for the arriving units. A reclaim after confirmed expiry restores the saved ages of the holding, work and collection. Time alone cannot prove expiry.
* Kind 1 names a principal. Kind 2 names a wallet. An unbound caller can claim only as that exact named wallet. An active bound caller can act for the named principal or the identity currently bound to the named wallet, subject to the validator's succession check. The burner's bound identity can also claim at 2,592,000,000 milliseconds after the native block that applied the burn. Another burn for the same bridge, asset, recipient kind, recipient and burner adds quantity and resets that clock. The handler fixes this wait at 30 days. NF6.13 proposes an adjustable wait.

### Reproduce the fixtures

Use the bridge Python requirements, Rust 1.96.0 and cached validator dependencies. From the bridge root run the following with a clean, disposable copy of the pinned validator as the last argument. The [runner](../../mirrors/replay.py) inserts a [test module](../../mirrors/validator.rs) into that copy during compilation and restores the original file on exit.

```sh
python -B -m unittest mirrors.test_model
python -B -m mirrors.replay ../validator-scratch
```

The [model](../../mirrors/model.py) generates the [trace](../../fixtures/r19/mirrors/trace.json) for serial 17 and a separate four-copy export. Each starts at outbox index zero. The model credits wallet 6 and transfers one numbered unit or three pooled units to wallet 8. Wallet 8 burns the numbered unit, or burns one and then two pooled copies. The validator tests compare the asset ID, payload hash and entry ID, apply the model's events, and check native accounting. Wallet 7 takes one unit for the named principal. For the pool, the burner's bound identity takes two after the wait. One copy remains abroad and six stay with the original native holder. A burn before mint confirmation cannot unlock a unit. A separate branch tests reclaim with register coverage one second short of expiry and exactly at expiry.

These tests assume the listings, identities, Ethereum mint, transfers, event roots and register coverage. They exercise the validator handlers directly. They establish no signatures, authenticated checkpoints, Ethereum contract execution, collection support or TDH award. Connecting a mirror still requires the fungible demonstrations, a verified checkpoint, a closed register admitting kind 7 and an admitted mirror contract for each slot.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
