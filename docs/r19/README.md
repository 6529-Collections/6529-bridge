# Rule Set 19 application and verifier studies

These studies follow a record across two chains. In the [identity example](../../test/r19/CheckedIdentity.t.sol), an Ethereum application reserves invitations for identities with at least 31 NIC. A wallet qualifies until 6529chain finalizes a lower rating and Ethereum accepts the update. The application chooses the threshold and how long a reading stays useful.

The four examples below use local chain 31337 and test keys. The [compatibility notes](compatibility.md) identify which features use synthetic rules and which records the public Validator can supply. The directory name groups related studies across several source schedules.

| Area | Evidence |
| --- | --- |
| Ethereum publication | The Sepolia pilots on chain 11155111 used [recorded data](sepolia.md) and [new identity updates](stream.md). The [recovery trial](recovery.md) measured score expiry during a relay outage. |
| Source evidence | [Six running Validators](validator-evidence.md) supplied checkpoints and proofs to a local Ethereum reader. |
| Signing rules | The [hash signature trial](hash-checkpoints.md) added five signatures. The [comparison](synchronized-standing.md) measured two signature profiles on the same history. |
| Validator changes | The [key renewal exercise](daily-keys.md) covered changes in TDH and account recovery. The [migration policy](migration-policy.md) identifies eligible voters during an outage. |
| Costs | The [prover study](prover-economics.md) compares earlier ways to pay for delivery. The [current reward design](../../research/paid_relay/NETWORK.md) funds scheduled updates and user requests in $6529. |

The trials start with test anchors and synthetic balances. Production custody, bootstrap verification and market prices remain outside their scope.

## What each example demonstrates

| Path | Follow the evidence | Result to check |
| --- | --- | --- |
| Ethereum assets on 6529chain | [Escrow tests](../../test/r19/Escrow.t.sol) and [native accounting](../../fixtures/r19/escrow/escrow_records.rs) | Deposit 100 base units, move 40 to a second holder on 6529chain and withdraw 15. Escrow and outstanding units each end at 85. Separate cases exercise ETH and a six-decimal test token. |
| 6529chain assets on Ethereum | [Test currency gateway](../../fixtures/r19/gateway/README.md) and [return events](../../tools/r19/return_events/README.md) | Lock 100 units and mint 100. Transfer 40 and burn 15 for return. The burner receives 15 on 6529chain. A burn for destruction pays nobody. |
| NETWORK decisions | [Vote to execution](../../checked_schedule/network.md) and [other proposals](../../fixtures/r19/network/README.md) | Six test voters authorize one counter increment. A separate history covers cancellation and a payment of 15 test wei. |
| Identity and standing | [Validator API proofs](../../identity/r19/README.md), [signed history](../../test/r19/HistoryEligibility.t.sol) and [daily TDH](standing.md) | Compare two wallets, a rating change, a removed binding and a new binding. Read NIC, total REP or category REP. A separate daily proof gives wallet and consolidation TDH. |

The [Wave reader](../../src/r19/WaveResult.sol) opens a DECISION result and ranked winners. An observer can verify the same result repeatedly. It grants no treasury or register privileges. The [NFT examples](nft.md) check how the validator tracks native mirrors. Ethereum collection imports still need ownership and continuity rules.

## Try the signed identity example

