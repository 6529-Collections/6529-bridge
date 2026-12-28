# Resume a V29 update after the first relay exits

This local rehearsal uses the sealed 256-member synthetic run on a fresh Prague Anvil chain. A second sender finishes the update using the public preparation, the recorded event and two reads from a trusted local host. The host chooses the target root before any preparation. Recovery needs no key or additional message from the first sender.

## What the host trusts

The host pins the [split run](../r20_large_meter/README.md) by the SHA-256 of `run.json`, `53acf16f8770c4e6223d048b181039779c9031be3d810d597501ab423d2e0329`. That manifest fixes the controller address, all 14 runtime hashes, the prior root at slot 6024 and the selected root at slot 6064. The host checks the network and Rule 20 schedule against the bootstrap in the pinned constructor. Those choices precede any recovery request.

The host trusts its own disposable chain 31337 and the installed lab software. It reads each snapshot at a fixed height and checks the block hash again. The host makes no Ethereum finality or receipt inclusion proof. The [offline comparison](../r20_large_meter/evidence.py) reconstructs all 23 windows from the archive. This experiment relies on the pinned source history and the V29 verifier for native authority. It does not execute a Validator, establish data availability on a public network or authorize funds.

## Recovery

1. A separate process supplies the initial requests through block 139. The host acknowledges the mined preparation and waits for that process to exit. The public cursor covers frames zero through three. The accepted state, support slot, observation, next roster authority and four overlap records stay unchanged.
2. The host reads the public transaction and its single `Prepared` event from its local tip. It checks the controller, bootstrap, accepted root, support slot, authorized day, weights and progress tag. It repeats the reads before recovery and again before submission.
3. A fresh Node process runs the [SDK helper](../../sdk/test/relay-v29-host.mjs) on JSON from standard input. It receives no endpoint or archive path. Node's read permissions cover the helper, compiled SDK, package metadata and dependencies. Only after recovery does the host open the expected continuation bytes for comparison.
4. The host simulates the candidate and sends those bytes from the second lab account with zero value. It requires a successful receipt and the matching published state. The accepted slot becomes 6064 and support advances from 6047 to 6087. Each account is an ordinary unlocked Anvil account.

| Block | Operation | Input bytes | Prague gas | Result |
| --- | --- | ---: | ---: | --- |
| 139 | Prepare from account 1 | 38,308 | 6,155,155 | Progress only |
| 140 | Advance from account 2 | 41,316 | 5,349,684 | Published once |
| 141 | Repeat from account 1 | 41,316 | 1,246,260 | Reverted with `BadSequence()` |

The recovered advance matches both recorded inputs byte for byte. Its Keccak digest is `0x57f8170b980bd4f79290b04935af530d51095715f2a4ad449a87183b39b2f8e5`. A repeated preparation also fails in simulation. The old progress tag remains set after delivery. Both a stale recheck and a fresh query against the advanced root must refuse the old offer. Eight further controls vary the deployment, selected root, schedule, roster, weights, progress flag and block identity or order.

## Run locally

Use Python with the lab dependencies, Anvil 1.7.1 and Node 22.12.0. Set `$Archive` to the sealed `s256/reuse-16` directory containing the manifest and numbered inputs. Set `$Sdk` to the matching built SDK directory with dependencies installed. Set `$FreshOutput` to a new directory under a lab-only scratch directory. Run from the project root with the verified hidden launcher, task-only temporary storage and captured logs.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_resume $Archive $Sdk $FreshOutput
```

The runner checks all 119 mined requests, input bytes, nonces, gas, receipt statuses and log hashes. It writes `offer.json` and, after all checks pass, `result.json`. These files contain synthetic session data. Do not publish them. Fresh block hashes and output file digests vary between runs.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
