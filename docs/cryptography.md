# Cryptographic Architecture of the 6529 Bridge

The 6529 Bridge lets Ethereum contracts verify finalized 6529chain state using the votes of 6529chain validators. Proof generation and submission are permissionless. The protocol requires no additional signing committee.

The proposed protocol uses stateful hash-based signatures for validators and a transparent proof system to verify thousands of signatures in a single Ethereum transaction. The prover checks the signatures. The Ethereum contract determines whose signatures are required, how much weight each vote carries and which block has reached finality. Both computations commit to the same ordered set of duties.

**Implementation status.** The Keccak verifier implements these checks for a bounded synthetic history. The public Validator client implements only part of the proposed protocol. The bridge has no production deployment or independent audit.

## Contents

1. [Introduction](#introduction)
2. [Design objectives](#design-objectives)
3. [System model](#system-model)
4. [Cryptographic primitives](#cryptographic-primitives)
5. [Validator signatures](#validator-signatures)
6. [Consensus verification](#consensus-verification)
7. [Proof system](#proof-system)
8. [Ethereum verification](#ethereum-verification)
9. [State and decision proofs](#state-and-decision-proofs)
10. [Ethereum consensus verification on 6529chain](#ethereum-consensus-verification-on-6529chain)
11. [Cryptographic design rationale](#cryptographic-design-rationale)
12. [Performance and resource requirements](#performance-and-resource-requirements)
13. [Security considerations](#security-considerations)
14. [Open research questions](#open-research-questions)
15. [References](#references)

## Introduction

A checkpoint identifies a finalized block by height and root. The block root commits to the state after execution, including the records that applications can read and the decisions they can act on.

Ethereum verifies consensus once per checkpoint. Any number of applications can then read records at that block by supplying a proof against the published root. The cost of verifying consensus stays the same whether one application uses the checkpoint or a thousand do.

```text
6529chain                         Ethereum
                                  Trusted initial checkpoint
                                             │
Signed blocks and votes ─────────► Consensus verifier ◄── Signature proof
                                             │
                                  Published checkpoint
                                             │
State record and Merkle proof ───► State verifier
                                             │
                                  Application contract
```

The reverse direction has a different source of authority. To establish what happened on Ethereum, 6529chain needs a finalized Ethereum header and evidence under that header. One use is to identify the relayer who delivered a checkpoint and pay the participants on 6529chain.

## Design objectives

| Objective | Requirement |
| --- | --- |
| Preserve native consensus | Derive voting power, eligibility and finality from the rules and state of 6529chain. |
| Permit open participation | Accept valid evidence from any sender. A prover or relayer can be replaced without changing the authority that certifies blocks. |
| Limit Ethereum costs | Share checkpoint verification across applications and keep individual validator signatures out of transaction calldata. |
| Support independent proving | Give independent operators access to the signed history, program, parameters and inputs required to produce the same public statement. |
| Use transparent proofs | Derive verification parameters without a ceremony that creates secret setup material. |
| Pursue post-quantum security | Use hash-based signatures and proof commitments on the 6529chain side, including the last verification step on Ethereum. |
| Support cryptographic upgrades | Bind each update to a recognized rule version and signature scheme. Authenticate any change under the preceding authority before accepting its first use. |

The current implementation fixes the proving program and supported transitions. Independent proof generation and the procedure for upgrading a live verifier remain [open work](#open-research-questions).

## System model

### Participants

**Validators** execute 6529chain blocks, propose successors, contribute randomness and vote on checkpoints. The protocol assigns each duty to a particular key and slot.

**Provers** obtain the signed history and produce a proof that the signatures satisfy the verification program. **Relayers** submit the proof and consensus evidence to Ethereum. One operator can perform both roles. A relayer needs no validator key.

**Applications** select a published checkpoint, specify which records to authenticate and decide what the result authorizes. An application that needs current state also sets a maximum checkpoint age.

### Initial trust

The bridge starts with a **trusted initial checkpoint**. Adopting a verifier means accepting a source network, a finalized block root, the rules in force at that block and the deployed verifier code and parameters. The first root determines which validator records the verifier recognizes. Every subsequent update must extend the accepted history.

For the [Keccak implementation](architecture.md), the outgoing validators committed the next roster and signing grants at block 264. The source history records finality for 264 at block 280. The new keys became eligible at slot 288. The verifier assumes finality of the initial root and correct enrollment of the keys. It checks the roster and grant records against that root. These heights belong to the test schedule.

### Safety and liveness

Safety requires that every accepted checkpoint belong to the finalized source history selected at initialization. The verifier assumes that enough native voting weight follows the consensus and execution rules. It checks the consensus evidence for a bounded interval and relies on those voters to have executed the underlying transactions correctly.

Provers, relayers and archive operators can supply arbitrary data, delay it or withhold it. The verifier checks their inputs against commitments it already recognizes. If nobody supplies sufficient evidence, publication stops. Previously published roots remain available and applications apply their own freshness rules.

## Cryptographic primitives

| Primitive | Function in the protocol |
| --- | --- |
| Keccak-256 | Hashes 6529chain records, duty commitments and proof transcripts. Ethereum also uses it for execution trie commitments. |
| SHAKE256 | Derives key material for the leanXMSS signature scheme. Its output length depends on the operation. |
| SHA-256 | Hashes Ethereum beacon consensus data under Simple Serialize (SSZ) rules. |
| Merkle commitments | Bind a root to a collection of records. A path authenticates a selected record using the hashes of its sibling subtrees. |
| Prime-field arithmetic | Represents execution constraints, polynomial evaluations and verifier challenges in a common field. |
| BLS over BLS12-381 | Authenticates Ethereum light client updates signed by Ethereum's sync committee. |

### Domain separation and encoding

A digest identifies a sequence of bytes. The protocol defines the meaning of those bytes through a domain tag, field order, widths and encoding. For example, the [state verifier](../src/r19/StateProof.sol) uses different tags for a key path, a leaf and an internal node. At an internal node the order of the two children matters.

The signature scheme and the Ethereum verifier use Keccak-256. Implementations must select the Ethereum variant explicitly. Standard SHA3-256 uses different padding. Likewise, packed byte concatenation and Ethereum ABI encoding give different results for many of the same input types. Each commitment specifies its own encoding.

These primitives authenticate published data. The bridge provides no encryption or confidentiality guarantee for the records that applications disclose.

## Validator signatures

### Keys and duties

The [leanXMSS implementation](r19/shs-transition.md) assigns a tree of one-time signing positions to each public key. The signer derives the key material and commits to the tree when it creates the public key. A signature authenticates the message at one position and includes the path that connects that position to the public key.

Each validator has separate grants for voting, proposing a block and contributing randomness. A grant identifies the key, role, first eligible slot and number of slots. The roster determines the validator's voting weight. The verifier checks the signature with the key assigned to that role.

| Field | Encoding in the prototype |
| --- | --- |
| Public key | 40 bytes |
| Signed message | 8 ASCII bytes `6529SHS1` followed by a 32-byte duty digest |
| Signature | 2,264 bytes, including a four-byte big-endian position at the start |
| Role | 1 for vote, 2 for proposal, 3 for randomness |

### Signing positions

In a synchronized hash-based signature scheme, the verifier derives the expected position from the slot assigned to the duty. It checks the grant range before comparing the position with the signature.

```text
firstSlot ≤ dutySlot < firstSlot + slotCount
position = dutySlot − firstSlot
```

In the measured history, each grant covers 64 slots starting at 288. A vote due at 319 uses position 31 even if a producer includes it in block 320. A proposal for 320 uses position 32 under the proposal key. Skipping a duty leaves its position unused. All later positions stay fixed.

### Signing state and rotation

A signer must prevent a second message from using the same key and position. The operator needs a durable record of consumed positions and exclusive control over signing across replicas. After a crash, the replacement signer must treat every position whose status is uncertain as consumed. A backup of the secret key alone cannot establish that history.

The next set of grants must take effect before the current positions run out. The verifier accepts a replacement key only after the prior authority has authenticated its grant. If that evidence is unavailable, the bridge cannot cross the change of authority.

## Consensus verification

### Authority and block continuity

[The roster reader](../research/indexed/RosterLite.sol) authenticates two records under the same prior state. Record `0x0c17` commits to the ordered roster and its weights. Record `0x0c28` commits to the signing grants and the initial commitments for randomness reveals. The order gives each participant an index shared by the voting calculation and the signature proof.

[The consensus reader](../research/indexed/Trial.sol) checks ancestry, reconstructs the [block bodies](../research/indexed/Body.sol) and derives the expected committee and proposer assignments. For each randomness contribution, it verifies the revealed value against the prior commitment. The revealed value enters the mix that determines later assignments. The signature authenticates the reveal.

A slot is an opportunity to produce a block. Height counts actual blocks. When a slot is empty, the last block can precede an epoch boundary even though the clock has crossed it. A verifier needs the actual checkpoint root and the intervening transitions. The measured history has one block per slot, so its heights and slots coincide.

### Vote accounting

The reader records each validator's first inclusion for a vote epoch, including a first vote that contributes zero weight. A vote contributes weight only if the validator is eligible, the target matches the checkpoint and the source matches the justified checkpoint for that vote epoch. The reader keeps separate tallies for the current and preceding epochs.

Let `W` denote total roster weight, `X` active weight, `F` first-day weight and `v` the weight counted for the target. With the corresponding roster present, the [native justification rule](../test/r19/native/NativeFfg.sol) is

```text
3v > max(2X, W − F)
```

For a fully active roster with no first-day weight, this reduces to `3v > 2W`. Equality fails. The number of signatures alone cannot establish a quorum.

### Justification and finality

At each epoch boundary the reader first processes the completed epoch. It shifts the four-bit history of justifications and sets the appropriate bits for the preceding and current tallies. The finality rules compare that history with the old justified checkpoints. Only then does the reader count votes carried by the new block.

For a completed epoch `e ≥ 2`, let `P` and `C` be the previous and current justified checkpoints before the transition. Bit 0 of the updated history represents justification of epoch `e`, bit 1 represents `e − 1` and so on. [`NativeFfg.step`](../test/r19/native/NativeFfg.sol) applies the following rules in order. Every bit in the specified mask must be set.

| Checkpoint epoch | Required bits | Finalize |
| --- | --- | --- |
| P.epoch = e − 3 | `1110` | P |
| P.epoch = e − 2 | `0110` | P |
| C.epoch = e − 2 | `0111` | C |
| C.epoch = e − 1 | `0011` | C |

The last matching rule determines the finalized epoch and root. If none matches, the previous finalized checkpoint stands. The Keccak reader supports a subset of the histories that this native rule can process.

### Checkpoint evidence

Three blocks play distinct roles in the update to 304.

| Symbol | Block | Evidence |
| --- | ---: | --- |
| E | 304 | The checkpoint Ethereum publishes. |
| T | 320 | The executed block whose state records E as finalized. |
| H | 328 | The boundary at which the verifier checks the accumulated support for T. |

In this history an epoch lasts eight slots. The proof covers 4,608 votes. The 512 votes first included at 320 belong to the preceding epoch. The 3,584 votes first included in blocks 321 through 327 contribute to support for T at the start of 328. The remaining 512 enter the tally inside 328, after the boundary calculation. The signature proof covers all three groups. The consensus reader counts only the weight available at each transition.

The distinction between E and T determines the scope of the result. The evidence establishes sufficient support for a block that records finality of E. Ethereum publishes E. Applications that need a later root must wait for a later publication.

## Proof system

### Public statement and witness

The proof establishes that the fixed verification program accepted the signatures for an ordered set of duties. The prover supplies the signatures and intermediate computations as the **witness**. The Ethereum contract derives the **public inputs** independently from the consensus evidence.

The binding between those two computations is the central invariant of the verifier. A signature over a valid vote establishes who signed that vote. To assign weight to it, the contract must also identify the signer's position in the authorized roster, the role key for that position and the message required at that slot.

```text
       Authenticated roster, grants and block contents
                         │
           ┌─────────────┴──────────────┐
           ▼                            ▼
   Ethereum consensus reader      Proving program
   Reconstruct duties             Check duty signatures
   Compute voting weight          Commit to ordered duties
           │                            │
           ▼                            ▼
   Expected public inputs ──────► Proof verifier
                                        │
                               Accept or reject
```

[`Trial._duties`](../research/indexed/Trial.sol) reconstructs the messages for the participating seats. A vote binds the network, slot, parent, source and target checkpoints, and roster. `Trial._fold` combines the duty batches in order with the assignment evidence. The resulting joint root commits to the correspondence between a signer and a duty.

[`Burst._verifyBatch`](../research/indexed/Burst.sol) derives two public inputs. Here `IV` is the program's fixed 32-byte initial value, `||` concatenates bytes and `LE128` reads 16 bytes as a little-endian unsigned integer.

```text
d  = Keccak256(IV || jointRoot)
p0 = LE128(d[0:16])
p1 = LE128(d[16:32])
```

Changing the ordering, the key assignment or the duty message changes the commitment the verifier expects. The relayer supplies the proof bytes. It has no independent choice of `p0` or `p1`.

### Execution constraints

The prover represents the execution of the signature verifier as tables of field elements called traces. Each row records intermediate values. An algebraic intermediate representation (AIR) encodes the program's rules as polynomial equations over those values. The [field implementation](../research/indexed/P128Field.sol) uses the prime

```text
p = 2^128 − 9 × 2^32 + 1
```

The prover commits to the trace before the verifier derives the challenges used to check it. Commitments fix the data. The equations specify what a valid execution of the program must do with that data.

### Sumcheck

Many of the checks reduce to a claim about the sum of a polynomial over all binary inputs. For a polynomial in `k` variables, the starting claim is

```text
C₀ = Σ f(b)    for b in {0,1}ᵏ
```

In the first round the prover supplies a polynomial in one variable. Its values at 0 and 1 represent the two subtotals obtained by fixing the first input bit. The verifier checks its degree and the sum of those values. It then evaluates the polynomial at a challenge point. Each round replaces one sum with a claim involving one fewer variable.

```text
Round i
    Check       gᵢ(0) + gᵢ(1) = Cᵢ₋₁
    Derive      rᵢ
    Set         Cᵢ = gᵢ(rᵢ)

Final claim     Cₖ = f(r₁, …, rₖ)
```

After `k` rounds, the verifier has one evaluation to check. It still needs evidence that this evaluation belongs to the computation committed at the start. That connection is the purpose of the final opening checks.

### Circuit and lookup arguments

The Goldwasser–Kalai–Rothblum protocol (GKR) reduces a claim about the outputs of a layered arithmetic circuit to claims about its inputs. The [Keccak GKR module](../research/indexed/P128KeccakGkrModule.sol) applies this technique to the repeated Keccak permutations in the signature computation. It groups the 24 rounds of Keccak-f[1600] into 12 pairs.

Some program steps read values from other tables. The [LogUp module](../research/indexed/P128LogUpGkrModule.sol) checks that the values requested by the computation agree with the table entries and their multiplicities. A value used twice must appear twice in the accounting. The [AIR module](../research/indexed/P128Stage3AirModule.sol) connects the circuit and lookup results to the program constraints and public inputs.

### Polynomial commitments

[WHIR](../research/indexed/P128WhirModule.sol) checks polynomial evaluation claims against the committed data. The verifier authenticates sampled entries with Merkle paths, checks consistency as the problem reduces in size and evaluates the final small polynomial directly.

Low degree constrains the form of a polynomial. The AIR determines whether it represents the required computation. The public inputs determine which duties that computation covers. The verifier requires all three conditions.

### Fiat–Shamir transcript and proof composition

The verifier uses the Fiat–Shamir transform to derive challenges from the transcript with Keccak-256. Both parties process the same commitments and proof messages in the same order. Each challenge depends on the messages that precede it.

The final stage checks proofs produced by earlier stages of the computation. [`Burst._verifyStage3`](../research/indexed/Burst.sol) starts the transcript with a versioned domain, the fixed program roots for stages three and two, the stage-one verification key digest, both public inputs and the main trace root. It checks the Keccak argument, verifies the nonce, derives the lookup challenges and absorbs the auxiliary trace root. The lookup and AIR checks supply the claims that WHIR verifies against the fixed and trace commitments.

The program commitments determine what computation the proof certifies. Changing a program, a transcript encoding or a verification module requires checking compatibility with those commitments.

## Ethereum verification

### Deployment and publication

The deployment binds the source configuration, the reader contracts, the verifier modules and their expected code to a particular Ethereum chain and verifier address. The [publication contract](../research/indexed/Burst.sol) also binds each claim to its accepted predecessor.

The two-call implementation separates preparation and confirmation.

1. `inspect` or `follow` computes a candidate update using the authenticated roster, block history and consensus rules.
2. `prepare` or `advance` stores a pending identifier. The current published checkpoint remains available to applications.
3. `confirm` checks that the claim still extends the accepted predecessor and verifies the proof against the derived public inputs. On success it updates the accepted checkpoint, records its native time and emits `Finalized`.

A different relayer can complete the second call. If another update advances the head, a pending identifier tied to the old predecessor can no longer authorize publication. The publication identifier and the proof inputs serve different purposes. The former specifies where and when an update can apply. The latter specifies which signature computation the verifier checks.

### Continuations

The [single-call implementation](../research/paid_relay/carry21.py) retains the voting state, history commitments, randomness, assignments and final duty batch checked during the previous publication. Publishing 296 already required evidence through 320. For the update to 304, the relayer therefore supplies eight new blocks, 321 through 328. The verifier combines them with the saved evidence for 320 and checks the proof for all nine blocks.

The cost of the next publication depends on what the previous one established, how much new evidence is required and whether the same authority remains in force. A fixed difference in block heights does not determine the price.

## State and decision proofs

### State commitments

A caller first selects a block root that the checkpoint verifier has published. It then supplies the exact key, the claimed value or absence, and an authentication path. [`StateProof`](../src/r19/StateProof.sol) derives the path and a present leaf using the contract’s domain tags.

```text
path = Keccak256(abi.encodePacked(PATH, expectedKey))
leaf = Keccak256(abi.encode(LEAF, path, Keccak256(value)))
```

The verifier combines the leaf with its siblings in path order, reconstructs the application or registration root, and checks the enclosing state and block commitments. An empty branch or a different leaf sharing the traversed prefix can establish absence. A missing response from a data provider leaves the claim unresolved.

Applications can authenticate arbitrary records covered by the state commitment. If a rule depends on two facts holding simultaneously, the application must check both against the same checkpoint. To use a historical fact, it must select an authenticated earlier root or verify the earlier block's inclusion in the accepted history.

### Decision authorization

A decision proof authenticates an instruction that an organization approved on 6529chain. The receiving Ethereum account defines which source authority it recognizes and which operations that authority can execute. The account checks the destination, target contract, value, calldata, nonce and deadline before acting.

The [decision account implementation](protocol.md) binds a contract call to the target's runtime code hash and expected return hash. Successful execution and expiry each consume the instruction's nonce. This lets an organization govern an Ethereum account through decisions made on 6529chain while retaining an Ethereum-enforced limit on the authority of each instruction.

That implementation uses [SLH-DSA-SHA2-128s](../src/SLH.sol), a separate finality rule and a test issuer. Integrating the authorization checks with Keccak checkpoints requires a common source rule for issuing decisions and authenticating the issuer. The [asset accounting model](../native/test_continuity.py) separately tracks debits and their disposition.

## Ethereum consensus verification on 6529chain

### Finalized execution headers

The [Ethereum light client](../ethproof/beacon.py) starts with a recent trusted beacon checkpoint and the applicable Ethereum fork configuration. It verifies the participating sync committee members' aggregate BLS signature and the SHA-256 Merkle branches that authenticate finality and the execution payload. The finalized update path requires at least 342 of the 512 committee members.

The execution header supplies two roots relevant to checkpoint delivery. The **state root** authenticates accounts and contract storage. The **receipts root** authenticates the results and logs of transactions in that block. Ethereum uses Keccak-256 Merkle Patricia tries for both.

### Proof of delivery

In the [reward protocol](../research/paid_relay/SETTLED.md), the selected prover commits to the hash of the checkpoint report and proof on 6529chain. The Ethereum delivery contract records the accepted statement, output hash, successful sender and timestamp. [Publication](../research/paid_relay/Publication.sol) calls a separate verifier. [NativeGate](../research/paid_relay/NativeGate.sol) verifies and records delivery in the same contract.

The [native payout prototype](../research/paid_relay/PAYOUTS.md) checks the expected contract account and runtime code hash under an authenticated Ethereum header. It then accepts either of two forms of evidence.

| Evidence | What Validator checks |
| --- | --- |
| [Receipt proof](../ethproof/receipts.py) | The receipt at the transaction index has successful status. The log at the specified position has the expected emitting contract, topics and data. |
| Storage proof | The delivery slot for the statement contains the commitment to the expected output, sender and timestamp. |

Validator checks the evidence against the winning bid and the delivery deadline. It credits the selected prover and the successful relayer once in $6529 on 6529chain. Anyone can submit the evidence. The identities in the accepted records determine who receives payment.

The delivery timestamp determines whether the relayer met the deadline. Evidence can arrive later. To settle a missed delivery, Validator requires a finalized header at or after the cutoff and a proof that the delivery slot is empty. Until the outcome is established, the funds remain locked.

## Cryptographic design rationale

### Validator signatures

A validator signature scheme for 6529chain must satisfy two sets of requirements. Validators must be able to sign and verify messages within the time and bandwidth available for a block. Ethereum must be able to establish that sufficient voting weight signed the required messages at a cost the network can sustain.

BLS supports aggregation. Many validators can sign the same message and a verifier can check a compact aggregate against the participating public keys. This property makes BLS attractive for consensus. Its security depends on elliptic-curve assumptions outside the post-quantum design objective for the 6529chain side of the bridge.

Hash-based signatures change both the resources a validator consumes and the state it must protect. A stateless scheme such as SLH-DSA lets a signer operate without keeping a durable record of one-time positions. A stateful scheme can use the consensus schedule to assign those positions in advance. A validator already knows the slot and role of every duty. That makes synchronized signing practical, provided the operator can preserve the signing record across failures.

The price is visible in the source data. The update to 304 contains 4,608 votes, nine proposals and nine randomness contributions. Sending the 4,626 leanXMSS signatures directly would require **10,473,264 bytes** before including keys, headers or other evidence. The [direct verifier](r19/shs-link.md) provides a reference for small sets. At the larger scale the signature data alone motivates proving the verification computation off chain.

### Keccak and the EVM

Ethereum exposes Keccak-256 as an opcode. Contracts can recompute Merkle paths, duty commitments and transcript challenges with the same hash function used in the source commitments. This simplifies the interface between the consensus reader and the proof verifier.

The prover has to express Keccak’s bit operations as field equations. A field-friendly hash can reduce that work for commitments where the protocol permits a choice of hash. Even then, the prover must verify every Keccak operation in the source signature scheme. The implementation therefore dedicates a circuit to repeated Keccak permutations.

### Transparent proofs

Transparency means that generating the proof parameters requires no secret setup material. The trusted initial checkpoint chooses the source history. The proof parameters determine how the verifier checks computations about that history. An operator needs to verify both choices independently.

The architecture assigns different parts of the computation to different arguments. GKR handles repeated circuit layers. LogUp accounts for repeated table accesses. WHIR lets the contract check evaluations against hash commitments while reading a sample of the underlying data. Wrapping the result in a succinct pairing-based proof offers a way to reduce calldata at the cost of restoring an elliptic-curve assumption at the final verification step.

The remaining cost falls on proof generation and Ethereum calldata. Both affect decentralization. A protocol can admit bids from anyone while requiring more memory or time than most operators can supply.

## Performance and resource requirements

### Proof generation and publication

The [continuation measurements](results/continuation.md) cover one update from 296 to 304 with 4,096 synthetic validators. Both runs used eight logical CPUs and the same proving program. The cold prover began with the signed inputs. The returning prover checked 64 locally retained results and ran the other 344 jobs. The Ethereum measurements used a local Prague network and 16 pages of fixed program data.

| Metric | Cold prover | Returning prover |
| --- | ---: | ---: |
| Elapsed time through proof completion | 4,770.048 s | 4,616.165 s |
| Peak committed memory | 60.35 GiB | 60.35 GiB |
| Complete proof | 126,004 bytes | 124,596 bytes |
| Proof sent to Ethereum | 121,556 bytes | 120,564 bytes |
| Total transaction input | 124,876 bytes | 123,884 bytes |
| Gas to publish 304 and record delivery | 4,996,060 | 4,956,290 |

The verifier can reconstruct part of the proof using the installed program data. The relayer omits those Merkle siblings and adds 3,316 bytes of consensus evidence and a four-byte function selector. Applications pay separately for state reads. Settlement on 6529chain incurs separate native fees.

### Calldata and installation costs

Under [EIP-7623](https://eips.ethereum.org/EIPS/eip-7623), the transaction input sets a minimum gas charge. The [returning prover's transaction](../research/paid_relay/updates21.json) reached that minimum.

```text
Base charge                         21,000
    669 zero bytes × 10 gas          6,690
123,215 nonzero bytes × 40 gas   4,928,600
                                 ─────────
Total                            4,956,290 gas
```

At this point, reducing verifier execution alone saves the sender no gas. Eliminating 1,000 nonzero bytes lowers the floor by 40,000 gas. The sender realizes the full saving only if execution stays within the lower floor. A duplicate submission that reverts can still incur the full calldata charge.

Installing the 16 pages and verifier contracts cost 92,559,649 gas across multiple transactions. Publishing the preceding checkpoint at 296 cost another 7,015,680 gas. Including the returning prover's update, the total through 304 was **104,531,619 gas**.

Installing 128 pages increased the initial cost by 412,987,224 gas and saved 65,160 gas on the same update. Recovering the extra installation cost would take 6,339 comparable updates. The calculation assumes the installed program data remains useful that long.

### Latency and throughput

The test clock assigns 300 seconds to each slot. The evidence for 304 was complete at 328, two hours later. The cold prover then needed about 79½ minutes of computation. A four-hour publication window leaves roughly 40 minutes for bidding, waiting for an eligible slot and delivering the proof. The [auction timing model](results/continuation.md#when-can-the-auction-start) shows how the opening time affects that margin.

The returning prover spent 2,146.866 seconds on final compression alone. Reusing early work left nearly half the elapsed proving time in that last step. Sustained throughput depends on how much work operators can overlap between consecutive checkpoints and which steps require the previous result.

Each column reports one observation. The clocks exclude installation, public transaction inclusion and Ethereum finality. The measurements establish the cost of this continuation. Larger intervals, missing blocks, changes in authority and different proof bytes require separate measurements.

## Security considerations

| Assumption | Consequence if it fails | Required control |
| --- | --- | --- |
| Correct initial checkpoint | The verifier can follow the wrong history while accepting internally consistent proofs. | Independently compare the initial root, network and rules with finalized native history. Verify the deployed code and parameters. |
| Honest native consensus and execution | A quorum can endorse an invalid execution result. | State the native voting assumptions explicitly and identify which transitions the bridge checks itself. |
| Prior authorization of new keys | The verifier loses the basis for assigning voting weight after a transition. | Require evidence of authorization before the new keys take effect. Stop at the last supported checkpoint if evidence is missing. |
| Exclusive use of signing positions | The security assumptions of a one-time signature no longer hold. | Preserve durable signing records, coordinate failover and rotate keys under authenticated grants. |
| Correct proof program and verifier | A proof can establish a weaker claim than the application expects. | Review the constraints, program commitments, public input encoding and deployed verification modules together. |
| Available history and proof data | Provers cannot advance the checkpoint or supply a requested state path. | Retain signed blocks, signature data, roster records and authenticated state paths at independent archives. |
| Correct application policy | A valid but stale or overly broad authorization can cause an unintended action. | Bind the authority, destination, permitted operation, freshness and replay rules in the receiving contract. |

**Proof soundness.** The field width describes the arithmetic. A security estimate for the complete proof also depends on the degree bounds, challenges, sampling parameters and composition of the proof stages. The [local changes to the verifier](../third_party/README.md) form part of the implementation that needs independent review. The prototype makes no numerical claim about the soundness of the combined system.

**Post-quantum scope.** The design uses hash-based validator signatures and a transparent proof on the 6529chain side. Ethereum finality still depends on BLS. Ethereum account authorization and the contracts that act on a decision introduce their own assumptions. Any end-to-end assessment must include those dependencies.

**Economic incentives.** The reward mechanism pays for producing and delivering evidence. An underfunded auction can leave a checkpoint unpublished. Increasing the reward can improve participation, while the verification rules remain the same for every bid and every sender.

## Open research questions

1. **Independent proof generation.** Can a second operator build the proving program, obtain the signed history and generate a fresh accepted proof using only the published materials? The [replay inventory](audit/disclosure.md) identifies the additional inputs required today.
2. **Consensus coverage.** Which additional transitions must the verifier check to support skipped slots, delayed finality and validator changes across arbitrary intervals? Which execution properties require trust in honest native voters?
3. **Signing operations.** How can validators recover signing state after an outage, replace an unavailable signer and authorize a new key range before the previous grant expires?
4. **Proof composition.** What soundness bound applies to the exact program, transcript, parameter set and Solidity implementation? Can independent implementations reproduce every intermediate commitment?
5. **Cost and latency.** How much can the final compression time and transmitted proof size fall at the same verification parameters? Can independent provers meet repeated four-hour deadlines under load?
6. **Deployment and upgrades.** How can users authenticate the first live checkpoint, review a replacement verifier and carry accepted state across a rule change?
7. **Application integration.** Which native rules can bind an organization's decisions and checkpoint payments to the same finalized history that Ethereum verifies?

## References

### Protocol and implementation

- [Checkpoint verification and contract interfaces](architecture.md)
- [Consensus duties and key migration](r19/shs-transition.md)
- [Decision account and execution rules](protocol.md)
- [Ethereum light client and receipt verification](../ethproof/README.md)
- [Native delivery and settlement](../research/paid_relay/SETTLED.md)

### Cryptographic specifications

- [leanXMSS implementation at the selected leanVM revision](https://github.com/leanEthereum/leanVM/blob/5693a0f899bf77f02e59c567e88c8ac22302555a/crates/lean_xmss/src/lib.rs). [RFC 8391](https://www.rfc-editor.org/rfc/rfc8391.html) describes the XMSS family. The prototype uses the leanXMSS encoding.
- [FIPS 202, SHA-3 and extendable-output functions](https://csrc.nist.gov/pubs/fips/202/final)
- [WHIR, a polynomial commitment scheme](https://eprint.iacr.org/2024/1586.pdf)
- [Ethereum light client sync protocol](https://ethereum.github.io/consensus-specs/specs/altair/light-client/sync-protocol/)
- [EIP-7623, Increase calldata cost](https://eips.ethereum.org/EIPS/eip-7623)

### Review and measurements

- [Protocol review questions](audit/community-review.md)
- [Testing methodology](testing/approach.md)
- [Continuation measurements and transaction receipts](results/continuation.md)
- [Source provenance and verifier modifications](../third_party/README.md)
