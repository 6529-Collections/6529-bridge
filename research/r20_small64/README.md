# A smaller Rule 20 verifier for 64 members

This local V27 experiment replays the signed [V26 pilot](../r20_fast64/README.md). It uses the same native blocks, weights, keys, finality checks, voting duties and two approved Rule 20 changes. The contract installs an ordered set of keys in two immutable data pages. The two pages serve all 22 days of the 64-member trial, including both later changes in weight.

Each transaction must fit **16 million gas and 125,000 input bytes**. The test uses zero value and chain ID 31337. It never contacts another chain. It grants no authority over real funds.

## Why the original installation fails

The Amsterdam interpreter charges 1,530 gas per new state byte. A new contract adds 120 bytes before runtime code. A new nonzero storage slot adds 64 bytes. The following V26 lower bounds omit all execution gas.

| Operation | State counted | Minimum state gas |
| --- | --- | ---: |
| Install the body reader | 12,932 bytes of code and one account | 19,969,560 |
| Install the controller with its evidence reader | 24,064 and 11,798 bytes of code and two accounts | 55,236,060 |
| Install the first 64-member roster | 448 new identity slots | 43,868,160 |

Each full V26 row stores a key ID, account, key length and four words of validated point data. [The audit](audit.py) checks all these identity words against the first installation. The bound omits daily weights, flags, ordering, array lengths and metadata. It suffices to rule out a 16 million gas installation. There is no valid V26 Amsterdam update price from an empty deployment under this cap.

[The original first creation](legacy.py) ran out of gas under the same Amsterdam cap. The interpreter retained no contract.

## Deployment and pages

[The builder](build.py) takes [pinned sources](pins.json) from the original closed build. The controller and permit now require version 27. Changing the version also changes the archived observation commitment. The selected root, state, realized target, support, terminal and signed calldata must match V26.

The lab creates ten helpers and one controller at fixed addresses derived from the local deployer's first eleven nonces. The controller requires the expected chain, address, genesis, body, proof and permit addresses and the commitment to the ten runtime hashes in deployment order. Module order is fixed. There is no administrator or upgrade function.

* R20Body and TxGate check the original body and transaction encodings. R20Evidence and SigGate verify the native proposals, reveals and votes. R20Proofs retains the original runtime.
* PairPermit checks the two native openings for a weight change, including their activation and observation version. Tables handles full installs and reuse. Window, Sign and Checks handle the participation window, proposer selection, votes and finality.
* The controller and those four storage modules inherit one layout. Every delegate call encodes a specific selector and targets a constant address. The module code requires execution in the controller's context. Link processing also requires a call from the controller itself. There is no caller-selected module, selector or code. [The audit](audit.py) compares the compiled storage layouts and deployed hashes.

Anyone can submit `stage(bytes)`. A page contains one to 32 ordered rows. Each row concatenates a 32-byte ID, a 32-byte account and the 128-byte padded G1 point. The page constructor prepends STOP, so the 64-member trial uses two 6,145-byte runtimes. Staging caches bytes under their hash. It neither opens a roster nor changes the published state.

Full installation still checks the authorized native root, ordered key IDs and account bindings, every compressed key and affine hint, the weighted tree, flags, totals and stable account order. It constructs the exact page contents from the checked entries and checks the deployed code hashes. Missing pages revert. The contract reads each retained ID, account or vote key by its original index. Reuse follows the authenticated pair binding to the original validated pages and supplies new, separately verified daily weights.

## Prague results

All four 64-member routes passed. Each route has 23 signed updates and 22 table operations. Totals include successful transactions for all 11 creations and both pages. The columns identify the two selected slots after the changes.

| Slots | Tables | V26 total gas | V27 total gas | V27 peak update |
| --- | --- | ---: | ---: | ---: |
| 5,768 and 6,056 | Full | 485,290,387 | 280,054,985 | 7,729,456 |
| 5,768 and 6,056 | Reuse | 460,155,076 | 274,393,778 | 7,729,456 |
| 5,776 and 6,064 | Full | 485,389,219 | 280,264,154 | 7,768,635 |
| 5,776 and 6,064 | Reuse | 460,253,908 | 274,602,947 | 7,771,309 |

On the later reuse route the V26 and V27 update totals were 175,465,859 and 176,095,131. Full installation fell from a peak of 13,399,874 to 3,761,144 gas. The two V27 reuses used 925,595 and 925,635 gas. The 18 refusals cost another 5,428,476 gas. The sender, independent preview caller, input bytes, success status and expected errors match the original calls.

The denominator changes twice. The selected slots below use the later reuse route. Counted weight comes from the target's eligible votes through the last supporting block.

| Selected slot | Realization slot | Last supporting slot | Counted weight | Total active weight |
| ---: | ---: | ---: | ---: | ---: |
| 5,736 | 5,752 | 5,759 | 2,899,256 | 3,332,864 |
| 5,776 | 5,792 | 5,799 | 2,948,048 | 3,334,912 |
| 6,024 | 6,040 | 6,047 | 2,931,048 | 3,334,912 |
| 6,064 | 6,080 | 6,087 | 2,947,840 | 3,336,960 |

