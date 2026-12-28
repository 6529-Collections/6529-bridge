# Resume a local V29 relay

If one relay stops after a successful `prepare`, anyone with the public calldata and the `Prepared` log can reconstruct the next call. The second relay needs independent access to the current controller state. It needs no signature, fee account or saved work from the first relay.

This experiment covers the [local V29 verifier](../research/r20_large/flow.py) with 256 synthetic validators on chain 31337. Its native schedule uses 300,000 ms per slot and eight slots per epoch. The SDK returns an unsigned zero-value **candidate**. It never submits the call. Only a successful `advance` can update the accepted checkpoint. The SDK does not verify native signatures, authenticate Ethereum blocks or establish destination finality.

## Obtain two independent reads

Choose the expected controller, code, bootstrap, network, accepted root, target root and target schedule from your own verified deployment and source history. Check the helper contracts against the deployment as well. A relay's event or JSON file cannot supply this trust. The [TypeScript definitions](src/relay-v29.ts) list the exact fields and trial constants. Use the following inputs after [building the SDK](README.md).

| File | Contents |
| --- | --- |
| `preparation.json` | Public `to`, zero `value`, full `prepare(bytes)` calldata as `data` and one `event` containing `address`, ordered `topics` and `data` from that call. |
| `pins.json` | `chainId`, `verifierVersion` 29, `controller` with `address` and `runtimeHash`, `bootstrap`, `network`, `acceptedRoot`, `selectedRoot` and `scheduleRoot` for the selected native rule. |
| `initial.json` | The first six deployment and checkpoint fields from the pins, read independently. Add `ethereumBlock` (hash), `blockNumber`, `supportedSlot`, `day`, `authorized`, `weightsHash`, `tag` and boolean `prepared`. |
| `recheck.json` | Repeat the entire initial read at the current canonical block immediately before handing off the call. |

For each read authenticate a single block and the controller code. Read `bootstrap()`, `network()`, `latest().blockRoot`, `supportedSlot()`, `authorized(day)`, `weightsHash(day)` and `prepared(tag)` there. Use the target day and the event's tag for the lookups. The controller's `schedule(rule - 1)` identifies the target schedule prefix. If the block has changed, check that the second block descends from the first. The SDK checks height and hash consistency only. Stop if you cannot authenticate the reads.

## Reconstruct one call

Run from the repository root. Supply `0x` hex bytes and unsigned decimal strings in JSON. Numeric literals must be whole numbers between zero and `2^53 - 1`. The last argument selects how many of the eight signed frames to complete in total. It must exceed the event's stop. A value below eight requests another `prepare`. Eight requests `advance`.

```sh
node sdk/dist/cli.js relay-v29 preparation.json pins.json initial.json recheck.json 8
node sdk/test/relay-v29.test.mjs
```

The CLI replays separate files. It cannot tell when they were obtained. For a fresh host read use `resumeRelayV29(pins, preparation, initial, recheck, stop)`. The SDK calls `recheck({ controller, day, tag })` after validating the first read. Return the current authenticated progress or throw. If state changes before use, repeat both reads. Other relays can still advance first.

The SDK checks the selected block and canonical link encoding, then rebuilds the [controller's scope](../research/r20_large/transport.py) from the deployment, accepted root, supported slot, day, roster, weights and link hash. It checks the event's position and binds the **exact emitted work bytes** to that scope and stop through the tag. Both reads must confirm that tag. An old tag can remain present after another relay advances. A change of accepted root or supported slot invalidates the handoff.

The [portable tests](test/relay-v29.test.mjs) use synthetic inputs. The [optional signed trial check](test/relay-v29-signed.mjs) takes a host's retained offer file and its independently pinned SHA-256 with a `0x` prefix. The offer contains exactly `pins`, `preparation`, `initial`, `recheck` and `stop`. It excludes the later call. The local trial at source slot 6,064 resumed from frame four to eight. The SDK, stdin adapter and CLI each reconstructed 41,316 bytes with Keccak-256 `0x57f8170b980bd4f79290b04935af530d51095715f2a4ad449a87183b39b2f8e5`.

[Integration guide](../docs/integrators/README.md)
