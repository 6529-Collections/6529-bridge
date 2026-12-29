# 6529 Bridge

The 6529 Bridge is a permissionless, bidirectional bridge between 6529chain and Ethereum. Ethereum contracts can verify any record in the finalized state of 6529chain and execute arbitrary EVM calls authorized on 6529chain. 6529chain can verify Ethereum state and transaction outcomes.

The bridge is a core component of the 6529 protocol. The Memes, 6529 Stream and NextGen run on Ethereum, where the network holds assets and earns mint revenue and royalties. When the network votes on 6529chain to open a mint, change a contract parameter or spend treasury funds, the bridge lets Ethereum contracts verify and execute that decision.

The same architecture makes **programmable social consensus** available to any Ethereum application. On 6529chain, an organization defines its electorate, voting weights, delegation rules and quorum. Its assets stay on Ethereum, where its contracts verify and execute the resulting decisions.

The protocol has two primary components.

- **Verification.** An Ethereum contract verifies proofs of 6529chain consensus and publishes checkpoints. Applications use those checkpoints to authenticate records, execute authorized calls and settle asset transfers.
- **Rewards.** A market on 6529chain pays provers and relayers in $6529 to produce and publish checkpoints. Protocol issuance funds regular updates. Users can pay for earlier updates.

Anyone can generate or relay a proof. The bridge relies on the consensus of both chains and a trusted initial checkpoint in each direction. It requires no additional signing committee.

> **Protocol under review.** This repository contains research implementations. The 6529chain Validator client implements part of the protocol. The bridge has no production deployment or independent audit. Do not send assets.

## Contents

