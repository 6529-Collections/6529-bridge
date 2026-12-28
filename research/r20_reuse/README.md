# Reuse a verified list when only weights change

The local version 24 verifier can reuse the public keys and account order of an authenticated electorate. It still verifies the new weights and eligibility, the native signatures, the finality calculation and the exact state claim. The calendar and committee bounds of the [compact reader](../r20_compact/README.md) still apply.

## The decision at midnight

1. The archive must already recognize a finalized old checkpoint. That checkpoint must name the next roster root and activation slot. For this synthetic 288-slot day, the supported checkpoint is 24 slots before midnight. The last support for it arrives before midnight.
2. The [permit](PairPermit.sol) opens the signed day's `0c17` and v2 `0c29` under that checkpoint. It checks the old and new commitments, day, count, flags, totals, activation slot and fixing rule and prefix. The [build](build.py) restricts use on the 20-rule test network to fixes under rule 20. Earlier transitions take full lists.
3. Compare the digest of the ordered key and account pairs. If it changes, require a new full list. A stable digest permits the [shorter opening](reuse.sol.inc) of nine bytes per position. References always lead to the original installed table. No caller can override a daily installation. If the shortcut is unavailable, the authenticated full list remains usable.
4. Check the schedule independently at the switch. An eligible vote from the previous day can arrive after midnight. It never contributes to the decision to accept the new authority. Refuse missing prior authority. Neither an incoming list nor a relay can grant authority.

These checks rely on the native executor deriving both digests from the same validated list. There is no approved recovery policy for an expired anchor or a missed handover. The shorter path also relies on honest native voting weight executing the signed target and on independently chosen trust inputs. No claim is made about an arbitrary set of conflicting forks.

## Results on signed synthetic inputs

The [action history](../r20_native/action.md) has 5,840 consecutive blocks. Twenty compact calls from the pinned bootstrap to 5,736 cost 145,884,863 gas and 711,536 input bytes. Old weight 114,880 out of 138,456 endorsed the state recording finality. At 5,760 all six weights change, totaling 138,648. A successful NETWORK execution at 5,770 leaves one authorization at both 5,776 and 5,800. The [full and compact runs](deliver.py) agree on all four signed transaction results, including the failed second execution.

| From the same accepted height 5,736 to the record at 5,776 | Calls | Prague gas | Input bytes |
| --- | ---: | ---: | ---: |
| Install full list during publication, then consume | 2 | 7,442,150 | 37,512 |
| Update weights, then publish and consume | 2 | 6,537,862 | 36,968 |
| [Single call](one_call.py) to update weights, publish and consume | 1 | 6,495,613 | 37,092 |

Initial synchronization and deployments cost extra. The optional [delivery](PairDelivery.sol) and [record](PairRecord.sol) helpers add 610,032 and 466,759 deployment gas respectively. The independent [table inspection](../r20/PairHandover.sol) costs 224,064 gas when used. A bad payload in the single call rolled the entire transaction back, costing 6,470,251 gas. When someone had already published, a stale attempt cost 1,154,970 gas. The successful standalone record cost 91,345 gas. Before quoting, check the accepted height, installation, receiver and event again. A simulation cannot prevent another submitter from winning.

In the [membership history](../r20_native/turn.md), one of six participants loses eligibility at 5,760 without any application activity. The shorter call refused the changed list. The [membership run](membership.py) published 5,768 with the new five-entry list for 6,930,892 gas. At 6,048 the same five changed weights. Publishing 6,056 cost 6,843,193 gas with full rows or 6,111,401 including the shorter update. Both paths reproduced 23 observations. Neither run establishes a live 6529chain or Ethereum result.

## Local reproduction

Use the checked Python dependencies, Foundry 1.7.1 and cached Solidity 0.8.37. Start in the bridge checkout with an approved noninteractive launcher. Keep outputs outside both the sealed inputs and the checkout. Use a fresh absolute directory for each build and a new file for each receipt. Capture both streams in local logs. The variables below denote the separate sealed action and membership directories, output paths and the two hashes in [the membership receipt](../r20_native/turn_receipt.json).

```text
forge build --offline -j 2 research/r20 research/r20_reuse/PairRecord.sol test/r19/state/NativeTransaction.sol test/r19/state/NativeHistory.sol test/r19/state/StateFacts.sol test/r20/SignedPairHandover.sol research/r20_pairs/PairWeights.sol --out READERS --cache-path CACHE
python -B -m unittest -v research.r20_reuse.test_permit
python -B -c "from research.r20_native import action; from research.r20_reuse import build; clock, pin, _ = action.preflight('ACTION'); print(build.build('WORK_A', clock, pin))"
python -B -c "from research.r20_native import turn; from research.r20_reuse import build; clock, pin, _ = turn.preflight('TURN'); print(build.build('WORK_B', clock, pin))"
```

Use the printed artifact directories as `A` and `B`. For the full comparison use the printed [full build](../r20_native/action.md) as `FULL`. The readers run on a disposable local chain with ID 31337.

```text
python -B -m research.r20_reuse.deliver ACTION --readers READERS --artifacts READERS --archive A --output PAIR_JSON
python -B -m research.r20_reuse.deliver ACTION --readers READERS --artifacts READERS --archive FULL --full --output FULL_JSON
python -B -m research.r20_reuse.one_call ACTION --helpers READERS --archive A --artifacts READERS --output SINGLE_JSON
python -B -m research.r20_reuse.membership TURN --seal CLOSED_SHA --blocks BLOCKS_SHA --artifacts READERS --archive B --output TURN_JSON
```

The [older maintenance experiment](archive18.py) uses another bootstrap, an 18-rule history and the full list at every switch. It stops at 4,903 even though the local record names 4,911. The evidence ends four signed frames short of the required support. A maintenance export does not activate the new record or the shortcut.

To replay that measurement, use the sealed vote export, matching checkpoint openings and CLI captures at heights 4,911 and 1,895. The reader compares the entire signed stream with its independent digest. `WORK_C` must be a fresh absolute path. Provide the same reader build as above. The project keeps these large synthetic inputs separately.

```text
python -B -m research.r20_reuse.archive18 VOTES OPENINGS CLI4911 CLI1895 WORK_C READERS WALK_JSON --compile
```

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
