# Delayed finality at slot 336

Version 23 adds one delayed realization to the [late vote trial](../r20_late/README.md). It uses the same sealed bootstrap, rules 1 and 2, six validators and 300-second slots. The application must pin the new reader and its runtime. Earlier readers retain their existing proof formats and deadlines.

## Why slot 312 can follow 304

The state at slot 320 records slot 304 as final. Its last support came at 328. On this branch slot 320 never appears as the finalized checkpoint. The next eligible checkpoint is 312. Its first realization in this archive is 336, three epochs after the checkpoint. Support for that proof runs through 343. The reader requires a higher selected height and a later last supporting slot on every accepted call.

Both test paths start by authenticating the next roster at 264 under the old electorate through 287. One path goes directly to 312. The other first accepts 304 with evidence through 328. Both produce the same observation for 312.

## How the proof works

The accepted checkpoint opens under the transaction history of 312. Three more history paths bind 312, 320 and 328 to the parent at 335. Their roots must match the selected block and the two retained native checkpoints. On the route through 304, the earlier continuation at 320 and saved terminal root at 328 must match those same checkpoints. The authorized day and active weights stay fixed throughout the interval.

At 335, the oldest retained checkpoint is epoch 40. Both justified fields still identify epoch 39 and the exact root at 312. The proof opens the two participation masks, checks the weight bounds, and reads the previous and current tallies of 88,500 and 87,500. It verifies the three randomness records used by the proposer and committee draws.

The reader runs the native epoch step before counting votes in 336. The four-bit mask shifts from 14 to 12. Both thresholds pass. The new mask is 15. Rules 2 and 3 apply in order, selecting the same epoch 39. The current justified checkpoint becomes epoch 41. The signed frame at 336 must contain the resulting finality record after its own body runs. Eight signed frames through 343 establish 89,000 supporting weight out of 106,500 on the executed target at 336.

The same honest execution and native consensus assumptions apply as in the late vote trial. Participation bounds do not reconstruct each vote before the opened parent. The proof relies on the native voters who executed the exact endorsed target for that earlier state. The reader publishes only 312 on this step. It cannot certify a different delay, promote the terminal frame, or derive a new electorate from this proof.

## Local comparison

Use the [full replay](../r20_native/README.md) prerequisites. On Windows use the verified hidden launcher and keep the logs local. Supply a new external work path with over 19 GiB available. Call `research.r20_delayed.build.build(work)` for the artifact directory. Pass it, the sealed archive through 328 and its continuation through 344 to `research.r20_delayed.trial.run`, in that order.

Two disposable local chains check the direct and overlapping paths. Controls include an attempt to select 320, incorrect ancestry, swapped openings, incomplete evidence and replay. Two calls to the pure helper also check the saved continuation and terminal comparisons separately. These calls use different inputs without modifying contract storage.

Application tests use `deploy`, `make_link` and `submit` from `research.r20_delayed.replay` in the same order as version 22. Choose the prior height 264 or 304 to match the accepted checkpoint. The helper derives the full roster requirement from that choice.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
