# Stock-clock handover selection

The selector chooses the earliest supported native checkpoint after each daily roster fixing, including the fixing block itself. Each handover carries a commitment to the next roster under the prior day's authority. The local planner emits candidate coordinates only. It cannot authorize a roster or publish a root.

## Reproduce the checks

Use Python with the [pinned repository dependencies](../../requirements-ci.lock). The tests construct synthetic metadata for missing days, skipped starts, changing keys, both endorsement timings and the two year lengths.

```sh
python -B -m unittest research.stock_windows.test_selection
python -B -m research.stock_windows "$PREFIX" --proofclock --days 1 --terminal
python -B -m research.stock_windows.check_prefix "$PREFIX" "$WORK"
```

Set `PREFIX` to the independently sealed proofclock prefix at slot 2,928. The command checks the [sealed archive](../delay_windows/archive.py), selects one handover and then asks for the next day's earliest eligible checkpoint. An exact `--epoch` or `--height` requests only that final checkpoint. If both are present they must name the same record. For the third command choose a fresh `WORK` outside the checkout and the source archive. This check repacks the signed prefix, reads two record streams with extra bytes after the seal and compares all 19 post-fixing decisions.

For stock6529y, use a separately retained `Pin(slot, tip_sha256)` and the matching directory of synthetic public inputs. The pin names one tip by its exact file SHA-256. The [reader](reader.py) separately pins the synthetic inputs, bootstrap, profile and start tuple. The 18 clock settings match proofclock. The annual release differs, with changed parameters at rules 6 and 13 and different activated roots from rule 6 onward. The reader consumes only that prefix, including when later bytes have been appended. It uses the [packed index](../stock_index/index.py) for the signed blocks, slots, offsets and transaction history. It checks the profile, bootstrap, ordered rosters, framed native finality records and the native record log. Each requested row must match its signed bytes, state commitment, opened transaction history, ordered body and vote encodings. The reader checks the complete sparse row manifest at construction. It records the digest of each listed row and checks it again on loading. A row present on disk but absent from the selected manifest is unavailable.

With `PUBLIC` pointing to the frozen synthetic inputs, use these checks for the first handover.

```sh
python -B -m research.stock_windows.check_stock "$PUBLIC"
python -B -m research.stock_windows "$PUBLIC" --stock 2952 dc97459cd91fb93263d9f6114dfc6bba29ab6932e016760c08d88a7b839d550b --days 1 --terminal
```

The Python API accepts `Reader.open(directory, pin)` or `Reader(directory, pin, index)` with a verified saved index. Run `route = plan(reader, days)` and check that `route["stop"]` is null. Then `terminal(reader, route)` recomputes the connection and selects the earliest supported checkpoint. Optional `epoch` and `height` arguments restrict the result to an exact match.

## Selection rules

A day has 2,880 slots of 30,000 milliseconds and 360 eight-slot epochs. Day zero is UTC day 20,746. The fixing slot is at offset 2,640. Rule 3 begins at epoch 720. The original proofclock contract has an 18-day bound. The annual experiment keeps rule 18 and its activated root after day 18. It allows up to 366 preparations and one final day for publication. Elapsed time uses native timestamps measured from genesis.

1. Start with the genesis roster. Check the key order, compressed key identifiers, weight totals, flags and native roster root against the earlier commitment. Only the current roster can support the next handover.
2. Scan actual finality records in ascending epoch order at or after the fixing slot. The selected checkpoint E must be an actual epoch start. The target T must first realize that exact checkpoint at the start of epoch E+2, E+3 or E+4. Its actual parent P must be in the preceding epoch.
3. Reconstruct the retained target checkpoints and seen keys at P. Start from its native finality fields. Apply the [native audit](../../tools/r19/native_audit.py) transitions and first inclusions in order. Compare all four finality masks, source and finalized checkpoints, weights, participant identities and credited first votes with the native fields.
4. Try the first produced block entering T+1, then T+2 if necessary. H is the first such block with sufficient prior weight and the corresponding justification bit. Require `3 * weight > max(2 * active, total - first)`. The first test uses current-target weight. The second uses previous-target weight. Votes in H arrive after the transition. H can also justify a newer target.
5. Require 2 through 17 signed frames, no missing support epoch and a single prior-authorized roster day through H. Keep the first supported E. If there is no connected handover, stop before the next day. An unobserved or unsupported native record cannot create a successor authority.

