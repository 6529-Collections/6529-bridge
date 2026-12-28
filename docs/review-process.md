# Prepare a bridge review

Use the [pull request template](../.github/PULL_REQUEST_TEMPLATE.md) for one change in behavior at a time. Keep the implementation, its tests and the rule they exercise together. Follow the [contribution guide](../CONTRIBUTING.md) for changes to authority, value or finality.

## Check the size before opening a review

Use a checkout that has both commits and their shared history. From the repository root, compare your committed changes with the intended target. For a change targeting `main`, the local estimate uses this command.

```sh
python -B tools/review_size.py --base origin/main
```

For a dependent change, replace `origin/main` with its actual parent branch. Add `--head` with a commit to measure an earlier revision or `--json` to capture the compared commits and totals. The tool reads local Git data only. Refresh the target ref before measuring. The comparison starts at the merge base and excludes uncommitted edits. Repeat the check after changing the base.

| Exit | Meaning |
| --- | --- |
| 0 | At most 300 files and at most 30,000 added plus deleted text lines |
| 1 | One or both limits exceeded |
| 2 | No reliable comparison, for example a missing commit or incomplete history |

A detected rename counts once. Binary changes count toward files and need separate review of their origin, byte hashes and regeneration process. GitHub and the bot can classify changes differently. Leave room under both limits and check the actual bot response. Run the tool tests with `python -B -m unittest tools.test_review_size`.

## Split a large change

The original import exceeded both limits. Review subsequent work in small changes with explicit dependencies. For example, start with separate tests of the Ethereum verifier and the $6529 auction. Add their integration once both have passed. Review the developer demonstration against that integration.

| Review | Evidence to request |
| --- | --- |
| Verifier | Pin the starting state. Show the accepted root, an altered proof refusal and a duplicate with no state change. |
| Rewards | Reconcile the reserve, deposits, bonds, payments and refunds. |
| Paid relay | Show one sender preparing and another finishing. Check the winner, late attempts, expiry and unused funds against the terms. |
| Developer tools | Repeat from a clean checkout. Check missing prerequisites and compare the displayed result with the contract state. |

Retain the full [review checks](../REVIEWING.md) on the combined change. Do not exclude fixtures, raise limits or lower test thresholds to fit a review. If splitting a change would obscure a dependency, record the skipped scope and arrange a human review of that scope.

## Read the required checks

The [Bridge checks workflow](../.github/workflows/ci.yml) runs on every pull request. Look for two results on the latest commit.

* **Static analysis** checks Solidity and Python test references against the [rule catalogue](spec/README.md). It compares contract interfaces, storage layout and bytecode with [reviewed snapshots](../test/snapshots) and checks size limits.
* **Contracts** requires seven jobs to succeed. They cover contracts and snapshots, SDK interoperability, static analysis, [symbolic and stateful checks](../formal/README.md), Keccak and relay payments, independent replay and receipts, and review configuration. A skipped, cancelled or failed job blocks this check.

The contract job runs the [mutation tests](../tools/mutation.py). The checkpoint and documentation workflows report their results separately.

## Verify who reviewed the change

1. Check the target branch. The app reads the policy on the trusted base. The [repository configuration](../.github/6529bot.yml) asks it to skip drafts. The policy on another base can differ.
2. The [configuration check](../.github/workflows/ci.yml) validates settings and readiness. [Writer](../.github/workflows/writing.yml) checks prose. Neither step reviews contract behavior.
3. For a ready pull request, inspect the bot response for the exact commit and review kind. Record a skip, budget refusal or missing result as unreviewed. Check unresolved comments and the latest test results before requesting a merge.

Use only reproducible test data and synthetic balances in the review. Keep secrets, sensitive findings and confidential transcripts out of the pull request. The [security policy](../SECURITY.md) explains reporting and the independent reviews required before considering any real assets.

[Documentation](README.md)
