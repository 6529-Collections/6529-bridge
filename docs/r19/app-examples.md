# Three Solidity apps that use 6529chain state

A wallet can prove enough TDH to mint an NFT. A second app can check category REP at the same block. Both can use a state update paid for by someone else. A third app opens an exhibition after a NETWORK decision.

These [examples](../../test/r19/state/Examples.sol) run offline on chain 31337. They use synthetic identities, NFTs and balances. The [tests](../../test/r19/state/Examples.t.sol) show which cases replay signed votes and which start from a fixed state.

## Run the examples

Use Foundry 1.7.1 and Solidity 0.8.37 from the repository root.

```sh
forge test --offline -j 2 --match-path 'test/r19/state/Examples.t.sol' --fuzz-seed 0x6529 --out work/apps-out --cache-path work/apps-cache -vv
```

The tests report gas around each external call and the encoded call size including its selector. Setup, earlier relay work and transaction charges fall outside those measurements. A call can reuse storage and memory already touched in the test. Use these measurements to compare steps. They do not quote the price of a transaction on Ethereum.

The [TypeScript client](../../sdk/examples/client.ts) prepares calls for all three apps. Choose the intended destination independently for each one.

| Client helper | Destination | What to supply |
| --- | --- | --- |
| `prepareMint` | `WalletTdhMint` | Verified proof bundle, caller's wallet, daily opening and optional update bytes |
| `prepareEntry` | `CategoryRepGate` | Bundle, caller's wallet, category name such as `art` and optional update bytes |
| `prepareExhibit` | `NetworkExhibit` | Bundle and proposal ID |

`testSdkExampleCalldata`, `testSdkLiveCalldata` and the [client tests](../../sdk/test/sdk.test.mjs) check matching lengths and Keccak digests. These include the complete update with a mint and the update with Art admission. An encoded call can still fail eligibility.

## Choose the source before fetching proofs

1. Pin the address and implementation of [the state verifier](../../test/r19/state/IStateBridge.sol). Obtain its expected bootstrap independently of anyone supplying proofs. The [native example](../../test/r19/native/NativeRelay.sol) binds the network, genesis files, anchor, activation, release and rule schedule. An address that merely returns the expected digest proves nothing.
2. Select a [reader](../../test/r19/state/StateFacts.sol) for the same verifier and bootstrap. Pin the application's category, rule or action and its eligibility criteria when creating the app.
3. Read `bridge.latest()`. Request [proofs at that exact block](state-facts.md) for keys derived from the caller and the app's policy. Anyone can supply the bytes. The reader checks them against the block and its state commitment. A valid proof of absence and a failed proof have different meanings.
4. Pass that block root to the app. If the bridge has advanced meanwhile, fetch the proofs again. When supplying an update and proofs together, name the expected **new** root and use proofs from that root.

The three readers compare Ethereum's `block.timestamp * 1000` with the native block's own `nativeTimeMs`. The block can be older than its finality event and its Ethereum receipt. The examples reject future timestamps. An age equal to the app's limit passes. A proof discloses its contents to anyone who reads the call.

## Mint once per qualifying wallet

`WalletTdhMint` uses the caller's `walletTDH` at the applied daily cycle. The [proof bundle](../../src/r19/WalletTdhReader.sol) contains the metadata and day records, the wallet's daily entry, its index and sibling hashes. The app checks the TDH rule ID and limits how far the applied cycle can lag the native block's UTC day. The daily consolidation total describes the group and contributes no extra credit to the wallet.

| Input to `mint(evidence, blockRoot, proof)` | Work in that call |
| --- | --- |
| Empty evidence | Check the wallet at the already accepted block and mint. |
| Update with no new frames | Publish the result of a signed history someone already processed, then check and mint. |
| Update with signed frames | Process the missing history, publish the new state, check and mint together. |

In `NativeAppTest`, [the reference bridge](../../test/r19/state/ReferenceBridge.sol) has accepted height 16 after processing height 32. Eight more signed blocks let it accept height 24. The wallet has 25,663 TDH on day 20,746. A minimum of 25,663 succeeds. A minimum of 25,664 or a different caller reverts the entire combined call, including the advance. Earlier transactions remain in place. A successful advance is immediately available to other apps.

In this fixture the 16 intervening five-minute slots take 80 minutes. The first mint allows exactly that much age. A second app allows one more second and accepts the same state after the first app stops accepting it. These limits illustrate the boundary. A live app also needs time for relay and destination inclusion.

The test also follows a roster change at midnight. Both blocks below are 80 minutes old at the time of the call. The app must check the applied TDH day separately.

| Native block | UTC day | Applied day | Wallet TDH | Same-day mint |
| --- | --- | --- | --- | --- |
| Height 287, slot 288 | 20,747 | 20,746 | 25,663 | Wait. A different app allowing one day of lag accepts this proof. |
| Height 311, slot 312 | 20,747 | 20,747 | 26,444 | Mint with the new proof. The earlier proof belongs to a different block. |

The test NFT can move after minting. Transfer leaves the original wallet's mint consumed. The gate does not check the recipient's TDH.

## Admit one active identity with enough category REP