A result includes the selected, parent, target and terminal heights, all transition heights, the input tallies, signer mask before H and the announced next root. The report distinguishes unsupported native delays, missed starts, missing support, cross-day evidence and absent days. Roster changes list added and removed keys and changes to an existing account, flag or weight. Inconsistent commitments, conflicting rosters or incorrect native tallies raise errors. A terminal request recomputes the connected route and stays before the next fixing slot. The annual archive only includes detailed rows in slots 0 through 72 and 2,616 through 2,879 each day. The reader refuses requests outside those ranges.

## Closed proofclock example

The 2,928-slot prefix has 2,563 signed blocks and 297 observed records. The 19 post-fixing records of day zero agreed with the [delayed policy](../delay_windows/policies.py). Fourteen were eligible. Two missed T's start, one missed E's start, one needed cross-day support and one had a cross-day target.

| Role | Epoch | Height | Slot | Weight before entering |
| --- | ---: | ---: | ---: | ---: |
| E | 331 | 2,320 | 2,648 | |
| P | 333 | 2,340 | 2,671 | |
| T | 334 | 2,341 | 2,672 | |
| First support attempt | 335 | 2,349 | 2,680 | 4 |
| H | 336 | 2,356 | 2,688 | 5 |

The fifth active unit vote arrived in the first support block. That block's transition had already run with four votes out of six. H therefore came one epoch later. The 16-frame suffix had one skipped slot. The next day's record at epoch 361 named an earlier block. Epoch 362 was the first supported publication, at height 2,531 and slot 2,896. That is eight minutes after the day boundary. No second-day handover exists in this prefix.

## First signed stock6529y handover

The [five pinned prefixes](check_stock.py) use slots 72, 2,640, 2,880, 2,928 and 2,952. The last prefix has 409 detailed rows, 366 finality records and two roster lists. It retains the same 24-hour result as the preceding prefix.

| Selection | E height | P height | T epoch | H epoch | Weight | Participant mask |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Day 0 handover | 2,640 | 2,655 | 332 | 333 | 5 | 47 |
| Day 1 publication | 2,880 | 2,895 | 362 | 363 | 5 | 31 |

At slot 2,640 both roster files were already available. No eligible finality record had authorized the second list. At slot 2,880 the route included the handover. The day 1 checkpoint still lacked the required support. At slot 2,928 the earliest supported publication was epoch 360, exactly 86,400,000 milliseconds after genesis. Selection by height, by epoch and by earliest eligible record gave the same root, `0x5ba62d0d455f195880d7128e3cee44b610109b09acf633fe0b9b1453d5eef74f`.

## Alternate membership experiment

The default profile `y` pins stock6529y. Select `z` explicitly for stock6529z. The [two starts](origins.py) pin separate native inputs, bootstrap files, profile manifests and constructor tuples. The reader checks the chosen profile against the tip and its index before accepting the records. The Z reader stops at slot 54,792, or 19 days plus 72 slots. It uses the same calendar as Y. Rules 6 and 13 have different parameter hashes, so the activated roots differ from rule 6 onward. Each profile requires its own complete list of 18 roots.

For each comparison, point `Y_PUBLIC` and `Z_PUBLIC` to their respective closed synthetic exports. The slot-37,512 pins cover the first 13 days and 72 more slots.

```sh
python -B -m unittest research.stock_windows.test_membership
python -B -m research.stock_windows "$Z_PUBLIC" --profile z --stock 37512 671481eba5dcf2446d439a1611e0320eb8e00cbd1d5d1d5da28ee6ba2f2de46a --days 13 --terminal
python -B -m research.stock_windows.membership "$Y_PUBLIC" --profile y 1461d248562310484556295f388161f11db7ed41838d0220b23e5af00c76a62d
python -B -m research.stock_windows.membership "$Z_PUBLIC" --profile z 671481eba5dcf2446d439a1611e0320eb8e00cbd1d5d1d5da28ee6ba2f2de46a
```

