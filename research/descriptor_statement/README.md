# What the Ethereum verifier can reconstruct for leanVM

These tests ask a local Ethereum contract to construct the exact statement that a separate Rust proof verifier checks. The contract verifies the old BLS history, the synthetic handover and role enrollment, then reconstructs the ordered frames of the proposed SHS update. **It does not verify a leanVM proof, publish a checkpoint or confer authority over any claim.** The off-chain result cannot replace an Ethereum verification step.

The inputs come from Trials 05, 06 and 07. All three use projected blocks 312 through 320, one omitted duty at 311, and the same root at 296 as the [direct reference](../thousand_delivery/README.md) for each corresponding trial. The tests include both the eligibility and voting weight calculation. They separate the last votes at the boundary from the weight already counted.

## Proof contents

The [indexed reader](../descriptor_keys/README.md) reconstructs each duty's key, message and index. The [faster reader](../descriptor_speed/README.md) uses a different table lookup and produces the same public digest. Both need an authenticated mapping of keys to the original duties.

The [grant reader](GrantKeys.sol) takes a different approach. The contract checks role membership and the ordered group of voters. It binds the proposal, randomness and vote digests, then [assembles](GrantRequest.sol) the request with the role assignment and configuration. The matching guest checks the ordered grant and derives individual messages. Each method commits the physical leaf, including the detached proposal. These are distinct programs. Their proof files and verifier parameters cannot be interchanged.

The calculator accepts a request for a changed proposal signature digest. That produces a different public input. The pinned offline checker must refuse the original proof against that input and must accept it against the original input. Neither the calculator nor its receipt says that a signature verified. The separate proof checks still need a verifier on the destination.

## Results

Each successful request starts from the corresponding installed roles and uses two local senders. The table counts the start and all extensions, including transaction overhead. It excludes predecessor verification, enrollment, setup, refusal controls and the external proof. The last column counts the zero and nonzero bytes of the proof package at the Prague transaction floor. It excludes base gas and ABI framing. The floor sets a minimum for a transaction. Do not add it to execution gas for the same call.

| Seats | Method | Frames per extension | Calls | Request gas | Input bytes | Proof data floor |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1,000 | Indexed | 5 | 3 | 15,821,801 | 66,188 | 8,102,860 |
| 1,000 | Faster lookup | 9 | 2 | 9,339,097 | 62,696 | 8,102,860 |
| 1,000 | Grant | 9 | 2 | 9,169,847 | 62,696 | 8,406,340 |
| 2,000 | Indexed | 4 | 4 | 30,265,713 | 106,320 | 8,807,470 |
| 2,000 | Faster lookup | 5 | 3 | 17,266,921 | 102,700 | 8,807,470 |
| 2,000 | Grant | 9 | 2 | 16,670,777 | 99,080 | 8,642,940 |
| 4,096 | Indexed | 2 | 6 | 62,194,141 | 190,808 | 25,228,250 |
| 4,096 | Faster lookup | 4 | 4 | 34,564,430 | 183,056 | 25,228,250 |
| 4,096 | Grant | 4 | 4 | 33,641,441 | 183,056 | 40,582,450 |

At 4,096 seats, the grant calculation saved 922,989 gas over the faster lookup. It required five proof segments instead of three. That change added 15,354,200 gas to the proof data floor. The cost of making a request alone is a poor basis for choosing a proof system.

## Reproduction

Run from the checkout root with the project Python dependencies, cached Solidity 0.8.37, Foundry 1.7.1 and fresh local output paths. These checks need no external witnesses.

```text
python -B -m unittest -v research.descriptor_statement.test_profiles
forge fmt --check research/descriptor_statement
forge build --offline -j 2 research/descriptor_statement/GrantRequest.sol --out work/descriptor-out --cache-path work/descriptor-cache
```

For the complete local experiment, supply the matching sealed trial directory, [predecessor build](../short_prefix/README.md), height 279 companion, [indexed roles](../descriptor_keys/README.md) build and the original ThousandOpenings or ManyOpenings artifact directory. Use the reference file for the same population from the off-chain indexed proof experiment. For the grant variant provide its second reference as well. The exact file hashes are part of [expected.py](expected.py) and [grant.py](grant.py). The program checks the bytecode hashes. The [separate checker](offline.py) verifies the executable and proof digests before invocation. The checker and proof are external inputs.

Substitute paths for the uppercase arguments below. Choose a fresh RUN directory. The example is the 1,000-seat grant experiment. Use the matching population and batch size in the table for other rows. For an indexed row select `--mode indexed`, or `--mode fast` for the faster table, and omit both `--grant` and its argument. Both use the same indexed proof. At 4,096 seats, supply the appropriate segmented verifier and whole ordered bundle. Keep all controls on.

```text
python -B -m research.descriptor_statement ARCHIVE PREFIX COMPANION ROLES OPENINGS work/descriptor-out EXPECTED RUN --seats 1000 --batch 9 --mode grant --grant GRANT --controls
python -B -m research.descriptor_statement.offline RUN CHECKER PROOF
```

The first command runs a disposable Prague EVM with chain ID 31337, records each accepted and refused transaction and writes two public inputs. The second checks every transaction against the input log, runs both proof comparisons and creates `checked.json` once. A missing external file is an incomplete experiment. The proof and archive inputs remain outside this checkout.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
