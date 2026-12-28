# One finalized state across two relays

The local Ethereum verifier reached block 296 and read **NIC 36 from one rater** at all three sizes. The outgoing BLS electorate authorized the next roster and experimental role registration at finalized block 264. No separate bridge signer participated. A second relay finished the update from the public inputs.

This was a local replay on simulated chain 31337. The predecessor used a test registration write. The successor used a projection of the native state, with short test key ranges, idle transactions, every slot filled and all keys active. Membership stayed fixed. Every weight changed. The old BLS bootstrap and projected successor make this unsuitable for a live route.

## What a relay checks

1. Verify the old history through 287. The [full replay](../thousand_prefix/README.md) checks the signed frames in order. The [short replay](../short_prefix/README.md) checks a supported link and five extra state openings at 279. Both require the old electorate to finalize 264 before the switch at 288.
2. Check the roster and the [role keys](../thousand_roles/README.md). Read the complete [grouped inputs](../many_input/README.md). A proposal, a RANDAO duty and each voter use distinct physical signature leaves under their assigned role keys. An omitted voter at 311 carries no weight.
3. Prove the ancestry and native state at 296. Block 312 records it as final. The verifier reconstructs the vote and proposer assignments and processes the signed frames through 320. Check the [link assumptions](../thousand_link/README.md#assumptions), including the need for honest voters to have validated their target. A vote included inside 320 cannot change the earlier boundary calculation.
4. Read the verified offset within frame 316. A fresh process gets the public archive, the profile, the frame root and the progress reported by the contract. It rebuilds the missing calls independently. A replacement can start in the middle of its own first page. A [fixed 32-vote slice](../slice_link/README.md) must start on a slice boundary.
5. Keep the published state at 264 until the final successful call advances the verifier and checks the NIC claim. Reusing those exact bytes from the other account must fail. Each complete run includes 21 refusals with no published advancement from a failed call.

## Prague receipts

Setup includes the predecessor, registration, role assignment and reader deployment. Update includes all successful calls from the first preparation through the final NIC read. Duplicate gas is a separate failed transaction. All gas measurements include transaction input.

| Validators | Predecessor and vote transport | Setup gas | Update calls | Update gas | Update bytes | Duplicate gas |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1,000 | Full, 42 votes | 865,118,602 | 37 | 131,684,414 | 2,986,996 | 3,987,530 |
| 1,000 | Short, 32-vote slices | 278,768,747 | 46 | 125,780,699 | 2,697,272 | 2,670,490 |
| 2,000 | Full, 32 votes | 1,576,191,035 | 82 | 276,962,076 | 6,634,632 | 2,828,530 |
| 2,000 | Short, 32-vote slices | 550,192,949 | 82 | 262,744,444 | 5,339,784 | 2,405,570 |
| 4,096 | Full, 32 votes | 3,074,665,066 | 154 | 722,214,859 | 15,879,144 | 3,808,490 |
| 4,096 | Short, 32-vote slices | 1,095,202,100 | 154 | 661,334,331 | 10,903,624 | 2,957,900 |

[Trial 05](measurements-1000.json) includes 1,142 signatures in the nine delivered frames. [Trial 06](measurements-2000.json) has 2,267 and [Trial 07](measurements-4096.json) has 4,625. The reports cover 29 combinations and repeats, including page changes in both directions. Comparing setup and update separately matters. The large saving comes mostly from replacing earlier BLS replay. The signatures still determine much of the routine update cost. No validity proof compresses them in these runs.

## Check the reports

Run the [offline tests](test_resume.py) with the bridge Python environment. The [receipt count](profiles.py) accounts for a partial page after takeover. At 4,096 seats a bare 39-vote call fits. Including the 740-byte claim and application ABI takes 125,028 bytes in the first frame and 125,092 with a full list. The harness caps every input, including refusal tests, at 125,000 bytes and uses at most 38 votes on this path.

```sh
python -B -m unittest -v research.thousand_delivery.test_resume
```

To repeat the first row, use the sealed [33-slot export](../thousand_input/README.md), the matching prefix, role and [link builds](../thousand_link/README.md). Supply the [QuorumRead and StateFacts artifacts](../shs_quorum/README.md). Each build path points to the artifact directory. Choose unused output paths. The harness starts a fresh local simulator. Use the hidden runner on Windows.

```sh
python -B -m research.thousand_delivery "$ARCHIVE" "$PREFIX" "$ROLES" "$LINK" "$READER" "$RUN" --seats 1000 --size 42 --handoff --controls
python -B -m research.thousand_delivery.audit 1000 "$ARCHIVE" "$REPORT" "$RUN" --compare research/thousand_delivery/measurements-1000.json
```

The [audit](audit.py) reconciles the unsigned calls, logs, signature bytes, handoff, refusal status, roots and charges. It excludes host-specific rebuild times from the comparison. The local receipt hashes and exact file inputs stay with the trial. A simulator receipt cannot establish public Ethereum finality.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
