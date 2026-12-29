# Local Rule 20 signed replay

This experiment accepts one branch on a fresh local Prague chain with ID 31337. Only use public fields from sealed synthetic inputs. Pin the genesis profile, release and schedule independently. Readers must also pin the exact archive runtime and bootstrap. No relayer identity grants authority.

## Evidence

The [delivery and restart checks](boundaries.md) compare application deadlines with the first usable signed evidence and test reader recovery across two changes of authority.

The relay starts at a Rule 1 genesis and checks each raw signed block in order. It verifies the parent, slot, rule, activated schedule root, StateV2 hash, proposer draw, BLS proposal and RANDAO, body sections and included votes. A duty uses its own day's roster and seed even when included on a later day. The first occurrence of a key in a vote epoch consumes participation. Weight requires activity and the matching target and source. Signature multiplicity never multiplies weight.

At each epoch start the relay applies all four native finality rules in order before counting this block's votes. A skipped boundary uses the latest real parent. The archive remembers only the final pair realized after processing all crossed boundaries and checking the entire signed block. A repeated physical root retains its first observation. The observation stores the checkpoint's actual state, slot, time and roster. Its continuation is the signed realization block root. Both support and realization slots refer to that frame. The voting roster identifies the most recent target needed by the winning rule. Rules 1 and 2 use the previous target. Rules 3 and 4 use the current target. The relay checks each earlier tally against its own day. A caller with a native 0c1a proof can use `verifyRealization` to compare the entire recorded finality state against the replay digest.

Opening a successor list only stages it. Before the first new-day frame, an old checkpoint carrying the new roster commitment and activation slot must have finalized in a checked old-day block. The activation block cannot supply this authorization, even through an earlier duty carried across midnight. `authorization(day)` records the old checkpoint root and the actual block root, slot and height of realization. Consumers can check additional 0c29 evidence against that checkpoint when the native rule supplies it. Use `effectiveRule(slot)` for the first slot of the fixing epoch. The verifier derives that rule and prefix from the pinned calendar through the verified head, including skipped slots. The rule in the selected checkpoint can already differ. At the crossing the verifier checks the actual new block's own rule, prefix and authorized list independently.

## Local checks

From the project root use the approved hidden launcher with local logs on Windows. Supply a fresh external directory for each command.

```text
python -B -m research.r20_native.regress ../scratch/replay
python -B -m research.r20_native.legacy ../scratch/loopback
```

The first command runs Foundry against older signed histories, including the negative activation-only snapshot. The second runs a new loopback Anvil, reconstructs complete frames from CE, matches archive receipts and checks duplicate refusal. These exercise earlier rules. A Rule 20 test also needs the new profile and signed blocks, typed transaction verifier and native record openings.

For an integrated run, `source.bootstrap` takes the trusted profile path, its independently checked SHA-256 hex digest and the finite number of days. It returns the clock, bootstrap pin and initial tuple. `source.package` takes the clock, initial tuple, ordered roster records and a sequence of raw CE, decoded StateFields and transaction pairs of ID and signature CE per block. `build.build` takes the new external directory, clock and pin. It checks the source inputs, compiles the body and pins its runtime in the evidence checker. Pass the returned artifact directory to the local Lab. `replay.install` takes the Lab, clock, pin, initial tuple, rosters by day and frames. It returns observations by epoch, authorizations by day and block heads by height.

## Sealed day-one comparison

The separate synthetic handover trial keeps the 18-entry accelerated schedule. It adds a 0c29 registration record on its own network under Rule 1. Day two uses Rule 2. It provides no evidence of Rule 20 transaction execution or a 1608 effect.

`day1.load(directory)` checks the fixed manifest and all 414 input digests, including the precommitted profile. It returns the clock, pin, initial tuple, rosters, frames and state openings. Pass the sealed directory and the two matching artifact directories to the local comparison.

```text
python -B -m research.r20_native.compare_day1 SEALED_DIR FULL_OUT COMPACT_OUT
```

The comparison checks every finalization, all available post-genesis finality preimages, both compact advances and the separate underweight case on a new loopback chain. A refusal in the compact path leaves the last selected checkpoint unchanged. The full reader can still establish that the selected block finalized under native consensus.

## Limits

This is a single-branch differential check with a 32-key bound, eight slots per epoch and one committee per slot. It relies on native validation of key possession, state execution, fork choice and proposal timing. It also assumes the pinned rule family preserves the supported vote, proposer and finality semantics. Application state, recorded transaction results and destination effects need their own exact proofs and checks.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
