# How we test the bridge

The [protocol](../../README.md) lets applications share one checkpoint. To test it, we compare what the source chain finalized, what the Ethereum verifier accepted and what each application did with that checkpoint. We check worker payments against the delivery record and asset balances against the original deposits.

The Keccak verifier, decision account and asset model use separate histories and trust assumptions. A successful run covers the path described in that run. We still need to exercise all three under a single production configuration.

## What each test must establish

| Question | Check |
| --- | --- |
| Who authorized the update? | Derive the validator set and weights from the previously trusted state. Check the signed duties against the native vote tally. |
| What did Ethereum accept? | Compare the published block and state roots with the finalized source record. A failed update must preserve the last accepted roots. |
| What can an application read? | Check the same key at different checkpoints. Distinguish a proof of absence from an invalid proof. |
| Who can execute a decision? | Check the issuer, account, exact call, nonce and deadline. Allow a retry after failure and reject a second execution after success. |
| Who earned the fees? | Race relayers and compare the delivery record with the balances of both workers, the reserve and every depositor. |
| Where are the assets? | Reconcile locked originals, outstanding representations and claims in transit for each route and token ID. |

Use the [test guide](../testing.md) for commands, invariant campaigns and coverage. The [results index](../results/README.md) links the measurements to their inputs.

## How Ethereum verifies a checkpoint

The [Keccak experiment](../architecture.md) follows 4,096 synthetic validators. Each epoch has eight slots. Every slot in this history has a block, so slot numbers and block heights coincide.

![Publication of 296 saves evidence through 320. The next proof reuses the state at 320 and adds eight blocks through 328 to publish 304.](../checkpoint-304.svg)

### The first checkpoint is trusted

