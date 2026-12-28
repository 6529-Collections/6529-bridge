# V30 controller deployment under conditional Amsterdam rules

**This build did not deploy within the 16,000,000 gas limit.** The first 13 module deployments matched the pinned Prague return and log hashes. Transaction 14, the R20Medium creation, failed with `OutOfGasError()` and empty return data. The interpreter stopped there. It did not execute the subsequent handovers or establish an Amsterdam cost for publication.

## Reproduced boundary

The [meter](meter.py) uses the same pinned EELS revision `16898000911c1e3caa57be08509536c10ae92d3e` as the [V29 comparison](../r20_large_meter/README.md). It begins with empty contract state and only synthetic actors on chain 31337. Each zero-value call has a 16 million gas limit, the block limit is 30 million and inputs are capped at 125,000 bytes. No RPC, signing or live consensus is involved.

The 13 successful creations cost 140,178,380 Amsterdam gas before and after settlement, versus 19,912,222 Prague gas. The highest successful Amsterdam charge was 15,674,281 for Sign. The failed controller had 16,306 input bytes, nonce 13 and calldata Keccak `0xc3d6b8ccf46314c5e43607d009fb112cd305a55a2d3277a064e44d2572365aac`. Its Prague deployment cost 3,166,156. The failure record carries no measured completion cost.

The [diagnostic](review.py) checks the compiled layout and the actual constructor arguments. Successful creation would require 39 new nonzero storage slots. Bootstrap, network and first authorization contribute three. The schedule contributes 20. Both the internal frontier and the application head contribute eight each. Their continuation slots are zero at genesis.

At 1,530 gas per byte of persistent state in this interpreter, the 9,634 runtime bytes, 120 account bytes and 39 slots of 64 bytes require at least **18,742,500 gas**. This lower bound already exceeds the limit by 2,742,500 before execution. The corresponding necessary runtime ceiling is 7,841 bytes with no execution cost, or 7,318 if reserving 800,000 gas for execution. These sizing bounds do not establish that a smaller implementation would pass.

## Prague comparison

The source's signed 256-member trial has a separate internal authorization frontier and application checkpoint. The diagnostic reconstructs the 22 preparation scopes, handed-off bytes, output and event hashes against the recorded Prague trace. It checks the last selected state and the recorded hash of the additional application ancestry path. Native consensus validity and ancestry verification remain with the pinned source and verifier. This diagnostic does not independently replay the validator.

| Phase | Calls | Input bytes | Prague gas |
| --- | ---: | ---: | ---: |
| Successful setup through initial installation | 24 | 174,706 | 38,500,564 |
| 21 preparations, handovers and table updates | 63 | 1,711,548 | 255,866,022 |
| Terminal preparation | 1 | 38,308 | 6,157,006 |
| Publication from genesis to slot 6064 | 1 | 41,988 | 5,455,628 |
| Total accepted | 89 | 1,966,550 | 305,979,220 |
| Additional refusal probes | 13 | 293,556 | 21,963,018 |

Peak Prague gas was 6,167,402. The single published observation has commitment `0xf968505ebf4d6092c02146149c534bce34623947e1f8c0194439b3ecdf177147`. Its block root is `0x053f748aca1af1542b131c10a4c1ced2530b75d37bc0b650468d6c21b2c2c7f6`.

## Local reproduction

Set `R20_REVIEW_ROOT` to the external directory holding the synthetic comparison files. Place `direct30/build256` and `direct30/trial1/reuse` beside the `meter30-first` output directory. The default is the `review` subdirectory of the `R20_LAB_ROOT` evidence directory.

Use the existing lab checkout and the verified hidden Windows runner with captured streams, noninteractive stdin, and the designated short, task-only temporary directory. The fixed lab inputs are under direct30 and the output directory is meter30-first. The runner requires fresh output names. The first command intentionally exits with an error after recording the failure. Only the second command is needed to review the retained evidence.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_catchup_meter.meter jump
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_catchup_meter.review jump failure.json
```

| Evidence | SHA-256 |
| --- | --- |
| direct30/trial1/reuse/run.json | `c259bb0851aec9b7def12db92c5f0ac9c470f82aea625214cc815bc924a21a83` |
| direct30/build256/build.json | `2562c14df9d0fc84c95104f9e999c46f352b4a077971583c275b5333531580f5` |
| jump/1.json through jump/13.json concatenated in numeric order | `89f36f7d813bb056c505221b0e6df32e2b8ae8f408ad5952dea91e70a8e87118` |
| jump/failed.json | `7e903fe5770b5a3d3be5bbfd6be407368da65e66945cbbff1ece251b0e63e51d` |
| failure.json | `bed0534b5126e5358246743e09bb8838d21be517e23d79a44a11fc017efe7836` |

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
