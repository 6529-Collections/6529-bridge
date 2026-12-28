# Cost of checking raw SHS signatures

For 13,796 synthetic voters, the local EVM checked 13,812 synchronized hash signatures (SHS) in 264 calls. The calls used **33,042,080 calldata bytes and 1,317,066,800 gas**. Every call reached the Prague minimum charge for its input. A faster verifier alone would leave that charge unchanged for these bytes.

## What a successful call establishes

The [fixture reader](fixture.py) checks each external file against a fixed SHA-256 digest. It reconstructs the eight assignments of voters, the proposer and randomness duties, the identity, the message and the leaf number. It checks that every duty has a distinct public key in the file. These synthetic assignments use two bits for the leaf, 30 seconds per slot and 240 seconds per epoch.

The [benchmark contract](RawSignatures.sol) checks a group within one slot. It derives the role from the row position, recomputes the identity and duty message, and derives the expected leaf from the slot. [NativeShs](../../test/r19/shs/NativeShs.sol) checks the physical leaf index and calls the [pinned leanXMSS verifier](../../fixtures/r19/lean-xmss/README.md) on each original signature. The caller supplies the public keys.

**The EVM does not authenticate roster membership, weights, key registration or committee assignment here.** It stores no progress and cannot determine that the caller supplied every group. The offline audit checks coverage. No result establishes native consensus, finality, a state claim or authority over assets. The bridge would need those checks separately. This experiment makes no claim about key management or the security of the signature scheme.

## Measurements

Each row covers one synthetic epoch. Each voter casts one vote. Eight proposal signatures and eight randomness signatures account for the other 16 duties. The table excludes deployment.

| Voters | Duties | Calls | Input bytes | Receipt gas | Busiest slot gas |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 401 | 417 | 8 | 997,728 | 39,754,410 | 5,052,590 |
| 1,000 | 1,016 | 24 | 2,431,328 | 96,968,930 | 12,124,270 |
| 2,000 | 2,016 | 40 | 4,823,200 | 192,264,490 | 24,036,410 |
| 4,096 | 4,112 | 80 | 9,837,376 | 392,134,120 | 49,021,670 |
| 13,796 | 13,812 | 264 | 33,042,080 | 1,317,066,800 | 164,695,000 |

A single deployment of the three contracts used 4,296 input bytes and 886,559 gas. Including this shared setup, each of the two runs used **51,136,008 bytes and 2,039,075,309 gas**. The runs agreed on all 416 verification calls and 21,373 duties. The largest call used 126,788 bytes and 5,055,470 gas under the test limits of 128,000 bytes and 16 million gas.

For each verification call the receipt charge equaled 21,000 plus 10 per zero byte and 40 per nonzero byte. The execution counter in the report covers work inside the checker. Adding it to the receipt would double count execution. The wall times include local simulation and receipt collection. They cannot predict public inclusion, fees or finality.

## Run the checks without the archive

From the repository root, use Python 3.12 and the [locked dependencies](../../requirements.lock). The tests check the duty transcript, batch boundaries, ABI, control requests and receipt arithmetic. They need no external data files, node, compiler or keys. They do not verify signatures.

```sh
python -B -m unittest -v research.raw_signatures.test_cost
```

## Inputs for a complete replay

The synthetic scale archive and its metadata remain separate from the repository. The [input pins](fixture.py) require these exact files. The runner neither downloads data nor generates signatures.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `n401-b2.bin` | 996,213 | `f7c4105462c342fe3aaf6a55201eb263333deee9508bd1dee5f5aa6fb1c08746` |
| `n1000-b2.bin` | 2,427,224 | `34c535b106db4546ca1d08ea6013228e38c5103c05620c4a14036e3d24448a95` |
| `n2000-b2.bin` | 4,816,224 | `ae2403a71f2c22ddd0276e8ac6a6dda39c5916503455982e98ec2a364318ad1e` |
| `n4096-b2.bin` | 9,823,568 | `0cd80e7124b0283255bc29c5c5b92e9ee74670964ca607e208d225c0cfa14c13` |
| `n13796-b2.bin` | 32,996,868 | `58f1cf78686bd30634bc33fd8cd47ca9a72378d9a74bf732a8785e8dbcaeb9e8` |

The SHA-256 of `native-shs-capacity-1223.json` is `54d2350e5278fe974675c5ad8a4a3e85052c4ce0cf7c243ba5d2db3abea0b224`. Keep its original bytes.

Each 2,389-byte row contains the role (1 byte), slot (8), voter index (4), identity (32), public key (40), duty message (40) and signature (2,264). Integers use big-endian order. Slots 8 through 15 each end with one proposal and one randomness duty. The first four signature bytes encode the physical leaf. The expected leaf runs from zero through three twice. The duty message also binds the absolute slot.

## Reproduce the local measurements

Use Foundry 1.7.1 with the cached Solidity 0.8.37 compiler and the repository [build settings](../../foundry.toml). Replace `DATA` with the directory holding the five binaries and `META` with the metadata file path. Use fresh directories for `OUT`, `CACHE`, `FIRST` and `SECOND`. The runner creates each results directory and refuses to overwrite it.

```sh
forge fmt --check research/raw_signatures/RawSignatures.sol
forge build --offline -j 2 --out OUT --cache-path CACHE research/raw_signatures/RawSignatures.sol
python -B -m research.raw_signatures.run --data DATA --metadata META --artifact OUT/RawSignatures.sol/RawSignatures.json --output FIRST
python -B -m research.raw_signatures.run --data DATA --metadata META --artifact OUT/RawSignatures.sol/RawSignatures.json --output SECOND
```

The [runner](run.py) starts and stops a local Anvil process on chain 31337 with Prague rules, zero fees and no funded accounts. It accepts no RPC endpoint. The [local driver](local.py) pins the deployment input and the leanXMSS runtime. It alternates two local sender labels. One previews each group and the other delivers the same bytes. Each call carries up to 53 complete rows within a single slot.

Each sender previews 12 [rejection cases](controls.py) per file. These include a wrong slot with the same leaf, a changed physical leaf and changes to the public key, duty message and signature. The runner expects 120 refusals per run. It sends none of those cases for inclusion.

Each result directory contains `report.json` and one `n<VOTERS>.json` file per input. To recheck existing results, use only the following command with the five binaries and two result directories.

```sh
python -B -m research.raw_signatures.audit --data DATA --first FIRST --second SECOND
```

The [audit](audit.py) compares the two saved runs excluding timings. It rebuilds each ABI payload, checks byte coverage and per-slot signature digests, and recomputes the calldata charges and totals. It reads local files only. The original EVM runs supply the evidence of signature acceptance.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
