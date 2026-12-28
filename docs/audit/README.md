# Review the checkpoint verifier and payment rules

Publication and payment have separate acceptance rules. In the [Keccak trial](../architecture.md), Ethereum checks the proof and publishes a root. In the bonded auction, 6529chain uses evidence of that publication to identify the relayer and settle a job. The auction names the prover before delivery. The contracts have had no independent audit.

Use the [community review](community-review.md) to trace height 304 from the starting authority through a record read and a race between relayers. The [evidence inventory](disclosure.md) distinguishes public inputs from retained archives. Choose the experiment before comparing balances.

| Experiment | Who can earn a payment | Evidence to compare |
| --- | --- | --- |
| [Direct confirmation](../../research/indexed/README.md) | The verifier offers no payment | Accepted block and publication event |
| [Bonded auction](../../research/paid_relay/BONDED.md) | The selected prover and successful relayer, or evidence providers after a proved failure | Delivery record, bond and test $6529 balances |

The [earlier decision account](../../REVIEWING.md) and the [asset model](../../native/README.md) have separate authority rules. The [security policy](../../SECURITY.md) covers confidential reports. Keep sensitive evidence out of issues and pull requests.

## Reproduce the evidence

Use a clean checkout. Record the commit, profile, compiler versions and test seed with each result. Follow the [quickstart](../quickstart.md). Compare the [unpaid replay](../../research/indexed/replay.py) and the [delivery trial](../../research/paid_relay/cycle.py). Retain the transaction status, expected and observed block roots, actor and balance changes for both accepted and rejected calls. Keep local transcripts out of the repository.

| Boundary | Trace in code | Question to answer |
| --- | --- | --- |
| Starting authority | [RosterLite](../../research/indexed/RosterLite.sol), `_fix` and `_anchors` | Do the roster and grants come from the same pinned old state, for the intended day and range? |
| Selected block | [Trial](../../research/indexed/Trial.sol), `_open`, `_boundary` and `_frame` | Does the native finality transition use only the weight available before each boundary? |
| Proof statement | [Burst](../../research/indexed/Burst.sol), `inspect`, `follow` and `_verifyBatch` | Does the proof cover the same duty statement that the reader computed for this predecessor? |
| Publication | [Burst](../../research/indexed/Burst.sol), `_prepare`, `confirm` and `_finish` | Can a failed or superseded candidate affect the accepted root? Check `advanceOnce` separately from the two-call route. |
| Application | [StateProof](../../src/r19/StateProof.sol) and [typed readers](../../sdk/src/facts.ts) | Does the consumer select the trusted root and exact key, and distinguish an absent record from a failed read? |
| Ethereum publication | [Publication](../../research/paid_relay/Publication.sol) | Does the sender match the address in the delivery record? |
| Delivery record | [NativeGate](../../research/paid_relay/NativeGate.sol) | Does the event agree with the stored commitment to the output, caller and delivery time? |
| Native settlement | [Bonded auction](../../research/paid_relay/bonded.py) | Which funds remain locked after a missed deadline when nobody has supplied evidence? |

## Roles and limits

| Actor | Can do | Cannot establish by that action |
| --- | --- | --- |
| Lab operator | Select the synthetic profile and initial trusted root | That the live validator recognized this root or rule |
| Native voters | Vote under the applicable roster and weight rules | Authority for a new roster solely from that new roster's votes |
| Prover | Supply proof bytes for a statement | A different accepted predecessor or rule |
| Relayer | Prepare or confirm an update | Ownership of a pending job or entitlement to payment for preparation alone |
| Requester | Specify a minimum height, deadline and deposit | Control over another requester’s refund |
| Application | Choose supported records and a freshness limit | Destination finality from a transaction receipt alone |

## Reconcile a payment

Compare the [settlement records](../../research/paid_relay/SETTLED.md) with the winning bid. Verify that the two fees and all refunds account for the original deposits. For a scheduled job, check that only the winning amount leaves the reserve.

## Interpret the checks

* Use the [rule index](../spec/README.md) to trace requirements to tests. Check skipped cases and unavailable inputs separately from passes.
* Inspect the [verifier state tests](../../research/indexed/STATE-MACHINE.md) for the difference between a staged claim and an accepted update.
* Compare [Keccak coverage](../testing/keccak.md) with the [publication mutation results](../testing/publication.md).
* The [symbolic checks](../../formal/README.md) have a narrower contract scope. They do not prove the Keccak proof system or the full payout path.
* Compare [build snapshots](../../test/snapshots) for the contracts they name. The Keccak replay separately checks hashes in its own manifests. A matching build reproduces code, including any errors in it.

## Unresolved before a live deployment

The fixture assumes prior native finality and valid enrollment. It relies on enough honest native voters executing the target. It uses a short key range, a gapless synthetic history and precomputed proofs. Review the complete live transition, including missing blocks, key renewal and recovery from an unavailable proof, against an adopted native rule.

The tests do not establish end-to-end post-quantum security, prover capacity under live deadlines, sustainable bids or protection against losses when multiple relayers race. The [native settlement comparison](../../research/paid_relay/SETTLED.md) uses synthetic Ethereum finality inputs. Independent review of the proof system, integrations and accounting remains open.

[Documentation](../README.md)
