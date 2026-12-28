# Costs of signature aggregation

Keep the individual signatures for the six-key trial. For a large roster, test a prover and a backup that can both read the same public votes. Make the complete ordered roster available separately. A destination that lacks the roster cannot use the short packet in this experiment.

The [leanVM binding](https://github.com/leanEthereum/leanVM/blob/bindings-v0.26.0/bindings/README.md) used the [same pinned wheel](validator-evidence.md#check-the-two-implementations) as the signature checks. All measurements used two prover threads and the low-memory setting. Timings come from one Windows host. They include other activity on that host. The [recorded measurements](../../fixtures/r19/prover-scale.json) use milliseconds and bytes.

The proof confirms the specified set of public keys and messages in the native verifier. The verifier learns neither a signature's leaf index nor its journal history from that set. The raw vote reader checks leaf zero in the single-use experiment. Independent checks of signer state and eligibility still matter. No Ethereum contract here checks an aggregate. No proof in this experiment establishes execution, a score, roster authority or finality on either chain.

## Six signers

Eight rounds of six [supplemental signatures](validator-evidence.md) supply 48 signatures of 2,264 bytes each. We combined them once in a single proof and again by combining eight child proofs. A separate process checked each saved proof against the exact expected claims.

| Pinned input | Raw signature bytes | One proof | Combined proof | Seconds to prove directly |
| --- | ---: | ---: | ---: | ---: |
| Block TDH | 108,672 | 194,504 | 235,304 | 0.523 |
| Daily certificate | 108,672 | 194,472 | 234,888 | 0.475 |
| Block NIC | 108,672 | 194,632 | 235,720 | 0.585 |

A single NIC round had 13,584 raw bytes. The smallest of the eight single-round proofs occupied 194,448 bytes. The individual signature verifier remains useful at this scale.

## Larger rosters

These are fresh synthetic keys signing a single common message. The largest count models a design limit. It does not describe enrollment. One prefix contains all the votes from the previous one. Every prefix gets a new proof. We supplied each expected key and message separately to the verifier.

| Keys | Raw bytes | Proof bytes | Proving seconds | Warm check, ms |
| ---: | ---: | ---: | ---: | ---: |
| 6 | 13,584 | 195,728 | 0.20 | 18.32 |
| 64 | 144,896 | 211,640 | 0.64 | 21.40 |
| 128 | 289,792 | 214,448 | 1.15 | 20.79 |
| 1,024 | 2,318,336 | 248,056 | 7.20 | 23.02 |
| 4,096 | 9,273,344 | 275,096 | 30.47 | 26.28 |
| 13,796 | 31,234,144 | 238,264 | 106.55 | 42.67 |

The first measured saving came at 128 signatures. One node with 13,796 signatures exceeded this library's budget. Four children of 4,096, 4,096, 4,096 and 1,508 fit. The full run reached a peak working set of 8,023,445,504 bytes. The last proof alone took 203.59 CPU seconds. Appending all 13,796 key and message pairs adds 1,103,680 bytes.

### How the grouping changes cost

For a controlled comparison, we took the first 4,096 public votes of the separate weighted experiment below. This prefix alone conveys no authority. We checked the same claims after each grouping.

| Children | Proof bytes | Proving seconds | Amsterdam data floor |
| --- | ---: | ---: | ---: |
| None | 275,832 | 30.96 | 17,668,248 |
| Two groups of 2,048 | 229,504 | 29.96 | 14,703,256 |
| Four groups of 1,024 | 246,136 | 30.74 | 15,767,704 |

The Amsterdam data floor is 15,000 plus 64 per input byte for [a zero-value call to a different account with no access list](settlement-window.md#what-a-sponsor-would-have-to-cover). The [transaction limit](https://eips.ethereum.org/EIPS/eip-7825) of 16,777,216 leaves at most 261,909 bytes before ABI overhead. The direct proof already exceeds the limit. The others pass only this size test. The full verifier, expected claims, state reads and ABI encoding need a separate measurement. Proving time includes encoding and excludes input collection and setup.

## Two builders and one roster

We gave seats alternating weights of two and one. Each row contains a 32-byte seat ID, a 40-byte public key and an eight-byte positive weight. The verifier checks the separately supplied roster digest and duty, then reconstructs claims in seat order from a bitmap. It requires strictly more than two thirds of **all** eligible weight.

| Item | Six seats | 13,796 seats |
| --- | ---: | ---: |
| Roster kept by verifier, bytes | 480 | 1,103,680 |
| Weight rejected at equality | 6 of 9 | 13,796 of 20,694 |
| Weight accepted | 7 of 9 | 13,797 of 20,694 |
| Votes | 4 | 6,899 |
| Raw signature bytes | 9,056 | 15,619,336 |
| Proof bytes | 195,584 | 230,112 |
| Packet bytes | 195,657 | 231,909 |
| Amsterdam packet data floor | 12,537,048 | 14,857,176 |
| Primary proof, seconds | 0.203 | 64.146 |
| Backup proof, seconds | 0.197 | 61.800 |
| First independent check, seconds | 2.661 | 2.796 |
| Second check, ms | 21.04 | 67.03 |
| Individual checks, ms | 0.23 | 212.57 |

The large packet contains the proof, a 32-byte digest, a shared 40-byte message and a 1,725-byte bitmap. Two children cover 4,096 and 2,803 signatures. The primary needed another 2.801 seconds to prepare. The backup needed 2.760. Both emitted identical bytes from saved public votes in separate processes. The backup never asked anyone to sign again. A standby prover can replace a lost builder only while the inputs remain available. A missing voter's authority cannot be purchased from the standby.

The first independent check includes lazy initialization. The individual timing starts after loading and selecting signatures. The packet tests exclude publication, execution, public finality, prover fees and the time to detect an outage. Budget for these separately using the [service measurements](settlement-window.md). Charge each job once even when several builders complete it.

## Repeat offline

Use the bridge dependencies and the optional binding in the separate environment described [here](validator-evidence.md#check-the-two-implementations). Set `WORK` to an existing scratch directory that only you can read. The large experiment uses temporary journals, fresh throwaway test keys and new output directories. Timing, messages and byte counts vary.

```sh
python -B -m unittest checked_schedule.run_lean_prover_test checked_schedule.lean_roster_test checked_schedule.lean_weighted_test checked_schedule.lean_partition_test
NIC=f264fef2dbfaf0c230acff89b680d1d0ae2470e4d77f9a77623a5ec80cf91c2c
python -B -m checked_schedule.run_lean_prover build nic-native "$NIC" "$WORK/nic"
python -B -m checked_schedule.run_lean_prover check nic-native "$NIC" "$WORK/nic"
python -B -m checked_schedule.lean_roster "$WORK" --through 13796
python -B -m checked_schedule.lean_weighted prepare "$WORK/votes" 13796
```

Retain the first output line from preparation. Supply its digest as `PIN` and its duty as `DUTY`. Keep those independent of the builders.

```sh
python -B -m checked_schedule.lean_weighted direct "$WORK/votes" "$PIN" "$DUTY"
python -B -m checked_schedule.lean_weighted prove "$WORK/votes" "$PIN" "$DUTY" "$WORK/first.bin"
python -B -m checked_schedule.lean_weighted prove "$WORK/votes" "$PIN" "$DUTY" "$WORK/second.bin"
python -B -m checked_schedule.lean_weighted check "$WORK/votes" "$PIN" "$DUTY" "$WORK/first.bin"
python -B -m checked_schedule.lean_weighted check "$WORK/votes" "$PIN" "$DUTY" "$WORK/second.bin"
python -B -m checked_schedule.lean_partition "$WORK/votes" "$PIN" "$DUTY"
```

The checker reads only the public roster from the votes directory. It also takes the expected pin and duty and the named proof packet.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
