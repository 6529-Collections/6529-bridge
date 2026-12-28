# Design comparison across six bridges

Bridge designs differ in what the destination records, which evidence another relayer can reuse and what applications can still verify after a newer update. The [archive trial](../research/indexed/archive.py) illustrates the effect of retaining earlier roots.

Consider two applications following a native block at height 288. One needs a record from exactly 296. The other needs a sufficiently recent fact and can accept 304. In the recorded local comparison, visiting 296 then 304 cost 11,811,275 gas after 288. Jumping directly to 304 cost 5,488,694 gas. The jump saved **6,322,581 gas, or 53.53%**, and left 296 unavailable through this gate. Without the first application's requirement, the jump would have been the better choice. With that requirement, taking the jump loses a promised result. A request for a *minimum* height cannot express that distinction.

These numbers come from the [indexed replay](../research/indexed/README.md#read-the-result). They cover successful calls on a local Prague chain. They exclude installation, proof generation, rejected transactions, application reads and operator payments. This is one supported path in a fixed history. It gives a concrete reason to ask callers what they require before optimizing relay cost.

- [Scope and evidence](#scope-and-evidence)
- [Which design decisions transfer](#which-design-decisions-transfer)
- [Observe a delivery before retrying](#observe-a-delivery-before-retrying)
- [Plan around applications and deadlines](#plan-around-applications-and-deadlines)
- [What to build later](#what-to-build-later)

## Scope and evidence

This study reads 6529 at `2fe706a88d51aef26e5cf8a77c2a9ae6d7d3c4c1`. Public implementation links use the exact revisions listed in the [test comparison](testing/bridge-benchmark.md). The links to project documentation describe intended behavior. Each code link identifies the implementation used for the comparison. Repository snapshots can differ from deployed versions. This is design research from source and existing reports. No fresh measurements, external executions or deployment claims follow from it.

The [current Keccak experiment](architecture.md) assumes an independently authenticated, already finalized block at 264 and valid role enrollment. The bounded trial checks the next roster and grants, duty evidence and realized native finality under an honest executing voter assumption. In the 304 example, the target at 320 carries finality for 304 and the verification window ends at 328. A vote first included at 328 arrives too late for that transition. Only 304 is published. The slot clock, contiguous blocks and supported short grants constrain this demonstration.

Keep the native Validator electorate as the only source of 6529 state authority. Anyone can carry evidence. A provider, payer or relay cannot replace a missing finalized handover. A usable general state proof starts with a published block root, a locally chosen key, the exact path and a decoder for the authenticated rule. A successful read supplies no general permission to execute. The earlier [decision account](protocol.md), [asset model](../native/README.md) and Keccak gate have different assumptions. The [V39 action](../sdk/src/set-record-v39.ts#L155-L204) has its own proof and deployment assumptions. Keep their evidence separate.

## Which design decisions transfer

### Optimism separates proof submission from the outcome of a call

The [OP withdrawal flow](https://docs.optimism.io/op-stack/bridging/withdrawal-flow) has distinct initiation, proof and finalization steps. The pinned Portal [stores the proof by withdrawal hash and submitter](https://github.com/ethereum-optimism/optimism/blob/107f14f685e73365880828d383bc8918b7d004ce/packages/contracts-bedrock/src/L1/OptimismPortal2.sol#L597-L610). [Finalization can select another submitter's proof](https://github.com/ethereum-optimism/optimism/blob/107f14f685e73365880828d383bc8918b7d004ce/packages/contracts-bedrock/src/L1/OptimismPortal2.sol#L699-L735), after [checking proof maturity and the dispute game](https://github.com/ethereum-optimism/optimism/blob/107f14f685e73365880828d383bc8918b7d004ce/packages/contracts-bedrock/src/L1/OptimismPortal2.sol#L829-L866). The Portal [reports the call's success flag](https://github.com/ethereum-optimism/optimism/blob/107f14f685e73365880828d383bc8918b7d004ce/packages/contracts-bedrock/src/L1/OptimismPortal2.sol#L793-L817). At a different layer, the [cross-domain messenger](https://github.com/ethereum-optimism/optimism/blob/107f14f685e73365880828d383bc8918b7d004ce/packages/contracts-bedrock/src/universal/CrossDomainMessenger.sol#L235-L302) permits a failed message to be retried and checks whether the versioned message has already succeeded. A past failure flag can coexist with later success.

For 6529, give each attempted transaction its own record and query the current claim independently. Preserve who prepared a claim so another sender can locate the corresponding packet. A failed confirmation can leave an earlier preparation intact. A confirmed root can outlive an application's use window. Label each state explicitly. Importing the OP dispute period would change the source assumptions and add delay without authenticating any additional native vote.

### Hyperlane checks for prior delivery on both sides of submission

The [Mailbox](https://docs.hyperlane.xyz/docs/protocol/core/mailbox) [checks version, destination and delivery identity](https://github.com/hyperlane-xyz/hyperlane-monorepo/blob/017221139bf38094b34dcf59fc2056ce302bf0d9/solidity/contracts/Mailbox.sol#L202-L246), records the processor and block, calls the recipient's verifier and invokes the receiver in the same transaction. A revert unwinds the delivery. The more useful operational pattern is in the [relayer](https://docs.hyperlane.xyz/docs/protocol/agents/relayer). Its worker checks delivery [during preparation](https://github.com/hyperlane-xyz/hyperlane-monorepo/blob/017221139bf38094b34dcf59fc2056ce302bf0d9/rust/main/agents/relayer/src/msg/pending_message.rs#L536-L570) and [during confirmation](https://github.com/hyperlane-xyz/hyperlane-monorepo/blob/017221139bf38094b34dcf59fc2056ce302bf0d9/rust/main/agents/relayer/src/msg/pending_message.rs#L924-L961). It also [restores retry information after restart](https://github.com/hyperlane-xyz/hyperlane-monorepo/blob/017221139bf38094b34dcf59fc2056ce302bf0d9/rust/main/agents/relayer/src/msg/pending_message.rs#L1097-L1174). Its [gas payment hook](https://github.com/hyperlane-xyz/hyperlane-monorepo/blob/017221139bf38094b34dcf59fc2056ce302bf0d9/solidity/contracts/hooks/igp/InterchainGasPaymaster.sol#L249-L271) associates payment with a message and destination independently of the delivery check.

Use the same independent reads when replacing a sender or a proof service. Before expensive proving, look for a qualifying publication. Before spending, re-read the predecessor and auction terms. After a lost receipt, check the outcome even if the next relay attempt is disabled. Give transient provider failures a separate retry count and deadline. No retry can extend a source grant or application window. Allow different application policies for freshness and record types while keeping native finality fixed.

### Arbitrum makes the recovery object visible

[Retryable tickets](https://docs.arbitrum.io/how-arbitrum-works/deep-dives/l1-to-l2-messaging) give parent-to-child delivery an identity, an automatic attempt and a manual redemption path with its own gas. In the pinned gateway, [deposit preparation](https://github.com/OffchainLabs/token-bridge-contracts/blob/267acf8b81ff4b4d2f637a5a30950f17781da2be/contracts/tokenbridge/ethereum/gateway/L1ArbitrumGateway.sol#L259-L309) passes separate fee parameters, constructs the destination calldata and emits a sequence number. The [messenger](https://github.com/OffchainLabs/token-bridge-contracts/blob/267acf8b81ff4b4d2f637a5a30950f17781da2be/contracts/tokenbridge/ethereum/L1ArbitrumMessenger.sol#L153-L189) supplies separate arguments for excess-fee and call-value refunds. The ticket lifecycle comes from the rollup. The gateway delegates it to the inbox.

Expose a printable recovery reference for a prepared checkpoint. Use it to locate the exact claim, evidence bytes and deployment, with a fresh estimate for the remaining call. Recompute the second sender's offer and required commitment. A local reference cannot guarantee that anyone stores the proof, reserve a reward or extend an expiry. The only refund in the paid checkpoint demo concerns a sponsor's offer. There is no retryable escrow for application value.

### Wormhole distinguishes finding evidence from consuming it

[Wormhole's VAA guide](https://wormhole.com/docs/protocol/infrastructure/vaas/) describes lookup by emitter chain, address and sequence and the dependence on final ordering. Its [wrapped transfer guide](https://wormhole.com/docs/products/token-transfers/wrapped-token-transfers/concepts/transfer-flow/) supports automatic delivery and manual retrieval. The EVM [redemption implementation](https://github.com/wormhole-foundation/wormhole/blob/6c77a63b2cbc16b645f5a4398df3299392755b1f/ethereum/contracts/bridge/Bridge.sol#L679-L711) verifies the message and emitter, checks completion by the verified message hash and enforces the target chain. A transfer carrying payload type 3 restricts redemption to its designated recipient.

Adopt portable evidence retrieval with an independently checked digest. Keep lookup identity, verified content and application consumption distinct. A read of a rating can be repeated. A one-way authorized record appearing at two published blocks still identifies a single application event. Index both paths by their roots and check consumption against the same event ID. Never use a transaction hash or proof filename as that ID. The native grant and role checks remain necessary. Guardian signatures and payload-specific sender restrictions would change the stated authority and relay model.

### IBC gives receipt, acknowledgement and timeout distinct evidence

The [IBC v2 packet handler](https://ibcprotocol.dev/docs/ibc/spec/IBC_V2/core/ics-004-packet-semantics/PACKET_HANDLER) separates receiving a packet from acknowledging the application's result. In ibc-go, [receipt](https://github.com/cosmos/ibc-go/blob/f4282c1723b055e05521482ddbed7173727e92eb/modules/core/04-channel/v2/keeper/packet.go#L112-L173) checks timeout and membership, handles a duplicate and writes a receipt. [Acknowledgement](https://github.com/cosmos/ibc-go/blob/f4282c1723b055e05521482ddbed7173727e92eb/modules/core/04-channel/v2/keeper/packet.go#L255-L308) proves the remote acknowledgement against the matching sent packet. [Timeout](https://github.com/cosmos/ibc-go/blob/f4282c1723b055e05521482ddbed7173727e92eb/modules/core/04-channel/v2/keeper/packet.go#L321-L395) checks the counterparty timestamp at the proof height, verifies an outstanding matching commitment, proves receipt absence and clears the commitment. The Tendermint client [verifies paths against the consensus state at the requested height](https://github.com/cosmos/ibc-go/blob/f4282c1723b055e05521482ddbed7173727e92eb/modules/light-clients/07-tendermint/client_state.go#L206-L287).

Borrow the root-specific query model now. Cache a checked path including a proved absence by network, verifier profile, root, schema and exact key. Re-evaluate its use policy every time. A missing proof page, stale root or RPC outage supplies no negative answer. The SDK's [current Validator arguments](../sdk/src/proof.ts#L218-L251) request the node's current finalized record. Serving an earlier exact root can require an archive. Capture the needed paths before the node moves on.

For any future round trip, require an independently authenticated destination outcome under the actual route rules. Local elapsed time and a missing transaction response cannot justify reversal. This study proposes no return protocol.

### CCIP makes manual execution diagnosable

The [CCIP 2.0 EVM manual execution guide](https://docs.chain.link/ccip/concepts/manual-execution) distinguishes a message that never ran from one whose execution failed. The pinned [OffRamp](https://github.com/smartcontractkit/chainlink-ccip/blob/1373a14aec06369a7b93024cf5bffa54dbe49df1/chains/evm/contracts/offRamp/OffRamp.sol#L188-L261) checks the route, message ID, prior execution state and gas override. Its protected call can persist an initial failure as an execution state. A repeated failure without progress reverts. The [verification step](https://github.com/smartcontractkit/chainlink-ccip/blob/1373a14aec06369a7b93024cf5bffa54dbe49df1/chains/evm/contracts/offRamp/OffRamp.sol#L333-L351) resolves and checks the required cross-chain verifiers.

Expose a reason and next action for each observation. “No proof available”, “waiting for destination time”, “this attempt reverted”, “another sender won” and “published but too old” demand different actions. Mirror the actual local semantics. A reverted confirmation rolls back the verifier update. Do not report a persistent on-chain failure state for that revert. Keep any gas adjustment in operator transaction policy and enforce existing caps. No external verifier quorum or configurable substitute can establish a native checkpoint.

## Observe a delivery before retrying

The [operator guide](operations/README.md) describes how to resume delivery. The [integrator guide](integrators/README.md#index-a-delivery) identifies which events to record.

Keep a separate record for each question.

| View | Required evidence | Operator or user decision |
| --- | --- | --- |
| Claim | Chain ID, gate, code and module pins, domain, predecessor accepted ID, canonical claim, pending ID, proof digest and packet availability | Decide whether the same packet can be resumed or needs rebuilding |
| Publication | Exact gate event and corresponding root, height and native time. Check [`published(root)` and the current head](../research/indexed/Burst.sol#L562-L582) separately | Distinguish historical availability from current-head eligibility |
| Destination | Block hash, number, timestamp, transaction hash, log position and the host's finality observation | Display provisional delivery separately from an independently confirmed result |
| Application | Exact key, supported decoder, verified membership or absence, time of use, age bounds and any action-specific consumed ID | Answer the question, request a newer proof, or report that evidence is unavailable |
| Payment | Winning bid, delivery event, timestamp and settlement on 6529chain | Determine which workers received payment |

Read state at one canonical destination block hash per observation. Retain each event's original block and transaction coordinates. Discard observations that leave the canonical chain and re-evaluate at a fresh pinned block. A later `latest()` can differ from the event's root even at the end of the same block. Never infer from that difference alone that a publication failed. The gate's `latest()` also reverts before its first publication. Distinguish a verified empty gate from a failed dependency check.

### Handoff after sender A disappears

1. Save the original canonical input and proof bytes, or a content-addressed reference with independent copies. Save the target, domain, prior accepted ID, claim ID and attempt coordinates. Keep keys and RPC credentials outside the handoff. The gate's `Prepared` log contains identifiers and sender, so the log alone cannot reconstruct proof bytes.
2. Sender B reads the actual published root and current predecessor first. If the target is already published, stop submitting and evaluate the application. If another predecessor has won, replan from that accepted state. An old `pending[id]` can remain set even when the ID cannot confirm against the new predecessor.
3. For an unchanged predecessor verify the claim ID with the exact profile encoding. Preparation binds domain, accepted ID and the canonical claim. Confirmation [expands the 584-byte report to 56 words](../research/indexed/Burst.sol#L410-L444) before computing the ID. Hashing only the transmitted compressed report would be wrong. Check proof availability, the earliest gate time and the entire call by simulation. If the preparation stands, skip paying for it again.
4. B checks the output commitment and deadline against the auction on 6529chain.
5. If a receipt is missing, B checks the Ethereum delivery record before submitting the proof again.
6. Re-evaluate usability at the required destination finality and actual time of use. A complete publication can still have no usable application result.

For example, checkpoint 304 can remain available in the archive after an application’s freshness limit expires.

## Plan around applications and deadlines

The [offline planner](../research/indexed/README.md#can-i-skip-a-checkpoint) implements the exact and minimum height cases for the fixed trial. It checks one age limit at a common read time. The remaining policies below are proposals for applications and operators.

**Ask for a result before asking for a checkpoint.** Give each request one of three policies. An exact historical read identifies a required root. A minimum-height or minimum-time read supplies a minimum height or time and maximum age. A latest-only read must still match the current head when used. All three name the network, accepted profile, keys, schema and destination finality requirement. A one-shot action also carries its immutable event identity, destination, scope and exclusive deadline in its own supported profile.

For each request, first look for a usable published root. Then consider only supported advances from the *actual* accepted predecessor. Group requests whose permitted roots and time windows intersect. Preserve every required intermediate publication, and refuse paths with unsupported handovers or missing prior authority. If two policies cannot share a root, split the work. An off-chain exact-root request is advisory to operators. A permissionless third party can still advance past it. Report that loss explicitly if it occurs.

The [SDK proof reader](../sdk/src/proof.ts#L199-L299) already fetches four keys per Validator page, checks up to 64 distinct keys and requires the same record bytes across pages. Use its verified bundles as the cache input. For a wallet-based rating, first resolve the wallet and active principal at one root. Derive aggregate REP, category REP and NIC keys using the supported schema. Deduplicate overlapping facts across callers. Serve historical pages only for the requested record. If the source changes between pages, restart at one eligible root or use a verified archive. Restrict retention to the agreed queries and minimize any logs of user interests. Report missing historical coverage.

### Budget the time of use

The existing [application window](../sdk/src/application-window.ts#L30-L66) and [freshness checks](../sdk/src/freshness.ts#L50-L98) supply the arithmetic. Add a forecast for remaining proving, transport, both submissions if required, destination finality and application delay. Count only work still outstanding. The earliest projected use is the later of gate readiness and evidence readiness, plus remaining sequential delays. An action can have a later opening time. Use inclusive block and export age limits and an exclusive action deadline. Recheck day boundaries where relevant. Treat estimates as advisory and repeat the check on authenticated evidence.

Two existing histories illustrate different limits.

- The indexed trial requires 24 slots of 300 seconds between native source time and earliest confirmation. A policy requiring that block within 30 minutes has no feasible route in this profile even with free proving. The two-hour floor is specific to this test.
- In a separate [Sepolia recovery experiment](r19/recovery.md#validator-processes-relay-recovery-and-nic-expiry), using its own test clock and fixed publisher, the score of 27 arrived aged 184 seconds against a 180-second limit. The score of 36 arrived aged 164 seconds. It had 16 seconds of remaining eligibility at that observation. Any requirement to wait longer before using it would exhaust the window. Neither receipt establishes a still-usable score at destination finality.

### Price successful use

Measure setup, proof generation, publication, failed transactions and application reads separately.

In the [settlement trial](../research/paid_relay/SETTLED.md), the prover earned 200 and the relayer earned 180 in test $6529. The relayer paid Ethereum gas in ETH.

A cheaper update can cost more overall once we include setup. On the same two-height local route, the cached profile spent 25,971,182 more installation gas and saved 23,802 gas on its last update. At that *hypothetical constant* saving, installation alone would require 1,092 such savings to recover. The short fixture cannot perform that many comparable updates. This arithmetic explains why a lower final-call gas figure alone cannot justify switching profiles.

## What to build later

| Proposal | Evidence needed first | Tradeoff |
| --- | --- | --- |
| Multiple verified archive providers and portable recovery packets | Show independent retrieval of identical bytes through an outage, including absent keys and a changed current source root | Availability improves while retention costs and query privacy obligations grow |
| A shared proof format for multiple keys | Measure duplicate path bytes, decoder work and total fees against ordinary exact-key openings on the same published root | More compact transfers add encoding and verification complexity. Reuse off-chain bundles first |
| Competing provers | Measure abandoned work, missed deadlines and duplicate preparation | Earlier bidding can reduce wasted computation but exposes the winner to changes in gas prices |
| Longer continuity and roster rotation | Demonstrate native finalized authorization of each successor, retention through gaps and explicit unsupported cases with fresh clocks | Availability can stop at the last verified state. A timer or service response cannot supply authority |

Measure the first two deliverables with a small set of operational outcomes. Count redundant preparations avoided after failover, claims superseded by a competing root, exact roots missed, archive coverage by requested key, finality-to-use slack, applications served per publication and unresolved spend after restart. Report costs for failed and successful attempts separately. For zero usable answers, report total cost and zero results. Leave cost per answer undefined.

In the local rehearsal a second operator reconstructs preparation from public evidence, checks the destination again and verifies the application's answer after an archive outage. Both processes and both archive copies still share one host. Repeat the handoff with independent providers, including the cost of recovering proof bytes and the time left to use them.

[Documentation](README.md)
