# Test results by revision

Use the [current rule catalogue](../spec/README.md) to find a test in this checkout. The counts below describe the code and test inventory at the time of each run. A historical count can include checks for contracts that have since been retired.

## Native checkpoint rewards

The local [contract suite](../testing.md) passed 560 tests across 117 suites with no skips. The 49 [invariant campaigns](../testing/bridge-benchmark.md) made 1,605,632 calls with zero handler reverts. All 71 Python tests in `research/paid_relay` and 92 SDK tests passed.

The earlier contract suite included 22 invariant campaigns for retired ETH payment contracts. The replacement suite covers the $6529 reward model and Ethereum delivery contracts. Each table records a separate revision.

## Keccak continuation and auction

Source `c926333c0bbc9aaa79d6bc49219342905b3a7ffe`. The [measurement report](continuation.md) links the inputs, timing records and gas receipts. The local runs used synthetic inputs.

| Check | Result | What the result covers |
| --- | --- | --- |
| Python discovery | 557 tests reported, 21 skips, no failures | Includes research and tooling tests. Some classes need extra data to start. |
| [Earlier auction](../../research/paid_relay/test_earlier21.py) and [returning prover](../../research/paid_relay/test_repeat21.py) | 12 passed | Funding, ordering, slot timing, deadlines, reused jobs and recorded costs |
| [Local Prague replay](../../research/paid_relay/atomic21.py) | 11 accepted updates, one oversized input withheld | Three proofs against four installations. Each accepted packet had 59 unsuccessful simulations and one rejected duplicate transaction. |
| [Rule inventory](../spec/README.md) | 279 linked rules, 402 distinct checks, three explicit gaps | The checker matches rules to named checks. A link alone cannot establish correctness. |
| [Documentation facts](../../tools/check_docs_facts.py) | Matched | Compares selected replay costs, Foundry campaigns and coverage figures to the repository records. |

From the repository root, use the [test setup](../testing.md) and run the checks below. The [replay commands](continuation.md#reproduce-the-checks) run the local Ethereum transactions separately.

```sh
python -B -m unittest discover -v
python -B -m unittest research.paid_relay.test_repeat21 research.paid_relay.test_earlier21
python -B tools/check_rules.py --uncovered
python -B tools/check_docs_facts.py
```

### Why the suite skipped tests

The skipped cases require sealed captures, long-running replays, retained comparisons or annual reports outside this checkout. The test log identifies each missing input. A class can skip during setup, so subtracting 21 from the reported total need not give the number of individual passing methods. The [earlier annual results](../r19/stock-costs.md) remain separate from this run.

## Contract, SDK and replay baseline

Source `ac5fa34fd4e424ba83bb7a9227f717bc6005de7e`. These GitHub Actions jobs ran before the single-call experiment. The run and job numbers identify the original logs while GitHub retains them. The workflow links give the test commands.

| Run and job | Recorded result | Related evidence |
| --- | --- | --- |
| 52158747790 / 161286451129 | 638 contract tests passed, none skipped. The snapshot and mutation steps passed. | [Contract workflow](../../.github/workflows/ci.yml) and [build snapshots](../../test/snapshots) |
| 52158747790 / 161286450802 | 93 SDK tests passed, none skipped. The contract interoperability steps passed. | [SDK tests](../../sdk/TESTING.md) |
| 52158747790 / 161286451277 | Symbolic and stateful checks passed under the recorded assumptions. | [Asset model](../../formal/README.md) |
| 52158747790 / 161286451085 | Independent replay and receipt job passed. Its Python discovery run reported 545 tests and 21 skips. | [Signed history](../../replay/README.md) and [Ethereum receipts](../../ethproof/README.md) |
| 52158747834 / 161286451718 and 161286452104 | Both checkpoint profiles passed. Each ran the same 122-test group alongside other checks. | [Checkpoint workflow](../../.github/workflows/checkpoint.yml) and [Keccak coverage](../testing/keccak.md) |

## Recording another result

Give the source revision, fixture digest, command, tool versions, measured quantity and unit. List the missing inputs, skipped checks and failures. For a timing run, include the start and stop events, CPU allocation and work reused. For a cost comparison, use the same proof on both routes. Keep installation, first use, later updates and failed calls separate. Link the supporting files and their verification command. Keep machine paths, keys and raw operator logs out of the repository.

[All test results](README.md) · [Review guide](../audit/community-review.md)

[Documentation](../README.md)