`CategoryRepGate.enter(blockRoot, identityProofs, categoryProof)` first checks the caller's wallet binding and active principal. It then checks the signed score in that principal's rating total for REP matter 1 and the specific category. The app requires a present record, even with a zero minimum. It rejects the all-categories key. A second wallet bound to the same principal cannot enter again.

An applicant can pay to deliver fresh evidence and enter in a single call to `advanceAndEnter(evidence, blockRoot, identityProofs, categoryProof)`. The [client](../../sdk/src/facts.ts) encodes this as `apps.advanceAndEnter(bundle, wallet, category, evidence)`. If the rating falls short, the transaction rolls back the entire update.

The [identity vectors](../../fixtures/r19/identity/vectors.json) supply a score of 125 in the test category. This unit test assumes a fixed root to isolate the gate's 15-minute age limit and one-entry rule.

## Share a new state between apps

Two separate synthetic Rule 7 histories use the same test principal and different wallets. In each trial a single update lets the wallet mint at 24,540 TDH. The other app then verifies the wallet binding and active principal, and the reader finds NIC of 36 at that same root.

| History | Pinned start → accepted block | Signed blocks checked at the end | Art gate |
| --- | --- | --- | --- |
| [prooflive](../../fixtures/r19/state/prooflive.pin.json) | 1,743 → 1,855, a jump of 14 epochs | 1,871–1,879 | Art REP is 17. A minimum of 17 admits the wallet once. |
| [proofnic](../../fixtures/r19/state/proofnic.pin.json) | 1,847 → 1,895, a jump of six epochs | 1,911–1,919 | Art REP is absent. Even a minimum of zero declines. |

In a separate run, the prooflive applicant submits the [update](../../fixtures/r19/state/prooflive-link.abi) with the Art claim. A minimum of 18 leaves the verifier at height 1,743. A minimum of 17 lets the same evidence advance it to 1,855 and admit the applicant. The all-categories score also happens to be 17. Its proof, a [personal rating](../../fixtures/r19/state/prooflive-art-rating.bin) and the other history's proof all fail to establish the Art total.

Both trials use the [light client](../../test/r19/compact/CompactLink.sol). Each [bootstrap](../../test/r19/state/StateFactLink.sol) binds the network start, the trusted prior checkpoint and the proof helper's code hash. The genesis digest alone fails. The verifier checks ancestry, state openings and a short run of signed blocks with native votes. In prooflive, block 1,871 records finality for 1,855. The last signed block at 1,879 lets the verifier check justification of 1,871. Each trial sets the app's age limit to exactly those 24 slots, or two hours. That leaves no allowance for relay or Ethereum inclusion.

The trials assume authentic old roster keys, native finality and an honest voter that checked execution in each counted endorsement. The light client covers a restricted pattern of epoch transitions. It checks the carried voting weight for consistency and relies on the authenticated state for earlier tallies. It omits the full intervening execution history.

## Open an exhibition after a governance decision

`NetworkExhibit.open(blockRoot, proposalProof)` accepts a specific proposal ID and typed action hash. Anyone can provide the proof. The app reads the key `0x010b || proposalId` with `StateFacts.value` and checks the Rule 19 proposal format, NETWORK account, call approval and executed status. Its only effect is to record once which block opened the exhibition.

In the [signed NETWORK history](../../checked_schedule/network.md), the chain dispatches a call to the outbox at slot 442. The exhibit cannot open at slot 449. At slot 450, the replay finalizes height 18 and the proof becomes usable. The exhibit has no age cap. It still needs a proof at the latest accepted root while that root contains the proposal. The test advances the local clock by a year while keeping the same root.

The app acts on dispatch. It never calls the target or establishes that Ethereum executed the call. A separate unit test uses synthetic records to check rejection of a different rule, account or execution status.

## What the calls cost in the tests

These are Forge gas measurements for the external calls only. The Art entry after a mint reuses a reader and verifier already accessed in the same test. The [transaction measurements](state-costs.md) separate other costs, including the cost of reading a single fact.

| History and operation | Call gas | Input bytes |
| --- | ---: | ---: |
| prooflive, update and enter the Art gate | 7,680,360 | 42,340 |
| prooflive, update and mint | 7,706,558 | 41,604 |
| prooflive, enter the Art gate after the mint | 85,005 | 3,076 |
| proofnic, update and mint | 7,713,085 | 42,052 |
| Eight new signed blocks, publish height 24 and mint | 5,116,832 | 21,444 |
| Publish height 24 after another sender processed the blocks, then mint | 152,157 | 3,012 |
| Open the exhibition after the NETWORK replay | 71,728 | 1,380 |

## What the replays cover

The eight-slot native replay follows one pinned branch with [native BLS signatures](state-migration.md). It processes intervening blocks and votes. The Validator handles execution and key possession. The NETWORK replay uses a separate [Rule 19 starting point](../../test/r19/CheckedScheduleFixture.sol), two-slot epochs and a synthetic Ethereum head. Its local adapter exposes one matching finalized state. These histories cannot authorize each other. The examples add no bridge signatures, establish no Ethereum finality and provide no live custody or post-quantum guarantee.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
