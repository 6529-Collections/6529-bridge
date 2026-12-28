# Changing the daily signing keys

A test wallet held 10,028 TDH on the first day, fell below 10,000 on day three and crossed back on day five. The wallet stayed the same. All six Validators replaced their test signing keys between days three and four.

This rehearsal exercises the proposed separation of duties for 6529chain. The daily certificates still use BLS. Six additional workers signed the daily records with disposable synchronized hash keys. The local Ethereum test uses a fixed set of days for this particular renewal exercise. It trusts the starting key assignments and the hashes of the six days. It cannot authenticate a future day on its own.

The [two-term trial](daily-lane.md) records the full signer weight, commits the next set of keys and measures the cost of a sufficient subset over sixteen days.

## Eligible signatures

Each signer had four positions. Positions 0, 1 and 2 signed days 20745 through 20747. After the last vote, position 3 authorized the next six keys together. The new keys signed days 20748 through 20750 at positions 0, 1 and 2. The test checked 36 day signatures and six renewal signatures. Neither a vote nor a renewal can stand in for the other.

The [local contract](../../test/r19/sepolia/DailySynchronized.sol) counts strictly more than two thirds of that day's full weight. Four signers carrying 81,660 out of 115,033 passed on the first day. Four carrying 72,192 failed. Each day has a new denominator. Dropping an absent signer from the denominator would change this rule.

| Day | Eligible weight | Weight required | Wallet TDH |
| --- | ---: | ---: | ---: |
| 20745 | 115,033 | 76,689 | 10,028 |
| 20746 | 115,934 | 77,290 | 10,560 |
| 20747 | 113,464 | 75,643 | 8,930 |
| 20748 | 118,013 | 78,676 | 9,268 |
| 20749 | 119,642 | 79,762 | 11,011 |
| 20750 | 123,875 | 82,584 | 11,442 |

The final position commits to all six successors. If one signer misses renewal, this specific contract stops. This avoids silent replacement and leaves an availability problem. The account example below tests a separate recovery policy. It cannot repair a stalled Ethereum contract.

## Local cost

Submitting four signatures saved 1,083,960 gas across six updates. The receipts come from fresh Anvil instances using Prague rules. An application read used a local call and incurred no separate transaction. Neither case verifies the original BLS votes on Ethereum. Both assume that someone has already authenticated each daily hash.

| Step | All six | Smallest passing group |
| --- | ---: | ---: |
| Install the verifier and reader | 2,649,848 | 2,649,848 |
| Six updates | 3,446,730 | 2,362,770 |
| One renewal | 578,900 | 578,900 |
| Total | 6,675,478 | 5,591,518 |

The [comparison](../../tools/r19/daily_cost.py) picked the four heaviest seats each day. All six had already signed. The smaller submission gave the same readings. The figures exclude key custody, availability and aggregation. They cannot price a full network.

## Recover an account

The [account example](../../tools/r19/account_policy.py) starts after trusted enrollment. The root and control keys use SLH-DSA-SHAKE-128s, a stateless hash signature specified in [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final). Public labels produce reproducible test vectors. OpenSSL signs and checks each command and a separate Rust implementation checks the signature. The suite name is explicit. A same-length SHA2 signature cannot replace it.

The [offline example reader](../../checked_schedule/check_slh_acvp.py) checks the same signature standard against public NIST data. OpenSSL 3.5.6 and RustCrypto `slh-dsa` 0.2.0 each verified cases 337 and 345 from group 25. The messages contain 6,408 and 6,810 bytes. Their contexts contain 141 and 136 bytes. Our account commands instead sign a 32-byte digest with an empty context. Both checks matter. These two examples do not certify either implementation or cover the separate synchronized signer.

1. A control key authorizes a daily signer for one seat.
2. The daily exercise verifies the signer's renewal.
3. The account root revokes the control key and grants a new one.
4. The new control key replaces the renewed daily key. The root then rotates itself.

Each signed instruction includes the network, identity, seat, current keys, revision, operation and replacement. A queued command from the old control key fails. A fresh command signed by that revoked key fails too. The retired daily chain cannot renew again. Revision 6 has four retired commitments. The test proves authorization to name a replacement. It does not show that a replacement machine is ready to vote.

The [synchronized signer](../../tools/r19/sync_signer.py) uses the [experimental Ethereum implementation](https://github.com/ethereum/lean-xmss/tree/85ea0cc29991a8fd3a25fc9ccba0f1282253f468). It retires on uncertain local state. A copied process or restored machine can have an outdated view of previous use. Before live signing, require independent evidence of the last reservation, single ownership of each key and a rehearsed retirement path. The tests supply no certification or independent assessment of the algorithms.

## Reproduce offline

Use the [pinned reference](synchronized-standing.md), the bridge Python environment, Foundry with Solidity 0.8.37 and local Rust 1.96.0 with cached dependencies. The account command also needs OpenSSL 3.5 or later. Set `REF` to the local upstream `evm/xmss.py` file. The six-day pin below includes the six historical day hashes.

```sh
PIN=e8dda2efc8b5b0137f39c6c84f293d2007e3de329201c84bb43e23e13afb3207
python -B -m tools.r19.daily_sync "$REF" "$PIN"
forge test --offline -j 2 --match-contract 'Daily(Synchronized|Wallet)Test'
python -B -m tools.r19.daily_cost fixed "$PIN"
python -B -m tools.r19.daily_cost quorum "$PIN"
python -B -m unittest tools.r19.account_policy_test tools.r19.daily_cost_test checked_schedule.run_accounts_test
python -B checked_schedule/run_accounts.py work/pq-account-target --reference "$REF" --anchor "$PIN"
```

For the independent examples, use the original `prompt.json` and `expectedResults.json` from [NIST's FIPS 205 test data](https://github.com/usnistgov/ACVP-Server/tree/3adf0837732eab0f801b387692b2db2166687208/gen-val/json-files/SLH-DSA-sigVer-FIPS205). Set `ACVP` to their local directory. The reader checks both file hashes. It builds the Rust example offline in a temporary copy.

```sh
python -B -m unittest checked_schedule.check_slh_acvp_test
python -B -m checked_schedule.check_slh_acvp work/acvp "$ACVP/prompt.json" "$ACVP/expectedResults.json" --rustcrypto
```

The [wallet generator](../../checked_schedule/run_daily_wallet.py) uses Validator `045fea33c8c455dc7f04073fa50e690288466fa9` and synthetic input 6529. It rebuilds 17 daily openings in a new directory. The first six supply the wallet results above. The fixture contains only public test data. Fresh synchronized test keys produce a different pin.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
