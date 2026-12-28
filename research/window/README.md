# A rolling proposer window

On the 300-second synthetic history, the second direct update moved the finalized height from 1895 to 1927. The original verifier wrote 28 new storage slots. The comparison verifier reused one slot for participation and wrote no new slots. Both accepted the same signed evidence and returned the same checkpoint.

## Replay locally

Use Python 3.12 with the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1 and a cached Solidity 0.8.37. From the checkout root, choose a new directory outside the checkout. Its parent must exist.

```sh
python -B -m research.window ../window-run
```

The command runs offline. It refuses an existing output path. It verifies [the source and fixture pins](inputs.json), copies the selected files into the new directory and generates two local contracts. For text files it converts CRLF to LF before checking SHA-256. It hashes binary fixtures as stored. It never updates the checkout or refreshes pins.

Forge builds for Prague on local chain 31337. The harness compares Keccak-256 hashes of creation code and runtime templates against [the baseline](baseline.json) before and after testing. It checks 22 original pairs and four comparison pairs. Runtime templates have placeholders for immutables. The tests also construct each verifier with its actual arguments. Use `--v1-only` to omit the comparison or `--build-only` to stop after the first hash check.

The full run has 34 tests. [The fixture hashes](inputs.json) bind four signed sequences to the replay. The 17 comparison tests cover signed updates, repeated evidence, rollback and retry, gaps, a pause, several links in one call and changes of UTC day. The tests compare return values, events, published state and authorized rosters. The two signed removals each drop the sixth key and change all five remaining weights. Synthetic cases cover key IDs that change index, account slices, backup eligibility, partial history, all four overlap lengths and the 32-key limit. The 30-second calendar has a pinned origin and synthetic proposer tests here. The signed sequences use 300-second slots.

| Fixture | Initial height | Selected epochs |
| --- | ---: | --- |
| [walk](fixtures/walk.abi) | 1847 | 237, 241, 242, 249 |
| [shift](fixtures/shift.abi) | 2772 | 357, 362 |
| [turn](../../fixtures/r19/compact/turn.abi) | 2139 | 285, 290 |
| [live](fixtures/live.abi) | 0 | 33, 69, 72, 73, 74, 75, 105, 108, 109 |

The [compact builder](../../tools/r19/compact.py) produced these packages from closed synthetic exports. Replay needs only the packaged evidence and the pinned repository files.

## What changes

[The generator](derive.py) keeps the original roster authentication, signatures, vote timing, finality and proof checks. It takes the proposer draw directly from [NativeRoster](../../test/r19/native/NativeRoster.sol). [WindowState](WindowState.sol.in) changes how that draw reads participation.

For endorsed epoch T, the authenticated parent opens five observations from T−7 through T−3. Each observation occupies 40 bits, including eight bits of length. A missing record differs from a present record with zero participants. The 32-bit endorsed epoch and the five observations fit in one slot.

T uses the first four observations. T+1 uses the last four. A later update compares every overlapping length and bitmap before replacing the snapshot. If the window spans midnight, the verifier matches old participants to the new list by sorted key ID, counts each key once and uses current weights. The third rule still requires the full retained interval before participation can affect the draw.

This works only when accepted epochs strictly increase. Returning to an earlier epoch during preparation can require observations that this verifier has discarded. The experiment leaves the recovery verifier and all original contracts unchanged. It gives no new authority to a relayer and authorizes no real assets.

## Measured costs

[The Forge tests](WindowLink.t.sol.in) measure gross gas around the call to `advance`. Setup runs separately. The tests count changed slots and slots that go from zero to nonzero at the verifier. These gas figures exclude transaction intrinsic charges.

| Heights | Evidence bytes | V1 call gas | V2 call gas | V1 new slots | V2 new slots |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1847 to 1895 | 39,520 | 7,699,586 | 6,891,106 | 88 | 54 |
| 1895 to 1927 | 36,512 | 6,300,972 | 5,620,868 | 28 | 0 |

A separate offline simulation used the Ethereum execution layer specifications for Amsterdam at commit `16898000911c1e3caa57be08509536c10ae92d3e`. It used unsigned local transactions with an explicit sender and zero fees, chain 31337, a synthetic block limit of 199,999,619 gas and a transaction allowance of 90,000,000 gas. These direct update charges include calldata and state costs. The Forge command above does not run this simulator.

| Final height | V1 simulated gas | V2 simulated gas |
| --- | ---: | ---: |
| 1895 | 15,862,317 | 12,061,158 |
| 1927 | 9,165,614 | 6,028,150 |
| 1935 | 6,853,320 | 6,024,356 |
| 1991 | 16,078,611 | 12,190,949 |

At an allowance of 16,000,000 gas all four V2 updates succeeded. The first V1 update ran out of gas in a nested call. It succeeded at 16,777,216. A successful charge alone does not establish the minimum allowance. Creating the verifier cost 62,693,533 gas for V1 and 63,598,124 for V2. Creating the separate helper cost 14,660,783 in each case.

These are synthetic measurements. There was no public deployment or live receipt. Gas depends on the fork, build, history and initial storage. Machine speed affects elapsed time. This run gives no bound on prover latency, throughput or performance on validator hardware.

[Validator set costs](../continuity.md#validator-set-costs) · [Research index](../README.md)