Use the tool versions and Python environment in the [repository instructions](../testing/approach.md#reproduce). Cache the compiler before running offline. Start in the bridge root. These commands need no wallet or RPC.

```sh
forge script --offline -j 2 test/r19/CheckedIdentity.t.sol:CheckedIdentityTest --sig "run(string,int128)" nic 31
forge script --offline -j 2 test/r19/CheckedIdentity.t.sol:CheckedIdentityTest --sig "run(string,int128)" rep 17
```

Both commands preview eligibility without spending the invitation. They use the same principal and the same two finalized checkpoints.

| 6529chain height | First final at head | NIC at least 31 | REP at least 17 |
| --- | --- | --- | --- |
| 32 | 40 | Yes, 31 | Yes, 17 |
| 34 | 42 | No, 30 | Yes, 17 |

The [checked schedule](../../checked_schedule/README.md) uses signed transactions and test balances under a local rule schedule that passes the validator's checks. The EVM starts from a pinned test parent and roster. It relies on the validators to execute the transactions. The [daily TDH test](../../test/r19/CheckedTdh.t.sol) reads 90,000 for the wallet and 90,000 for its one-wallet group. These describe the same holdings. The last applied day is 20772. A request for day 20788 fails even though the block is recent.

## Try a second wallet and a change of principal

The [wallet example](../../fixtures/r19/eligibility/README.md) uses a different set of test identities. A second wallet on the same principal cannot claim a second entry for the same action.

```sh
forge script --offline -j 2 test/r19/EligibilityClient.sol:EligibilityClient --sig "run(string,string,string,int128)" rebound B nic 100
forge test --offline -j 2 --match-contract HistoryEligibilityTest
python -B r19/check_manifest.py --fixtures
```

The first command uses fixed test roots. Wallet B qualifies at height 4 with NIC 100. At height 10 its new principal has NIC 0. The second command uses the [signed checkpoint replay](checkpoints.md). A missed voting period leaves the latest checkpoint behind the head. The application stops accepting current claims when the evidence ages past its limit. It can accept them again when a fresh checkpoint arrives. Both time limits are example policies.

## Follow a NETWORK vote to Ethereum

```sh
python -B -m finality.replay --checked-network
forge test --offline -j 2 --match-contract 'PaidNetworkReplayTest|CheckedNetworkTest'
```

The [independent reader](../../finality/README.md) checks the signed history and the approved instruction. The [Ethereum test](../../test/r19/CheckedNetwork.t.sol) checks the register's code, proposal and votes. The instruction appears at slot 442 and becomes final at slot 450. The seven-day notice starts at Ethereum acceptance. Two submissions produce one counter increment. The test compares the consumption log with the expected bytes.

The native rebuild below also captures that log from Foundry and continues the validator run beyond the exported history. The validator removes the pending instruction at slot 621. This continuation checks settlement under signed synthetic Ethereum observations. The Ethereum replay does not independently finalize slot 621.

## Follow both asset round trips

```sh
python -B -m finality.replay --checked-assets
forge test --offline -j 2 --match-contract 'CheckedAssetsReplayTest|CheckedAssetsTest'
```

The [asset history](../../checked_schedule/assets.md) uses a separate schedule that lists three contracts. The validator processes the Ethereum inputs it already supports. The Ethereum contracts use 6529chain proofs to decide when to issue or release assets.

| Native slot | What the checkpoint shows | First final at slot |
| --- | --- | --- |
| 456 | The schedule activates the asset lines | 464 |
| 458 | The validator has locked 100 units for minting on Ethereum | 466 |
| 472 | The Ethereum holder returned 15 units. The validator still holds 85. The other line has a withdrawal pending. | 480 |
| 482 | The withdrawal settled. Two holders on 6529chain have 60 and 25 units backed by 85 in escrow. | 490 |

These are signed observations from the local test validators. Their Ethereum heads contain synthetic hashes and receipt roots. The separate receipt tests below use different headers. Neither run establishes Ethereum mainnet finality.

## Reproduce the native inputs

Use the [public validator at the pinned revision](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318). The commands below assume that checkout is a sibling named `validator`. Prepare Rust 1.96.0 and the validator's locked dependencies locally.

```sh
python -B r19/check_manifest.py --validator ../validator --fixtures
python -B tools/r19/rebuild.py ../validator --only checked-schedule checked-network checked-assets
python -B tools/r19/rebuild.py ../validator
```

The [runner](../../tools/r19/rebuild.py) checks out the pinned commit in a disposable local clone. The shorter run compares the three checked histories. The full run also recreates the other fixtures and replays selected Ethereum logs. Use `--only identity standing` for the two fixed-root examples. Use `--only return-events receipts` to run the asset returns with supplied headers and again with synthetic receipts. Compiler output stays under `work/`.

## How to interpret the tests

- A fixed root lets you check a consumer against known bytes. The test supplies the fact that the root was accepted.
- The 34-block replay checks signatures, proposal selection, voting, checkpoint timing and a roster change. Its starting state, rule schedule and application inputs are synthetic. It follows one branch.
- The [outbox](../../outbox/README.md) test uses direct handlers. The paid proposal test exercises voting in a separate history. Each test describes its own roster and assumptions. Matching wallet addresses across fixtures do not connect their histories.
- The [return tests](../../tools/r19/return_events/README.md) feed local EVM logs to the validator. They check how the validator handles delayed delivery and reopens its state after a restart. The [receipt example](../../outbox/README.md) rebuilds all 14 logs, including events the validator ignores. The synthetic header changes the gateway's Ethereum input and application roots. The mint instruction stays the same across runs. The examples assume contract listings and Ethereum finality for those headers.
- Wallet TDH, consolidation TDH and principal TDH answer different questions. The validator computes principal TDH and Level in the [reference examples](standing.md). A contract still needs evidence for those exact fields before it can accept them as identity facts.

See the [cost and recovery measurements](reproduction.md) before estimating fees. A checkpoint can serve several applications. Its relay and roster costs are separate from the cost of one additional claim. The test roster has six seats. No full-size Ethereum replay or operating budget exists yet.

[Documentation](../README.md)
