# A historical 6529chain status verified on Sepolia

On 23 December 2026 one [Sepolia transaction](https://sepolia.etherscan.io/tx/0x3f2ad4195f8659e25cdeb4c081bc0f4d6cfe2015d8d76741d0ebd86e43700120) advanced a verifier from 6529chain height 1,743 to 1,855 and recorded an observation about a synthetic wallet. The receipt arrived **8.352 seconds** after submission. The reader verified a finalized Ethereum head covering the record **1,049.743 seconds** after the record block's timestamp. The two intervals start at different moments.

The trial used the `prooflive` devnet under Rule 7. The Sepolia contracts accept one predetermined endpoint. The observation grants no access, pays no reward and moves no assets. It says nothing about the wallet's current standing or who controls it.

## What the observation says

| Field | Value at height 1,855 |
| --- | --- |
| Synthetic wallet | `0x940a0704c52a8f434ac3bf7fa23e2135d8747c59` |
| Active principal | `0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204` |
| NIC | 36 |
| REP across all categories | 17 |
| Art REP | 17 |
| Applied TDH day | 20,752 |
| Wallet TDH | 24,540 |
| Consolidated TDH | 24,540 |
| Stored digest | `0x0830b615d64bc859cf4bc45f29e102c61fd64c264247942cf30fa58ab7820532` |

The reader checked the wallet binding, active principal, three distinct rating totals and a daily wallet opening at the same block. The two REP scores have different keys even though their values coincide. The wallet belongs to a one-wallet group, so the two TDH figures describe the same holdings. Adding them would double count.

## What Sepolia verified

The starting point was a trusted checkpoint at slot 1,744, epoch 218. The target was slot 1,856, epoch 232. The verifier checked ancestry and native evidence across the 14-epoch gap. It used nine signed blocks at heights 1,871 through 1,879. Block 1,871 recorded finality for 1,855. At the boundary in block 1,879, native votes justified the checkpoint at 1,871 with 108,222 of 123,900 active weight. A later vote in that block arrived after the justification calculation.

The test used the existing BLS proposals and votes. Six active Validators belonged to this fixture. Only native consensus supplied voting authority. Submission was open to anyone. The relayer paid Sepolia gas and had no power to certify state. BLS remains a conventional signature dependency.

The short proof relies on the trusted starting roster, native finality and an honest validating participant in each counted endorsement. It checks one pattern of epoch transitions on one branch. The roster stayed the same. The verifier relies on the authenticated state for earlier tallies and execution. This run leaves membership changes, general fork choice and a continuing service untested.

## Contracts and receipts

The destination was Sepolia, chain ID 11155111. The last transaction called `record` with the update and proofs together. All four transactions had zero value. Fees below come from the included transactions and successful receipts.

| Contract | Address | Runtime Keccak-256 |
| --- | --- | --- |
| [LinkProofs](https://sepolia.etherscan.io/address/0x904e956d5d29037a6e51e88f1fd0a9d756e26c49) | `0x904e956d5d29037a6e51e88f1fd0a9d756e26c49` | `0x4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf` |
| [SepoliaNativeReplay](https://sepolia.etherscan.io/address/0xece6be5f0968ef4f3d585875b60f3118612406b9) | `0xece6be5f0968ef4f3d585875b60f3118612406b9` | `0x92842d166409a9a6c2ca0a89490328c00327488490abe0d4b12fb80d7996db0c` |
| [NativeStatus](https://sepolia.etherscan.io/address/0xd8655465081a8644aeee43ab32f896334be688b5) | `0xd8655465081a8644aeee43ab32f896334be688b5` | `0x694c796b860543d5e4c3b2214797286b9130a2a3dbb9ab7b20100d22a387ece1` |

| Receipt | Block | Index | Input bytes | Gas used | Fee in wei |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Deploy helper](https://sepolia.etherscan.io/tx/0x7756c838c84f6a48f29eab08101ba23fae812d3a04fcfabbf692e4e4fd626ecf) | 12,397,742 | 86 | 9,372 | 14,660,783 | 294,637,755,951 |
| [Deploy verifier](https://sepolia.etherscan.io/tx/0x0d16da8df28991cc02e08f737eb6de6658bf4bd2102490c56d272eac7c82a6f1) | 12,397,749 | 58 | 45,638 | 63,177,556 | 1,270,816,538,940 |
| [Deploy observer](https://sepolia.etherscan.io/tx/0xe481210e4bd4d02485d5e35fa2487fdd232a6464e08234588d861803e2f6b4ef) | 12,397,750 | 81 | 15,291 | 22,530,755 | 453,318,790,600 |
| [Advance and record](https://sepolia.etherscan.io/tx/0x3f2ad4195f8659e25cdeb4c081bc0f4d6cfe2015d8d76741d0ebd86e43700120) | 12,397,751 | 79 | 46,628 | 16,206,250 | 326,150,781,250 |
| **Total** | | | **116,929** | **116,575,344** | **2,344,923,866,741** |

The four calls cost **0.000002344923866741 Sepolia ETH**. The 44 earlier transactions cost 222,357,204,035,188 wei. Together the 48 transactions used 224,702,127,901,929 of the approved 250,000,000,000,000 wei, leaving 25,297,872,098,071 wei under the cap. The low testnet fees provide no estimate of mainnet cost. Deployment accounts for three of the four receipts.

## Timing and finality

The native clock and the observer's clock serve different purposes. The selected native block carries timestamp `1793011200000` milliseconds, 26 October 2026 at 10:40 UTC. The final signed block in the proof follows 24 native slots later, or two hours on the fixture schedule. Sepolia recorded this historical result on 23 December. The contract has no age limit. A time-sensitive application would need its own rule.

The local export took 6.556 seconds and preparing the proof took 0.359 seconds, about 6.915 seconds together. The saved package was 41,664 bytes. A verifier update alone encodes to 39,268 bytes. The 46,628 bytes in the record transaction include the application proofs too. During a separate local rehearsal, the reader observed NIC 27 and 36 on a local EVM 32.050 and 29.016 seconds after their respective native observations. Those timings exclude Sepolia.

All times below are UTC on 23 December 2026.

| Time | Event |
| --- | --- |
| 17:58:40.265 | Local submission of the record transaction. |
| 17:58:48.000 | Timestamp of Sepolia execution block 12,397,751. |
| 17:58:48.617 | RPC receipt observed locally, 8.352 seconds after submission. |
| 18:14:56 | Two RPC services returned the recorded result. Both still reported finalized block 12,397,740, before the transaction. |
| 18:15:52.738 | The reader's previous finalized beacon slot, 11,859,584, still fell short. |
| 18:16:17.651 | The reader first saw a beacon update covering the four transactions. |
| 18:16:17.702 | The reader verified the sync committee BLS signature. |
| 18:16:17.743 | The execution hash matched [block 12,397,772](https://sepolia.etherscan.io/block/12397772), 1,049.743 seconds after the record block timestamp. |
| 18:16:20 | Both RPC services reported that same finalized execution block and identical readings. |
| 18:16:39.476 | The reader finished checking the parent links. |
| 18:16:41.141 | The Validator completed all six independent receipt and state proof checks. |

The finalized execution block itself has timestamp 18:03:00. Observation times measure when this reader learned and checked the result. They cannot establish when any other reader first observed finality.

## Trust anchors and evidence

The 6529chain bootstrap binds the synthetic network start, the prior checkpoint and the helper's runtime code hash. The genesis digest alone cannot select that checkpoint. The input file hash checks that two readers have the same bytes.

| Native input | Expected value |
| --- | --- |
| Network | `0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26` |
| Genesis digest | `0xa8b6f38912fc57c649e5a37d36a99c33c0628a67ec7b6342ec19ffde315fb0e4` |
| Starting block root | `0x197906b575cb4df72db2ad0a2f9140b34f4c95206459a4f49a1757bf69561b2c` |
| Verifier bootstrap | `0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1` |
| Accepted block root | `0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0` |
| State commitment | `0xa0556f4e12bd0636695dbcbb815841638d827fe2c3267e1e2100c9b71bb6d0d8` |
| [Update package](../../fixtures/r19/state/prooflive-link.abi) SHA-256 | `aca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c` |
| [Application proofs](../../fixtures/r19/state/prooflive.abi) SHA-256 | `8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb` |

The separate Ethereum reader started from an independently pinned beacon root and checked the Gloas sync committee transition from period 1,446 to 1,447. The aggregate in slot 11,859,681 included 461 participants who signed the attestation at slot 11,859,680. The update finalized beacon slot 11,859,616. The reader followed 31 execution headers back through the helper deployment.

A [second snapshot](sepolia-second.md) extends the original trust anchor through period 1,448. All ten stored words matched across two snapshots eight hours apart. The synthetic rating still dates from October.

| Ethereum input or result | Expected hash |
| --- | --- |
| Trusted beacon slot 11,845,632 | `0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0` |
| Finalized beacon slot 11,859,616 | `0xa2b5a328c317fe9ffcc7feb305610aac8f88aef285f082961b8d3ace80d5c91b` |
| Execution block 12,397,772 | `0xd957334ebfca8cb732e7b5b147cbd4db1b4071efbf69430aa1876bd67f425593` |
| Execution state root | `0xb66146a993087f87e8486c2de6e9e05104d54d820ad8bdd4e150baedf067c252` |

For each transaction, the reader matched the signed transaction and successful receipt at the same trie index. The preceding receipt supplied the cumulative gas needed to calculate individual fees. The reader checked all four record events, the verifier's runtime hash and storage slots 22 through 30, and the observer's runtime hash and slot zero. The helper's deployment input contains its runtime. The capture has no separate account proof for that helper.

Two RPC services returned the same values at blocks 12,397,751 and 12,397,772. Simulations of a duplicate record returned `AlreadyStored()`. Repeating the update returned `BadSequence()`. The independent proof checks rely on Ethereum consensus and valid execution. RPC agreement alone cannot supply those guarantees.

## Repeat the checks offline

Run these commands at the repository root with the Python proof dependencies, Foundry 1.7.1 and Solidity 0.8.37 already installed. Neither check needs a wallet or a network connection.

```sh
python -B -m ethproof.sepolia_status
forge test --offline -j 2 --match-path 'test/r19/sepolia/RecordedStatus.t.sol' --fuzz-seed 0x6529 --out work/recordproof-out --cache-path work/recordproof-cache -vv
```

The [historical verifier](../../ethproof/sepolia_status.py) checks the saved beacon update, headers and trie paths. It also checks the exact synthetic evidence, native signatures, votes, state values, fees and receipt events. Expect 461 sync committee participants, four receipts and the digest above. One local call to `verified()` took about 0.105 seconds after Python imports. This measures replay of saved evidence.

The [Foundry test](../../test/r19/sepolia/RecordedStatus.t.sol) starts in a fresh local EVM. It uses the public sender and nonces 110 through 113, rebuilds the four inputs from compiled artifacts and fixtures, and checks their lengths and Keccak hashes. It reproduces the three addresses and runtimes, ten storage words, the returned digest and the observation event. It neither submits transactions nor establishes Ethereum inclusion or finality on its own.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
