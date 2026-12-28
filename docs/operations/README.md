# Checkpoint proving and delivery

The proposed protocol pays the selected prover and the relayer whose delivery Ethereum accepts. Both earn $6529 on 6529chain. A prover can submit its own proof or let another participant pay Ethereum gas and earn the delivery fee.

The [local demo](../quickstart.md) assumes a winning bid and uses a saved proof. It runs an Ethereum contract on Anvil and settles synthetic balances in Python. The following procedure describes the operations a live implementation needs to support.

## Before bidding

1. Verify the source network, accepted predecessor, roster and target. Determine the first slot at which the complete evidence is available. A finalized block can require later votes before the verifier accepts it.
2. Identify the funding window and both deadlines. Budget time for proving, inclusion of the output commitment on 6529chain and delivery on Ethereum. Round the commitment time up to an occupied native slot. The [timing comparison](../results/continuation.md#when-can-the-auction-start) includes the delay this introduces.
3. Quote a proving fee and a delivery fee. The [auction](../../research/paid_relay/BONDED.md) ranks eligible bids by total price. The leader locks a bond. If the fee attracts no relayer, the winner risks forfeiting that bond.

## Before submitting

The winner commits the output hash on 6529chain. A relayer checks the report and proof against that commitment, verifies the job's chain, endpoint and runtime hash, and reads the current predecessor. Use the delivery method specified by the job.

| Route | State to check before sending |
| --- | --- |
| Separate preparation and confirmation | The pending identifier belongs to the expected statement and current predecessor. Another sender can complete preparation. |
| Single-call continuation | The verifier still holds the predecessor and retained state required by the packet. |
| Publication without a delivery record | An accepted checkpoint advances the verifier. A paid job also requires delivery through the selected endpoint. |

Estimate ETH expenditure using the full transaction input. Compare that cost and any native evidence fees with the quoted reward. Simulate immediately before submission. A competing delivery can still land first and a reverted transaction can still incur the calldata charge.

## Recover from interruptions

| Observation | Next step |
| --- | --- |
| Another relayer prepared the update | Check that the pending identifier and previous checkpoint match. Anyone with the matching proof can finish delivery. |
| A transaction receipt is missing | Check the original transaction and the delivery record before retrying. A newer checkpoint alone cannot identify the payee. |
| The confirmation reverted | Read the current head and delivery record. For a two-call update, also check the pending identifier. |
| Someone else delivered first | Stop submitting. Compare the recorded output, sender and timestamp with the job terms before attributing a fee. |
| The deadline passed | Prove delivery, late delivery or absence against a finalized Ethereum block. Funds remain locked until 6529chain can determine the outcome. |
| The validator set changed | Check that the previous set finalized the new authority before its first use. Stop if evidence is missing. |

## Collect payment

Anyone can submit the [Ethereum evidence](../../research/paid_relay/SETTLED.md). Validator checks the account and code hash at the same finalized block as the receipt or storage proof. The selected prover earns the proving fee. The sender recorded at delivery earns the relayer fee. The evidence submitter cannot redirect either.

A timely delivery can settle after the deadline. To establish a miss after commitment, prove late delivery or an empty delivery slot under a finalized header at or after the cutoff. If the receipt is unavailable, check storage. The funds stay locked while both routes lack evidence. The [bond rules](../../research/paid_relay/BONDED.md) compensate the first payers for required evidence of a miss.

[Documentation index](../README.md) · [Application events](../integrators/README.md#index-a-delivery)
