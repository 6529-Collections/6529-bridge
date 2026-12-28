# Check a departure and a NETWORK decision with the large verifier

**One Ethereum runtime handled the 1,024-member history and both small histories.** On the small histories, loading the full weights against an existing directory cost less than proving the shortcut. The native vote and finality rules stayed the same.

[Build checks](build.py) require the ordered modules of the [V39 experiment](../r20_page_fold/README.md), their creation and runtime bytes and the controller runtime. A single 32-byte bootstrap constant changes in the controller constructor. [Build digests](profiles.json) distinguish the inputs. A matching runtime alone leaves the origin unspecified.

## What changed on the source chain

- `turn-d` has 6,096 signed blocks and 759 finalization observations. The original six validators holding weight 138,456 authorized five with weight 118,040. Reusing the six identities failed. Registering the five and installing their weights cost 607,528 gas across three successful calls. The next day the same five had weight 118,200. Loading the full weights cost 159,154 gas. The paired shortcut cost 256,419.
- `action-c` has 5,840 signed blocks and 727 finalization observations. The six members stayed. All weights changed, taking the total from 138,456 to 138,648. Loading the new weights cost 159,802 gas and the shortcut cost 257,947. The [receiver](../r20_action39/README.md) uses the same event under two finalized roots.

The source is a preselected test domain on a synthetic calendar of 20 rules. Each slot lasts 300 seconds. The first Rule 20 roster decision at slot 5736 becomes final at 5752. Its old-day support includes only native votes through 5759. The new day starts at 5760. The next decision on the departure branch follows the same timing at 6024, 6040, 6047 and 6048.

The [replay](replay.py) reads the sealed histories and checks membership proofs of participation and current weight at each support endpoint. The verifier checks the eight signed frames, including native votes, their assignments, the transition recording finality and the link to the earlier state. This requires the pinned bootstrap and schedule, ordinary consensus safety and honest execution among the counted target voters. The test covers uninterrupted histories. An unavailable or late roster authorization cannot select a new authority.

## Comparing relay options

The gas totals include 14 deployments, first registration, all required daily handovers and table calls and **two** application publications. Reverted controls are separate. Prague gas includes calldata. Bytes count contract inputs, including creation code. A split uses a different relay for the last four signed frames. A replacement relay can reconstruct the next call from the receipt and the public test data. No sender acquires authority by submitting data.

| History | Route | Successful calls | Gas | Input bytes | Largest call in gas |
| --- | --- | ---: | ---: | ---: | ---: |
| Decision | Full | 59 | 158,365,218 | 843,031 | 6,048,020 |
| Decision | Reuse | 59 | 158,469,928 | 845,175 | 6,049,331 |
| Decision | Full, split | 81 | 166,757,193 | 1,156,463 | 3,454,180 |
| Decision | Reuse, split | 81 | 166,869,903 | 1,158,607 | 3,454,180 |
| Departure | Full | 63 | 164,332,301 | 877,383 | 5,945,957 |
| Departure | Reuse | 63 | 164,430,820 | 879,527 | 5,945,957 |
| Departure | Full, split | 86 | 173,109,111 | 1,205,027 | 3,451,435 |
| Departure | Reuse, split | 86 | 173,211,630 | 1,207,171 | 3,451,435 |

Each run withheld public application roots during the intervening roster handovers. The application heights were 5776 then 5800 for the decision and 5768 then 6056 for the departure. The direct reuse paths repeated on two fresh chains. Across all ten runs the [audit](audit.py) checked 881 receipts and inputs, 90 preparations with a different finishing sender, 225 recorded support results and 20 published observations. The repeat comparison excludes local block timestamps and resulting block hashes. Local mining can move the clock a second during setup. Charges, calls, topics, sender sequence, native decisions and publication bytes must match.

## Reproduce offline

Use the verified hidden runner, the pinned dependencies, fixed [build inputs](../r20_catchup/README.md), the generated 1,024-member V39 lab, a new output directory and the two public synthetic archives. Work only on disposable chain 31337 with the lab's existing account and gas limits. The following example runs one route. Set `$Name` to `action-c` or `turn-d`. The build path must be fresh for each profile. Choose a fresh case directory for each call to the replay.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small39.build $Template $Build $Name
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small39.replay "$Archive/$Name" $Build $Case $Name
```

Add `--full` to install full weights at the final change, `--split` for the four-frame relay exchange or both flags. The verifier receives the same ordered public keys and accounts for either table method. No live service, signatures, release changes or external calls are required.

The audit checks the SHA-256 digests of the [recorded runs](runs.json) before reading their inputs. Point `$Archive` at the parent of both sealed native directories and `$Runs` at the parent of the original build and run folders. Use these commands for the original closed receipts. [Twenty altered readouts](controls.py) must fail independently of the contract tests.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small39.audit $Archive $Runs
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_small39.controls $Archive $Runs
```

All source transactions used test balances. These local receipts establish neither public Ethereum finality nor asset settlement.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
