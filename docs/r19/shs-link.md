# SHS checkpoint verification across multiple blocks

In the first local trial, [ShsLink](../../test/r19/shs/ShsLink.sol) accepted height **296** directly from **264**. A reader then verified a NIC total of **36 from one rater** under the new block. The linear [reference verifier](shs-replay.md) reported the same block and state. Both tests used the same synthetic six-seat history on local chain 31337.

## Update cost

| Step | Gas | Calldata or creation input |
| --- | ---: | ---: |
| Deploy the direct verifier and its proof reader | 5,086,100 | 25,725 bytes |
| Deploy the fact reader | 2,339,150 | 10,938 bytes |
| Advance from 264 to 296 | 3,129,758 | 78,500 bytes |
| Attempt to deliver that update again | 2,794,370 | 78,500 bytes |
| Verify the NIC total at 296 | 66,342 | 1,028 bytes |
| Advance from 296 to 304 | 3,235,254 | 81,156 bytes |
| Attempt to reuse the old proof at 304 | 59,162 | 1,028 bytes |

These are receipts on a fresh local Prague chain. The duplicate transaction reverted and paid the calldata floor. Simulate against the current head before submitting. A simulation cannot guarantee a win if someone else delivers first. The two accepted updates used different senders. For each, the other account successfully simulated the exact same bytes first.

The reference spent 9,834,762 gas and 195,820 bytes in three transactions to reach the same 296 result. The direct update cost about 68% less. Both runs exclude the shared [BLS prefix and duty setup](shs-replay.md) from that comparison. The direct path needed evidence through **320**, eight slots later than the reference. It adds one native epoch of evidence collection in this example. It has no separate signing step.

## What the proof means

The old BLS verifier reached height 287. Its last finalized block, 264, established the ordered next roster and activation at **slot** 288. Trial 01 pinned the SHS role keys and the reveal commitments outside that history. Its chain-specific bootstrap is `0x3fe00ec2fc29da10144b7503b6572cd823263c74644f2785c1614413730bb8a3`. The program and starting checkpoint must be authenticated by the caller.

1. A relay supplies the candidate E at 296 and P at 311. History paths show 264 and 287 under E. Two more paths show E and the next target at 304 under P. The trial is gapless. Inferring epoch-start targets directly from heights would be wrong in a history with skipped slots.
2. [Six openings](../../test/r19/shs/ShsOpenings.sol) under P establish its Finality record, two participation bitsets and three epoch mixes. In this restricted example every participant was active and every first inclusion counted. The contract checks the totals against the old chain's independently authorized list. Real histories can contain first inclusions worth zero. The general path must account for them.
3. At 312, T's own state records E as finalized. The verifier reproduces the epoch transition. One validator missed the vote at slot 311. The other five had 96,749 of 113,464 weight at the boundary.
4. The contract reconstructs nine signed frames from T through 320. It checks the proposer and vote assignments, actual signature leaf indices, committed randomness, parent links, idle history, detached duties and exact Finality record in every frame. The votes justifying T carry 96,749 weight before the next boundary. A last-slot vote included at 320 can count only after the transition. The new result is E alone. Neither T nor the later head is published as finalized.

The verifier assumes that validators with sufficient native voting weight validate the target and its parents according to the native rules. An opening by itself establishes no finality. The terminal proposer alone cannot authenticate its history. A party submitting these bytes receives no consensus authority. This check does not replay source transactions or resolve competing branches independently.

The contract verifies the native SHS signatures directly. No zero-knowledge proof or Ethereum proof precompile is involved. It covers only epochs 36 through 38 of this gapless, idle projection with six seats and one committee member per nonempty slot. Trial 01 pins the role keys separately. The later [registration trial](shs-registration.md) proves them under the old electorate's finalized state. The caller still depends on the earlier BLS chain. The preloaded score illustrates state access. It does not demonstrate a new rating arriving under live SHS consensus.

## Reproduce the checks

The Solidity tests use the included synthetic fixtures. The receipt runner and generator also require the original native trial export [`suffix-01.json` with its frozen digest](shs-replay.md).

```sh
forge test --offline --match-path 'test/r19/shs/*.t.sol'
python -B -m tools.r19.shs_links suffix-01.json fixtures/r19/shs/links-01.abi
python -B -m tools.r19.shs_link_cost suffix-01.json direct01.json
```

The [generator](../../tools/r19/shs_links.py) emits four cases. Three start at 264 and end at 288, 296 and 304. The last advances from 296 to 304. All use nine signed frames. The complete fixture has SHA-256 `4ab24372a4003e5a556eed38d92a0ddc57accfc7b3a0d9c6c208aaa58b56ebda`. [The tests](../../test/r19/shs/ShsLink.t.sol) check the authenticated ancestors, actual leaf index, full vote window, relay replacement, repeat delivery, regression and proof reuse against another root.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
