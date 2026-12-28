# Checkpoint rewards and native settlement

6529chain funds a checkpoint, selects a prover and pays both workers in $6529. Ethereum verifies the checkpoint and records who delivered the selected output. The contract that records delivery holds no reward balance.

## Follow one payment

| Step | Participant | State change |
| --- | --- | --- |
| Fund | Network or users | The [funding model](NETWORK.md) reserves one scheduled allowance or locks user deposits for an earlier update. |
| Select | Provers | The [auction](BONDED.md) ranks bids by the sum of the two fees. The leader posts a bond. |
| Commit | Winning prover | The winner records the hash of the report and proof on 6529chain. |
| Deliver | Any relayer | The Ethereum contract stores a commitment to the output, sender and timestamp and emits a delivery event. |
| Settle | Any evidence submitter | Validator authenticates the record, pays both recipients once and releases the unused funds. |

The [settlement walkthrough](SETTLED.md) follows an example with a proving fee of 200 and delivery fee of 180. It compares a scheduled job with an identical update paid for by three users. The [bonded model](BONDED.md) adds a financial penalty for missing delivery and rewards for proving the miss.

## Contract interfaces

[Publication.sol](Publication.sol) calls an existing verifier and records delivery when confirmation succeeds. [NativeGate.sol](NativeGate.sol) performs both steps inside the verifier. The job fixes which endpoint counts for payment.

The output commitment identifies what the selected prover produced. The Ethereum sender identifies who delivered it. The [native payout prototype](PAYOUTS.md) checks an authenticated contract account plus either a receipt or a storage proof. A sender who supplies settlement evidence can differ from both workers.

## Run the local example

Follow the [setup instructions](../../docs/quickstart.md#setup), then run this command at the repository root.

~~~sh
python -B tools/bridge_demo.py
~~~

The demo runs Solidity on a disposable Ethereum chain and models balances in Python. The [Validator tests](PAYOUTS.md) used a separate Rust prototype. The public client still needs the checkpoint market and payout rules.

## Comparing costs

- [Proving cost](proving_cost.py) counts work shared across checkpoints. [Cold proof timing](STOPWATCH.md) measures proof generation with no earlier proof available.
- [Continuation measurements](../../docs/results/continuation.md) compare fresh and returning provers, retained verifier state and the calldata floor for a single transaction.
- [Budget model](budget.py) compares the allowance with the cost of proving and publishing. Keep ETH expenditure, native evidence fees and $6529 rewards separate.

[Operator guide](../../docs/operations/README.md) · [Research index](../README.md)
