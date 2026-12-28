# Read historical wallet TDH at a V31 publication

Use `walletAtExport(pin, query, evidence)` to check a wallet's entry in the daily export carried by a particular published 6529chain block. This [TypeScript helper](src/wallet-export.ts) targets the [256-validator trial](../research/r20_modules_meter/README.md) on local chain 31337. The [reader contract](../research/r20_wallet31/ExportView.sol) accepts native Rule 20 through verifier 31. No RPC, signing or transaction is involved in the SDK check.

## Choose the publication

The host must authenticate the destination block, the deployment and the read from `observation(blockRoot)` independently of whoever supplies the wallet proof. The helper compares your pins with the trial constants. It cannot authenticate an Ethereum header or decide destination finality.

| Argument | Supply |
| --- | --- |
| `pin` | The destination `chainId` and `ethereumBlock` hash, `controller` and `reader` address and runtime hash pairs, `verifierVersion`, `bootstrap`, `anchorRoot`, `network`, `scheduleRoot` and the authenticated `publication` pair of `blockRoot` and `commitment`. |
| `query` | The requested destination block hash, published source block root, source `rule` 20, wallet address, daily `cycle` and independent `tdhRuleId`. |
| `evidence` | The 480 bytes of `abi.encode(Observation)`, the full 17-word `state` tuple, the daily `header` and the wallet `opening` with its standing, index and siblings. |

Check the controller and its helper deployments against the trusted build. Verify the reader's own address and deployed code, including its immutable controller, bootstrap, network, schedule and version. Use the same destination block for the code and publication reads. A zero commitment means the publication is unavailable. Neither the relay's log nor a validator handover receipt establishes that the application can read this root.

The SDK checks the observation commitment, signed trial schedule and support window. It hashes all state fields, reconstructs the wallet list root at the exact address and index, then checks the daily header against `tdhExportHash`. It also requires the cutoff before the UTC boundary and the boundary at or before the selected source block. A missing path fails. An authenticated wallet entry can have zero TDH.

## Use the result

The returned `to` and `data` describe a read at `ethereumBlock`. The selector is `0x47f2d8d8`. If you also obtain a result from the pinned reader, call `decode(resultBytes)` on the returned object. It checks all 128 bytes against `expected`. Matching bytes alone cannot establish whether a call took place.

* `walletTDH` is the requested wallet's contribution.
* `consolidationTDH` corresponds to the ABI field `identityTDH` and applies to the entire daily group. Count it once for the group. The leaf also gives its `cid` and `walletCount`. It establishes no principal, signer, control of another wallet, current ownership or Level.
* `block.nativeTimeMs` is the selected source block time. `boundarySeconds` is the daily UTC boundary. `cutoffSeconds` is the Ethereum input cutoff time recorded by the source. The SDK does not establish the exact block that first applied the cycle, or impose an application age policy.

In the signed trial slot 6,064 carried cycle 20,766 even though the block was on day 20,767. Its native time was 91,200 seconds after the boundary. Slot 6,024 carried the same export. The controller published only slot 6,064 to applications in this run. Comparing the wallet values alone would miss that difference.

After [building the SDK](README.md), run the portable test from the repository root.

```sh
node sdk/test/wallet-export.test.mjs
```

The portable test uses a synthetic three-wallet list and a supplied test publication. It checks the calldata, return values, odd final leaf, individual and group amounts, all 17 state fields and separate clocks.

## Compare the signed local trial

The [offline comparison](test/wallet-export-signed.mjs) takes four arguments in order. Supply the sealed wallet witness, the original V31 run, the [separate reader replay](../research/r20_wallet31/__main__.py) report and the independently retained SHA-256 of that report with a `0x` prefix. The test also pins the original run and witness digests. It compares the sole publication against the replay log and checks both 1,892-byte requests, all return words, changes to each of the ten header fields and six unavailable reads under other roots. The retained `readout.json` has SHA-256 `0xd429c641613af3a9e23d28d94bdac30711a75b887f145aa87a3b9dfa45a496ad`. Fresh disposable replays can have different block hashes and report digests.

In this trial the first and last of 256 wallets had 236,640 and 68,640 TDH respectively. Each was a singleton. The portable test covers a two-wallet consolidation whose total differs from either wallet's amount.

[Integration guide](../docs/integrators/README.md)
