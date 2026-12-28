# Wallet TDH from a V35 checkpoint

**One publication served all 1,024 wallet reads.** Each of seven delivery schedules reached the same slot 6064 observation in separate Prague simulations on chain 31337. The [harness](__main__.py) matched 1,050 archived transactions and checked every wallet in each run. The eight complete sets of reads include a further 1,024 historical entries at slot 5736.

## Which questions the evidence answers

The [native adapter](native.py) checks the closed manifest, all 7,225 members and the numbered inputs for each schedule. It rebuilds 21 daily wallet trees. It checks each SYSTEM item in the corresponding frame and opens the export commitment in the native state. The next scheduled day lies beyond the archive. The daily network identifier differs from the source network identifier.

The [build](build.py) compiles the [wallet reader](../r20_wallet31/ExportView.sol) in memory with its constructor pin changed from 31 to 35. It checks the source and creation byte hashes. The original reader and SDK still require V31. The [host](host.py) checks the actual controller, bootstrap, 13 dependencies, reader code and stored observation on each new chain. Controller code alone cannot distinguish these deployments.

| Checkpoint | What the wallet reader found |
| --- | --- |
| 264 | The archive remembered the root on two schedules. The reader refused Rule 1. |
| 5736 | The release schedule remembered cycle 20765. The first wallet had 324,608 TDH. |
| 6024 | The race schedule retained this root. A historical read worked. The latest check refused it. The reuse schedule omitted it and the historical read failed there. |
| 6064 | All seven schedules remembered cycle 20766. The first wallet had 324,640 TDH. Every wallet gained 32 since cycle 20765. Crossed proofs failed in both directions. |

The export covers the requested address, consolidation ID, wallet TDH, group TDH and wallet count. Every group has one wallet in this trial. Slots 6024 and 6064 carried the same export. At 6024 every corresponding active voting weight was 32 below the exported value. At 6064 each matched. An app must read the export to answer a TDH question.

The unchanged [generic reader](../../test/r19/state/StateFacts.sol) also checked all 38 stored paths at 6064. It found 27 records and proved 11 absences. The day 20767 roster plan bound the ordered keys, accounts, weights and flags. The next plan was absent. A missing proof failed separately. All 1,119 saved proof groups cover consensus records only. No supplied path establishes a current principal, wallet control, NIC, REP, level, asset balance or outbound authorization. This trial issued no user transactions. The generic reader refuses typed identity queries under Rule 20.

## Time and cost

Cycle 20766 began 91,200 seconds before the selected native block. The SYSTEM item entered 19,200 seconds before it. The archived reuse receipt followed the block by 6,661 synthetic seconds. The export boundary was already 97,861 seconds old. A two-hour block limit alone would accept that block. Applications must also choose an export cycle and TDH rule. Equality passed the example age check. One millisecond less budget failed. Historical reads still worked after expiry.

| Local transaction on reuse 4 and 8 | Gas | Input bytes |
| --- | ---: | ---: |
| Publish from prepared work | 7,221,967 | 27,012 |
| Read first wallet | 71,340 | 1,956 |
| Read last wallet | 71,460 | 1,956 |
| Read first wallet with cycle, rule and age | 88,130 | 2,052 |
| Publish and check the first wallet together | 7,277,421 | 29,060 |
| Open 38 consensus records together | 1,458,000 | 45,924 |

An app can read through `eth_call` without paying transaction gas. The table measures separate mined examples with base and input costs. It excludes earlier work and the reader deployment of 1,969,426 gas. The combined call saved 32,676 gas over publishing and checking separately. Wrong wallet and stale combined calls each consumed over 7.27 million gas and rolled back publication. A different caller reused the preparation and produced identical controller storage. A repeat failed. Another account then read the last wallet.

## Reproduce privately

Use the locked Python environment, Solidity 0.8.37, Anvil 1.7.1 and the hidden noninteractive launcher. Supply the closed 1024g source directory, the directory containing the seven archives and a new output filename. The direct Python entry points are

```text
python -B -m unittest -v research.r20_claim35.native_test
python -B -m research.r20_claim35 SOURCE RECEIPTS OUTPUT
```

The output includes an exact wallet call and response under `reuse-4-8.example`. Each schedule checks the same SHA-256 over the ordered wallet calldata and responses. Replay block hashes, clocks and elapsed times can vary. The simulation checks local inclusion and contract behavior. It provides no public chain finality, production authority or settlement.

| Pin | Digest |
| --- | --- |
| Closed manifest SHA-256 | `fad859e41036c2550aa5d40fc52a596c5d538785d063a394b88259c7d9eb86b9` |
| Delivery comparison SHA-256 | `7716417cb01682194e7bee310351ba814c82d9ca96be898ef9759c659088a007` |
| V35 observation | `0xcf65c0326df6a121e2ae7c5dd8c1953e54bc525e087e8b8f55047e5319308897` |
| Wallet calls and results SHA-256 | `2b436caebcc56c69ea88d063fb85cc930d50e0b9527a111cdb66caf6b34ed618` |

[Applications](../rule20.md#applications) · [Research index](../README.md)