In Python select `Pin(slot, digest, profile="z")`, then use `Reader.open(directory, pin, profile="z")` or `Reader(directory, pin, index, profile="z")`. Each reader checks the sealed tip before exposing any roster. Each successful route still needs the [independently compiled verifier](../stock_link/README.md) for acceptance.

The [membership check](membership.py) recomputes the day-13 path and the exact publication proof bytes. It checks the new roster against the prior selection's announced root. In the signed target's parent P it opens the native finality record and all six positive participation records for epochs T−7 through T−2. Each bit indexes the roster of its own epoch. The check maps it to the current index by key ID before taking the three overlapping four-epoch unions. It expects the same five active keys throughout those windows. This comparison checks positive membership only and stops on a missing record.

Y has six entries throughout. One key becomes inactive on day 20,753. The native exporter reports the first retained list with flag 2 on day 20,758. The flag comes from the sealed roster metadata. The native roster root authenticates the ordered entries and weight totals. It does not commit that diagnostic flag.

In Z, the old roster authorized the five-entry list before slot 37,440. The native flag changes from 0 to 1, and the total weight drops from six to five. The signing weight available to reach quorum stays at five. The retired key was last in the old list, so each surviving key kept its index. The [synthetic mapping test](test_membership.py) separately exercises a removal that moves four indices.

| Observation | Y | Z |
| --- | ---: | ---: |
| Old roster authorizing height at epoch 4,650 | 37,200 | 37,198 |
| Old roster endorsement weight | 4 | 5 |
| New roster checkpoint height at epoch 4,680 | 37,440 | 37,438 |
| New roster entries and active weight | 6 and 5 | 5 and 5 |
| Participation bits at each epoch 4,675 through 4,680 | 61 | 31 |
| Eligible masks for T, T+1 and T+2 | 61, 61, 61 | 31, 31, 31 |
| Endorsement mask and counted weight | 29 and 4 | 15 and 4 |

Both publications use T at epoch 4,682 and H at epoch 4,683. Only the votes counted before H contribute to the endorsement. Z missed slots 14,416 and 14,440, which accounts for the two-height difference at identical slots. Both paths measure exactly 13 days from their own synthetic genesis.

Z's publication root is `0x9965ce3bbdba1b629bc950ca05a3d5710656b2a8a46a1f83408a96b42db1e5c8`. The ABI-encoded link has SHA-256 `8c07c294343fd009fe8655f507cd4f6c442cfb4a3e836121356c7651de79dfd2`. This hash excludes the outer function selector and dynamic bytes wrapper.

The final Z tip covers 19 full days plus 72 slots. To reproduce the last midnight checkpoint, run

```sh
python -B -m research.stock_windows "$Z_PUBLIC" --profile z --stock 54792 d15d5b90a941170a3f66225662b5fd8b0b750fdf2995dd0cf2dd05a67a44437c --days 19 --epoch 6840
```

The first 13 handovers agree with the earlier prefix. Rule 18 remains active at the endpoint. Epoch 6,840 is height 54,718 at slot 54,720, exactly 19 days from genesis. Its root is `0x88e16d568d3aa3eff25b3f4280555747771635bb9e0e8006ec0d3110bd6e0620`. The sealed tip has no qualifying record for a twentieth handover.

## Proof boundary

These checks depend on a trusted closed native replay. The opened finality fields at P, committee assignments and prior participation come from that replay. The selector does not independently check BLS signatures, proposer eligibility or state-tree witnesses. The verifier must still authenticate the old checkpoint, both history openings, participant and seed records, signed frames, the target transition and the terminal transition. The selector cannot establish that the chosen checkpoint is the newest available. The synthetic tests exercise selection logic only. A nominal year in test metadata supplies no evidence of a signed annual replay.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
