# Rule 20 inputs for the V29 comparison

The [reader](source.py) checks the sealed 256f and 1024g histories. Each trial has an independent bootstrap pin, a signed block archive and a closed manifest. Both use synthetic keys and a synthetic release calendar. The histories include 256 and 1,024 validators respectively.

## What the reader checks

The 256f trial uses the [V28 pins](../r20_wide_input/pins.json). The reader checks the profile, five genesis files, initial state and 20 scheduled rules. It matches each member of the sealed manifest, checks the sequence of 6,096 blocks, reconstructs 22 daily lists and compares 759 finalization records. Both weight changes require the registration and roster openings under the old state. This comparison assumes active seats, no first-day weights and unchanged ordered identities at the two fixes.

The [body decoder](frames.py) checks the block context and body root without changing the original signed bytes. It accepts only a context, optional system records and the expected vote group. The first frame has no group. All later frames contain one complete aggregate from the preceding slot. The group still uses its old roster at midnight.

| Seats | Voters per group | Aggregate bytes | Mask bytes | Timely voters |
| ---: | ---: | ---: | ---: | ---: |
| 256 | 32 | 318 | 32 | 224 |
| 1,024 | 128 | 510 | 128 | 896 |

The mask length is a four-byte big-endian integer. The following mask uses little-endian bit order. Seven committees vote in time. Their weight must exceed two thirds of the total for these fully active trials. A vote inside a boundary block cannot count toward the step that opened that block.

The pinned 1,024-seat profile requires an initial active and total weight of 278,784,000 and zero first-day weight. Its profile and roster array have separate JSON limits of 8 and 22 MiB. Both reject duplicate fields. The smaller trial retains its original limits. The reader refuses a new trial until its [bootstrap pins](pins.py) are present. Reading the history also requires independent manifest and block archive hashes.

## Independent comparison

The [offline runner](__main__.py) checks both 256f schedules against the [complete V28 report](../r20_wide_input/README.md). The 1024g comparison uses its own manifest and both V29 schedules. Each schedule selects 19 common checkpoints, both fixes at slots 5736 and 6024, and two subsequent checkpoints. Each prediction keeps the Keccak digest of the complete encoded link, even when transport splits it across calls. Each day's account digest uses the original roster indices sorted by account and then index. The reader concatenates two-byte big-endian indices and applies Keccak-256.

| Selected after each change | Predicted V29 history SHA-256 for 256f |
| --- | --- |
| 5768 and 6056 | `8b63cc2ebd9365b9ad5e503db02a2a4c2c9233c2595d87161aeac06785ac905e` |
| 5776 and 6064 | `c29f50619c766b13ea82a0c914336762acdd373e13f545221b4192c6e29fdaf6` |

| Selected after each change | Predicted V29 history SHA-256 for 1024g |
| --- | --- |
| 5768 and 6056 | `dbe31baf0ad7d5ab1688cf5110e8aed716eded4f23564746e19665329a19d362` |
| 5776 and 6064 | `8808a1c966e96936703327b37c0ffa49da1f8902e8ae6a4a9242cb12f3c6c8fd` |

The report predicts the observation for each selected checkpoint. It relies on native execution and public key registration. It does not verify signatures, establish finality, prove a transport step or publish a result. A destination verifier must check the evidence from its own trusted bootstrap.

## Reproduce

Use the existing Python environment from the repository root. Set `$Archive256` to the sealed 256f directory and select a new output filename outside the repository and archive.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.r20_large_input.test_source -v
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_input $Archive256 --seats 256 --output ../finality/r20-large-input/v29-256.json
```

The expected report SHA-256 is `32033ef909a8c4018b321b06b1b1f657849f98262f8c82587d4e16e2865b3ed9`. For 1024g, supply its archive with `--seats 1024` and a new output file. The expected SHA-256 is `8f38c747e7489a454f1a67e375c4fd9e204d0907cb8c02d3ada97a53045cb01d`. The [unit tests](test_source.py) run without the signed archive.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
