# Ethereum verification at the SHS transition

In a local test the verifier accepted **block 296 at block 312**. [StateFacts](../../test/r19/state/StateFacts.sol) opened the raw NIC total of **36 from one rater** under the resulting state. The earlier attempt to read that state failed while block 296 was only the head. The proof also failed at the later finalized block 312. Reusing a proof requires the same authenticated root even when the score has stayed the same.

This is a synthetic projection with idle transaction sections. It tests the change of signing scheme, native voting and a preloaded record. It does not exercise a new rating, public Ethereum or a running SHS Validator network.

## Evidence used for acceptance

1. [BlsWindow](../../test/r19/shs/BlsWindow.sol) started at the pinned devnet genesis. It verified 287 signed BLS blocks. Block 264 committed the next roster and its activation slot 288. Block 280 showed 264 finalized under the old roster. No post-cutover BLS proposal entered.
2. The independently supplied [trial manifest](../../tools/r19/shs_fixture.py) bound the current network, activation, full schedule, old head, ordered grants and opening commitments. It was frozen before these duties. **The old chain authorized the next roster. The trial supplied the mapping to SHS keys separately.** The live design needs finalized native key registration before activation.
3. [TrialDuties](../../test/r19/shs/TrialDuties.sol) checked the native draws, role, position, range and message for each of 41 proposals, 41 randomness duties and 29 individual votes. The mix came from a committed opening. No BLS successor supplied a root or signature.
4. [ShsRelay](../../test/r19/shs/ShsRelay.sol) reconstructed each context, ordered vote item, sidecar descriptor, header root and idle transaction history. It counted each eligible key once per epoch, processed the native epoch change before late votes and verified the exact Finality record against every resulting block. The reference chain is linear. It assumes valid execution of the projected native state.
5. At slot 311, index 3 missed a vote worth 16,715. Epoch 38 still justified with 96,749 of 113,464. The next transition at 312 finalized epoch 37. Epoch 39 itself finalized at 328. No second threshold or extra signature enters. These six seats are a fixture.
6. The final read used the specific synthetic principal, matter 2 and the zero category under family `0704`. This is a raw record from an experimental Rule 2 projection. Production identity semantics and the rule gates on typed application calls are unchanged.

## Reference implementation cost

The [receipt runner](../../tools/r19/shs_cost.py) started a fresh Prague Anvil with chain ID 31337. It checked all 41 observed roots, mixes and history commitments, 29 vote events, six finalizations and five published results. A different account simulated each exact advance before delivery. The simulation sent no transaction. The unsuccessful duplicate did.

| Step | Transactions | Gas | Input bytes |
| --- | ---: | ---: | ---: |
| BLS verifier deployment | 1 | 9,080,021 | 43,700 |
| Old and incoming lists | 2 | 2,755,670 | 5,960 |
| Old prefix replay | 24 | 180,272,751 | 659,968 |
| SHS duties and enrollment deployment | 1 | 5,223,083 | 28,369 |
| SHS relay deployment | 1 | 4,725,678 | 23,353 |
| General fact reader deployment | 1 | 2,339,264 | 10,938 |
| All 41 successor blocks | 5 | 16,142,375 | 323,924 |
| Duplicate delivery refused | 1 | 2,246,520 | 61,668 |
| Raw NIC read | 1 | 70,992 | 1,028 |
| Wrong block refused | 1 | 63,812 | 1,028 |

The five accepted transactions covered slots 288–296, 297–304, 305–312, 313–320 and 321–328. Their published heights were 280, 288, 296, 304 and 312. Replaying every intermediate block is expensive. Use this run to compare the [direct proof of the same result](shs-link.md). The cost of signatures alone omits the rest of the work in this table.

## Repeat locally

[The test](../../test/r19/shs/ShsRelay.t.sol) consumes only the frozen synthetic fixtures. The independent receipt comparison also requires the original synthetic export `suffix-01.json` from the Validator trial. Use a new output file on each run.

```sh
forge test --offline --match-path test/r19/shs/ShsRelay.t.sol
python -B -m tools.r19.shs_cost suffix-01.json receipts.json
```

The [frame encoder](../../tools/r19/shs_frames.py) checks the prior four block headers and carries the native history frontier. Rebuild the bundle using the [accepted prefix](../../tools/r19/shs_prefix.py) and the exact original suffix.

```sh
python -B -m tools.r19.shs_frames accepted.json suffix-01.json fixtures/r19/shs/suffix-01.abi
```

| Input | SHA-256 |
| --- | --- |
| Old prefix ABI | `1347ecc8cf5b4313d4d1219dae38976f641b8ecf8d5fd94a875923e3d0d829f6` |
| Public grant manifest | `0bc3bb963ec6eabce29aa6775412cd2eaf4a0604d00fbfd1cac8dbe1db699744` |
| Native suffix | `892106e730185abaa0ef91647db43c2a716e3b10970abbb42959fa2d27041ea1` |
| SHS frame ABI | `bc0ad9dabad3245bfc006f857675b1043c48089df955cc426dbc565104bc019c` |

The [signature profile](shs-transition.md) explains the 64-position trial keys. The later [registration trial](shs-registration.md) added an experimental grant under a finalized old state. Further work includes production enrollment, arbitrary block contents and gaps, full client execution, durable one-use signing, recovery, fork choice, authority renewal and independent review.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
