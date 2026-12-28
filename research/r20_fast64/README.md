# V26 participation and committee costs

On the signed 64-seat turn-64e history, **each compact update cost under 7.85 million gas**. The full list installation still cost about 13.4 million gas in a separate transaction. These are local Prague receipts on chain 31337. They exclude off-chain work, native execution and later application calls. They do not predict costs under other forks.

## Scope

The [builder](build.py) applies two changes to the [V25 template](../r20_turn64/build.py) and changes the verifier and permit discriminator to 26 in the generated lab. The ABI and artifact name `R20Medium` stay the same. Use a fresh deployment. The storage layout and observation commitments changed.

1. V25 wrote a Boolean for each participating key and epoch. Four full epochs of 64 seats meant 256 new storage words per disjoint window. V26 keeps the original per-epoch commitment to byte length and mask. It checks exact agreement on repeats. Each proof still supplies all four authenticated openings when required. The verifier takes the union of the voter positions within each day. On this 36-epoch daily calendar the four-epoch lookback spans at most today and yesterday. It merges the two strictly increasing lists of key IDs to translate older positions into current positions. Only a matching ID can carry eligibility. The verifier then sums current weights once per eligible key and keeps that result for the link.
2. V26 computes each of the two epoch permutations on first use in a link. The verified voter list, network and epoch-specific mixes stay fixed for all its frames. Each vote uses the original slot-specific slice. The permutation and eligibility have no lifetime beyond the call.

The code retains the threshold, first-inclusion credit, group counts, current and previous vote handling, roster roots and key-account checks. It preserves native retention rules, account ordering and same-account backup exclusions. It accepts no caller-supplied draw or eligible mask. [The compact proof boundary](../r20_turn64/README.md) still applies, including native validation of execution, roster derivation and key possession.

## Measurements

The two numbers in each schedule are the selected slots after the two Rule 20 handovers. Full means opening all rows. Reuse requires the same ordered identities and two authenticated v2 plans. Each route includes 23 signed updates, 22 table operations and four creations.

| Slots | Table | V25 max update | V26 max update | V25 successful gas | V26 successful gas |
| --- | --- | ---: | ---: | ---: | ---: |
| 5768, 6056 | Full | 14,682,789 | 7,793,050 | 632,281,603 | 485,290,387 |
| 5768, 6056 | Reuse | 14,662,070 | 7,693,718 | 607,175,339 | 460,155,076 |
| 5776, 6064 | Full | 14,733,139 | 7,843,358 | 632,380,520 | 485,389,219 |
| 5776, 6064 | Reuse | 14,662,070 | 7,721,680 | 607,277,904 | 460,253,908 |

The 64e deployment including three helpers rose from 14,845,781 to 14,891,131 gas. Creation data grew by 210 bytes to 70,414 bytes total. The deployed verifier grew from 23,854 to 24,064 bytes. Each standalone 64-seat installation cost 35 more gas and each reuse cost 18 more. All later inputs were identical across versions, including the rejected transactions. The later reuse schedule used 1,485,442 input bytes over its 49 successes. The 18 additional refusals cost 5,381,040 gas.

The [cost breakdown](profile.py) holds the later reuse schedule fixed. The 23 update calls alone cost 322,535,941 gas in V25. Computing the eligible union in memory with repeated shuffles cost 184,078,638. Reusing the permutations brought this to 175,465,859, a further 8,612,779 gas saved. These are whole-program comparisons. Compiler layout can affect their differences. The intermediate build only measures the shuffle cost and has a separate runtime digest.

## Checks

The [comparison](compare.py) matches every post-deployment calldata digest, sender, preview seat, verdict and expected refusal. It compares the 23 roots, support weights, realization targets, native terminal roots and evidence hashes for each pair. It reconstructs the observation commitment independently for each version. The [harness adapter](adapter.py) derives two copies of the pinned V25 receipt checks under the output directory. Only the version assertions, expected observation version and import binding change.

In the signed turn-d control the roster shrank from six keys to five. Removing index 3 forced a complete list opening. The next change reused the replacement list. The 29 accepted transactions including setup cost 166,489,521 gas, down from 179,684,007. Both versions rejected reuse on the changed identities and rejected stale weights. The [Solidity tests](Draws.t.sol.in) compare V25 and V26 committee slices, interleaved epoch use, primary and backup results, and 256 generated key-set and partial-mask transfers. These synthetic table checks grant no authority over a signed history.

## Reproduction

Use the pinned synthetic directories `$Turn64` and `$TurnD` and fresh destinations outside the checkout. The runner uses Solidity 0.8.37, Foundry 1.7.1, two offline compiler jobs and zero-value loopback calls. The 16 million gas and 125,000-byte transaction limits remain in force. The [source digests](inputs.json) use LF normalization.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_fast64.draws ../finality/r20-fast64/draw01
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_fast64 $Turn64 $TurnD ../finality/r20-fast64/fresh01
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_fast64.profile $Turn64 ../finality/r20-fast64/profile01
```

The main summary SHA-256 is `8d70927615f04d8bca6f6a5fc94f0b2e429a761d5785c14b68061db8526e4aef`. The deployed 64e V26 runtime Keccak at the lab addresses is `0x0eca9d7706c7bc402541c93a72a5cbfaca04104906f43f79fef89714e05b9931`.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