The bridge starts from an agreed, finalized 6529chain block. The Ethereum verifier takes its root as a [trust anchor](../architecture.md#the-trusted-first-checkpoint). Anyone adopting the verifier needs to check that root against the intended chain. A false starting root can commit to a false validator set. A verifier starting there can accept a fabricated history.

**Why block 264?** In this trial, the network fixes the next day's validators at 22:00 UTC. At five minutes per slot, that is slot 264. The old validators finalize the block at 280, before the new keys take effect at midnight, slot 288.

[RosterLite](../../research/indexed/RosterLite.sol) hardcodes the root of 264. The trial assumes its finality and correct key enrollment. Under that root the contract verifies the roster and weights (`0x0c17`) and the signing grants and randomness commitments (`0x0c28`) for slots 288 through 351. In this run, Ethereum verifies **296** as the first checkpoint after the anchor.

Each validator uses separate [leanXMSS keys](../../fixtures/r19/lean-xmss/README.md) for votes, proposals and randomness reveals. Each key has a sequence of one-time signing positions. The verifier requires the signature's leaf index to equal `dutySlot - firstSlot`. A vote due at 319 and included at 320 uses leaf 31. The distinction matters when a late vote crosses a [change of keys or voting weight](../r19/shs-registration.md).

### Why publishing 304 requires evidence through 328

To accept 296, the verifier checked blocks through 320 and saved the voting state, history commitments, randomness and last batch of signed duties. **Block 320 records 304 as final.** Ethereum still needs evidence that the validators supported that exact block at 320.

The [continuation verifier](../../research/paid_relay/carry21.py) uses the saved state and eight more blocks. It checks 4,608 signed votes. **Only 3,584 count toward the transition at 328.**

| Votes first included in | Which votes count toward the transition at 328 |
| --- | --- |
| 320 | 512 votes belong to slot 319, in the preceding epoch. |
| 321 through 327 | Seven groups of 512 validators support the target at 320 in time for the next epoch transition. |
| 328 | The last 512 votes for 320 arrive after the transition at the start of 328. |

The [native finality rule](../../test/r19/native/NativeFfg.sol) counts each validator's first participation once per epoch. In this trial all seats are active and past their first day. The 3,584 timely votes must carry strictly more than two thirds of the **entire roster's weight**. Once the verifier confirms that quorum, Ethereum publishes the block and state roots for **304**.

### How the signatures and the tally agree

The [Solidity reader](../../research/indexed/Trial.sol) reconstructs the ordered duties from the headers, committee assignments and participation masks. The prover checks the signatures against the authorized role keys. The two computations must agree on the same ordered commitment covering all 4,608 votes, nine proposals and nine randomness reveals.

The [verifier](../../research/indexed/Burst.sol) derives its public input from this commitment and checks the Keccak and LogUp GKR proofs, execution constraints and WHIR proof against fixed program commitments. It checks the relevant consensus transitions on Ethereum. Correct execution of the underlying transactions depends on enough honest native voters having executed the target state.

## Proving time and verification cost

On the 300-second test clock, two hours pass between blocks 304 and 328. A cold proof took another 79 minutes and 30 seconds on eight logical CPUs. In a four-hour window, the auction schedule determines whether a prover starting at selection can deliver.

In the [timing model](../results/continuation.md#when-can-the-auction-start), the original auction opened 40 minutes after the evidence arrived. The prover missed the deadline. Opening a ten-minute auction as soon as the evidence arrived gave bidders time to respond and left 30 minutes from the first possible commitment slot to the delivery cutoff.

The [Ethereum measurements](../results/continuation.md) use local Anvil under Prague rules and 16 pages of fixed program data.

| Operation | Gas |
| --- | ---: |
| Install the verifier and program data across several transactions | 92,559,649 |
| Accept 296 and save the state at 320 | 7,015,680 |
| Publish 304 and record delivery in one transaction | 4,956,290 to 4,996,060 |

The range covers three proofs of the same update. Each transaction hit the gas floor for its 123,884 to 124,876 bytes of calldata. At that floor, reducing verification work alone saves no gas. Application reads, execution and native settlement incur separate costs.

## Application reads and execution

The [state reads](../../research/indexed/READ-PATHS.md) compare records at two published roots. The [Sepolia identity pilot](../r19/sepolia.md) covers REP and TDH. The [standing reference](../r19/standing.md) describes how to calculate Level.

### What the local contracts execute

* The [decision account](../protocol.md) uses its own signed history and a test issuer. The [inbox](../../src/NativeInbox.sol) checks the instruction and decision ID at the same outbox position and verifies the issuer's active grant. The [account](../../src/EthereumAccount.sol) enforces the target, code hash, ETH value, calldata, gas limit and expected return hash. Success consumes the next nonce. Failure rolls back the call and leaves it open for retry. After the deadline anyone can prove expiry and retire the nonce.
* In the [governance test](../../checked_schedule/network.md), six voters approved `increment()`. The local chain finalized the instruction. After seven days of notice the Ethereum counter advanced once and the register emitted `Consumed`. The test returned the event to 6529chain, which cleared the pending entry and rejected a repeat. The test assumes Ethereum finality and ends before the block that clears the entry finalizes.

### Asset transfers

Moving value between chains adds a conservation rule. For each route and token ID, locked originals must cover all outstanding representations and claims in transit.

In the [separate asset model](../../ASSETS.md), the Ethereum vault locks ETH. 6529chain verifies the deposit and credits a representation that stays pending until acknowledgement. Burning the representation authorizes release of the original ETH. The model also covers tokens native to either chain. A refund for an expired withdrawal requires proof of the expiry event. Recovery of a deposit that never receives native credit remains open.

## Reward contracts and settlement

### Checkpoint reward implementations

**What the public Validator client includes.** Validator calculates [daily issuance](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-econ/src/daily.rs) and processes [balance transfers](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-exec/src/money.rs). Its [Ethereum proof verification](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-exec/src/eth/proof.rs) code checks evidence about Ethereum accounts, storage and receipts.

The separate Rust prototype adds the auction and payments under `crates/chain-exec/src/checkpoint_pay.rs` in Validator. It requires the `test-clock` feature. See the [native balance checks](../../research/paid_relay/PAYOUTS.md) and [settlement walkthrough](../../research/paid_relay/SETTLED.md) for the scope of the comparison.

The Python models in this repository cover [issuance](../../research/paid_relay/emissions.py) and [deposits and refunds](../../research/paid_relay/native_market.py). The [auction model](../../research/paid_relay/bonded.py) selects the winning bid and accounts for the bond.

### Funding and bidding

The [trial funding rule](../../research/paid_relay/NETWORK.md) reserves up to 0.10% of each day's supply-capped issuance before dividing the remainder between proposers and voters. This reduces potential validator earnings. Six four-hour publication windows on a later day share the settled reserve. Users who want an earlier checkpoint can pool deposits specifying a minimum height and a deadline.

In the [bonded auction](../../research/paid_relay/BONDED.md), anyone can bid. Each bid quotes a proving fee and a delivery fee. The lowest eligible total wins. The leading bidder posts a bond. The winner commits to the hash of the exact output. Any relayer can deliver it and pay the gas in ETH.

### How Ethereum records the payee

[Publication.sol](../../research/paid_relay/Publication.sol) exposes `confirm`, which calls the verifier to confirm a prepared proof. After confirmation it emits `Delivered` and writes a commitment to storage. [NativeGate.sol](../../research/paid_relay/NativeGate.sol) performs both steps inside the verifier through `confirmPaid`.

The [single-transaction version](../../research/paid_relay/carry21.py) hashes the full calldata. Here `H` denotes Keccak-256. Tuples use Solidity's `abi.encode`.

```text
id            = H(domain, previousAcceptedId, claim)
output        = H(raw transaction calldata)
delivered[id] = H(output, msg.sender, block.timestamp)
```

The domain binds the verifier to its chain, contract and configuration. Two relayers can submit identical bytes. The first successful transaction advances the checkpoint and records the sender. A duplicate reverts. Both senders pay gas if Ethereum includes both transactions.

To settle, 6529chain checks the contract address and code hash against a finalized Ethereum header. Under that same header it verifies either the transaction receipt or the contract's storage. To establish a miss, a submitter can prove the job's delivery slot was empty at or after the cutoff.

| Outcome | Settlement under the bonded rule |
| --- | --- |
| The output arrives after commitment and before the cutoff | Pay the winner and the successful relayer. Release the bond and return the unused budget. |
| The winner misses the commitment deadline | Return the budget and forfeit the bond. |
| A proof establishes late delivery or an empty slot at or after the cutoff | Return the budget. Use part of the forfeited bond to reward those who supplied the evidence. |
| The winner committed but delivery remains unknown | Keep the funds locked until evidence arrives. |

In the [payment rehearsal](../../research/paid_relay/SETTLED.md), users deposited 300, 200 and 500 test units. The prover earned 200 and the relayer earned 180. The users split that cost in proportion to their deposits and recovered 186, 124 and 310. The rehearsal used a prepared proof and simulated Ethereum finality.

## Reproduce

Follow the [local setup](../../research/indexed/README.md#run-locally) for Python 3.12, Foundry 1.7.1 and Solidity 0.8.30 and 0.8.37. From a fresh Python environment in the repository root, replay the saved proofs.

```sh
python -B -m pip install --require-hashes -r requirements-ci.lock
python -B -m research.paid_relay.atomic21
```

[Compare the receipts](../results/continuation.md#reproduce-the-checks) or [verify an application read](../../research/indexed/READ-PATHS.md). The [input guide](../audit/inputs.md) describes what you need to generate fresh proofs.

[Documentation](../README.md)
