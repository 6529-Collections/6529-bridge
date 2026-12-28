# 6529 Bridge documentation

The [protocol overview](../README.md) describes the proposed bridge. This index separates the Ethereum verifier, the native reward protocol and the applications that use a checkpoint. The implementations use different histories and trust assumptions. Each guide identifies the evidence you can reproduce locally.

## Start here

| Goal | First step | Next step |
| --- | --- | --- |
| Understand the protocol | [Checkpoints and state proofs](overview.md) | [Trust assumptions](../README.md#trust-assumptions) |
| Run a local example | [Paid checkpoint quickstart](quickstart.md) | [Interpret the four outcomes](quickstart.md#read-the-result) |
| Build an application | [Integrator guide](integrators/README.md) | [TypeScript SDK](../sdk/README.md) |
| Evaluate proving or relaying | [Operator guide](operations/README.md) | [Proving time and publication cost](results/continuation.md) |
| Review the protocol | [Community review](audit/community-review.md) | [Rules and executable evidence](spec/README.md) |
| Contribute inference | [Research priorities and worked example](inference.md) | [Research index](../research/README.md) |

## Protocol components

### Checkpoints

A published checkpoint authenticates a block root. Applications select which state records they need and how recent that block must be.

- [Verifier architecture](architecture.md) covers initial authority, validator changes and the publication transaction.
- [Cryptographic architecture](cryptography.md) specifies the signature checks, proof inputs, verification algorithms and tradeoffs.
- [State reads](../research/indexed/READ-PATHS.md) compare present and absent records at two roots. The [archive example](../research/indexed/ARCHIVE.md) covers recovery when one provider lacks the requested path.
- The [glossary](glossary.md) distinguishes a block root, a state root and a publication identifier.

### Checkpoint rewards

Ethereum records delivery. The proposed native protocol awards the proving and delivery fees in $6529 on 6529chain. The [implementation status](../README.md#implementation-status) identifies the parts available in the public Validator client.

| Stage | Rules | Evidence |
| --- | --- | --- |
| Funding | [Scheduled reserve and pooled requests](../research/paid_relay/NETWORK.md) | [Daily issuance model](../research/paid_relay/emissions.py) |
| Selection | [Bids and bonds](../research/paid_relay/BONDED.md) | [Timing and eligible slots](results/continuation.md#when-can-the-auction-start) |
| Delivery | [Ethereum record](../research/paid_relay/README.md) | [Competing senders](audit/community-review.md#follow-competing-deliveries) |
| Settlement | [Native payout rules](../research/paid_relay/PAYOUTS.md) | [Balances, fees and refunds](../research/paid_relay/SETTLED.md) |

### Decisions, assets and Ethereum evidence

The [decision account](protocol.md) checks instructions under its own signed history and issuer policy. The [asset model](../ASSETS.md) tracks custody on both chains. The [Ethereum proof reader](../ethproof/README.md) authenticates finalized execution records. Each uses its own starting authority. A successful checkpoint replay alone grants no authority to spend.

## Implementation and evidence

| Area | Sources | Review boundary |
| --- | --- | --- |
| Keccak verifier | [Local replay](../research/indexed/README.md) and [state machine](../research/indexed/STATE-MACHINE.md) | Recorded proofs and bounded consensus transitions |
| Application interfaces | [State fields](../test/r19/state/IStateBridge.sol) and [SDK tests](../sdk/TESTING.md) | Shared record format with distinct update methods |
| Decision execution | [Signed history](../replay/README.md) and [independent reader](../reader/README.md) | Separate SLH-DSA authority and finality rules |
| Asset transfers | [Native ledger](../native/README.md) and [formal checks](../formal/README.md) | Synthetic custody, representations and claims in transit |
| Identity and governance | [Rule Set 19 examples](r19/README.md) and [checked schedule](../checked_schedule/README.md) | Local test identities and distinct schedules |
| Historical Ethereum data | [Sepolia trials](r19/sepolia.md) and [recorded light client evidence](../ethproof/README.md) | Historical observations with no current spending authority |
| Earlier designs | [Research index](../research/README.md) and [bridge comparisons](bridge-design.md) | Different experiments, assumptions and cost models |

## Testing and contribution

Use the [testing methodology](testing/approach.md) to choose a property and the [test guide](testing.md) to run its checks. The [results index](results/README.md) links measurements to their inputs. The [evidence inventory](audit/disclosure.md) identifies material required for independent reproduction.

Start a review with the [review guide](audit/README.md). Follow the [contribution process](../CONTRIBUTING.md) for changes and the [security policy](../SECURITY.md) for confidential reports.
