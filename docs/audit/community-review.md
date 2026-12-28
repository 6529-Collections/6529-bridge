# Trace a checkpoint from the vote to the payment

The [single-call experiment](../results/continuation.md) carries verified work from block 320 into the next update. Check which information the first call retained, which fields the second call recomputed and whether any caller can replace a saved result.

In the earlier local Keccak trial, one relayer prepares height 304 and another confirms it. An application can then read a rating at 304. A successful read alone tells you nothing about who earned a reward.

For a first review, follow the [read checks](#check-what-an-application-can-read). For a payment review, start with the [competing deliveries](#follow-competing-deliveries). Use the [offline setup](../../research/indexed/README.md#run-locally) and synthetic accounts only. These experiments have no production authority.

## Establish the starting authority

The [first checkpoint](../architecture.md#the-trusted-first-checkpoint) is trusted. For a deployment, compare the chosen network, height and root with a finalized record from an independent Validator. The trial assumes the prior voters finalized block 264 and the source enrolled the role keys correctly. It also assumes enough honest voters executed the later target. The Ethereum contracts check selected consensus transitions over a short history with no skipped slots.

1. Identify the network, prior roster and schedule in [RosterLite](../../research/indexed/RosterLite.sol). In `_anchors`, trace the roster record `0x0c17` and role grants `0x0c28` to the same block root and day. Check where the grants start and end.
2. Follow `_resolve` in [Trial](../../research/indexed/Trial.sol). The history entries at 265 and 288 identify their parents at 264 and 287. The latter binds the first new block to its history. Where does the contract pin the root of 264? What records let an operator check that the old voters finalized it before slot 288?
3. Compare the participation record in `_parent` with the weight used in `_boundary`. Slot 320 records finality for 304. At slot 328 the verifier checks support for the target at 320. In `_frame`, find the transition that runs before the new votes count. Which votes first arrive too late to affect that transition?

Keep the [open requirements](../spec/README.md#open-qualification-gaps) with the result. A digest links evidence to an anchor. It cannot establish that a live network chose the anchor.

## Trace the compressed proof

The trial uses separate stateful hash-based signature keys for proposals, votes and randomness. In `_duties`, the vote in a frame belongs to the preceding slot. Trace the leaf index back to the duty slot minus the grant start. Check which part of the proof ties that index to the signature under the assigned role key.

Compare the ordered duties in `_fold` with the claim that [Burst](../../research/indexed/Burst.sol) constructs in `inspect` or `follow`. Trace the claim's `joint` field into `_verifyBatch`. Which program root applies to 304? Which values bind the claim to this gate and its last accepted identifier?

The [timed replay](../../research/paid_relay/clock20.py) splits the proof across two calls and uses installed program data. Compare two checks.

* [Proof reconstruction](../../research/paid_relay/proving_cost.py) restores omitted siblings from the fixed tree. The runner compares the result byte for byte with the full proof.
* [Packet tests](../../research/paid_relay/test_pack20.py) check that reusing earlier reader bytes reproduces the original input. Inspect the refusal for a different predecessor.

Both comparisons check encoding. Reviewing the program's signature checks and the soundness of the proof system requires separate evidence. The [coverage report](../testing/keccak.md) measures which instructions the fixed packets reach.

## Check what an application can read

Start with the block root in `latest()`. Keep the state root and accepted identifier in separate fields. For the [record checks](../../research/indexed/READ-PATHS.md), compare the same key at 296 and 304. The rating total stays at 36 in these fixtures. A proof from the wrong block still fails.

| Observation | What the application knows |
| --- | --- |
| `open` returns a value | The record exists under the selected published root. The caller still has to check the subject and interpret the value. |
| `open` accepts an absence proof and returns empty bytes | That exact key has no record at that root. |
| No provider supplies a usable path | The record's presence and value remain unknown. |

The [archive tests](../../research/indexed/test_archive.py) use scripted responses. Check that switching providers preserves the key, root and age limit. What happens if the destination block changes during the read? Which independent archive retains the path if the first provider stops?

The [route tests](../../research/indexed/test_plan.py) distinguish a minimum height from an exact root. After the jump from 288 to 304, the gate has no publication at 296. A consumer that needs that exact checkpoint cannot recover it by querying the latest one.

## Follow competing deliveries

In the [race test](../../research/indexed/state_machine.py), a pending identifier can remain visible after another candidate wins. Compare the accepted predecessor before and after the race. Check why the old identifier no longer suffices and which evidence another sender can reuse.

Choose one payment rule for each balance calculation.

* In the [bonded auction](../../research/paid_relay/bonded.py), follow the leading bidder's bond through replacement and selection. Only the winner can bind the output. In [NativeGate](../../research/paid_relay/NativeGate.sol), compare the caller in `Delivered` with the courier committed in storage. If a different courier delivers the same output, who receives each share and who paid the transaction fees?

The [native ledger tests](../../research/paid_relay/test_native_market.py) cover scheduled work funded from a settled reserve and earlier work funded by deposits. The model takes an eligible target from its caller. Review the source of that decision separately. Reconcile the winning price with refunds in the smallest unit. Can a later window spend funds that still back an unresolved job?

## Decide whether the deadline passed

The [bond tests](../../research/paid_relay/test_bonded.py) distinguish a winner who never binds an output from one who binds it and disappears. In the first case the model can return the job budget when the binding period ends. In the second, missing evidence leaves the liability open.

For a bound output, compare the commitment time, Ethereum delivery time and exclusive cutoff. A matching delivery must fall strictly between the first and last. Evidence can arrive later. To prove a miss by absence, check the contract account and empty storage slot under the same finalized header at or after the cutoff. A missing log cannot settle that question. The [header checks](../../research/paid_relay/finalized.py) use a synthetic Ethereum bootstrap and committee. The Python auction assumes the importer already checked the evidence. Trace the bond to the first payers for that evidence. When two failed jobs share an account proof, which job pays the account reward?

The [timed trial](../../research/paid_relay/STOPWATCH.md) missed its scheduled proof budget. Compare the [timing tests](../../research/paid_relay/test_timing20.py) with the first instant the complete source evidence was available. Which tasks ran again? How much time remained for delivery? Record any assumed queue delay and distinguish local inclusion from Ethereum finality. The [payment rehearsal](../../research/paid_relay/SETTLED.md) used a prepared proof and a simulated clock.

## Report a result

If your result suggests a vulnerability, [report it privately](../../SECURITY.md#report-a-vulnerability). Keep the reproduction and supporting evidence out of public issues, pull requests and waves.

For a public reproduction, include the commit, profile, route and fixture digest. Name the rule and test, the expected outcome and what you observed. Give the first differing field or the missing input. Distinguish a check you ran from an assertion you read. Identify results you did not reproduce. For costs, separate installation, successful calls and failed attempts. Name the tool, network and hardfork with each gas measurement.

[Documentation](../README.md)
