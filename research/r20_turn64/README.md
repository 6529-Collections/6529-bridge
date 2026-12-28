# Turn 64e with V25 on Prague

This experiment compares a complete list opening with reuse of an ordered set of 64 key and account pairs on two fresh, disposable Prague chains. Each chain starts from the same [pre-vote inputs and closed history](pins.json). The [builder](build.py) uses the [existing V25 transforms](../r20_medium/build.py) with the independent 64e bootstrap. The [template pins](sources.json) use LF line endings. The experiment leaves earlier verifier builds unchanged.

## Evidence and checks

The [reader](source.py) validates all sealed members, the 6,096 contiguous blocks and their state, the daily input schedule and 22 native roster roots. Each block after the first carries one aggregate for the previous slot with eight unit counts. The trial has no user transactions. Its 300-second slots give 288 slots per day. Rule 20 starts at slot 5472.

The EVM checks compact links from genesis. For each selected slot E it checks ancestry, the authenticated state openings at E + 15, eight consecutive signed frames from E + 16 through E + 23, and finality observations. It records E only. The harness compares each observation with the native finalization log and reads it again after both changes. The reader checks all 759 native records against the corresponding block roots and realization slots. Each EVM replay selects 23 of them. Only the selected windows undergo EVM signature checks. The comparison assumes the native chain validated execution, public key possession and roster derivation.

Both routes first install 20 complete lists and finalize 19 daily roster decisions. At slots 5736 and 6024 the old voters authorize the next root. One route supplies all 64 entries again. The other opens the signed v2 registration and matching roster record, proves equality of ordered compressed public key and account pairs and supplies 576 bytes of new weights and flags. The second reuse reads the original day 20765 keys. Both paths check the stable account permutation, including its upper word, and the independent reader recomputes the duty masks, selection power and primary proposer positions for the eight supporting frames.

## Local Prague receipts

Each route has 49 successful transactions. Each has a 16 million gas allowance and at most 125,000 input bytes. Actual peak usage was 14,733,139 gas and 41,785 bytes. The deployed verifier is 23,854 bytes. Input counts include creation data. The numbers exclude previews, failed controls, offline work and native block production.

| Selected slots after each change | Route | Successful gas | Input bytes | Refusals | Refused gas |
| --- | --- | ---: | ---: | ---: | ---: |
| 5768 and 6056 | Full | 632,281,603 | 1,541,136 | 14 | 54,934,048 |
| 5768 and 6056 | Reuse | 607,175,339 | 1,485,264 | 18 | 5,381,868 |
| 5776 and 6064 | Full | 632,380,520 | 1,541,104 | 14 | 54,933,038 |
| 5776 and 6064 | Reuse | 607,277,904 | 1,485,232 | 18 | 5,380,858 |

Four creations cost 14,845,781 gas for 70,204 bytes. The common 39 transactions after setup cost 532,071,321 gas for 1,270,204 bytes. The remaining six successful transactions include both old-day decisions, both list operations and two post-change publications. The table below shows these legs separately for the later pair of checkpoints.

| Slot or list | Full gas | Reuse gas | Full bytes | Reuse bytes |
| --- | ---: | ---: | ---: | ---: |
| 5736 | 14,593,509 | 14,593,509 | 34,788 | 34,788 |
| Day 20766 | 13,399,839 | 949,783 | 30,820 | 2,884 |
| 5776 | 14,704,561 | 14,586,417 | 34,724 | 34,724 |
| 6024 | 14,632,531 | 14,655,331 | 34,724 | 34,724 |
| Day 20767 | 13,399,839 | 949,823 | 30,820 | 2,884 |
| 6064 | 14,733,139 | 14,625,939 | 34,820 | 34,820 |

Each change replaced all 64 weights. Both kept the same ordered identities. The paired route saved 25,102,616 gas and 55,872 bytes on the later schedule, including the higher cost at 6024. The [replay](replay.py) compares all 23 signed update inputs by their Keccak digests, and requires identical selected records, eligibility and support in both arms.

| Selected slot | Realized at | Supported through | Credited stake | Eligible stake |
| --- | ---: | ---: | ---: | ---: |
| 5736 | 5752 | 5759 | 2,899,256 | 3,332,864 |
| 5768 | 5784 | 5791 | 2,934,048 | 3,334,912 |
| 5776 | 5792 | 5799 | 2,948,048 | 3,334,912 |
| 6024 | 6040 | 6047 | 2,931,048 | 3,334,912 |
| 6056 | 6072 | 6079 | 2,884,840 | 3,336,960 |
| 6064 | 6080 | 6087 | 2,947,840 | 3,336,960 |

All four lookback epochs had full participation for each row above. Seven groups contributed 56 unique voters to each final support tally. The account-ordered slots exercised both words of the permutation. At 5793, position 22 selected index 43. At 6081, position 56 selected index 54. Positions and indices are zero based.

The submitter who installs the list and publishes the next checkpoint differs from the caller who recorded the old-day decision. The first caller previews the same publication and then loses a duplicate after the other caller succeeds. Every refusal checks the error selector and unchanged state. The controls cover early installation, early and late reuse, duplicate installation and the losing publication. Full-list controls also change an account and omit a row. The reuse controls try old weights, a changed flag, an omitted row and a truncated roster proof. The two routes therefore have different refusal workloads.

## Reproduction

Use the sealed synthetic archive as `$Archive`, a new directory on a volume with over 19.75 GiB free, cached Solidity 0.8.37, Foundry 1.7.1 and the same Python environment as the [V25 replay](../r20_medium/README.md). Run from the checkout root. The [runner](__main__.py) uses two offline compiler jobs. All transactions have zero value on local chain 31337.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.r20_turn64.test_turn research.r20_medium.test_medium
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_turn64 $Archive ../finality/r20-turn64/repeat
```

The output directory includes the generated lab, individual receipt transcripts and a deterministic summary with SHA-256 `7909f7bae0c93039b7766fc0d489a901370c1b88568d3189bf294e35248815a1`. The [portable tests](test_turn.py) check pins, calendar, grouped vote counts and wide participation bits without requiring the archive or running an EVM.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
