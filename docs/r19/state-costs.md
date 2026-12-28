# Cost of keeping 6529chain state current on Ethereum

This study measures earlier verifier designs. The [Keccak continuation results](../results/continuation.md) cover a different update, proof and deployment. Compare like-for-like costs within each study.

**A daily update used about 8.21 million gas with six synthetic keys.** At an assumed 5 gwei that works out to **14.98 ETH per year** for direct updates. This projection excludes deployment, failed attempts and operator fees. The figures extrapolate a local experiment. In particular, these contracts cannot follow a year of changes.

The first constraint at scale is getting the evidence onto Ethereum. At 2,000 keys, the existing roster input alone has a floor of 21,976,750 gas. The signed six-to-five trial fit in one transaction at 15.25 million gas and assumed a new starting checkpoint after a gap. Keep full native replay as a reference. Before paying for a service, test a smaller proof that handles the missing handover without a new starting checkpoint.

- [Measurement scope](#measurement-scope)
- [Recovery after a publication gap](#recovery-after-a-publication-gap)
- [Application costs](#application-costs)
- [Roster size and update cost](#roster-size-and-update-cost)
- [Hash-based signature costs](#hash-based-signature-costs)
- [Relayer requirements](#relayer-requirements)
- [Reproduce the comparisons](#reproduce-the-comparisons)

## Measurement scope

All gas and input sizes below use fresh local Prague transactions on chain 31337 unless stated otherwise. Gas includes transaction overhead. Inputs count transaction data, excluding the signed transaction envelope. The balances are synthetic. No test establishes Ethereum finality.

* [Full replay](../../test/r19/native/NativeRelay.sol) follows the signed headers, votes, native finality decisions and authenticated roster changes. It keeps a prefix. A later update must supply the missing blocks.
* [CompactLink](../../test/r19/compact/CompactLink.sol) can skip intermediate checkpoints. It opens ancestry, checks a specific native finality path and requires a later signed state and counted native votes. It relies on native safety and at least one honest counted voter for that state. It cannot handle arbitrary skipped boundaries, finality patterns or rule changes. Its short suffix does not execute every application transition.
* Both approaches need independently pinned network, genesis, activated schedule, start state and roster commitments. Starting at block 1,847 also assumes that exact earlier finalized checkpoint. Both rely on native key registration. The caller supplies the appropriate lists and state openings. Neither path adds bridge signatures. A relay has no vote.

The `proof18` reference followed 4,929 blocks across 4,930 slots. Deployment took 8,191,290 gas for the feed and 1,563,847 for its reader. Eighteen lists used 24,879,648 gas and 434 relay batches used 3,174,576,275. The total was **3,209,211,060 gas** and 11,491,033 input bytes across 454 receipts. This includes blocks after the last finalized height, 4,911. Opening the initial list and sending the first three batches reached epoch 2 after block 36. The median batch carrying one new finality event used 7,726,959 gas across 237 such batches.

| Local path | Gas | Input bytes |
| --- | ---: | ---: |
| Full replay, deploy feed and reader | 9,755,137 | 46,345 |
| Full replay, reach first observed finality | 22,769,480 | 83,344 |
| Full replay, complete second UTC day | 184,000,232 | 668,588 |
| Compact, deploy helper and verifier at genesis | 11,178,733 | 54,731 |
| Compact, genesis to block 551 in one transaction | 15,464,446 | 71,620 |
| Compact, deploy helper and verifier at 1,847 instead | 11,179,282 | 54,731 |
| Compact, 1,847 to 1,895 with first roster | 8,072,057 | 39,588 |
| Compact, 1,895 to 1,927 on loaded roster | 6,654,054 | 36,580 |
| Compact, 1,927 to 1,935 one epoch later | 6,190,180 | 36,452 |
| Compact, 1,935 to 1,991 including next roster | 8,193,131 | 39,428 |
| Compact, four further 24-hour steps, mean rounded up | 8,210,097 | 39,500 |

The compact rows use the signed `proofnic` branch. Starting at genesis, 17 advances through block 4,903, epoch 613, used 145,300,999 gas and 699,204 bytes before deployment. Those calls covered 17 roster changes. The [full run](../../tools/r19/native_delivery.py) on this same branch used 3,195,907,820 gas and 11,446,912 bytes before deployment, including an additional finalized epoch. The compact path still lacked evidence for that last epoch. These are different endpoint guarantees.

## Recovery after a publication gap

Both histories had 613 finalized records, each observed 16 slots after the source checkpoint. With 300-second fixture slots and eight slots per epoch, that is 80 minutes of source time. CompactLink also needs the next epoch's evidence, taking the regular path to 120 minutes. A destination application must add construction, delivery, inclusion and its own Ethereum finality wait. The 60 seconds used below for construction through inclusion are an assumption. A local receipt does not measure these delays on Sepolia.

The direct path can pass more than one checkpoint in a call. It still needs an authenticated transition for every authority day. A final source checkpoint late enough to announce the next list must precede each handover. The two links in the first advance already cost 15.46 million gas. Splitting a longer proof into transactions exposes intermediate advances. It fails the goal of one direct update across an arbitrary gap.

| Gap | Full gas | Full bytes | Repeated daily links, gas | Link bytes |
| --- | ---: | ---: | ---: | ---: |
| 1 day | 186,905,336 | 668,575 | 8,210,097 | 39,500 |
| 7 days | 1,308,337,352 | 4,680,019 | 57,470,679 | 276,500 |
| 30 days | 5,607,160,077 | 20,057,222 | 246,302,910 | 1,185,000 |
| 365 days | 68,220,447,592 | 244,029,534 | 2,996,685,405 | 14,417,500 |

**These are projections.** Full replay multiplies the measured recurring totals by 288 slots per day and divides by 4,930. The direct column repeats the four-day mean for blocks 1,991 through 3,143. Four separate daily transactions cost 8,208,310 to 8,214,172 gas each. Deployment, storage service and any paid wrapper are extra. The trials stop within an 18-day schedule. Extending the rows assumes comparable traffic, clocks, successful handovers, evidence availability and fresh native rules throughout. If an authenticated transition is missing the verifier must stop. Pricing a long gap does not repair missing evidence.

### What if the first roster change arrives late?

The separate `proofturn` run produced 2,940 signed blocks in 3,009 slots and 361 finalized records. We compared each checkpoint time with the native block that first showed its finality. The median wait was 80 minutes. The longest was 165 minutes. Nine checkpoints were already older than the trial reward pool's 140-minute limit at source finality. Paying more cannot make those records fresh.

The reference relay stopped at height 247, slot 288. The last final checkpoint available at that transition was from slot 256. The day fixed the next roster at slot 264. The checkpoint from slot 272 became final only at slot 296, after the first block requiring the new roster. The relay correctly refused to trust the new list. The cost projections above do not apply across this gap. A later, timely change in this same native history let us measure a signed membership change.

### Signed six-to-five handover costs

We started CompactLink after the gap at a separately pinned finalized checkpoint, height 2,139. The first link delivered height 2,211 and authorized the new roster. The second delivered height 2,251 under that roster. The first counted 87,526 of 112,066 active units, the second 92,261 of 123,483. Native rules set the threshold in each case.

| Delivery | Gas | Input bytes |
| --- | ---: | ---: |
| Deploy helper and verifier at the new anchor | 11,179,246 | 54,731 |
| Direct to 2,211 | 8,952,486 | 41,284 |
| Continue from 2,211 to 2,251 | 6,449,508 | 35,716 |
| Both links in one transaction to 2,251 | 15,250,305 | 76,868 |

Combining the calls saved 151,689 gas and 132 bytes. It left 749,695 gas below the local 16 million limit. Assembling the combined proof from the exported data took 369 and 434 ms in two runs. Repeating the two cases on fresh chains reproduced the transaction hashes, costs, authorizations, votes and accepted roots. The new anchor does not resolve the earlier gap.

## Application costs

A [fixed test bridge](../../test/r19/state/StateFactFixture.sol) supplied the end state to isolate reading costs. These calls check their return bytes before measuring a separate transaction. They assume the application already trusts the endpoint verifier. A local `eth_call` pays no gas fee. A contract composing a read pays its incremental execution cost. See [the first and repeat calls](state-facts.md) and [application measurements](app-examples.md).

| Standalone local transaction | Gas | Input bytes |
| --- | ---: | ---: |
| Deploy StateFacts | 2,338,948 | 10,938 |
| Wallet and consolidated TDH, Rule 7 | 107,779 | 2,500 |
| Binding and active principal, Rule 7 | 98,730 | 2,148 |
| NIC 36, Rule 7 | 73,401 | 1,156 |
| Proven missing REP, Rule 7 | 70,509 | 1,060 |
| Present aggregate REP, Rule 19 vector | 71,808 | 1,124 |
| Present category REP, Rule 19 vector | 69,078 | 1,060 |
| NIC, Rule 19 vector | 69,170 | 1,060 |
| Proposal record, Rule 19 | 79,644 | 1,508 |
| Earlier NIC 27 at block 1,879 | 111,271 | 3,076 |
| Earlier NIC 31 at block 1,863 with history | 131,057 | 3,556 |
| Twelve paths at block 1,895 | 429,020 | 13,988 |
| Same twelve paths packed | 334,968 | 7,012 |

The optional earlier reader cost 1,565,266 gas to deploy. Packing the twelve paths saved 94,052 gas per transaction and repaid the extra 755,004 gas deployment after nine such calls. For the five identity vectors it saved only 671 gas. Packing removes repeated fields but still checks every path. Results from different fixtures do not form a single proof at one root.

One daily update costs about as much gas as 112 standalone NIC reads. If 1,000 paying applications shared that update equally, each would bear about 8,210 gas of publication cost in addition to its own read. No contract here charges that fee or guarantees the demand.

### Cost of the same calls after a signed update

We measured two [signed updates](../../tools/r19/annual_cost_claims.py) on separate synthetic networks. In each case the local reader took its root directly from CompactLink. Each read used exactly the same calldata as the matching fixed-snapshot test.

| Transaction | First network, height 1,895, gas | Second network, height 1,855, gas | Second input bytes |
| --- | ---: | ---: | ---: |
| Advance from height 1,847 or 1,743 respectively | 8,072,057 | 8,063,642 | 39,268 |
| Wallet and consolidated TDH 24,540 | 108,153 | 101,508 | 2,372 |
| Binding and active principal | 99,104 | 99,436 | 2,116 |
| NIC 36 | 73,775 | 72,938 | 1,124 |
| Aggregate REP | 70,883 | 73,736 | 1,124 |
| Art REP | 71,265 | 73,306 | 1,124 |
| Five raw paths packed | 167,750 | 171,859 | 3,140 |
| Twelve paths | 429,020 | 419,540 | 13,796 |
| Twelve paths packed | 335,342 | 332,290 | 6,852 |

The first network proved absence for both REP totals. The second proved 17 from one rater for each. The Art read used 2,041 more gas in the second case. The proof paths also differ. The five raw paths give the binding, principal and three ratings. An application still needs to interpret these records.

Opening the individual Art rating separately took 74,669 gas and 1,252 bytes. Adding it as a thirteenth path brought the ordinary batch to 456,000 gas and 15,012 bytes. Packing it took 355,020 gas and 7,364 bytes. The extra record cost 22,730 gas above the packed twelve. The 755,004 gas packer deployment pays back after eight such thirteen-path reads. The advance and the packed read in two separate transactions totaled 8,418,662 gas, about 0.04209 ETH at 5 gwei before deployment.

## Roster size and update cost

The [native probe](../../checked_schedule/annual_cost_roster.rs) uses the Validator's `Rules::v1`, `verify_list` and full epoch committee draw. Each synthetic key has its own account. Every key appears exactly once in the epoch. The initial list gives each active key 1,000 units. One alternative adds 1 through 101 units in repeating order. A second alternative replaces the first sorted key with a new inactive first-day key. The probe checks both against their respective native roots and rejects substituting the other list.

The scale cases include the first two-committee population, 1,601, and the pinned maximum of 13,796 roster keys. These are capacity tests. The eventual number of enrolled Validators, their key distribution and their weight distribution remain unknown.

| Keys | Committees per slot | Largest committee | List check, ms | Epoch draw, ms | Roster bytes | Calldata floor, gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 1 | 1 | 0.018 | 0.003 | 2,980 | 87,910 |
| 32 | 1 | 4 | 0.105 | 0.007 | 15,460 | 372,670 |
| 128 | 1 | 16 | 0.410 | 0.024 | 61,540 | 1,423,270 |
| 512 | 1 | 64 | 1.643 | 0.098 | 245,860 | 5,639,770 |
| 1,000 | 1 | 125 | 3.302 | 0.176 | 480,100 | 10,996,930 |
| 1,601 | 2 | 101 | 5.223 | 0.295 | 768,580 | 17,607,670 |
| 2,000 | 2 | 125 | 6.706 | 0.377 | 960,100 | 21,976,750 |
| 4,096 | 3 | 171 | 13.558 | 0.743 | 1,966,180 | 44,986,300 |
| 13,796 | 9 | 192 | 45.549 | 2.647 | 6,622,180 | 151,463,500 |

Timings are medians of nine runs per size. At 13,796 keys the slowest list check took 48.50 ms and the slowest draw 3.12 ms. The reweighted and replaced lists took 45.38 and 45.30 ms at the median. This measures checking an already computed list and assigning committees. It omits registration, daily eligibility calculations, consensus and signature verification.

The [roster harness](../../test/r19/native/NativeRoster.t.sol) installs a list in empty storage. It accepts the root as an argument and adds 32 bytes compared with the relay call. The native probe supplies the expected root. These tests isolate installation from the finality work that authenticates a transition.

| Keys | Base gas | All weights changed, delta | One key replaced, delta |
| ---: | ---: | ---: | ---: |
| 5 | 1,184,811 | 0 | +19,010 |
| 6 | 1,367,847 | 0 | +21,304 |
| 16 | 3,286,634 | 0 | +20,320 |
| 32 | 6,409,176 | −12 | +17,173 |

Each alternative still pays for a full new list. Deltas include the encoded root, day, key order, flags, calldata composition and storage. The 12 gas decrease is within one changed zero byte. There is no constant-cost membership update here.

The same harness also checked all 11 lists from `proofturn`. Every transition changed the weights of all retained entries. One member became inactive on day 20,748 and left the list on day 20,754. The earlier list of six cost 1,367,402 gas to install. The next five cost 1,185,230, a decrease of 182,172 gas. The old-day checkpoint at slot 2,280 became final at 2,296 before the switch at 2,304. These are native observations and independent installation receipts. The earlier gap prevented end-to-end delivery from genesis in this run.

The contract limits lists to 32 keys. Above that, the table measures only ABI encoding at `100 + 480 × keys` bytes. The [Prague floor](https://eips.ethereum.org/EIPS/eip-7623) for an ordinary call is `21,000 + 10 × (bytes + 3 × nonzero bytes)`. Compare it with the separate [transaction limit](https://eips.ethereum.org/EIPS/eip-7825) of 16,777,216 gas. The local tests used a 16 million gas limit. Even an all-zero payload at 65,536 or 100,000 keys would cost at least 314,594,800 or 480,022,000 gas in this layout. Both sizes also exceed the current native key limit and 8 × 16 × 200 committee capacity.

## Hash-based signature costs

[The native path still uses BLS](state-migration.md). A separate local SHS verification wrapper cost 437,622 gas to deploy. Eight successful standalone test vectors used 2,628 input bytes and 117,300 to 117,840 gas per transaction. None established consensus. The following sizing exercise assumes one prospective 2,264-byte SHS vote per scheduled key during a fully participating eight-slot epoch.

| Keys | Busiest slot, voters | Current BLS item, bytes | SHS signatures in that slot, bytes | SHS signatures in epoch, bytes | Gas for separate checks per epoch |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 125 | 504 | 283,000 | 2,264,000 | 117,300,000–117,840,000 |
| 2,000 | 250 | 754 | 566,000 | 4,528,000 | 234,600,000–235,680,000 |
| 4,096 | 512 | 1,278 | 1,159,168 | 9,273,344 | 480,460,800–482,672,640 |
| 13,796 | 1,725 | 3,704 | 3,905,400 | 31,234,144 | 1,618,270,800–1,625,720,640 |

Current `VoteItem` uses 254 fixed bytes including one 96-byte signature, plus two bytes per covered voter. The table assumes all committees in the slot agree on one message. Different messages can require more items. The prospective SHS columns count only signature bytes. They exclude metadata, key material and proposer duties. Replacing both the block signature and randomness reveal with signatures of the same size would add another 36,224 signature bytes per full epoch.

* **ABI packing** can remove redundant framing on Ethereum. Even 1,000 raw vote signatures in an impossible all-zero payload would cost 22,661,000 gas at the calldata floor. Packing alone cannot solve this.
* **Native block capacity** constrains the source. The pinned rules allow 6,144 bytes for votes and 16,384 for the whole block. Enlarging native blocks requires a native rule decision and fresh bandwidth, storage and timing evidence. It does nothing to reduce Ethereum costs.
* **Aggregation or a validity proof** can reduce destination work only if Ethereum can check it. A bridge-only proof leaves the source size problem. A native solution must preserve signer selection, exact duties, signature indices, inclusions, weights and finality. The earlier [single-message study](prover-scale.md) covered a narrower statement.

These sizes deliberately keep the number of signers, the number of committees and the number of Ethereum transactions distinct. They imply no second signing requirement or change to native quorum.

### SHS consensus trial costs

The [linear SHS trial](shs-replay.md) replayed a [proposed switch](shs-transition.md) after a signed BLS history through slot 287. Five advances checked 41 synthetic SHS blocks with 41 proposals, 41 randomness reveals and 29 votes. This required **16,142,375 gas and 323,924 input bytes**, excluding setup and the state read. Each advance had one operator simulate and a different one submit. The two operators swapped roles for each new batch.

| SHS source slots | Finalized height | Gas | Input bytes |
| --- | ---: | ---: | ---: |
| 288–296 | 280 | 3,632,264 | 70,212 |
| 297–304 | 288 | 3,159,279 | 63,940 |
| 305–312 | 296 | 3,043,219 | 61,668 |
| 313–320 | 304 | 3,143,690 | 63,940 |
| 321–328 | 312 | 3,163,923 | 64,164 |

At slot 312 one participant had missed its vote. The remaining weight was 96,749 out of 113,464. The trial finalized height 296 and verified NIC 36 from one rater there for 70,992 gas and 1,028 bytes. Submitting the same third batch again failed and cost 2,246,520 gas. Trying to read that old proof against the later root failed for 63,812 gas.

Four deployments cost 21,368,046 gas. The two roster calls and 24 BLS batches cost another 183,028,421. In total the 36 successful transactions used 220,609,834 gas and 1,097,240 input bytes. This counts both advances after the NIC read. The old chain authenticated the new roster. A separate trial manifest mapped its members to SHS keys. The trial assumes that mapping, branch choice and idle source execution. It cannot establish the cost of a working migration or of a change in NIC.

### Savings from a direct SHS proof

The [direct trial](../../tools/r19/shs_link_cost.py) reached the same finalized height 296 from 264 in one call. **It saved 6,705,004 gas and 117,320 bytes on that advance**, about 68% of the gas and 60% of the input. It needed eight more signed blocks before delivery. The linear replay published with evidence through slot 312. The direct proof needed slot 320, another 40 minutes on the test clock.

The first 28 transactions matched on both paths. They installed the BLS verifier, opened both lists, replayed the old history and installed the SHS duties. Their 197,331,525 gas and 737,997 bytes are common to both runs and excluded from the comparison below.

| Step | Linear gas | Linear bytes | Direct gas | Direct bytes |
| --- | ---: | ---: | ---: | ---: |
| Deploy successor verifier and fact reader | 7,064,942 | 34,291 | 7,425,250 | 36,663 |
| Advance from 264 to 296 | 9,834,762 | 195,820 | 3,129,758 | 78,500 |
| Read NIC 36 at 296 | 70,992 | 1,028 | 66,342 | 1,028 |
| Duplicate final call to 296, reverted | 2,246,520 | 61,668 | 2,794,370 | 78,500 |
| Advance from 296 to 304 | 3,143,690 | 63,940 | 3,235,254 | 81,156 |

Including setup and the NIC read through height 296, successful transactions totaled 214,302,221 gas for replay and 207,952,875 for direct delivery. The savings shrink to 2.96% with that shared cost. For the next single epoch, the direct path **cost 91,564 more gas**. The linear replay already had a signed prefix through slot 312. The direct verifier needed fresh openings and the suffix through slot 328.

The three linear advances to 296 had a combined Prague calldata floor of 7,142,320 gas. The direct call's floor was 2,794,370 gas, about 89% of its receipt. Both rejected duplicates paid the floor of the call they repeated. On the linear path that was only the last batch. At 5 gwei, a losing direct sender would spend about 0.01397 ETH against 0.01565 ETH for a successful advance. Rechecking the accepted state before broadcast matters even when the proof saves work.

The [direct verifier](../../test/r19/shs/ShsLink.sol) checks ancestry, the transition that finalized 296, and nine signed blocks from 312 through 320. Both native weight checks counted 96,749 of 113,464. The proof relies on honest native voters validating the underlying state. It only accepts selected epochs 36 through 38 within this six-member test window. It assumes the pinned grants and schedule, idle transactions and consecutive slots. Neither the gas savings nor the smaller input can be assumed across arbitrary gaps. The annual model continues to use the measured BLS cases.

A fresh build reproduced 38 linear receipts and 35 direct receipts. Transaction hashes, calldata, events, roots, refusals and gas matched. Only local block hashes and timings differed.

### Aggregation savings

The two-thread, low-memory Keccak WHIR trial checked ordered signatures and leaf indices without consensus. The scale inputs used synthetic public keys with one existing signature per key at leaf zero. The smaller typed case used 29 votes, 41 proposals and 41 randomness reveals from a proposed native fixture. The verifier also needed an independently expected list to derive a 32-byte digest. The typed case used 193 bytes per duty. The scale trials used 104 bytes per key.

| Inputs | Raw signature bytes | Proof bytes | Expected list bytes | Proof floor, gas | Floor carrying both, gas |
| --- | ---: | ---: | ---: | ---: | ---: |
| 111 typed duties | 251,304 | 154,920 | 21,423 | 6,153,600 | 6,946,590 |
| 1,000 signatures | 2,264,000 | 186,728 | 104,000 | 7,420,460 | 10,885,960 |
| 2,000 signatures | 4,528,000 | 192,416 | 208,000 | 7,649,030 | 14,580,270 |

Both scale trials used `log_inv_rate = 4`. Proving took 12.09 and 28.42 seconds respectively. Peak working sets reached 3.81 and 9.88 GB. Verification after compilation took 16.70 and 18.25 ms. These are individual CPU observations. The table applies the Prague formula to the actual proof bytes and then to the proof plus list, before ABI framing. Use the greater of the floor and the ordinary gas charge. No EVM transaction verified these proofs. A verifier that derives the digest from authenticated native data can avoid transporting a duplicate list. A digest selected by the relay would leave that work unchecked. None of these proofs checks quorum, consensus transitions or a state claim.

At 5 gwei, carrying the proof and list already costs at least 0.0544298 ETH for 1,000 signatures and 0.07290135 ETH for 2,000. Both exceed the trial pool cap before adding a complete consensus statement. The six-key annual pricing cannot fund a large deployment on those assumptions.

A separate run with `log_inv_rate = 2` used less memory and produced larger proofs for the same prefixes. The two configurations have different proof parameters. These measurements compare their resource requirements only.

| Signatures | Proof bytes | Proof plus list floor, gas | Proving, s | Peak memory, GB | Verification, ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 234,088 | 12,743,490 | 5.29 | 1.45 | 17.54 |
| 2,000 | 243,360 | 16,581,460 | 12.67 | 2.83 | 19.73 |
| 4,096 | 274,552 | 25,073,460 | 33.30 | 7.84 | 24.07 |

At 4,096 keys, the proof alone has a floor of 10,878,460 gas. Carrying the 425,984-byte list with it exceeds the transaction limit. The 2,000-key combination also exceeds the local 16 million gas budget.

## Relayer requirements

The measurements used a shared Windows host with an Intel Xeon 6975P-C, 48 logical CPUs and 405.8 GB RAM. CPU seconds add work across observed threads. Each native release binary ran three times in a fresh process. Assembly used five fresh Python processes. The [profiler](../../tools/r19/annual_cost_profile.py) sampled the process tree with a requested 10 ms interval plus sampling overhead. It also read the Windows root process peak working set. Short jobs and peaks between samples can escape observation. Storage counts the logical bytes written in the output directory. Compilation, source node storage, temporary files, logs, source retrieval and machine provisioning are outside these numbers.

| Job | Wall seconds, median / max | CPU seconds, median / max | Peak MB | Output MB |
| --- | ---: | ---: | ---: | ---: |
| Native evidence export for 4,930 blocks | 23.69 / 24.56 | 25.55 / 26.28 | 102.21 | 52.80 |
| Compact state openings for those blocks | 20.83 / 21.29 | 23.81 / 23.88 | 56.40 | 15.57 |
| Replay 1,911 blocks and export claims | 7.96 / 8.00 | 9.16 / 9.17 | 23.72 | 0.75 |
| Replay 1,871 blocks and export twelve present records | 6.36 / 6.36 | 7.55 / 7.73 | 23.80 | 0.73 |
| Repeat those 1,871 blocks for the separate Art rating | 6.43 / 6.45 | 7.39 / 7.44 | 23.74 | 0.71 |
| Assemble eight compact calls using both exports | 1.17 / 1.21 | 1.05 / 1.11 | 109.31 | 0.31 |

Peak MB uses the greater of the root peak and sampled tree resident memory. The exports require separate native replays of the same 4.04 MB of signed block files. A cold operator needs both exports to assemble a link with this implementation. Do not use assembly time as the total. The eight regenerated proof and call hashes matched the measured inputs in all five runs.

After initialization, assembly of the first link from 1,847 to 1,895, including the history index, took 362.60 ms at the median and 378.49 ms at worst. The next link took 9.94 and 10.37 ms. The four daily links across five runs took 53.74 and 77.10 ms. This reuses the index and already exported openings. Separately, generating, verifying and encoding twelve native state paths after replay took 0.202 and 0.217 ms for 11,223 bytes. Decoding and verifying them again took 0.133 and 0.151 ms.

On the second network the twelve present paths took 0.171 and 0.180 ms after replay for 11,054 bytes. The additional 929-byte Art rating path took 0.022 and 0.023 ms. These timings include generating, checking and encoding the paths. We regenerated and compared every proof byte from both fixtures in three fresh processes each.

We also repeated the 17-advance run from genesis on three fresh local chains. The proof hashes, transactions, accepted roots, votes, roster authorizations and gas matched the original. Assembling all 17 calls from the exported data took 972.29 ms at the median and 1,006.40 ms at worst, excluding setup, simulation and delivery. The initial pair of links to height 551 took 118.12 and 120.60 ms. The next 15 daily calls took 55.66 and 70.02 ms across 45 observations. The last four-epoch advance took 9.33 and 9.71 ms. These timings omit the native replays that produced the inputs.

### Other proof experiments

* The direct Rust check of 4,927 `proof18` blocks to finalized epoch 614 took 73.78 seconds in one run. Its input was 6,903,901 bytes. The shorter `proofnic` span from epoch 231 to 237 used 96,996 bytes and took 0.57 seconds. Each produced a 704-byte journal. A journal alone cannot authenticate the statement on Ethereum.
* SP1 light execution for 32 signed frames and 76 BLS checks used 296,098,367 guest instructions, 54.08 seconds and 4,231,892 KiB peak process memory. Omitting BLS and committing the required checks used 2,793,774 instructions, 0.91 seconds and 53,752 KiB. These are execution measurements on a shared six-CPU Linux environment. Every omitted signature still needs verification.
* A separate SP1 Core proof for the hybrid epoch 2 to 4 case took 1,639.59 seconds to prove after 205.21 seconds of initialization and 12.63 seconds of key setup. Peak memory reached 21,182,156 KiB. Including the slow write across filesystems, the process ran for 38 minutes 35 seconds and consumed 5,520 CPU seconds. The proof took 4,322,301 bytes. The 76 external signature requests added 13,680 bytes. Independent local verification took 225 ms for the staged proof and 212 ms for those signatures. The verifier also needed 0.32 seconds to initialize and 7.42 seconds for setup. Reading the file from local Linux storage took 0.29 seconds. Reading it across the Windows mount took 386.58 seconds. Sending all 4,335,981 bytes has a Prague floor of 169,437,930 gas before ABI framing. The result starts at an externally established epoch 2 checkpoint and requires the external signature checks. No Ethereum verifier ran for this proof.
* A two-thread Keccak proof for ancestry, an observed finality record and NIC 36 used 113,256 bytes. Its five-process medians were 79.98 ms to prove and 10.84 ms to verify. Its observer still needs external authentication. A different program checking six test signatures and their indices took 215.9 ms to prove after 1.49 seconds of compilation. It turned 13,584 raw signature bytes into a 138,728-byte proof. Six test vectors cannot establish quorum or the cost at scale.

The annual model gives no discount for these experiments. To replace the direct path, an Ethereum verifier needs to check the entire transition from the accepted start, including native votes, roster authority and the specific state commitment. A separate claim still needs its own proof.

## Reproduce the comparisons

From the repository root use the [pinned environment](../testing/approach.md#reproduce). The first two commands use Python and recorded inputs. The claims example compiles the contracts locally and uses a disposable Anvil chain.
```sh
python -B -m unittest -v tools.r19.annual_cost_test
python -B -m tools.r19.annual_cost
forge build --offline -j 2 --out work/annual-clean --no-cache test/r19/compact/CompactLink.sol test/r19/state/StateFacts.t.sol test/r19/native/NativeRoster.t.sol
python -B -m tools.r19.annual_cost_claims --artifacts work/annual-clean
```

The larger trials need offline inputs. Work outside the repository. `VALIDATOR` must contain commit `4a1921b44b1923706c4a0ebec6cb48c298b2751a` and the offline Rust 1.96.0 toolchain must have the locked dependencies. The roster tool builds the probe in a separate archive. It never signs.

Prepare `EXPORT` with the [native evidence reader](../../checked_schedule/run_native_evidence.py) and `OPENINGS` with the [compact reader](../../tools/r19/compact_input.py). Both use the same 4,930-block offline branch and [input pin](../../fixtures/r19/compact/proofnic.pin.json). The pin identifies the input. It cannot reconstruct missing blocks, genesis or day files. The optional `REPLAY` is the retained `proof18` report with SHA-256 `a407a356043132a68613aef74855440890308a820ffe06a6d569fc387515dcd1`. A fresh replay has different timings. Omit `--replay` without the original report.

```sh
python -B -m tools.r19.annual_cost_roster "$VALIDATOR" "$SCRATCH/build" --artifacts work/annual-clean
python -B -m tools.r19.compact_cost "$EXPORT" "$OPENINGS" 0 '33,69' 105 141 177 213 249 285 321 357 393 429 465 501 537 573 609 613 --artifacts work/annual-clean
python -B -m tools.r19.annual_cost --replay "$REPLAY"
```

To repeat the list checks and source timing, use the separate `proofturn` native export ending at height 2,940 as `TURN_EXPORT`. Use the corresponding compact openings as `TURN_OPENINGS`.

```sh
python -B -m tools.r19.annual_cost_roster --retained "$TURN_EXPORT" --artifacts work/annual-clean
python -B -m tools.r19.compact_cost "$TURN_EXPORT" "$TURN_OPENINGS" 2139 '285,290' --artifacts work/annual-clean
python -B -m tools.r19.compact_cost "$TURN_EXPORT" "$TURN_OPENINGS" 2139 285 290 --artifacts work/annual-clean
```

For both SHS paths, use the original [signed trial export](shs-replay.md) as `SUFFIX` and fresh receipt filenames.

```sh
forge test --offline -j 2 --match-path 'test/r19/shs/Shs*.t.sol' --out work/annual-shs-v2 --cache-path work/annual-shs-v2-cache
python -B -m tools.r19.shs_cost "$SUFFIX" "$SCRATCH/shs_cost-v2.json" --artifacts work/annual-shs-v2
python -B -m tools.r19.shs_link_cost "$SUFFIX" "$SCRATCH/shs_link_cost-v2.json" --artifacts work/annual-shs-v2
```

For resource measurements the profiling interpreter used `psutil` 7.2.2. Use a new directory per profile. Set `PYTHON` to the path of the Python interpreter prepared for the receipt tools. For native jobs replace the builder command after the directory with the compiled release executable, offline branch directory, matching pin including the history digest and literal `{out}` argument. Do not publish logs or raw outputs.

```sh
python -B -m tools.r19.annual_cost_profile --runs 5 "$SCRATCH/times" "$PYTHON" -B -m tools.r19.annual_cost_paid --export "$EXPORT" --openings "$OPENINGS" --build-only '{out}'
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
