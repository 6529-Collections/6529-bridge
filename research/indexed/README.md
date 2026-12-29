# Replay a Keccak checkpoint

A checkpoint gives Ethereum a block root that many applications can share. A separate proof opens a particular fact under that root. No accounts or transactions are copied into Ethereum storage one by one. Anyone can relay the proof. No bridge committee signs it.

## Run locally

Use Python 3.12 with the [locked packages](../../requirements-ci.lock), Foundry 1.7.1 and both native Solidity compilers installed through Foundry. The [indexed job](../../.github/workflows/ci.yml) shows the setup. You can also point `SOLC_0_8_30` and `SOLC_0_8_37` at local compiler binaries. Run either command from the repository root.

```sh
python -B -m research.indexed.replay choice
python -B -m research.indexed.replay cached
```

Each command rebuilds eight contracts, checks their creation hashes and starts a fresh local Anvil chain for each route. It uses only Anvil accounts on chain 31337. You need no wallet, API key or external node.

Look for `matched all eight creation hashes` on the first line. The remaining lines give the profile, route, accepted height and gas for the two successful calls at that height. A different hash, state, receipt status or gas total fails the run. Check compiler versions, line endings and Foundry version before investigating a mismatch. Keep the pinned inputs unchanged.

Next, [read two records and prove absence](READ-PATHS.md), or [measure the eight verifier modules](../../docs/testing/keccak.md).

## Supported publications

The gate accepts a first checkpoint at 288 or 296. It requires an accepted predecessor for 304. Both implementations use the initial program at 296 even when a relayer has already published 288. The initial program requires a recorded opening before a relayer can call `advanceOnce`. The 304 program supports a self-contained proof as long as the call fits the input limit.

The [routing check](routing.py) compares `advanceOnce` and `confirm` at 296, then publishes 304. It extracts the 296 ancestry proof from the signed 304 packet and reads the earlier NIC record. The choice profile publishes 288 with its recorded proof. The cached profile has no saved 288 proof. Its additional dispatch check starts with a reconstructed local 288 head. Its recorded two-step replay starts at 296 on a separate empty chain.

The current [build and gas pins](routing.json) reuse the original calldata and expected states. Installation costs 32,068,079 gas for choice and 58,059,383 for cached. The last update on the 296 to 304 route costs 5,475,425 and 5,451,436 gas respectively.

## Read the result

**Original measurements.** Append `--original` to either replay command to reproduce the table below. The [archived sources](archive/) preserve the exact inputs to the published gas, coverage and paid relay experiments. The original manifests remain pinned to those files. Use the current sources for new integrations.

| Profile and route | Installation gas | Accepted heights in order | Gas for the last update |
| --- | ---: | --- | ---: |
| choice, both | 32,052,138 | 288, 296, 304 | 5,476,635 |
| choice, jump | 32,052,138 | 288, 304 | 5,488,694 |
| choice, two | 32,052,138 | 296, 304 | 5,475,385 |
| cached, two | 58,023,320 | 296, 304 | 5,451,583 |

The two routes starting at 288 answer a specific question. Once Ethereum has accepted 288, publishing 296 and then 304 costs 11,811,275 gas. Going straight to 304 costs 5,488,694 gas. In the latter case Ethereum never published 296 for applications to use. The test says nothing about an arbitrary gap.

The cached verifier installs more data up front. Count that cost when comparing a short run. These are local Prague receipts. They exclude rejected calls, proving time, application reads and relay payments.

## Can I skip a checkpoint?

Use the [offline planner](plan.py) with the same locked Python dependencies. It compares prefixes of the recorded routes on an already installed test gate. Each height has one root in these fixtures. Supply every previously published height in order. A height alone does not identify a live root.

Suppose the gate already published 288. The first request accepts any checkpoint from 304 onward. The second example adds a caller that needs the exact root at 296. Both examples allow an age of 9,600 seconds at use.

```sh
python -B -m research.indexed.plan choice --published 288 --minimum 304 --max-age 9600
python -B -m research.indexed.plan choice --published 288 --minimum 304 --exact 296 --max-age 9600
```

The first plan costs 5,488,694 gas and publishes 304. The second costs 11,811,275 gas and publishes both roots. At the earliest possible common read time, 296 is exactly 9,600 seconds old. Add `--delay 1` to the second command and the result becomes `no-supported-route`. A jump already made cannot supply the missing publication later.

Pass `--now` in synthetic Unix seconds to start later. The planner uses the later of that time and the gate's earliest publication time, then adds the supplied delay. Include your estimate of proving, transaction and destination finality delays still outstanding. Zero delay gives an optimistic lower bound. Each answer still needs a valid application proof. The planner reads local files only and cannot establish proof availability, live cost, destination finality or the state of a deployed gate.

## What the verifier assumes

This is a fixed 4,096-seat synthetic trial with short grants covering slots 288 through 351. The starting assumption is a native finalized block at height 264 and valid role enrollment. [RosterLite](RosterLite.sol) checks the roster and grants against the pinned prior state. The trial separates vote, proposal and randomness duties and binds the signing leaf to the duty slot. The consensus model assumes enough honest native voters executed the target state. It covers selected state transitions in an experimental client.

[Trial](Trial.sol) checks the native evidence. [Burst](Burst.sol) binds that evidence to the proof and publishes the checkpoint. [The replay](replay.py) uses different senders for preparation and confirmation. It checks that preparation alone leaves the accepted state unchanged and rejects early confirmation, duplicate calls and a modified proof at height 304.

[The compiler driver](compile_lab.py) rebuilds the modules with Solidity 0.8.30 and the gate with 0.8.37. It first builds the roster against the reader types, then builds the reader with the actual roster hash. The [choice](choice.json) and [cached](cached.json) manifests pin inputs, compiler outputs, gas and expected state. The fixtures contain synthetic calldata and program tables. This replay verifies existing proofs. It does not generate fresh ones or establish security of the proof system.

The `P128` Solidity modules use and adapt the MIT-licensed [leanVMSolidity sources](https://github.com/AztecProtocol/leanVMSolidity/tree/7635bd86b9f22c5d21ea753bd7aec0bee889d458). Keep their license identifiers and exact source bytes when reproducing this run.

[Research index](../README.md)
