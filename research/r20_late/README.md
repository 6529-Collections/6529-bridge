# One late vote for the executed state at slot 320

Version 22 is a separate local reader for a sealed six-validator trial. The [eight-frame reader](../r20_compact/README.md) keeps its original deadline. The new reader accepts a ninth frame for one specific proof. It uses the same native signatures and the same threshold.

## Decision

Accept the finalized checkpoint at slot 304 only after checking the signed inclusion at slot 328. The state at slot 320 already records 304 as final. Native votes endorse the execution of that exact state. They do not give slot 320 a finality record of its own.

The first call opens the previous accepted root in the history of slot 264. It checks the old roster, the finality transition at 280 and the signed frames through 287. The old voters provide 90,000 weight out of 106,500 before the change at 288. Only then can the new day use the roster commitment from 264. This deadline stays fixed.

The second call proves ancestry from 264 to 304. It verifies the next list against the commitment, then opens the state at 319 and checks the native transition before processing any votes in 320. It verifies consecutive signed frames from 320 through 328 using one roster. The last frame uses the new epoch's proposer draw. The vote uses its own earlier duty epoch, seed and committee.

| Evidence | Credit for the target at 320 | Native state |
| --- | ---: | --- |
| End of slot 327 | 70,000 current | Below the minimum of 71,001 |
| Epoch transition before the body of 328 | 70,000 previous | Finalized epoch 38, justified epoch 39 |
| Duty 327 included in 328 | 88,500 previous | Same finalized and justified epochs |

Both finality records and both participation masks at 327 and 328 must open under the corresponding signed roots. Index 3 adds 18,500 exactly once. Its vote must match the previous justified source and the target at 320. The first inclusion consumes its bit even if it earns no credit. The archive records 304 as the selected block, 320 as the realization slot and 328 as the last supporting slot.

The sealed continuation lets us try selecting 320 with a new proof through 343. Its parent at 335 does not show the required justification of 320. The reader rejects this proof. Slot 312 first reaches finality at 336, outside this reader's two-epoch realization interval. The archive ends at 344 before it can support a fresh proof for 328.

## Limits

This decision assumes native consensus safety and at least one honest voter who executed the exact target at 320 among the credited voters. Signed frames check the supplied inclusion path. They cannot independently establish that the terminal block at 328 is canonical. Key registration and the state before the opened parent depend on native execution. The reader accepts no additional authority from a relay.

The trial uses synthetic rules 1 and 2 and a pinned bootstrap. Its schedule has no backup or account-ordered proposer in scope. The build retains all roster commitments and skips unused account-order storage. It pins the helper code and uses one optimizer run to fit the deployment limit. Later rules, an actual Rule 20 transaction, a real network and authorization over assets are outside this test.

## Reproduction

Use the [full replay](../r20_native/README.md) prerequisites, an empty external work path and over 19 GiB free. Run through the verified hidden launcher on Windows. Keep both closed archives and logs local.

Call `research.r20_late.build.build(work)` to get the artifact directory. Pass that directory, the sealed 328-frame archive and the sealed 344-frame continuation to `research.r20_late.trial.run`. The test uses a fresh loopback chain with ID 31337. It checks the two archive entries, the two relay accounts, the exact late credit and the refusal of a new proof for 320. The shorter archive alone runs the same checks up to 328.

For application tests, import `deploy`, `make_link` and `submit` from `research.r20_late.replay`. Use the compact reader's argument order for the two calls from genesis to 264 and from 264 to 304. Pin the new runtime and verifier version independently in the application.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
