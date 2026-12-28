# Contributing frontier-model inference to the 6529 Bridge

If you have access to frontier models, use them to answer a protocol question that another contributor can verify. The most valuable outputs are independent implementations, executable tests, reproducible measurements and precise descriptions of missing evidence.

Our highest priorities are to establish whether a new operator can reproduce a checkpoint, recover across changes of authority and publish often enough to sustain an open market for proving and delivery. The [open requirements](spec/README.md#open-qualification-gaps) describe the evidence needed for each claim.

## Start with one question

Pick a commit, one implementation and one claim. Use the [architecture](architecture.md) to identify the component and the [available evidence](audit/disclosure.md) to establish what you can reproduce. The [rule catalogue](spec/README.md) links requirements to executable checks. Read the assertions to determine what the check establishes.

For example, the auction has a deadline for the prover to commit its output on 6529chain. Proving takes wall-clock time, but commitment requires an occupied block. A model that subtracts two timestamps can predict success even when the first available block is too late. A useful contribution computes that block independently and compares it with the implementation.

Run locally with the repository's public fixtures or new synthetic inputs. Use a dedicated checkout and disposable local chains. Keep credentials, production data and confidential material out of model inputs. Review generated code before execution. Keep the original fixtures and expected results intact.

## Research priorities

### 1. Independent checkpoint reconstruction

**Question.** Can an independent reader reconstruct the exact statement that the Ethereum verifier checks using only authenticated records and the published encoding rules?

Derive the public inputs using the [cryptographic architecture](cryptography.md). Compare your result with the [checkpoint reader](../research/indexed/Trial.sol) and [verifier](../research/indexed/Burst.sol). Assign separate runs to roster ordering, signing positions, vote inclusion, randomness, ordered duties and the public input encoding.

Build a second reader without importing the implementation that computes the expected answer. Record the input digest and output of each step. Compare intermediate values before comparing the final root. If the repository lacks an input, identify its producer, exact format, commitment and first consumer. Distinguish replay of a supplied proof, reconstruction of its public inputs and generation of a fresh proof.

**Deliverable.** A small reference implementation, one reproducible comparison and a list of inputs still required from an independent operator. For [GAP-1](spec/README.md#open-qualification-gaps), a synthetic initial root exercises the procedure. A live root requires a separately authenticated Validator record.

### 2. Continuity and recovery

**Question.** What must an operator retain to resume publication after missing a validator change?

Use the [consensus rules](../test/r19/native/NativeFfg.sol) and [roster reader](../research/indexed/RosterLite.sol) to establish a reference history. Follow the [recovery procedure](operations/README.md#recover-from-interruptions) at different points in that history. Vary the duration of an outage, empty epoch starts, late votes and whether the roster changed keys or only weights. Keep source height, slot and first inclusion separate.

For each history, record the last authenticated checkpoint, the first block committing the new roster, the block in which the previous authority finalized it and the first duty under the new keys. Compare a continuous reader with one that restarts from the retained data. If the evidence ends before authority passes, record the last checkpoint each reader can establish.

**Deliverable.** A compact timeline and a replay that identifies the minimum retained records for the tested histories. Label proposed behavior outside the current reader's supported interval. The [current trial](testing/approach.md) alone cannot resolve GAP-2 for arbitrary gaps.

### 3. Proof size, proving time and Ethereum gas

**Question.** Can an operator reduce the total cost of repeated publications while preserving the statement, verification parameters and accepted state?

Establish a baseline with the [continuation measurements](results/continuation.md) and [transaction receipts](../research/paid_relay/updates21.json). The [proof encoder](../research/paid_relay/atomic21.py) shows which parts of the proof the verifier can reconstruct locally. Divide work among lossless encoding, reuse of authenticated predecessor data, fixed program storage and scheduling of independent proving jobs.

For an encoding change, reconstruct the original proof byte for byte. Compare the same update, fork, program, predecessor and delivery effect. Record zero and nonzero calldata bytes, transaction count, gas per transaction, installation cost and the number of updates needed to recover any additional installation cost. Include the case where a new program invalidates the installed data.

For timing, report hardware, thread count, memory peak, cached inputs, elapsed time and where the clock started and stopped. Label an estimate, a replay of stored proof bytes and a timed run generating a new proof separately. If fresh generation requires unavailable inputs, report that limit.

**Deliverable.** A reproducible before-and-after table with the exact inputs, outputs and measurement commands. A result explaining why a proposed optimization saves no gas at the calldata floor is useful.

### 4. Auctions and native settlement

**Question.** Under what conditions do independent provers and relayers cover their costs while the network funds six checkpoints per day?

Derive the expected payments from the [funding model](../research/paid_relay/NETWORK.md) and [bond rules](../research/paid_relay/BONDED.md). Compare them with the [settlement results](../research/paid_relay/SETTLED.md). Assign independent runs to issuance, pooled requests, bid selection, delivery, delayed evidence and settlement. Keep separate ledgers for Ethereum fees in ETH and native payments in $6529. State any exchange rate and price assumptions explicitly.

Track the reserve, locked funds, deposits, refunds, bonds, worker balances and evidence fees across several windows. Include a missed delivery with evidence arriving the following day. Compare the receipt and storage routes for the same delivery. For economic scenarios, vary participation, proving cost, gas prices and competing relays. Identify the price at which each participant breaks even.

**Deliverable.** A ledger that reconciles every unit and a sensitivity table with explicit assumptions. Synthetic scenarios can bound the prices a market requires. GAP-3 also calls for observations of real demand and contention.

### 5. Applications, decisions and custody

**Question.** Can two independently implemented clients agree on the exact record, permission or asset balance at the same checkpoint?

Choose one protocol per task. Compare the requested key, block root, value and absence result with the [state SDK](../sdk/README.md). For the [decision account](protocol.md), follow the issuer, execution terms, nonce and expiry. For the [asset model](../ASSETS.md), reconcile original custody, outstanding representations and claims in transit for one route and token ID at a time.

**Deliverable.** An independent decoder or accounting model with a short sequence of transactions and the expected state after each step. Identify any additional source rule needed to join two currently separate implementations.

### 6. Executable coverage

**Question.** Which protocol requirements still lack a direct assertion about the resulting state?

Assign one rule from the [catalogue](spec/README.md) to each run. Compare the [Keccak coverage report](testing/keccak.md) with the [test results](results/README.md). Record what the implementation reads, what changes and what the test asserts. For example, when a replay checks a return value, determine whether it also checks the published root, emitted event and balances.

**Deliverable.** One focused regression test with an independently derived expected result, or a precise explanation of why an existing test already covers the requirement. Keep profile names, source revisions and coverage denominators with the result.

## Worked example of a commitment deadline

The rules [PAY-76 through PAY-85](spec/README.md) govern auction timing. The [auction clock](../research/paid_relay/earlier21.py) and its [tests](../research/paid_relay/test_earlier21.py) use synthetic 300-second slots. All times below are seconds after the source checkpoint.

A prover wins at 7,800 and needs 4,771 seconds to prepare its output. The prover finishes at 12,571. The next scheduled slot is 12,600. If that slot is empty, the next opportunity is 12,900. The output commitment must land strictly before 14,100. Delivery on Ethereum must land strictly before 14,400.

Give one model the timing rules and ask it to implement the calculation independently. Give another the repository implementation and ask it to produce the observed result. Compare only after both have recorded their answers.

| Slot availability after the prover finishes | Expected first commitment | Expected outcome |
| --- | ---: | --- |
| All scheduled slots | 12,600 | Eligible to commit |
| 12,600 empty | 12,900 | Eligible to commit |
| 12,600 through 13,800 empty | 14,100 | Commitment deadline missed |

The last case distinguishes a strict deadline from an inclusive one. A timely commitment still requires evidence of delivery before the second deadline. Preserve the original funding window and amount in all three cases.

To check the repository implementation, run this Python snippet from the repository root with the [demo dependencies](quickstart.md). The model accepts a duration in microseconds and skipped slots as absolute timestamps. Its report gives times relative to the source checkpoint.

```python
from research.paid_relay.earlier21 import TARGET, compare

for n in (0, 1, 5):
    skipped = [TARGET.source + 12_600 + 300 * i for i in range(n)]
    row = compare(4_771_000_000, skipped=skipped)["reactive"]
    print(row["award"], row["firstBindingSlot"], row["eligible"], row["serviceIndex"], row["allowance"])
```

The three results must agree on the award time, service index and allowance. The eligibility column reads `True`, `True`, `False`. This calculation uses a supplied duration. It tests the scheduling rule only.

## Organizing 1,000 runs

This is a suggested allocation for a first campaign. Use ordinary code to enumerate inputs and compare outputs. Spend inference on independent reasoning, implementation and interpretation.

| Assignment | Runs |
| --- | ---: |
| Independent checkpoint reconstruction | 160 |
| Continuity and recovery | 150 |
| Proof size, timing and gas | 120 |
| Auctions and settlement | 110 |
| Applications, decisions and custody | 90 |
| Executable coverage | 70 |
| Independent reproduction of selected results | 200 |
| Resolving disagreements and preparing minimal submissions | 100 |
| **Total** | **1,000** |

Start with a small batch. Give each run a unique combination of question, rule, implementation, input family and expected output. Vary the method as well as the inputs. For example, one implementation can advance a clock one slot at a time while a second computes the next eligible slot arithmetically.

Group results by the rule and the first point where observed behavior differs from the prediction. Reproduce each distinct result in a clean checkout. Give the reproducer the inputs and the question without the first model's conclusion. Resolve disagreements with a trace, an independent calculation or a smaller executable example.

Measure progress by new reproducible results, requirements with stronger assertions, verified savings and questions resolved. Record the number of distinct results per batch. When several batches return the same evidence, move the remaining budget to another question.

## Prompt for a single run

> Work offline on the specified commit. Choose one assigned rule and one implementation. Derive the expected outcome from the protocol description before reading the implementation's result. Identify the state that must stay fixed, then change one input. Run the smallest local comparison that answers the question. Give the exact command and observed output. If a required input is missing, identify it and stop at the last verifiable step. Keep assumptions, predictions and observations separate. Leave the original fixtures unchanged. Return a report using the fields below. Keep the report local for human review.

### Assignment and result

```text
Repository revision:
Protocol and implementation:
Question or rule ID:
Permitted local inputs and their hashes:
Independent method:
One variable to change:
Conditions to hold fixed:
Expected result and its derivation:
Command, seed and tool versions:
Observed result and first difference:
Evidence another operator needs to reproduce it:
What remains unknown:
```

## Submitting results

Review the result yourself. Combine duplicates into one contribution per distinct result. Include the smallest runnable example, expected and observed outputs and the revision tested. Link to a rule ID where one exists. Include a negative or inconclusive result when it changes a design decision or identifies a missing prerequisite.

Use the [contribution guidelines](../CONTRIBUTING.md) and [review checklist](../REVIEWING.md). Keep model conversations, bulk logs, credentials and local environment details out of submissions. Do not automate issue or pull request creation. Report security concerns through the [confidential reporting process](../SECURITY.md#report-a-vulnerability).
