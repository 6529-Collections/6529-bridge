# Cold restart after another relay publishes a checkpoint

This V34 lab replays 116 recorded requests with 256 synthetic validators on a fresh local Prague chain. The controller tracks both the last checkpoint it has verified and the last one applications can read. These checkpoints can differ.

| Local block | Sender | Action | Verified slot | Published slot | Gas |
| --- | --- | --- | ---: | ---: | ---: |
| 118 | First relay | Prepare four of seven frames | 6024 | 264 | 6,132,173 |
| 121 | Competitor | Publish the verified checkpoint | 6024 | 6024 | 167,472 |
| 137 | Replacement | Finish the remaining three frames | 6064 | 6064 | 3,913,049 |
| 138 | Original account | Repeat the same call and revert | 6064 | 6064 | 440,250 |

## Recovery procedure

The host replays the sealed prefix and stops the first relay process after the preparation receipt. The preparation leaves the application observations and verified checkpoint unchanged. Before block 121, advancing from published slot 264 would require another ancestry proof. The competitor supplies the proof to publish slot 6024. The controller keeps the same progress entry through this change.

The host discovers the preparation from controller logs. It checks the public transaction and event against the same block, verifies all 14 runtime hashes and reads the current checkpoint, publication, support slot, roster, weights and progress. The [SDK helper](../../sdk/test/continuation34-host.mjs) runs in a new Node process for each request. Its input contains only the selected public context, the preparation and event, and two host reads. Node grants file reads for the helper, compiled SDK, package metadata and dependencies. The helper receives no archive path, RPC endpoint or key.

Two reads at block 136 produce the same candidate as a recheck that spans the competitor's publication. The [remaining frames](../r20_frames/wire.py) carry the original link digest, both points, the terminal opening and the last three frames. The host independently reconstructs the call, compares every byte against the archived request and simulates it. It reads the state again before sending. Only a successful receipt and the matching published observation complete the update.

The 15,780-byte call has Keccak digest `0xd950c6a6ea797bf1fb6b2d4f54edcfe26558aff11c0908aacb9dfd509481086c`. Support moves from slot 6046 to 6086. The replacement account's nonce increases once. The earlier progress entry still exists. The SDK suppresses delivery after a recheck sees slot 6064 and after a fresh restart. The host separately forces the recorded replay from the original account. It reverts with `BadSequence()` and the storage root stays unchanged.

## Reproduce locally

Use the lab Python dependencies, Node 22.12.0, the matching built SDK and Anvil 1.7.1. Supply the race directory, build directory, SDK directory and a fresh output path under a lab-only scratch directory. The host checks these SHA-256 values before it starts Anvil.

| File | SHA-256 |
| --- | --- |
| Race `summary.json` | `46718cfa4accf3dccbc13565da01224c4e551db16ce11c2168fab229f3973154` |
| Race `race/run.json` | `63ae2389afa4040fb81cca4f86f839657c84ae88f67c54cef9d8ab6393669568` |
| Build `build.json` | `e3e63af9eae7355cd170b5ba19783ff49dfbfdac4720bfd9a4da1d9204e13b36` |

Run from the project root with the verified hidden launcher, task-only temporary storage and captured logs.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_tail_resume $Race $Build $Sdk $FreshOutput
```

Keep `offer.json`, `observations.json` and `result.json` in the lab. The first contains the replacement's inputs. The second preserves the three destination views. The last records the SDK digests, receipt checks and refusal cases. Fresh runs have different block hashes.

## Trust boundary

The host trusts its own disposable Anvil on chain 31337 and the pinned synthetic history. The host can read the archived controls, including the failed catch-up call. The replacement SDK receives none of those controls. Each call has zero value. The test covers one sequence of transactions with one relevant preparation and one transaction per occupied block. It relies on the supplied verifier for native consensus and on local RPC for current state. It proves neither public Ethereum finality nor availability of historical calldata.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
