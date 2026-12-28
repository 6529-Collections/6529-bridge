# Ethereum state reads with evidence from six Validators

A test wallet had 25,663 TDH. Its validator still had a voting weight of one. An application that used the voting weight would have returned the wrong answer about the wallet.

We ran six instances of the Validator on a local network and asked each for a checkpoint and up to four records at the same block. We added a second signature from each seat using the experimental Ethereum hash signature implementation. A local Ethereum contract checked the signatures and the link to its last accepted checkpoint.

The bridge experiments below use disposable keys and synthetic state on one machine. They run on a local EVM with chain ID 31337. The [Sepolia relay](recovery.md) used a different source and reader.

## Read one block consistently

The source for the block tests was Validator `c11947b582b7626466d4e1b94cc23483ed28ecf3`. Its local export requires `VALIDATOR_FINALIZED_RECORD=1` at startup. It authenticates a loopback read. It adds no public route and gives the consumer no signing authority. This is a development build. The released client does not supply that command.

The [local reader](../../tools/r19/local_record.py) requests all keys in one call. It checks the expected network, the signed header's block root, the state commitment and the membership of every returned value. The Validator checks absence. The reader leaves an absent value unavailable. It never substitutes zero.

Two consecutive calls initially exceeded the Validator's one-read-per-second limit. Six workers missed the requested checkpoint and stopped before signing. Each reader now spaces its calls, retries temporary failures within one deadline and discards a response from a later epoch. When the day changes it requests the whole set again.

The [three sample responses](../../fixtures/r19/local-record) show the distinction between a balance and voting weight.

| Block height | Applied day | Wallet TDH | Voting weight | Weight based on day |
| ---: | ---: | ---: | ---: | ---: |
| 16 | Unavailable | Unavailable | 1 | 20745 |
| 24 | 20746 | 25,663 | 1 | 20745 |
| 63 | 20746 | 25,663 | 25,663 | 20746 |

The wallet proof requires the daily wallet list as well as the block export. We [rebuilt that list](../../checked_schedule/run_block_wallet.py) using the synthetic input and devnet wallet mapping. The contract checks the opening against the root in the block. Anyone serving a real user would need a reliable source for that opening.

## Follow successive checkpoints

The [checkpoint contract](../../test/r19/sepolia/ValidatorWindow.sol) starts from a separately recorded hash. It commits to the network, an already finalized block, its height and epoch, the test clock and six pairs of public keys. It contains no future scores or headers.

Every eight epochs the contract checks a native BLS proposer signature. Four consecutive state proofs open the Finality record at two-epoch intervals and lead back to the last accepted root. All six workers also sign the new record and previous root for this contract and starting hash. A signer reserves one position before it signs. A missed position cannot serve a later checkpoint.

The [reader](../../test/r19/sepolia/WindowReader.sol) uses only the last accepted block. It rejects a proof from an earlier or later root, even if the score stayed the same. The checkpoint contract rejects a second submission. A new reader can look up the same result again.

This test trusts the initial roster and the workers' local views of finality. The proposer signature alone cannot establish how the committee voted. The contract does not run the chain's consensus or execution rules. The test schedule covers earlier rules. It cannot activate Rule 19.

## Change one person's NIC twice

We started a separate six-node network with six synthetic identities. One rater gave a second identity 31 NIC in the starting import. The same rater then changed the score to 27 and later to 36, using the Validator's `identity rate` and `identity submit` commands.

The first attempt stopped before submission. The command compared the draft's expiry in the devnet's simulated October with the computer's December date. For this test we used a separate CLI build that checked expiry against the running devnet's protocol clock. The six running nodes kept the original block test build. They finalized the changes in blocks 1,867 and 1,893. Those heights come from the Validator's transaction status. The fixtures below prove subsequent state, not transaction inclusion.

The two relays used the same observations and separate test keys. Each started at epoch 186, before the changes. The [paired replay](../../tools/r19/block_readings_test.py) checks that the headers, proposals, links and readings match byte for byte. The two enrollment hashes and all six signing keys differ. Both local EVM readers returned the same principal and one rater throughout.