On turn-d, six identities became five. Reusing the old list failed. The contract required a complete opening of the replacement list and later reused it. It rejected stale weights. The 23 signed updates and remaining successful calls cost 158,383,276 gas in total. This route includes in-line list installations in the early updates. It uses one page for each distinct roster.

## Amsterdam results

The pinned Amsterdam interpreter at `16898000911c1e3caa57be08509536c10ae92d3e` replayed the later 64-member reuse route and the removal route. Each gas figure covers the entire row. The peaks apply to one call.

| Operation | 64 members | Peak | Six to five | Peak |
| --- | ---: | ---: | ---: | ---: |
| Eleven creations | 129,028,714 | 15,762,529 | 129,028,726 | 15,762,529 |
| Two pages | 19,632,216 | 9,816,138 | 3,912,684 | 2,104,632 |
| Separate full installations (20 and 1) | 124,411,876 | 6,220,604 | 1,394,878 | 1,394,878 |
| Separate reuses (2 and 1) | 6,593,310 | 3,296,675 | 1,367,290 | 1,367,290 |
| Signed advances (23 each) | 190,506,351 | 8,392,876 | 171,294,690 | 7,723,706 |
| Successful calls (58 and 38) | **470,172,467** | 15,762,529 | **306,998,268** | 15,762,529 |
| Additional refusals (18 and 2) | 11,249,840 | 2,243,480 | 327,472 | 164,760 |

The tightest call on each route installed Checks. Its 10,059 bytes of runtime left 237,471 gas to spare. The removal route includes the early list installations within the advances. Its two refusals returned `NeedNewList()` and `InvalidWeights()`.

Both builds have the same ordered helper commitment `0de85c1aa2683a626cdf4783f18d415f84323f2766b33dc92d4cc18536a6285e` and controller runtime Keccak `2be26a649feb475f93f9e6099d4dc6a16452ce2b8c5a890d78715a13f65a9f37`. Each constructor checks a different starting state. Consumers must check `bootstrap()` as well.

| Route | Bootstrap | Amsterdam report SHA-256 |
| --- | --- | --- |
| 64 members | `d146996448f796fe840561eae3b688a344da1091167315bf0acc59d3e990c2cf` | `068e6519eb553045e5d25139a3da19d0de159bf4faf2c77312c9cf42f51101e9` |
| Six to five | `d83dbc85eb098bc1ac2d2a28aaa8c63c4f439842f88c067bc59eef2f022568a5` | `afa673566be1def83523640be79039b1a70d84fd20cebfbd80428129af4c0c81` |

## Proof boundary

Only the selected signed windows undergo EVM verification. The trial assumes native execution, voter key possession, correct native roster derivation, native finality safety and at least one fully validating honest signer in each counted endorsement. It uses the original 300-second slots and 288 slots per day. Each selected checkpoint requires the exact parent 15 slots later, realized finality at slot +16 and support through slot +23 within that day. A delayed or skipped boundary, missing evidence or a different terminal cannot use this path. The experiment does not extend the 30-second delayed verifier.

V27 still caps the roster at 64, uses the 64-bit first-inclusion mask and keeps the two verified epoch permutations only in memory for one link. The full roster and point data must be available for installation, even when the pages are already present. New identities can require new pages. The pages and their index entries remain in state. The lab holds the exported trial and the interpreter state in memory. It measures gas on these paths, with no throughput or peak host memory claim.

## Reproduce

For a separate checkout set `R20_LAB_ROOT` to the absolute parent of `r20-fast64` and `fork-model`. Set `R20_V27_OUTPUT` to a new empty directory before running the commands. Both settings apply to the test process.

Use the original V26 build and receipt archive under `../finality/r20-fast64/fresh01`. Its summary SHA-256 is `8d70927615f04d8bca6f6a5fc94f0b2e429a761d5785c14b68061db8526e4aef`. Set `$Turn64` and `$TurnD` to the sealed synthetic directories. The [runner](run.py) uses the original source readers to check both manifests. It adapts the two receipt harnesses for the version and extra deployment transactions. Use Foundry 1.7.1, cached Solidity 0.8.37 and the repository Python environment. Run from the checkout root using the hidden launcher, a fresh `../finality/r20-small64` directory with its own temporary directory and local logs.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.build first fast
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.build small turn-v26
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.run old $Turn64 reuse-16 v26
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.run test1 $Turn64 reuse-16 first
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.run full16 $Turn64 full-16 first
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.run reuse8 $Turn64 reuse-8 first
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.run full8 $Turn64 full-8 first
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.run case-turn $TurnD turn small
```

The Prague reports include local block timestamps, so a fresh report can have a different file digest. Supply the exact `run.json` SHA-256 printed by each new run as `$Digest64` and `$DigestD`. The [offline meter](meter27.py) requires the pinned sibling execution environment under `../finality/fork-model`. It replays each branch from empty contract state using the original sender, nonce, destination, gas limit, block number, timestamp and bytes. It checks output and event hashes, expected reverts and state charges. The explicit timestamp-only blocks advance the block number without a transaction.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.legacy old
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.meter27 test1 $Digest64 meter2
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.meter27 case-turn $DigestD meterd
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small64.audit summary.json meter2 meterd
```

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
