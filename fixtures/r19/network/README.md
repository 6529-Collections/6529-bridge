# A NETWORK call and its receipt

This offline fixture uses signed transactions in the public validator at `bd0c6069bf03b4440a83034741d14a91654fd318`. The test provides the roster snapshot, listed register, initial balances and checkpoint. It provides the Ethereum head and event commitment too. It proves neither chain's finality.

## Replay

Use a clean, disposable checkout of that revision. Set `VALIDATOR` to its directory. From the bridge root with the Rust dependencies already cached, run

```sh
python fixtures/r19/network/replay.py "$VALIDATOR"
forge test --offline -j 2 --match-contract NetworkAccountTest
```

[The script](replay.py) adds [a test](export.rs) to the validator's `paid_dispatch` module for the run and restores the file afterward. Use `--write` to rebuild [the trace](trace.json) before the replay. The first pass computes expected logs. Replay reads the open register's actual logs from Foundry, checks all three against the expected emitter, topic and bytes, and delivers them through the validator's `ETH_EVENTS` handler.

## Votes and calls

The clock starts at height 100 and Unix second 1800000000. The validator uses `Rules::rule19_devnet([7; 32])`, Ethereum chain 31337 and open register 2. Each address repeats one byte 20 times. The register uses `02`, the treasury `19`, the counter `29`, the recipient `39` and the relayer `33`. The test installs their contract code at fixed addresses and gives the treasury 15 wei.

| Index | Votes out of 1,000 | Instruction | Result |
| --- | --- | --- | --- |
| 0 | 400 + 200 | CALL 0 after a seven-day vote delay | Counter rises once |
| 1 | 400 + 400 | CALL 1 | Cancelled by index 2 |
| 2 | 400 + 400 | VOID targeting index 1 | Consumes only index 2 |
| 3 | 400 + 400 | CALL 2 | Pays 15 test wei |

The first 400 votes cannot dispatch any proposal. A separate run without the register fails even after the delayed vote succeeds. The trace preserves the original action and the stored form, which omits the calldata.

## Execution limits

The test supplies the cumulative outbox root at height 121. Ethereum accepts it 30 seconds after the source timestamp. The CALL notice runs for seven days from acceptance. VOID has no notice. Entries expire at the exact deadline. At synthetic blocks 70, 74 and 78 the register records indices 2, 0 and 3. The validator removes those three records and rejects replay. Index 1 stays in native state until expiry processing. Its VOID mark prevents execution.

[The account](../../../src/r19/NetworkAccount.sol) allows the pinned counter's `increment()` and plain ETH transfers to addresses without code above `0xffff`. It counts the value stipend within the gas limit. Calls must succeed and return no bytes. Rule Set 19 CALL carries no expected return hash. Token calls remain unsupported. This treasury holds no bridge escrow.
