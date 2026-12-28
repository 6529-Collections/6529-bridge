# Fresh NIC ratings on Sepolia

The [next trial](recovery.md) gives each validator its own process and checks what happens when the relay stops during a rating change.

An Ethereum application responded to two new ratings while a 6529 devnet produced blocks. A test wallet started with 31 NIC. A second wallet lowered the rating to 28 and then raised it to 34. An Ethereum contract checked whether the first wallet met a threshold of 31 after each change.

| 6529 height | NIC | Qualifies | Sepolia receipt |
| --- | ---: | --- | --- |
| 12 | 31 | Yes | [12,395,623](https://sepolia.etherscan.io/tx/0x07def73a8a80ef043f4338ac9ee86ef066bfaf23c6f50878b0908340df85f07f) |
| 20 | 28 | No | [12,395,628](https://sepolia.etherscan.io/tx/0x95ce98cb591eb7fa32d942c5d49919f7b194fb2966d52668693294bd9aa338be) |
| 30 | 34 | Yes | [12,395,634](https://sepolia.etherscan.io/tx/0x24b040149c2072fa175c717701a3e8ef9931a4566d0a191065210eb11a9f83d2) |

The source used the validator's test network and synthetic keys. The experiment ran a single branch on one machine. No real identity, asset or production network took part.

## Update latency

Each column measures elapsed wall time from the local rating request. The producer took about eight seconds per slot. Each slot advanced the test clock by one hour. These timings apply only to this clock and roster.

| Change | Included on 6529 | Final on 6529 | Verifiable on Sepolia | Read from the app |
| --- | ---: | ---: | ---: | ---: |
| 31 to 28 | 7.9 s | 71.9 s | 97.7 s | 108.0 s |
| 28 to 34 | 8.0 s | 72.0 s | 88.2 s | 125.9 s |

The verifier accepted the [first update](https://sepolia.etherscan.io/tx/0x0bae33dd4a2d4a5d3f18c22a6e3ad673dd75a390952a039e04d2a0d10f4d1ba1) and the [second update](https://sepolia.etherscan.io/tx/0x4b2f4bfe47abdca46b26d77c214c2a192cb239a22832947a141fd74ec568d3a8) at the end of separate batches. We timed the first successful checkpoint read after each receipt. We then timed the first result from the application after its own transaction. Both measurements include polling and RPC delay.

Two Sepolia providers first reported both records as finalized at block 12,395,645. That took 18 minutes 36 seconds from the first request and 17 minutes 16 seconds from the second. We sampled both providers about every 12 seconds. The two transactions reached finality in the same poll.

## Publication cost

| Work | Transactions | Gas used |
| --- | ---: | ---: |
| Deploy the feed and application, including its identity reader | 2 | 46,203,586 |
| Open two rosters and relay 31 signed blocks | 10 | 62,800,417 |
| Check and store three ratings | 3 | 746,644 |
| Total | 15 | 109,750,647 |

The receipts total 0.000065856112889044 Sepolia ETH. The paid relay stopped after slot 462. The producer and observer ran through slot 590, agreeing on all 159 blocks over 21 minutes. Both then stopped. The cost of a shared feed depends on block frequency and roster size. Reading a stored result off chain requires no transaction.

## How it works

The [producer](../../checked_schedule/stream.rs) starts from the same [checked schedule](../../checked_schedule/README.md) and trusted parent as the first pilot. One process runs all six test signers. It takes rating requests from files and submits signed RatingSet transactions. The two requests arrived after slots 443 and 453. The validator included them in slots 444 and 454. Votes finalized those checkpoints at slots 452 and 462.

A separate [observer](../../checked_schedule/observer.rs) reconstructs the parent and applies the raw signed blocks to its own state. Both processes use the same validator implementation. The [encoder](../../tools/r19/stream.py) waits for matching roots, heights and finality before preparing batches. The testnet operator ran a separate relay with a fixed gas budget.

The [Sepolia feed](https://sepolia.etherscan.io/address/0xff82e74a28c8a0f0d285cfb9088ad2a95bf3188d) uses a fixed publisher because anyone can reproduce the test keys. The publisher chooses which branch to deliver and can stop delivery. The [verifier](../../test/r19/sepolia/SepoliaStream.sol) still checks signatures, voting weight and checkpoint finality. It has no list of future block roots.

The [application](https://sepolia.etherscan.io/address/0x302eb455c6cb2ff1b54e4b194d44ef64e0322445) checks the wallet binding, active principal and NIC proof against the latest accepted checkpoint. Anyone can submit the proof. The application rejects a prior height. Its `atTip()` read fails between a checkpoint change and the next proof, including when a rating stays the same. The encoder publishes observations only for the initial rating and subsequent changes. A stopped feed can leave its last answer readable indefinitely. A real application needs an age limit and a policy for outages.

## Reproduce offline

Use the pinned [validator](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318) with its Cargo dependencies cached. Use Rust 1.96.0 and the repository's Foundry and Python setup. From the bridge root choose a new output directory and replace `CHECKOUT` with the local validator path.

```sh
python -B checked_schedule/run_stream.py CHECKOUT work/stream-example --last 462 --interval-ms 0 --change 444 28 --change 454 34
forge build --offline --no-cache -j 2 --out work/stream-out test/r19/sepolia/SepoliaStream.sol
python -B -m tools.r19.stream work/stream-example 0xff82e74a28c8a0f0d285cfb9088ad2a95bf3188d --last 462
python -B -m unittest tools.r19.stream_test
forge test --offline -j 2 --match-contract SepoliaStreamTest
```

The zero interval removes the waits. The commands regenerate the unsigned inputs for all 15 transactions without connecting to Ethereum. The Solidity tests use the original history to exercise the publisher restriction and the change of checkpoint.

For interactive operation, omit the changes and use `--interval-ms 8000`. The producer accepts a file named `nic-444.txt` for slot 444. Write a decimal rating from 1 through 40 to a temporary file and rename it into the output directory before that slot begins. Choose a different value from the current rating. Use a later slot for each new request. Omit `--last` on the producer for a continuous run and create an empty `STOP` file in the output directory to end it. The observer checks the remaining blocks before exiting. The encoder still requires an explicit ending slot.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
