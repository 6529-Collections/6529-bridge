# What Sepolia finalized

The bridge stored a checkpoint for each of the three NIC scores in the [recovery trial](recovery.md). The application published two. A reader can still check all three scores against Sepolia's history.

| Verified NIC | 6529 test height | Age when the feed accepted the checkpoint | Age when the application published it |
| ---: | ---: | ---: | ---: |
| 31 | 12 | 100 seconds | [112 seconds](https://sepolia.etherscan.io/tx/0x55b0e60147ef5fbf5cf023e8f3f5dd553f08c3b3d437838f70e38e1c0d5f0f21) |
| 27 | 36 | [184 seconds](https://sepolia.etherscan.io/tx/0xc280e4c35b09655414936a2feec6f214c5e5960ca720b84c360520dacf269985) | No publication during the trial |
| 36 | 46 | 152 seconds | [164 seconds](https://sepolia.etherscan.io/tx/0x0b90be497fc32e4d37ddc7eeda4d1a33ad1c16d142bc7fc5d44e8174326580da) |

At verified Sepolia block [12,396,413](https://sepolia.etherscan.io/block/12396413), the last score was 8,276 seconds old. The application allows 180 seconds. An expired score cannot grant access. It also cannot establish that the holder's NIC fell below a threshold.

The [two-hour timing study](settlement-window.md) follows a separate sample of 120 blocks. It also verifies the committee change into period 1447 starting from an earlier trusted root and extends the execution history to block 12,396,568.

## Reproduce without a provider

Use the bridge Python environment with the pinned trie dependency. Run the following commands at the bridge root. The commands read only local files. They use no wallet.

```sh
python -B -m ethproof.sepolia_pilot
python -B -m unittest ethproof.test_sepolia ethproof.test_sepolia_receipts ethproof.test_sepolia_storage ethproof.test_sepolia_pilot
```

The [combined report](../../ethproof/sepolia_pilot.py) checks that the transaction history and contract storage lead to the same finalized block. The 16 transactions used 138,226,338 gas and cost 0.000074412545583186 Sepolia ETH. That amount includes deployment.

## How the checks fit together

1. The [light client](../../ethproof/sepolia.py) starts from a trusted beacon root at slot 11,858,112. We compared the root from [PublicNode](https://ethereum-sepolia-beacon-api.publicnode.com/eth/v1/beacon/headers/11858112) with ChainSafe and saved the [comparison](../../ethproof/sepolia/checkpoint-11858112.json.gz). The client checks the committee membership proof, participation by 461 of 512 seats, the aggregate BLS signature and the finality proof for slot 11,858,144. Under the [Gloas light client rules](https://ethereum.github.io/consensus-specs/specs/gloas/light-client/sync-protocol/) that header authenticates the execution hash for slot 11,858,143. Reconstructing the execution header gives the state and receipt roots.
2. The [receipt checker](../../ethproof/sepolia_receipts.py) follows 629 execution headers back to the first deployment. For each selected transaction it checks both trie paths at the same index. It uses cumulative gas, the preceding receipt where needed, the block base fee and the transaction fee limits to calculate costs. The logs cover 47 replayed blocks, 20 accepted checkpoints, two roster openings and two application observations. The header filters exclude the specific observation for height 36, its root and this principal from blocks 12,395,785 through 12,395,810 inclusive.
3. The [state checker](../../ethproof/sepolia_storage.py) opens the feed, application and reader accounts using the saved [state proofs](../../fixtures/r19/sepolia-state.json). We obtained these from PublicNode using [eth_getProof](https://eips.ethereum.org/EIPS/eip-1186). It compares the runtime hashes with the recorded deployments. Twelve storage openings establish the latest root and score, the clock and the three accepted state commitments. The original [Rule 19 test history](../../fixtures/r19/certified-standing.abi) supplies wallet, principal and rating proofs for those commitments.

The [application](../../test/r19/sepolia/FreshNic.sol) stores the last root in slot 0. Slot 1 packs height, scheduled time and signed rating, in that order from the low end. The [feed](../../test/r19/CheckpointReplay.sol) stores height and head in slots 2 and 3, and the finalized epoch and root in slots 9 and 10. Mapping slot 16 records each root's commitment and, four slots later, the height, native time, acceptance time and rule version.

## Repeat the checks in the Validator candidate

The development client adds two offline commands. The client receives the trusted root, slot, clock bound and expected transaction or contract separately from the witness. It reads no wallet and makes no RPC call. The test inputs stay in this repository. A public release does not include them.

Use the bridge Python environment and set `VALIDATOR` to the built candidate executable. These comparisons need no network connection.

```sh
python -B -m ethproof.sepolia_cli --compare "$VALIDATOR"
python -B -m ethproof.sepolia_cli_storage --compare "$VALIDATOR"
python -B -m ethproof.sepolia_cli --export work/receipts
python -B -m ethproof.sepolia_cli_storage --export work/accounts
```

Choose new directories for each export. The last command also prints the arguments for each account. The receipt check for the final score uses this example.

```sh
"$VALIDATOR" chain sepolia-receipt --proof work/receipts/16.json \
  --checkpoint 0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0 \
  --slot 11845632 --as-of 11858374 \
  --transaction 0x0b90be497fc32e4d37ddc7eeda4d1a33ad1c16d142bc7fc5d44e8174326580da --json
```

The client verifies a Sepolia beacon update and links the execution headers to the target block. It checks a type 2 transaction and a successful receipt at the same index. The output matched all 71 logs in the 16 receipts. A repeat read returned the original result. Eleven inconsistent examples gave no output, including a different checkpoint, a missing committee update and mismatched proof paths.

The storage command checks the block directly committed by its beacon update, with a different clock bound for this earlier capture. It reproduced three code hashes and 12 storage words at 12,396,413. It rejected 13 different inputs, including wrong addresses, slots and values. The bridge interprets these words and applies the expiry rule. The generic Validator command has no NIC policy.

## What remains trusted

This check relies on the pinned starting root, the Sepolia fork schedule, the sync committee assumption and Ethereum execution validity. It covers one update in one committee period. The root comparison gives provenance. It cannot supply an enduring checkpoint renewal policy. The Ethereum signature in this proof is BLS. The separate [hash signature tests](hash-checkpoints.md) do not change that fact.

The pilot used synthetic Rule 19 blocks and a fixed publisher. Its source keys and clock are test inputs. Execution on Sepolia establishes what the contracts recorded. It cannot authorize a production route, prove the live 6529chain roster or show the first moment a provider reported finality.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
