# Review the bridge

Start with the [trust assumptions](SECURITY.md). Identify the initial authority, the statement the verifier accepts and the state that can change as a result. Follow the path that the change affects.

| Path | Review task |
| --- | --- |
| Checkpoint publication | Trace [block 304](docs/audit/community-review.md) through the verifier. Identify what the verifier inherits from block 296 and which new evidence it checks. |
| Worker payment | Reconcile a [scheduled or accelerated job](#review-checkpoint-rewards) with the delivery record on Ethereum and the balances on 6529chain. |
| Application read | Check the [record proof](docs/integrators/README.md) against the selected root. Check the application's rule for the age of the record. |
| Decision execution | Trace one [signed instruction](replay/README.md) through the [inbox](src/NativeInbox.sol) and the [destination call](src/EthereumAccount.sol). Identify who controls each argument and how the account handles failure. |

## Evidence to collect

| Rule | Reproducible evidence |
| --- | --- |
| No voter chooses its own authority | The retired-roster test and the independent reader check the handovers. The last roster rejects 800 of 1,200 and accepts 850. |
| One approved action has one result | Native replay tests cover failure, retry, wrong chain, altered fields, duplicate delivery and the exact expiry second. |
| Assets stay backed | The [formal checks](formal/README.md) combine symbolic Solidity execution, arithmetic proofs and a stateful test. Review the assumptions before relying on any count. |
| Ethereum inputs require finality | The [receipt verifier](ethproof/README.md) checks the beacon update, execution payload and log. The native tests check all seven refund routes. |
| Compiled behavior is reviewable | [Build snapshots](test/snapshots) record ABI, storage, bytecode hashes and size. Review changes to the files and budgets separately. |

Follow the [test setup](docs/testing.md) and the following checks. The mutation runner uses temporary copies. A compiler error cannot count as a detected mutation.

```sh
forge fmt --check
forge test --offline -j 2 --fuzz-seed 0x6529
forge build --offline -j 2 --no-cache src
python -B tools/check_build.py
python -B tools/mutation.py
python -B -m research.fri verify research/weights.fri
```

Use a separate Python environment for [Halmos and Z3](formal/README.md). The CI job uses a Linux lockfile. Regenerate a snapshot only after explaining the change, with `python -B tools/check_build.py --write`. Review runtime templates separately from the deployed code with its immutables.

Build the full source directory together before taking snapshots. Solidity 0.8.37 can inline the same function differently when compiling a smaller set of files. For example, an incremental build of WalletTdhReader inlined the historical read twice and emitted 7,800 runtime bytes. Clean builds on Linux and Windows shared that code and emitted 5,851 bytes. Use the clean result for comparison. Investigate any remaining differences.

For the [Rule Set 19 examples](docs/r19/README.md), review ten additional contract snapshots. They record the first local build of the readers, eligibility application, register, admissions, account, escrow, gateway and test token. The [size limits](tools/check_build.py) flag growth above these initial templates with some room for changes. They set no gas target. The checkpoint replay belongs to the test suite. The earlier symbolic checks have their own scope and do not cover these contracts.

## Review checkpoint rewards

Follow one job through the [settlement walkthrough](research/paid_relay/SETTLED.md). Trace both fees to their recipients.

1. **Reconcile the budget.** Trace scheduled funds from [daily settlement](research/paid_relay/NETWORK.md#six-regular-windows). For an [accelerated request](research/paid_relay/NETWORK.md#pay-for-an-earlier-checkpoint), verify that the two fees and all refunds sum to the deposits. Keep native transaction fees separate.
2. **Check the winner.** Follow both quoted prices and the leading bond through [bid replacement and selection](research/paid_relay/bonded.py). Check who can commit an output and who can deliver it.
3. **Identify the payees.** Read the event and stored commitment in [Publication](research/paid_relay/Publication.sol) or [NativeGate](research/paid_relay/NativeGate.sol). Check the [native balance changes](research/paid_relay/PAYOUTS.md) to verify that a replacement relayer earns only the delivery fee and that submitting evidence cannot redirect either fee.
4. **Resolve a miss.** Check the [deadline rules](docs/audit/community-review.md#decide-whether-the-deadline-passed). Trace the [forfeited bond](research/paid_relay/BONDED.md) to the first payers for the required evidence. Check that a shared proof earns at most one reward and an unresolved delivery keeps its funds locked.

## Repository controls

The checks follow [Provenance](https://github.com/6529-Collections/6529-provenance/tree/55fc35ff7201369cd9ff14dd9557df0a414ac5f7) and [Stream](https://github.com/6529-Collections/6529-stream/tree/6d8c051883f7f586a4de066fef9a996c09d897f7). The [workflow](.github/workflows/ci.yml) pins its actions, runs with read access and needs no wallet or RPC secret. The extended test workflow runs on the default branch after integration.

[6529 Writer](.github/workflows/writing.yml) checks documentation. CI validates the [6529reviewbot configuration](.github/6529bot.yml) against the pinned tool and its onboarding checks. The central app reads the base branch. A passing configuration check does not establish installation or an independent review. Confirm app access, required checks, code owner enforcement and independent approval rules before merging. A single temporary owner is insufficient for live custody.

External audit, full-scale proof economics and independent validation of the deployed source rule remain open. No release or deployment workflow is included.
