# Replaying the two-day weight change

Use a sealed synthetic package with the [recorded input hashes](day2_receipt.json). The first roster has six active keys. One native daily item at slot 240 changes their weights for the next day. The old electorate finalizes slot 264 at 280, before the first new duty at 288. The test uses native rules 1 and 2 on a synthetic clock. The full reader's version number is 20. This trial makes no claim about a Rule 20 transaction or an asset action.

## Run locally

Use the [full replay prerequisites](README.md). Start from the repository root with the project Python environment. Keep all outputs local. On Windows run through the verified hidden launcher and capture both output streams. Use the sealed input directory as `SEALED`. Choose a new external directory for `WORK` on a volume with more than 19 GiB free.

```text
python -B -m research.r20_native.compare_day2 SEALED --build WORK
```

To reuse the matching compiled artifacts, pass the exact output directory.

```text
python -B -m research.r20_native.compare_day2 SEALED --artifacts WORK/work/foundry-out
```

The command prints one JSON report on standard output. The build log goes to standard error. The test uses a fresh local chain with ID 31337. It checks all input hashes and the exact bytes of the native daily item. It then verifies the signed blocks in order. It compares the randomness mix and both checkpoint pairs after every block. It also compares 91 finality values with the replayed state and verifies the 17 available proofs at the exact blocks that first record finality.

The receipt count includes two deployments, two roster calls and 344 single-block calls. Gas for the three refused submissions appears separately. Each affected call must revert. The synthetic comparison assumes native state execution and relies on the separate handover reader to verify the contents of the new registration record.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
