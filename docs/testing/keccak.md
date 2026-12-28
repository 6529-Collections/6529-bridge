# Measure Keccak verifier coverage

Run both profiles with the [replay prerequisites](../../research/indexed/README.md#run-locally). Each coverage run builds all eight contracts and checks every creation hash. The replay uses fresh local Anvil chains and synthetic proofs.

```sh
python -B -m unittest -v research.indexed.test_source_coverage
python -B -m research.indexed.source_coverage choice --output work/coverage-choice.json
python -B -m research.indexed.source_coverage cached --output work/coverage-cached.json
```

The [tracer](../../research/indexed/trace_runtime.py) follows the pinned routes, checks the Keccak module's public constants and input length limits and runs the [state reads and proof previews](../../research/indexed/READ-PATHS.md). The previews reuse the proof bytes from the confirmation calls at heights 296 and 304. The [format checks](../../research/indexed/conformance.py) replay the Keccak, LogUp and AIR calls independently. Each response must match the exact bytes the gate received. The tests also compare the default and explicit terminal settings, verify program pages and check the IDs of staged openings. The Keccak module rejects value on both constant getters and oversized ABI offsets and lengths. The tests cover both halves of packed field pairs and the last value in three groups of the second Keccak round. They also check the roster, reader trailer and sparse proof lengths. For malformed proofs, the trace must show the expected module and error. Each route also runs the [relay campaign](../../research/indexed/state_machine.py) with seed `0x6529`. The tracer counts code reached in successful and reverted calls. Repeated hits count once per deployment role across all routes in a profile.

## Read a report

Each pair gives hits and total locations. The [mapper](../../research/indexed/source_coverage.py) checks the deployed code against the compiler template and its declared immutable fields. The [floors](../../research/indexed/coverage_floors.json) also pin the full deployed code hash, including those fields. Each contract must retain its own hit counts and exact denominators in each profile. The checker also compares the two lists of missed conditional outcomes at each program counter. Exercising a new branch cannot hide the loss of a previously tested one.

| Runtime | Instructions | Conditional outcomes | Mapped start lines |
| --- | ---: | ---: | ---: |
| Keccak GKR, either profile | 10,474 / 10,568 | 240 / 272 | 124 / 124 |
| Publication gate, choice | 10,852 / 11,278 | 603 / 914 | 258 / 261 |
| Publication gate, cached | 10,278 / 11,201 | 572 / 912 | 246 / 264 |
| All eight modules, choice | 75,303 / 79,008 | 2,856 / 4,238 | 1,379 / 1,400 |
| All eight modules, cached | 74,639 / 79,043 | 2,813 / 4,234 | 1,365 / 1,403 |

Totals count source lines once per runtime. The same inlined code can appear in multiple runtimes. The choice campaign covers three publication routes. The cached campaign has one. Compare the profiles only with those differences in mind.

| Field | What counts |
| --- | --- |
| `instructions` | One program counter per opcode in the runtime source map. Push data consumes bytes but adds no instructions. |
| `jumpiSuccessors` | Two possible observations per conditional jump. The next step either visits the adjacent instruction or reaches another jump destination. |
| `sourceStartLines` | Distinct lines where at least one instruction's compiler source span begins. One executed instruction marks that line as covered. |

For example, the Keccak module reaches all 124 mapped start lines in each profile. It reaches 10,474 of 10,568 instructions and 240 of 272 conditional successors. The line figure alone would hide those gaps.

To investigate, find the contract in the JSON report. Check `missedPCs`, `missedNextPCs` and `missedOtherPCs`. The last two list the conditional jump's own program counter. Look it up in each source's `jumpiStartLines`. Check `missedLines` for source locations with no hits. Compiler filenames can refer to different inputs between builds. Compare each source's SHA-256 before looking up a line in the repository.

When a check fails, compare the reports and reproduce the missing behavior with a test. Review changes to the compiler, fixtures and program before changing the floors. The checker writes the observed report before comparing counts. It never updates its own thresholds.

## Limits

These figures describe optimized bytecode. A single span can cover many lines of inline assembly. The optimizer can combine branches or generate several jumps for one condition. A jump to the adjacent instruction counts only in the adjacent class. The tracer cannot distinguish that jump from falling through.

`unmappedInstructions` counts instructions with no original source location, including compiler-generated code. They still count toward instruction and conditional coverage. `excludedTailBytes` covers the separator and data after the last mapped instruction. The report excludes constructors and separate data pages. It measures execution on fixed proofs. Review the [trust assumptions](../../research/indexed/README.md#what-the-verifier-assumes) before interpreting a passing run.

[Documentation](../README.md)
