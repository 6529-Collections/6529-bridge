# Test currency gateway

This offline fixture checks a single 18-decimal test currency. Every amount below counts base units. The local EVM uses chain 31337. The validator uses Rule Set 19 on the test network whose ID is 32 copies of byte 7. Neither side authenticates finality in this fixture.

## Reproduce the trace

Use a disposable copy of the public validator at `bd0c6069bf03b4440a83034741d14a91654fd318`. Copy [gateway.rs](gateway.rs) and [gateway.json](gateway.json) into `crates/chain-exec/tests/`. With the pinned dependencies cached, run this command from the validator root.

```sh
cargo +1.96.0 test --offline -j 2 -p chain-exec --test gateway
```

The test compares the generated proofs and logs with the JSON. To regenerate that copy, set `WRITE_GATEWAY_FIXTURE=1` for the test. From the bridge root run the [Solidity tests](../../../test/r19/Gateway.t.sol).

```sh
forge test --offline -j 2 --match-contract GatewayTest
```

## What moves

The validator test seeds 1,000 units at its test wallet ending in `a1`. The wallet locks 100 and names the Ethereum recipient whose address repeats byte `11`. That recipient transfers 40 to the address repeating byte `22`. The second address burns 15. A relayer submits the mint, but gets no units. The validator credits the burner's own address for RETURN.

| Step | Locker | Native lock | Wrapped supply | Native burner balance | Native units destroyed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Start | 1,000 | 0 | 0 | 0 | 0 |
| Lock pending | 900 | 100 | 0 | 0 | 0 |
| Mint and transfer | 900 | 100 | 100 | 0 | 0 |
| Burn in flight | 900 | 100 | 85 | 0 | 0 |
| RETURN delivered | 900 | 85 | 85 | 15 | 0 |
| DESTROY instead of RETURN | 900 | 85 | 85 | 0 | 15 |
| Expired before mint, refund delivered | 1,000 | 0 | 0 | 0 | 0 |

The last two rows are separate runs. The refund requires the register's delivered head to cover expiry. Advancing only the local clock cannot release the lock. A pre-expiry consumption delivered late still settles. The test rebuilds native state from its records and checks both roots before continuing. It preserves the list frontiers in memory. Replaying a delivered event item fails.

## Proof boundary and limits

The validator test uses synthetic LIVE listings from Ethereum block 100, a one-block grid and a one-head window. Line 1 is the closed register and line 3 is the gateway. The test calls the validator's line creation and lock handlers, commits synthetic Ethereum heads and runs the Ethereum event dispatcher. It omits signing, fees, head attestations and consensus. Header fields outside the tested state are placeholders.

Foundry installs fixed runtimes for the register and [gateway](../../../src/r19/Gateway.sol). The gateway creates its own token at nonce 1. Admission checks four records at one supplied root. Each mint requires the outbox entry and a line proof under the same supplied root. Cumulative mints cannot exceed outflows less refunds. The `invalid` fixture deliberately pairs a real mint with a ledger short by one unit. The tests compare the Ethereum log topics and data with the validator's inputs.

This profile fixes the outstanding cap at 1,000 and the minimum at one. The mint bucket holds 1,000 units and refills over 24 hours. A full-cap run returns and relocks one unit. Refill fails at 86 seconds and succeeds at 87. Burns share a four-block interval. RETURN requires the caller to be the transaction origin. The profile excludes permit signatures, successor gateways, limit changes and currency migration.

The validator requires a LOCKED line to use the current currency. Other fungible assets need new native rules for line eligibility, asset identifiers, decimal conversion, rounding and supply accounting. Each needs a distinct token and backing record. This test gives no authority over real funds.
