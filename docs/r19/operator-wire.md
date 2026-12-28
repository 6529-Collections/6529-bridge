# Relay quotes and receipt reports

A local operator can simulate an Ethereum checkpoint update, set a maximum gas cost and reconcile the result. The version 1 adapter submits directly to the verifier. It accepts only a null reward contract, zero minimum payment and an empty request list. The [$6529 auction](../../research/paid_relay/BONDED.md) uses a separate protocol.

## Check an example without a node

This example reads and writes JSON files. Times use UTC seconds.

```sh
mkdir -p work/relay-example
python -B -m tools.r19.relay_adapter example direct intent > work/relay-example/intent.json
python -B -m tools.r19.relay_adapter example direct observation > work/relay-example/observation.json
python -B -m tools.r19.relay_adapter example direct recheck > work/relay-example/fresh.json
python -B -m tools.r19.relay_adapter example direct receipt > work/relay-example/receipt.json
python -B -m tools.r19.relay_adapter quote work/relay-example/intent.json work/relay-example/observation.json > work/relay-example/quote.json
python -B -m tools.r19.relay_adapter check work/relay-example/quote.json --at 1792552801
python -B -m tools.r19.relay_adapter recheck work/relay-example/quote.json work/relay-example/fresh.json --at 1792552813
python -B -m tools.r19.relay_adapter receipt work/relay-example/fresh.json work/relay-example/receipt.json
```

## Operator checks

1. Verify the network, verifier address, runtime code and starting checkpoint. The operator fixes the destination independently of the evidence supplier.
2. Read the target checkpoint and simulate the exact call. Reserve the gas limit times the maximum fee per gas plus preparation costs.
3. Check the block, calldata hash, spending limit and deadline again immediately before submission. If the state changed, obtain a new quote.
4. Record the transaction hash. Reconcile the receipt against the exact sender, calldata, block and verifier event. Count gas even when a competing transaction wins.

## Recover a missing receipt

Keep the reservation until the outcome is known. An advanced head alone cannot tell you which transaction succeeded. Check the original transaction and its canonical block before retrying.

## Connect a local operator to CompactLink V1

The [callback](../../tools/r19/relay_adapter_callback.py) starts a fresh loopback Anvil instance using the [fixed proof](../../fixtures/r19/compact/proofnic.abi). It accepts one quote, a recheck and a matching submission. See the [callback tests](../../tools/r19/relay_adapter_callback_test.py) for the exact messages, including refusal of changed terms and duplicate approval.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