| Checkpoint epoch | Block height | Rule | NIC |
| ---: | ---: | ---: | ---: |
| 194 | 1,551 | 6 | 31 |
| 202 | 1,615 | 6 | 31 |
| 210 | 1,679 | 6 | 31 |
| 218 | 1,743 | 7 | 31 |
| 226 | 1,807 | 7 | 31 |
| 234 | 1,871 | 7 | 27 |
| 242 | 1,935 | 7 | 36 |
| 250 | 1,999 | 7 | 36 |

The [contract tests](../../test/r19/sepolia/ValidatorNic.t.sol) reject a previous reading even when the score has stayed the same. They also reject submissions out of sequence, signatures from the other enrollment and any read before the first accepted update.

On the accelerated clock a new sample came every 128 seconds. From the last local checkpoint observation to a successful contract read, the Python relay took 38.17 to 168.01 seconds, with a median of 55.72. The native signer took 0.28 to 0.63 seconds, with a median of 0.49. One Python update ran longer than a sampling interval. The collectors kept the next checkpoint and the relay caught up in order. After all six signatures were available, the median time to read was about 0.11 seconds in both runs.

From the end of each submission command to the native relay's first changed reading, approximately 44 and 123 seconds elapsed. A real service would also have to wait for the destination to finalize. All times above measure one machine with different disposable keys.

## Follow a wallet across days

At epoch 86 we recorded the first root. The next eight samples covered epochs 94 through 150 under Rules 3 through 5. The first three showed 27,272 TDH. The next four showed 27,919. The last showed 28,746. The contract checked 32 links, eight proposals and 48 hash signatures.

We enrolled fresh keys at epoch 160 on the same network. The native leanVM library signed the next eight samples. The Python reference checked each signature before the relay sent it. The first two samples showed 28,746 TDH. The next five showed 29,581. The last showed 30,411. This run crossed Rules 5, 6 and 7. It used a new starting hash. We did not prove a handover from the previous six signing keys.

A [separate daily test](../../test/r19/sepolia/NativeDaily.sol) started from the cycle for day 20748 on Validator `045fea33c8c455dc7f04073fa50e690288466fa9`. Each worker checked its local Validator's report against a verified daily certificate. All six members signed each of the next eight days. The contract checked the native daily BLS aggregate and six additional hash signatures on every step. Each day's basis had to equal the previous cycle. The wallet held 11,011, 11,442, 12,366, 12,552, 13,217, 13,916, 14,075 and 14,777 TDH.

The daily and block examples use different synthetic wallets. The daily example fixes the starting committee and the rule for calculating TDH. It cannot authenticate changes of committee. The [earlier key renewal test](daily-keys.md) uses a separate fixed list of days and measures a different service.

| Local Anvil replay | Deployment gas | Gas for 8 updates | Update bytes |
| --- | ---: | ---: | ---: |
| Block records with wallet readings | 4,348,324 | 6,089,547 | 158,112 |
| Next eight blocks sampled with native signers | 4,348,336 | 6,097,981 | 158,496 |
| Daily certificates | 2,792,175 | 6,329,434 | 126,496 |
| NIC with the Python signer | 4,348,336 | 6,124,983 | 159,520 |
| Same NIC changes with native signers | 4,348,348 | 6,123,697 | 159,520 |

These totals come from local Prague transaction receipts. The [cost model](settlement-window.md) also gives a lower bound for the same calldata under Amsterdam. Reading the wallet afterward used `eth_call`. No application write or Ethereum finality delay enters the totals. In each replay a second local account rebuilt update four from the signed inputs and accepted root. It spent the same gas as the first account would have spent. A backup publisher still needs all six signatures. The replay did not test an independent host.

We timed the two block runs from the last of the six local observations until a successful read from the application. The median fell from 75.84 seconds to 0.38 seconds. The two runs used different blocks. The first used a Python signer. The second used the native signer. Both required all six signatures. These times omit the wait for the source to finalize, the interval between samples and the time Ethereum would take to finalize.

## Check the two implementations

