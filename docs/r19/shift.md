# When the roster changes on the first block of a day

One of six synthetic Validators stopped after epoch 84. Its last vote was for slot 682. Five nodes continued. The network later removed the silent key and changed all five remaining weights. Another relay took over on the first block using the smaller list.

The full local replay matched **421 finalized records**. Starting at genesis, the compact relay stopped much earlier, at epoch 102. At one midnight the old set's approval appeared in the first block of the new day. The compact relay needs evidence from the old set before the change. A caller cannot supply a new list to get past that requirement.

## Two midnights in the same signed history

| Native observation | Weights change | One key leaves |
| --- | ---: | ---: |
| New day | 20749 | 20756 |
| Old total and active weight | 118,013 and 118,013 | 138,161 and 121,201 |
| Native minimum to justify | 78,676 | 80,801 |
| First finalized checkpoint containing the next list, height / slot | 836 / 848 | 2,844 / 2,856 |
| Where finality first appears, height / slot | 852 / 864 | 2,860 / 2,872 |
| First block of the new day, height / slot | 852 / 864 | 2,868 / 2,880 |
| Weight counted at the end of the old epoch | 84,592 | 121,201 |
| Old weight included after processing the boundary | 17,339 | 0 |
| Carried total after processing the block | 101,931 | 121,201 |

At slot 840 the chain fixed the new roster. Epoch 105 never produced a finalized record. The first record with the new commitment referred to epoch 106 at slot 848. At slot 864 the client processed the previous epoch **before** admitting the vote from slot 863. The full reference relay processed those steps in the same order. The late vote retained its old weight of 17,339 even though its new weight was 16,561.

Old votes targeted the block at height 844. Only the late participant named height 851 as its head. A proposer signature on 851 and a tally at 851 do not independently prove the execution of that whole suffix. The replay assumes the branch follows valid native execution. It does not turn a relayer's choice of branch into a certificate. The [boundary test](../../test/r19/native/ShiftBoundary.t.sol) starts from an explicit test snapshot at height 820 and replays 40 signed blocks. It also switches senders in a separate local repeat and checks rollback.

The removal was different. The silent validator's seven-day lease ended at slot 2,698. By day 20755 its entry still counted toward total weight, but its 16,960 contributed nothing to the active sum. At slot 2,856 the old roster committed to five entries. By slot 2,872 the old set had finalized that commitment, eight slots before it took effect. The new total and active weight were both 130,592. The new minimum was 87,062. No extra signature was required. In particular the old duty at slot 2,879 belonged to the missing participant.

## What each Ethereum trial accepted

All costs here are local Prague gas measurements. The native schedule had 300-second slots. Each slot took two seconds on the test host. The fixture has twelve daily handovers. SHA-256 of the 3,447 signed blocks with a u64 big-endian length before each block is `324b9dbab729ba51d22eb45ac69452abb596af8c7ae502197cdbf74157656799`.

* **Full reference.** The independently fixed start was `0xe84c9c0c736c12120486e3f3c2ad3a150d0c8d2604d0c18dfe605420d794d8fc`. The reference replay checked 2,241 vote items, 11 carried across days, 12 skipped slots, nine backups and all four finalization rules. The run used 2,187,334,067 gas across 457 receipts and made 419 TDH reads. The final checkpoint was height 3,428, epoch 430. There were eight gaps between finalized epoch numbers.
* **Relay replacement.** The initial relay previewed the first block under the five-entry roster. The alternate sent the same calldata for height 2,868. Its digest was `0x736a630c0dbd0a11090b83f4822354d94558c990b093461e60a12a1b686188b1`. That local transaction used 615,289 gas and 1,988 input bytes. Repeating it failed. No signer or service had a delivery privilege.
* **Compact from genesis.** Of 421 recorded checkpoints, 381 met the individual evidence requirements. Only 87 were reachable from this start before the missed handover. The last one was height 804 at epoch 102. The [other gap](roster-turn.md) in a separate run appeared eight slots after activation.
* **Compact across the removal.** This separate local deployment explicitly trusted height 2,772, bootstrap `0xc910753e93518b314fda49d0d17ab370d4c4a7a2aa27aba84b8e1cb9aec34254`. A direct update to height 2,884 included the handover at 2,844 in the proof. It cost 15,266,644 gas and 76,996 bytes. Publishing both checkpoints separately cost 8,956,629 and 6,461,848 gas.
* **Interrupted recovery.** Another separate bootstrap at 852 was `0xdcbd23bc9f92a1c95adcef8ba7f73694bd21596ee3e34924c27f608791011a76`. Nine ordinary advances through height 3,420 used 71,311,471 gas. [Staged recovery](resumption.md) with a restart after step five published only the endpoint. Eight preparations and one publication used 73,276,315 gas and 350,116 bytes. Deployment added 11,624,090 gas. Separately priced duplicate attempts used 10,645,840 gas.

An operator cannot choose either later bootstrap on a running contract. They are independent measurements. The owner would need to adopt any native change to roster timing. A possible rule is to finalize a future-dated list earlier and specify when eligibility changes take effect if the old authority cannot finalize it in time.

## Repeat the local checks

The bounded test and Python checks use the committed fixture. To regenerate it use the signed `proofshift` export and the full trial's checked receipt file. The state openings must match the same history.

```sh
forge test --offline -j 2 --match-path test/r19/native/ShiftBoundary.t.sol
forge build --offline -j 2 test/r19/compact/RecoveryLink.sol
python -B -m unittest tools.r19.shift_boundary_test
python -B -m tools.r19.shift_boundary proofshift shift-verified.json fixtures/r19/native/shift/boundary.abi
python -B -m tools.r19.compact_walk proofshift openings --output walk.json
python -B -m tools.r19.compact_cost proofshift openings 2772 357,362
python -B -m tools.r19.compact_cost proofshift openings 2772 357 362
python -B -m tools.r19.recovery_cost proofshift openings 852 141 177 213 249 285 321 357 393 429 --restart-after 5 --price-duplicates
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
