# One admission per principal

Two wallets can qualify for the same action. Only the first wallet to claim it gets an entry in the [campaign](../../../src/r19/Eligibility.sol). The entry has no monetary value. A different campaign has its own records.

## Replay the example

The [local client](../../../test/r19/EligibilityClient.sol) compares a snapshot at height 4 with a current campaign. It uses the [identity fixtures](../identity/vectors.json) from validator `bd0c6069`. Foundry supplies the roots, clock and synthetic callers on chain 31337. The reader checks StateProof v1 against those roots. **This run assumes checkpoint acceptance.** It cannot establish finality.

From the repository root, use Foundry 1.7.1 and Solidity 0.8.37.

```sh
forge script --offline -j 2 test/r19/EligibilityClient.sol:EligibilityClient --sig "run(string,string,string,int128)" rebound B nic 100
forge test --offline -j 2 --match-contract EligibilityTest -vv
```

The last four arguments select the latest fixture, wallet (`A` through `D`), rating (`nic`, `rep` or `category`) and inclusive signed minimum. Each run starts two fresh campaigns. It prints the historical and current outcomes with block height, root, Unix seconds and rule version. Bound wallets also show principal status and binding cycle. Each success simulates a claim in memory. The test suite also tries two wallets in one campaign.

For wallet B and a minimum NIC of 100, the historical result stays at principal A with 100. The current result changes as the fixture advances.

| Latest fixture | Height | Current result for wallet B |
| --- | ---: | --- |
| `initial` | 4 | NIC 100, eligible on principal A. Wallet A can claim first and block B. |
| `changed` | 6 | NIC −1, below the minimum. |
| `removed` | 8 | Unbound. |
| `rebound` | 10 | NIC 0 on principal B, below the minimum. |

Try a minimum of 0 at `rebound`. The recorded NIC of 0 qualifies. The absent REP record fails. Wallet C shares principal B and therefore shares its one claim. The limit follows the principal across blocks. A wallet that changes principal can claim for the new principal if it qualifies and nobody has used that entry.

## Evidence and timing

The campaign fixes one action, reader, rating scope, threshold and time policy at construction. A snapshot requires its exact block root. A current claim requires the reader's latest accepted root with source age from 0 through 60 seconds in this example. The clock starts at the block's native time rounded down to seconds. A delayed relay cannot reset it. Ratings, binding and principal status can change after that block. New facts affect current eligibility only after checkpoint acceptance. A historical campaign intentionally allows a wallet that later lost its binding to use the earlier snapshot.

The [tests](../../../test/r19/Eligibility.t.sol) have two observers reproduce the same decisions with `preview`. Only `claim` consumes an entry. It checks the binding of `msg.sender` and requires status 1 (active) and a present rating. The reader rejects missing proofs and mixed roots. A proof from the head must wait until its root becomes the latest accepted checkpoint.

For principal A, aggregate REP is 200 across two categories from one rater. The example category (`0xcc` repeated 32 times) has REP 125. A category proof cannot satisfy the aggregate campaign or vice versa.

## Read wallet TDH separately

Run `forge test --offline -j 2 --match-contract WalletTdhReaderTest -vv` for the [wallet reader](../../../src/r19/WalletTdhReader.sol). It opens Meta and TdhDay at one supplied block root and checks the daily export hash in StateCommitment. The requested cycle and TDH rule must match. The wallet opening uses a zero-based list index and sibling hashes. A missing opening gives no answer. The current query also checks the latest accepted root and the block's age.

The [standing fixtures](../../../docs/r19/standing.md) use different roots from the rating examples. Wallets A and B have 60 and 40 TDH on both days. Their shared cluster has 91 on day 1 and 125 on day 2. Count the cluster once. The validator derives separate principal totals of 60 and 52 after the split and rollover. The wallet opening alone cannot establish either principal total or stored Level. The campaign accepts only ratings. Its binding cycle says when the wallet joined a principal.

## What becomes public

A submitted claim reveals the caller, campaign, principal, height, time and block root. The proof bytes expose the wallet binding, cluster identifier, principal record and rating scope, total and count. Observers can link wallets that prove the same principal. Even a failed transaction can expose its input. This threshold check offers no confidentiality. The example has no call to an asset register, decision account or vault.