We checked the same messages using the [pinned Python reference](synchronized-standing.md) and the [leanVM Python binding](https://github.com/leanEthereum/leanVM/blob/bindings-v0.26.0/bindings/python/README.md). The [binding uses Rust on Windows](https://github.com/leanEthereum/leanVM/blob/bindings-v0.26.0/bindings/README.md). The adapter requires `py-lean-pq` 0.26.0 in a separate environment. We used the [CPython 3.12 Windows x86-64 wheel](https://pypi.org/project/py-lean-pq/0.26.0/#files) with SHA-256 `20b048537a46525bdd581ba5f7d1126128e7453966948954a9adce028281adbf`.

The [comparison](../../checked_schedule/run_lean_reference.py) covers the same 40-byte key, 40-byte message and 2,264-byte signature. The EVM test runs the pinned verifier for each share. No aggregation or Ethereum validator registration occurs. Ethereum's [transition plan](https://pq.ethereum.org/transition/) still leaves the final parameters open. The [account exercise](daily-keys.md) uses a different, stateless algorithm for control and recovery.

The separate [prover experiments](prover-scale.md) combine the same public shares in a native verifier. They also measure two builders working from a much larger synthetic roster.

## Reproduce offline

Use the bridge Python environment, Foundry and the upstream reference file named in the [signature comparison](synchronized-standing.md). The pins below came from the respective starting records, before collecting any of the eight results.

```sh
BLOCK=31d48f790060949016887a7e254845a2d00d3a5c9872b158d56ea973f39b6b0c
NATIVE=5b893d58f73593c272a825d03057271ca5447efb8c3fe6d06ba88dd38bb42fbe
DAY=44a027499eafea3d8e5f8cbcf086f9a5260e6d980384ae1f20aedfad5470594f
NIC=6a6d419ec796a6b21503c85fa5f90597dca71458559a54233aba4079ca997007
PAIRED=f264fef2dbfaf0c230acff89b680d1d0ae2470e4d77f9a77623a5ec80cf91c2c
python -B -m tools.r19.validator_window "$REF" fixtures/r19/block-nic.abi "$NIC"
python -B -m tools.r19.validator_window "$REF" fixtures/r19/block-nic-native.abi "$PAIRED"
python -B -m tools.r19.validator_window "$REF" fixtures/r19/block-tdh.abi "$BLOCK"
python -B -m tools.r19.validator_window "$REF" fixtures/r19/block-tdh-native.abi "$NATIVE"
python -B -m tools.r19.native_daily "$REF" "$DAY"
python -B -m unittest tools.r19.local_record_test tools.r19.block_readings_test
forge test --offline -j 2 --match-contract ValidatorWindowTest
forge test --offline -j 2 --match-contract ValidatorNicTest
python -B -m tools.r19.window_cost nic "$NIC" --standby 4
python -B -m tools.r19.window_cost nic-native "$PAIRED" --standby 4
forge test --offline -j 2 --match-contract ValidatorNativeSignerTest
forge test --offline -j 2 --match-contract NativeDailyTest
python -B -m tools.r19.window_cost tdh "$BLOCK" --standby 4
python -B -m tools.r19.window_cost tdh-native "$NATIVE" --standby 4
python -B -m tools.r19.window_cost daily "$DAY" --standby 4
```

To check a second version of the EVM verifier, use the creation bytes from the [EIP-8483 draft comparison](../../fixtures/r19/lean-xmss). The test checks the signatures in this experiment. Their messages differ from the ones Ethereum uses to register a key.

```sh
python -B -m checked_schedule.run_lean_reference --draft window fixtures/r19/block-tdh.abi "$BLOCK"
python -B -m checked_schedule.run_lean_reference --draft window fixtures/r19/block-nic.abi "$NIC"
python -B -m checked_schedule.run_lean_reference --draft window fixtures/r19/block-nic-native.abi "$PAIRED"
python -B -m checked_schedule.run_lean_reference --draft native-daily "$DAY"
python -B -m unittest tools.r19.draft_verifier_test
```

With the optional native binding in the Python environment, run

```sh
python -B -m checked_schedule.run_lean_reference window fixtures/r19/block-tdh.abi "$BLOCK"
python -B -m checked_schedule.run_lean_reference window fixtures/r19/block-nic.abi "$NIC"
python -B -m checked_schedule.run_lean_reference window fixtures/r19/block-nic-native.abi "$PAIRED"
python -B -m checked_schedule.run_lean_reference native-daily "$DAY"
python -B -m unittest checked_schedule.run_lean_reference_test
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
