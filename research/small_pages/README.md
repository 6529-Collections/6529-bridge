# Smaller deployments for a 1,000-seat replay

The [local installer](__main__.py) starts a new chain 31337. The synthetic trial uses the same signed inputs and the same parent openings as the [ordered baseline](../ordered_delivery/README.md). The test measures how much work fits into each call. It does not authorize a live registration, an Ethereum payout or a change to native consensus.

The caller must independently select the test bootstrap and check the deployment against the expected build and addresses. The link binds the plan, manifest and runtime hashes of the prefix and duty verifier. The compact history still relies on native voters checking execution. It does not choose between competing histories.

## How the setup works

The [prefix](../small_prefix/replay.py) authenticates both rosters in 32-seat pages. The last page has eight seats. The old roster finalizes slot 264 before the new keys can take effect at 288. The second list preserves membership and changes all weights.

The [role installer](install.py) checks the prefix and the code of the helper that verifies the registration. A separate call creates the pinned signature verifier. The grant cannot open before that call. The registration supplies all 1,000 row hashes and opening heads together. Each of 25 pages then supplies 40 rows. A complete page occupies 7,361 bytes including a leading stop instruction. The final order check covers all 3,000 role keys. A failed check leaves the grant unavailable. A different caller can finish with the correct order.

The [link](../small_link/README.md) and [application](../small_facts/README.md) use separate helpers. The link still verifies the original signed frames. The selected state at 296 has a finality record in the target at 312. The trial reaches its support requirement through 320. The NIC result is 36 from one rater at 296. Seat zero missed a vote of weight 200,001. Before the two transitions, 223,339,605 and 224,152,080 counted against a minimum of 169,915,001. The 31,332,894 and 30,720,420 that arrived inside the two boundary blocks do not contribute to those transitions.

## Local measurements

The first build uses Solidity 0.8.37 and the Prague target. The link uses one optimizer run. The prefix, roles and reader use 200. The Amsterdam column uses the local execution model on exactly the same unsigned calls. Each call declares at most 16 million gas and carries at most 125,000 input bytes.

| Phase | Calls | Prague gas | Amsterdam gas |
| --- | ---: | ---: | ---: |
| Setup from scratch | 114 | 174,673,962 | 875,839,948 |
| Signed update and NIC | 46 | 137,059,749 | 236,190,395 |
| Successful total | 160 | 311,733,711 | 1,112,030,343 |
| Separate refusals | 21 | 42,957,524 | 64,393,042 |

The most expensive Amsterdam call was the prefix constructor at 15,293,989 gas. The largest input was 73,796 bytes. A second relay took over after 32 signatures at slot 316. Both relays completed 23 calls each. All 46 inputs matched the earlier signed delivery byte for byte. The separate refusal total includes a duplicate terminal submission.

## Matching the original compiler settings

A second run used the [200-run link](../small_many_link/README.md) to match the other modules. The same 181 calls fit both local models. The peak stayed at 15,293,989 gas on Amsterdam. The two relay senders spent 120,236,995 and 115,935,841 gas respectively for the update.

| Phase | Prague gas | Amsterdam gas |
| --- | ---: | ---: |
| Setup from scratch | 174,796,633 | 876,667,615 |
| Signed update and NIC | 137,042,577 | 236,172,836 |
| Successful total | 311,839,210 | 1,112,840,451 |
| Separate refusals | 42,951,247 | 64,388,396 |

The 200-run build costs 827,667 more gas at setup and saves 17,559 per update in this Amsterdam replay. The totals exclude source work, transport costs and any reward for the relay.

## Reproduce the local journal

Run from the repository root in a hidden console. Use a fresh external directory `OUT` beside the frozen ordered baseline. Supply the closed 05 archive, parent companion and the prefix, link and application artifact directories from the same build. The role build writes generated Solidity and compiler outputs under `OUT/b3`. The local simulator uses no upstream RPC or wallet.

```sh
python -B -m research.small_pages.build "$OUT/b3"
ROLES="$OUT/b3/work/foundry-out"
python -B -m research.small_pages "$OUT/n1000" "$ARCHIVE" "$COMPANION" "$PREFIX" "$ROLES" "$LINK" "$FACTS"
python -B -m research.small_pages.test_roles --modular "$ARCHIVE" "$COMPANION" "$PREFIX" "$ROLES" "$OUT/modular03.json"
python -B -m research.small_pages.report "$OUT/n1000" "$ARCHIVE" "$OUT/modular03.json" "$PREFIX" "$ROLES" "$LINK" "$FACTS" "$OUT/summary.json"
```

[The role test](test_roles.py) separately verifies all 33 proposals, 33 randomness reveals and 3,999 votes, with 54 controls. The [report](report.py) checks the journal, reconstructs the page data from the archive and records the source and runtime digests. For another gas schedule, replay the unsigned calls from the same empty state with the original addresses and limits. Never preload the deployment state. For the compiler comparison, repeat the delivery and report commands with the second link directory and fresh output names. The other module artifacts and separate duty checks stay the same.

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
