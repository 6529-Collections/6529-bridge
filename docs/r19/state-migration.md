# How the bridge follows a change in Validator signatures

**The released Validator depends on BLS.** Validators use BLS to sign proposals and votes and to reveal randomness. A post-quantum signature protects the software release list that Validators use to select updates.

The [native SHS experiment](shs-transition.md) switches all three duties at slot 288 on a separate synthetic branch. It uses a fixed test enrollment and the original BLS history through slot 287. The numbers below describe the BLS reference branch.

Anyone can relay the native evidence. The bridge adds no signing group, second threshold or extra signature from a Validator. The six participants in the [fixture](../../fixtures/r19/native-votes.abi) have no special role outside that test. This is an offline rehearsal on a single synthetic branch. It activates no new rule.

## What each part uses

| Part | Current dependency and limit |
| --- | --- |
| Validator software | At Validator `bd0c6069`, `crates/releases/src/{sig,pq}.rs` require ECDSA over secp256k1 with SHA-256 and ML-DSA-87 on the release list. [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) specifies ML-DSA. The list authenticates software distribution. |
| Native proposals, votes and randomness | [NativeEvidence](../../test/r19/native/NativeEvidence.sol) checks BLS12-381 for `6529.ChainProposal.v1`, `6529.ChainVote.v1` and `6529.ChainRandao.v1`. [CheckpointBls](../../test/r19/CheckpointBls.sol) uses the proof-of-possession suite with SHA-256, 48-byte public keys, 96-byte signatures and [EIP-2537](https://eips.ethereum.org/EIPS/eip-2537) operations. It assumes native registration checked key possession. |
| Commitments | The release and fixture files have SHA-256 digests. The [bootstrap](../../test/r19/native/NativeRelay.sol), [rosters](../../test/r19/native/NativeRoster.sol), [state](../../src/StateV2.sol), blocks and continuation identifier use Keccak-256. These hashes bind bytes. Finality also requires native signatures and voting rules. |
| Proof sent to Ethereum | The [reference bridge](../../test/r19/state/ReferenceBridge.sol) uses direct signed history. It has no succinct proof or separate proving setup. It still needs BLS pairing verification. The [FRI experiment](../../research/weights.md) checks a calculation on sample weights and cannot establish native finality. |
| Ethereum | [Validator votes use BLS](https://pq.ethereum.org/transition/). Ordinary [externally owned accounts](https://ethereum.org/en/developers/docs/accounts/) use ECDSA. A relay key pays for submission. It cannot certify 6529chain state. A transaction receipt alone does not establish Ethereum finality. |

Earlier [synchronized hash signature trials](daily-keys.md) and [stateless signature trials](hash-checkpoints.md) are separate experiments. A synchronized hash signature (SHS) requires the signer to track which positions it has used. [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final) specifies stateless SLH-DSA. Neither trial activates native SHS or supplies credentials the state bridge accepts.

## Two changes that can happen at different times

A native rule determines the valid evidence for a duty. A verifier version determines which rules, transitions and proof formats the destination can check. Keep the two numbers separate.

The [offline check](../../tools/r19/state_migration.py) reconstructs two [finalized states](../../test/r19/state/IStateBridge.sol) from the fixture. The bridge can move directly from A to E while the source processes the intervening history. This prototype still processes every signed block in the local EVM. A compact proof must preserve that result.

| Observation | Height | Slot | Native rule | Verifier version |
| --- | ---: | ---: | ---: | ---: |
| A, already accepted | 24 | 24 | 1 | 1 |
| Vote from slot 287 enters a block | 287 | 288 | 2 | 1 |
| E, the new finalized state | 311 | 312 | 2 | 1 |
| Head that confirms E | 327 | 328 | 2 | 1 |

The vote belongs to rule 1. Its inclusion belongs to rule 2. Both rules use BLS. If the first slot of an epoch is empty, the checkpoint refers to an older block. Keep that block's own rule and time. A verifier can also need a newer rule to confirm a block from before the change.

The name `NativeRelay/Frame.v1` identifies the input format in this exercise. The on-chain contract consumes the original ABI bytes. The [tests](../../tools/r19/state_migration_test.py) give a hypothetical second verifier a new vote format while proposals and randomness remain on BLS. They check selection only. No SHS implementation or key enters the test. An unknown format, a missing intermediate rule, an unsupported transition or a return to an earlier verifier fails the check.

## Order of migration

1. **Establish the starting point.** Independently pin the network, genesis files, anchor header and state, activation, release and schedule. Pin the destination chain, verifier and dependency code. The reference bootstrap covers 18 days with eight slots per epoch and 288 slots per day. The relay cannot select the pins.
2. **Prepare the native change.** The native release must specify the activation slot, keys and domains for each duty, how to register and rotate keys, how to handle earlier votes and when old keys retire. Rehearse proposer selection, randomness, missed slots, changing rosters and weights, missing participants and recovery. A stateful signer must preserve used positions across restarts and failover. A change to votes alone still leaves other duties on BLS.
3. **Verify the handover.** Replay both implementations against identical native histories before changing the application. Require equal results wherever their rules overlap. Carry forward authenticated rosters, schedules, participation, randomness and finality state, or reconstruct them by replay. The continuation hash alone cannot restore them. Verify all intervening transitions and later confirming votes. The previous day's finalized commitment must authenticate the next roster, including its keys, flags and weights. The transition names the first slot of the new day, even if no block arrived in that slot. Open each state claim separately under E.
4. **Retire the old route.** Recheck queued submissions against the current A, E, proof format, confirming history and installed verifier. Rebuild changed jobs. Save the last authenticated state before retiring support for its evidence. Keep historical results readable under their original rules. No old signature becomes post-quantum retroactively. If evidence is missing or an era has no supported verifier, stop advancing. Recover from the authenticated history or make a separate explicit trust-anchor decision. Never let a relay choose a replacement root.

The [reference implementation](../../test/r19/state/ReferenceBridge.sol) has a fixed verifier and no upgrade mechanism. It runs on chain ID 31337. The compatibility check trusts its local release and capability tables. It checks metadata and dispatch, without verifying finality, fork choice, signatures, state openings, contract code or the completeness of history. Application freshness and delivery deadlines remain separate.

## What to require of a compressed proof

Plan for both quantum computers and possible AI-assisted advances in classical cryptanalysis (PAI), even without quantum hardware. Prefer a transparent proof that Ethereum verifies directly. Use established hash families. Keep Keccak-256 where the protocol uses it and SHA-256 where the format specifies it. Keccak-256 and SHA3-256 have different encodings. The [Ethereum Foundation's hash guidance](https://blog.ethereum.org/2026/11/24/pqai-1) recommends Keccak-256 for Ethereum.

Record the exact hashes for commitments, the proof transcript, recursion and public outputs. Identify the final Ethereum verifier, any setup and every signature scheme it relies on. A SHA-256 output alone says nothing about the inner proof's hashes. A pairing wrapper adds a conventional dependency even when the inner proof is transparent. Require the full native statement and test the same inputs against direct verification. Changing proof format gives a prover no authority to change the result.

Ethereum's [draft registration proposal](https://eips.ethereum.org/EIPS/eip-8483) separates registering keys from using them. Its [roadmap](https://pq.ethereum.org/plan/) on 23 December 2026 leaves the activation date and final parameters open. 6529chain has chosen SHS for its native migration. The synthetic slot and key ranges do not set a live activation schedule. No Ethereum upgrade or new precompile is assumed here.

## Reproduce offline

From the repository root with the project's Python dependencies installed, run both commands.

```sh
python -B -m tools.r19.state_migration
python -B -m unittest tools.r19.state_migration_test
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
