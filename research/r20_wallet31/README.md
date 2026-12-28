# Read two wallets from one accepted checkpoint

**A buyer can finish a verified update and use the result in the same transaction.**

In a local Prague run, one caller prepared slot 6064, a second caller finished the update and opened a wallet entry, and a third account read a different wallet at the same root. A failed read rolled back the publication. A different relay then used the original preparation.

## What the result means

The [reader](ExportView.sol) checks the pinned [V31 archive](../r20_catchup/README.md) and the full State.v2 commitment. It reconstructs the ordered wallet list path and the TDH export under the daily network identifier. This binds the exact wallet, its consolidation ID, the wallet and group TDH totals, and the number of group wallets at the selected cycle. Do not add a group total once per wallet. The two test groups have one wallet each. See the [SDK example](../../sdk/wallet-export.md).

The 256-member BLS test network published slot 6064 under Rule 20. It carried cycle 20766. The daily boundary was **91,200 seconds earlier** than the block and the SYSTEM item was 19,200 seconds earlier. The daily export and the published block run on different clocks. An app can require a cycle, TDH rule and maximum block age separately. In this test the block age was 6,961 seconds at the read. The inclusive two-hour cap was an example. Historical reads still worked after it expired.

The unpublished roster fix at 6024 carried the same export. The corresponding voting weights were 236,608 and 68,608. The two wallet values were 236,640 and 68,640. The application refused both reads at 6024. The published checkpoint and correct export are both required. A daily membership proof does not establish control, a current principal, a level or any right to move assets. The archive lacks the metadata and daily record openings required by the separate full identity reader.

## What the buyer paid in the simulation

The precondition was the [split delivery](../r20_modules_meter/README.md) through the first half of the final link. The table shows local Prague transactions after that step. The alternative branches started from a common snapshot on chain 31337. Each row includes its transaction base and data costs. A local read through `eth_call` needs no transaction.

| Action | Gas | Input bytes |
| --- | ---: | ---: |
| Publish only | 5,479,414 | 41,988 |
| Read the first wallet | 68,930 | 1,892 |
| Read the second wallet | 68,990 | 1,892 |
| Read the first wallet with cycle, rule and age checks | 86,073 | 1,988 |
| Publish and check the first wallet atomically | 5,537,623 | 43,972 |

The atomic call saved 27,864 gas over separate publication and a checked read. The reader cost 1,969,426 gas to deploy. Earlier deployment, handovers and first-half preparation are separate. No relay reward is assumed. No public sender, RPC, wallet key, asset or settlement was involved.

Of 46 transactions over the branches, eight succeeded and 38 failed as intended. All failures preserved the controller storage root and emitted no logs. Wrong wallet, expired request and wrong checkpoint failed inside the final transaction. Each cost over 5.5 million gas. Simulate with the intended wallet and check freshness again before sending. The successful combined transaction produced the same controller storage as direct publication. A replay failed.

## Reproduction

Use the locked environment, an offline Solidity 0.8.37 compiler and the hidden noninteractive launcher. `ARCHIVE` contains V31 run.json and the numbered transactions. `WITNESS` is the separately reconstructed wallet export. Choose an unused local output path. The run checks the original receipts through destination block 122 before adding the reader and testing alternative branches. Block hashes and local transaction times can vary.

```text
python -B -m research.r20_wallet31 ARCHIVE WITNESS OUTPUT
node sdk/test/wallet-export-signed.mjs WITNESS ARCHIVE/run.json OUTPUT 0xOUTPUT_SHA256
```

| Artifact | SHA-256 |
| --- | --- |
| Signed trial input manifest | `972dda90aeb5bd6395eb5cc48e41e802d4b9f455d9f947a37f9e91a17d303654` |
| V31 reuse run | `a48c70cb6bc62003f9190b6c2bf7fb5c852d3eb5a7c4f01e157ef16c91ebaa64` |
| Wallet witness | `795cdc3df9bffdbd5491d0517d0d39c656d243aa738e9614956e47861269c582` |
| Reference receipt report | `d429c641613af3a9e23d28d94bdac30711a75b887f145aa87a3b9dfa45a496ad` |

[Applications](../rule20.md#applications) · [Research index](../README.md)