1. [System architecture](#system-architecture)
2. [Protocol capabilities](#protocol-capabilities)
3. [Trust assumptions](#trust-assumptions)
4. [Checkpoint verification](#checkpoint-verification)
5. [State proofs and execution](#state-proofs-and-execution)
6. [Checkpoint rewards](#checkpoint-rewards)
7. [Cryptographic design](#cryptographic-design)
8. [Economic security](#economic-security)
9. [Cost and latency](#cost-and-latency)
10. [Implementation status](#implementation-status)
11. [Open protocol questions](#open-protocol-questions)
12. [Integration and review](#integration-and-review)
13. [License and attribution](#license-and-attribution)

## System architecture

![The 6529 Bridge exchanges proofs between 6529chain and Ethereum. Ethereum verifies checkpoints and records delivery. 6529chain verifies Ethereum records and pays the workers.](docs/protocol-flow.svg)

A **checkpoint** identifies a finalized 6529chain block. Its root commits to the state after that block executed. Ethereum verifies consensus once per checkpoint. Each application then supplies a proof for the particular records it needs under that root.

A prover collects the signed history and generates a proof that the authorized validators signed the required messages. A relayer submits the proof and consensus evidence to Ethereum. When the verifier accepts a checkpoint, the delivery contract records the output hash, the relayer's address and the time of publication.

6529chain can use that record to pay the workers once Ethereum finalizes it. An application can use the published checkpoint independently. If a treasury executes a payment, the receipt for that transaction provides separate evidence of the payment.

## Protocol capabilities

| Capability | Application |
| --- | --- |
| Arbitrary state and history | Verify the value or absence of a key at a chosen checkpoint. Establish block ancestry, transaction inclusion and execution results. |
| Identity and eligibility | Check wallet bindings, group membership, reputation (REP), TDH and Level at the same block. |
| Programmable social consensus | Define how an organization selects decision makers, weighs votes and approves instructions. |
| Arbitrary EVM execution | Authorize calls within an Ethereum account's permissions, including payments, contract configuration and upgrades. |
| Asset transfers | Move ETH, fungible tokens and NFTs in either direction, including ERC-20, ERC-721 and ERC-1155 assets. |
| Ethereum state and execution proofs | Verify ownership, deposits, contract events and storage values on 6529chain against finalized Ethereum headers. |

A public goods fund can use REP earned in open-source development to select grant reviewers. Each reviewer gets one vote. Once two thirds of the panel approve the recipients and amounts on 6529chain, anyone can present proof of the decision to the fund's Ethereum treasury. The treasury verifies the authorization and pays the recipients. The fund can change how it selects next year's panel without changing its Ethereum contracts or moving its assets.

**Ethereum mainnet is the initial target.** The network can adapt the verifier and execution contracts to other EVM chains. A non-EVM chain such as Solana requires its own verification and execution programs. For each additional chain, 6529chain also needs a way to authenticate that chain's finalized results.

## Trust assumptions

**Initial checkpoint.** The Ethereum verifier starts with a trusted 6529chain block root. That root authenticates the first validator records the verifier uses. Anyone adopting a deployment must check the network, finalized starting root, rule version, contract code and parameters. An incorrect starting root can give the wrong validator set authority over every subsequent update.

**Native consensus.** The bridge relies on enough honest 6529chain voting weight to execute the source transactions correctly. Ethereum checks evidence of finality and the authority of the voters. The outgoing validator set must authenticate its successors before their first use.

**Ethereum consensus.** Ethereum executes the verifier and receiving contracts. The [Ethereum light client](ethproof/README.md) starts with a trusted recent beacon checkpoint and relies on Ethereum's sync committee and finality rules to authenticate results returning to 6529chain.

**Proofs and availability.** Applications rely on the proof system and verifier implementation for correctness. They can accept evidence from any prover, relayer or archive operator. Those parties can delay or withhold data. Progress depends on access to signed history, available proving capacity and transaction inclusion. Each application decides how old a checkpoint it can accept.

## Checkpoint verification

1. The prover obtains the signed blocks, votes and validator records needed to extend the last accepted checkpoint.
2. The prover generates a proof that the authorized keys signed the required messages. A relayer submits the proof and consensus evidence to Ethereum.
3. The verifier reconstructs the duties, checks which votes arrived in time and counts their voting weight. The proof must cover the exact ordered duties the verifier reconstructed, including votes that arrived too late to count.
4. The verifier checks the native finality record and the votes supporting the block that contains it. It publishes the finalized checkpoint and retains the evidence needed for the next update.

A change of validator set requires a finalized commitment to the new keys and weights under the previous authority. If the verifier lacks that evidence, it stops at the last checkpoint it can establish. The [verifier architecture](docs/architecture.md) describes the supported transitions and the state retained between updates.

## State proofs and execution

**State reads.** An [application](docs/integrators/README.md) selects a published checkpoint, derives the key it needs and checks the record against the block root. If eligibility depends on several records, the application checks them at the same checkpoint. A proof of transaction inclusion identifies what a sender submitted. A result proof establishes what the chain executed.

**Authorized calls.** The [receiving account](docs/protocol.md) checks the issuer, destination, target code, ETH value, calldata, nonce and deadline. A successful call consumes the nonce. If the call reverts, anyone can retry the same instruction through its deadline. After the deadline, proof of expiry consumes the nonce.

**Asset custody.** The [asset protocol](ASSETS.md) locks originals on their chain of origin and issues matching representations on the other chain. Burning the representations authorizes release of the originals. Each route accounts for assets in custody, outstanding representations and claims still in transit.

## Checkpoint rewards

**6529chain pays two fees in $6529.** The prover earns a fee for producing the accepted proof. The first relayer to deliver that proof successfully earns the delivery fee and pays Ethereum gas in ETH. One participant can do both jobs.

### Funding

The proposed schedule funds **one checkpoint every four hours**. Every $6529 issued for a checkpoint reduces the issuance available to validators. The [rolling proposal](research/paid_relay/ROLLING.md) reserves a share of the issuance allowance with each block. At each auction the protocol uses available funds first and issues only the shortfall when it selects a winner. An auction without a winner issues nothing.

The [original model](research/paid_relay/NETWORK.md) allocates up to **0.10%** of daily issuance to a reserve capped at **60,000 $6529**. It divides settled funds into six budgets at midnight UTC. Waiting until midnight leaves too little time to prove the midnight checkpoint in the measured trial. Block reservations let bidding start 40 minutes earlier. Both the issuance share and the reserve cap remain open for review.

Users who need an **earlier checkpoint** can submit a minimum block height, a deadline and a deposit on 6529chain. Compatible requests pool their deposits and fund the entire job. A scheduled checkpoint that satisfies a request before its deposit enters an auction releases the full deposit. Every application can use the resulting checkpoint regardless of who paid for it.

### Auction and settlement

Anyone can bid before generating a proof. Each bid quotes both fees. The lowest eligible total within budget wins. The leading bidder locks a bond in $6529 and recovers it if another bid takes the lead. The winner commits the hash of the report and proof on 6529chain. Anyone can then relay those exact bytes without acquiring the prover's right to payment.

For example, a prover quotes 600 for proving and 200 for delivery. The winning price is 800. The table gives amounts in $6529.

| Funding source | Charge on successful delivery | Balance |
| --- | --- | --- |
| Scheduled window with a budget of 1,000 | The reserve pays 800. | 200 stays in the reserve. |
| Two users depositing 250 and 750 | They pay 200 and 600 in proportion to their deposits. | They receive refunds of 50 and 150. |

Ethereum records the accepted output hash, sender and timestamp. Once Ethereum finalizes the record, anyone can prove it to Validator. Validator checks the contract and the record against the winning commitment and deadline. It credits the auction winner and the successful Ethereum sender once, then releases the winner's bond.

### Missed delivery

If the winner never commits an output, 6529chain can establish the missed deadline directly. After commitment, Validator needs finalized Ethereum evidence of late delivery or an empty delivery slot at or after the cutoff. Until the outcome is known, the funds and bond stay locked. A delivery made on time remains eligible even if the evidence arrives later.

A proved miss returns the job budget to the reserve or depositors and forfeits the winner's bond. When Ethereum evidence is required, the [bond rules](research/paid_relay/BONDED.md) reward the first account that paid for each required proof. The same proof earns that reward at most once.

## Cryptographic design

The proposed 6529chain signing scheme assigns separate **leanXMSS** keys to votes, proposals and randomness contributions. Each duty slot selects a one-time signing position. Validators must preserve their signing history across restarts and failover.

The prover uses **GKR** and **LogUp** to prove the computation that checks the signatures. The Ethereum verifier checks the program constraints and a **WHIR** polynomial commitment proof. Keccak-256 binds the records, duties and proof transcript. The design uses transparent proof parameters and retains the trusted initial checkpoint described above.

The Ethereum return path uses BLS signatures, SHA-256 beacon proofs and Keccak-256 execution trie proofs. Ethereum's reliance on BLS limits the post-quantum objective to the hash-based components. The [cryptographic architecture](docs/cryptography.md) gives the verification rules and the rationale for each choice.

## Economic security

The value exposed to a consensus failure includes **every asset and permission that a verified decision can control**. A bridge contract can hold zero ETH while entire treasuries depend on its correctness.

Suppose a museum caps acquisitions at 10 ETH per month. If the same voting authority can upgrade the contract that enforces the limit, it can also remove the cap. The museum must then count its entire treasury as exposed. Applications can limit that exposure by granting narrower permissions and assigning upgrade authority separately.

Publication has its own economic risks. Provers price computation, memory and the risk of losing their bond. Relayers compare the fee in $6529 with their ETH costs at the prevailing exchange rate. In a race, two relayers can pay gas while only one earns the fee. If no eligible bid fits the budget, the window can pass without an update.

## Cost and latency

Checkpoint publication has three costs. Deployment installs verifier code and fixed program data. Each update pays for proof generation and an Ethereum transaction. Applications then pay for their own record proofs and contract calls.

On Anvil under Prague rules, [publishing the next checkpoint and recording delivery](docs/results/continuation.md) cost **4.96–5.00 million gas** with 4,096 synthetic validators. This measurement covers one call to a verifier that already held the preceding checkpoint. The [local demo](docs/testing.md#check-an-actual-paid-update) uses two transactions to prepare and confirm the update. Installation cost 92.56 million gas across several transactions. Each update reached Ethereum's calldata floor. At that point, reducing the bytes sent to Ethereum lowers the bill. The number of blocks between two publications alone cannot predict the cost.

Proof generation took **77–80 minutes** on eight logical CPUs. The source chain also needed time to accumulate finality evidence. A four-hour schedule must allow for both intervals, bidding and Ethereum inclusion. The measurements cover a bounded synthetic history. The [results](docs/results/README.md) report installation, proving, publication and application costs separately.

## Implementation status

| Component | Available implementation | Scope |
| --- | --- | --- |
| Checkpoint verifier | [Solidity verifier and replay](research/indexed/README.md) | Checks a bounded history with synthetic validators and recorded proofs. Fresh proving requires [additional inputs](docs/audit/disclosure.md). |
| Delivery contracts | [Publication.sol](research/paid_relay/Publication.sol) calls a verifier. [NativeGate.sol](research/paid_relay/NativeGate.sol) performs both operations in one contract. | Both record successful delivery on Ethereum. Validator uses that evidence to pay workers on 6529chain. |
| Native rewards | [Funding](research/paid_relay/emissions.py), [requests](research/paid_relay/native_market.py) and [auction](research/paid_relay/bonded.py) models in this repository. | A separate Rust [Validator prototype](docs/testing/approach.md#checkpoint-reward-implementations) tests native settlement and spending under `test-clock`. |
| Decisions and assets | [Decision account](docs/protocol.md) and [asset vaults](ASSETS.md) | The account uses a separate signature scheme and finality rule. The vaults run against a local asset ledger. |

The public Validator client already checks Ethereum evidence and processes balance transfers. A live bridge still requires native rules for the checkpoint reserve, requests, bids, bonds and payouts. The network has yet to activate these rules. There are no live checkpoint rewards.

## Open protocol questions

- **Initial authority.** How can independent operators reproduce the first trusted checkpoint and verify its validator records before adopting a deployment?
- **Continuity.** How can a new operator recover after an extended outage and authenticate every intervening change in voting authority?
- **Proof generation.** Can independent implementations produce compatible proofs within the same memory, latency and calldata budgets?
- **Incentives.** Can the proposed reserve sustain competing provers and relayers across changes in proving costs, ETH prices and demand?
- **Integration.** Can the verifier, decision accounts, asset routes and Validator agree on finality and settlement under a common production configuration?

**If you have frontier-model inference available, point it at this repository.** We want independent implementations, reproducible measurements and tests that settle specific protocol questions. The [inference contribution guide](docs/inference.md) describes how to divide thousands of runs across these questions, reproduce the strongest results and submit the evidence for review.

## Integration and review

| Task | Resources |
| --- | --- |
| Run a checkpoint locally | [Quickstart](docs/quickstart.md), [testing approach](docs/testing/approach.md) and [test guide](docs/testing.md) |
| Build an application | [Integrator guide](docs/integrators/README.md) and [SDK](sdk/README.md) |
| Review consensus and contracts | [Architecture](docs/architecture.md), [community review](docs/audit/community-review.md) and [protocol rules](docs/spec/README.md) |
| Review the economics | [Funding and price model](research/paid_relay/NETWORK.md), [delivery and payout rules](research/paid_relay/PAYOUTS.md), [settlement walkthrough](research/paid_relay/SETTLED.md) and [review checklist](REVIEWING.md#review-checkpoint-rewards) |
| Contribute research | [Inference guide](docs/inference.md), [documentation index](docs/README.md) and [contributing guidelines](CONTRIBUTING.md) |
| Report a security concern | [Confidential reporting instructions](SECURITY.md#report-a-vulnerability) |

## License and attribution

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) and [third-party credits](third_party/README.md) for separate terms, including the MIT identifiers on Solidity files.
