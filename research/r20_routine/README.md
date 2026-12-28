# Routine state updates on two signed histories

The [replay](replay.py) starts a fresh local chain for each schedule. It authenticates 19 changes from genesis and publishes slot 5448. The measured interval then runs for two source days through slot 6024. Both days require a handover with updated weights. Slot 6064 is a separate observation after a further 40 slots.

Each [offline prediction](../r20_routine_input/report.py) uses a prefix ending 22 slots after the selected state. The reader verifies the previous selection, ancestry and evidence through the new terminal. The contract checks native signatures, weighted support, finality and progression. The trial compares the resulting frontier and published observations with the predicted roots, timestamps, roster, support and commitments. All participants and balances are synthetic.

## V35 on local Prague

The two histories use 300-second slots. In this calendar 24 slots take two hours and 48 slots take four. The measurements count accepted transactions during the two days, including both new weight tables. They exclude initial enrollment, catch-up through 5448, the extra sample at 6064 and separate refusal tests. Each observation uses one call for 256 seats and two calls from alternating accounts for 1,024 seats.

| Schedule | Published roots | 256 gas | 1,024 gas |
| --- | ---: | ---: | ---: |
| Every 24 slots | 24 | 213,061,195 | 438,460,586 |
| Every 48 slots | 12 | 107,126,116 | 220,492,356 |
| Shift by 8 slots | 22 | 195,592,102 | 401,670,882 |
| Shift by 16 slots | 22 | 195,479,159 | 401,971,342 |
| Miss two ordinary updates | 22 | 195,412,822 | 402,041,348 |
| Start at 5472 and keep both fixes | 3 | 27,415,303 | 56,363,044 |
| Start at 5568 and keep both fixes | 3 | 27,453,938 | 56,441,701 |
| Process only the two handovers | 0 | 18,439,619 | 38,071,231 |

The idle case keeps the public checkpoint at 5448. The contract verifies both handovers without publishing a new application root. Their transactions and calldata remain visible on the local chain. The subsequent public jump to 6064 costs 8,979,870 or 18,421,066 gas respectively. Publishing both fixes earlier brings that last step to 8,940,959 or 18,382,211 gas.

Each signed archive supplies 143 distinct transitions across 67 selected slots. Eight additional timing candidates are excluded. Four would straddle the roster fix. Four need evidence from the next day. These are limits of this narrow proof construction. The trials retain the same ordered identities and two changes of all weights. They do not establish membership changes, a production clock or public gas prices.

## Reproduction

Use the offline environment and hidden runner described for the [V35 builds](../r20_pick/README.md). Supply a sealed archive, matching build, seat count and fresh external paths for the prediction and each result. Capture output privately. The local chains use no network provider.

```powershell
$py = '../.venv/Scripts/python.exe'
python ../run.py $py -B -m research.r20_routine_input $Archive $Prediction --seats $Seats --controls
python ../run.py $py -B -m research.r20_routine $Archive $Build $Prediction $Main $Seats
python ../run.py $py -B -m research.r20_routine $Archive $Build $Prediction $Extra $Seats --mode shift8 shift16 skip sparse delayed
```

Every run records deployment, earlier history and subsequent calls. Each entry in `phases` uses zero-based boundaries into the receipt list. The link occupies `[start, after)` and installation occupies `[after, end)`. The last phase is the extra sample. Costs for refusals remain separate. The time file records prefix assembly on an already loaded archive and local simulation and mining. Its timings exclude archive download, startup, source finalization and destination finality.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
