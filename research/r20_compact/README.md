# Eight signed frames for an old-day handover

This lab checks one regular native finality transition per call on chain 31337. It uses the same reviewed BLS bodies, schedule and genesis as the [full replay](../r20_native/README.md). The archive identifies this verifier as version 21. Pin its deployed runtime and bootstrap independently.

## What each proof establishes

The previous accepted state A starts at genesis. The selected checkpoint E must be an exact epoch start. The transaction history in E must open A's root at the next height. The current roster must match the authorization already held for that day. The caller supplies the ordered list once, including the compressed keys, account identities, weights and activity.

T starts two epochs after E. The proof opens the last parent P of T and checks the earlier justification of E, both checkpoint roots, previous participation and three randomness records. Where proposer selection uses a participation window, four additional records cover epochs t−7 through t−4 for T's epoch t. The verifier runs the native epoch transition before including any vote from T. It checks the resulting finality record under the signed T and requires E as the exact finalized epoch and root.

Eight consecutive signed frames from T through T+7 bind the proposer, RANDAO, body, votes and native roster. A duty must predate its inclusion. Previous-epoch votes and current-epoch votes consume separate first-voter bits. A repeated signer gets no further weight. The verifier checks the source, target, activity and native weight for each credit. The terminal finality record must match the computed state. The current target tally must strictly exceed the native threshold before the next epoch.

Only E enters the archive. Its continuation is T's block root. The observation records T's slot, the final checked slot and the voting roster. When E contains the next list commitment, authorization follows all these checks. Neither the successor list nor a frame at midnight can contribute. For example, the trial checks slots 280 through 287 to authorize the next day from slot 264. A later call can use that list to verify slots 312 through 319 and publish slot 296.

## Assumptions and scope

This proof assumes native FFG safety and at least one honest validator executing the exact endorsed T among the counted voters. The contract checks the justification and participation openings at P. It relies on that execution assumption for the earlier tally, state transitions and native key registration. It does not replay a full intervening history. T remains an endorsement target. No additional signature is requested.

The adapter accepts only a complete interval from E through T+7 with consistent roster commitments and no skipped slot in that interval. It requires the native version of the vote and proposer rules implemented by the trial, eight slots per epoch and a roster of at most 32 keys. Delayed finality, a missing handover or a future schedule lookup stops the path. The schedule and version at the actual fix come from `effectiveRule`. Application effects and transaction outcomes require separate evidence.

## Local reproduction

Use the same local prerequisites as the full replay and a new external work directory on a volume with over 19 GiB available. On Windows use the verified hidden console launcher and capture output to a local log. The following command takes the closed six-seat export and its matching compact state openings.

```text
python -B -m research.r20_compact.legacy WORK CLOSED_EXPORT OPENINGS
```

The regression first compares independent payload encodings and then checks two authorizations, a later proposer window, both relay accounts and rejected submissions on loopback. It uses earlier native rules.

For a new fixture, pass the full replay's clock and pin to `build.build(work, clock, pin)`. Set the fresh Lab's artifact directory to the returned path. Call `replay.deploy(lab, pin, initial)`. Use `source.make_link(clock, lists, frames, openings, old_height, selected_height)` with the full replay's unpacked lists and frames. Supply native StateProof bytes as `openings[slot][hex_key]` at P, T and T+7. Pass `installed=True` only for a list previously installed in this deployment. `replay.submit(lab, link, seat)` checks the decoded observation and supporting weight in the receipt. The caller separately compares these against the native records.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
