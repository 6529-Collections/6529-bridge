# Larger registered links at 200 optimizer runs

This local experiment applies the [five-contract split](../small_link/README.md) to the [signed slice readers](../slice_link/README.md) at 1,000, 2,000 and 4,096 seats. It uses the repository compiler settings throughout. The first split used one optimizer run to limit code size. Rebuilding that same source at 200 runs grew the main creation input by 530 bytes. All three builds still fit under the 49,152-byte creation limit.

## Measured sizes

| Seats | Role pages | Participation bytes | Main creation with arguments | Main runtime | Largest helper runtime |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 25 | 125 | 44,995 | 6,708 | 9,304 |
| 2,000 | 50 | 250 | 45,393 | 6,708 | 9,304 |
| 4,096 | 103 | 512 | 45,401 | 6,708 | 9,304 |

All sizes count bytes. Each build's largest helper is StartCheck. At the rehearsal rate of 1,530 gas per state byte, its runtime and 120 account bytes require 14,418,720 gas for state. Execution costs extra. The build report assumes nine new storage slots for the main controller and zero for each helper. Only a complete replay in the target interpreter can establish the total gas used by each transaction.

## Eligible voting weight

The [generator](build.py) checks the original signed-slice source digest for each width before splitting it. The larger readers use the active weight table from the authenticated prefix. Each record is an unsigned eight-byte big-endian weight. Both the parent check and frame projection check the full table length and bound every index. The helper name `ThousandOpenings` stays the same across builds for the [installer](../small_link/__init__.py). Each build uses its own roster width, module runtime hashes and reader version.

The role page size is 40 and the vote page size is 32. At 4,096 seats, the last role page has 16 entries. The first frame has 511 included voters and each later frame has 512. The voter assignments, duty signatures, history and native finality checks come from the original [bounded profile](../many_link/README.md).

## Repeat locally

Use the [repository setup](../../README.md) with Solidity 0.8.37 and Foundry 1.7.1. Give the build and result files a dedicated external parent directory. Replace BUILD with a new directory, SEATS with one of the three counts above, and RESULT with a fresh JSON path.

```sh
python -B -m research.small_many_link.build BUILD SEATS
python -B -m research.small_link.check BUILD RESULT
```

Check `BUILD/sizes.json` for byte counts and state gas estimates. The [module test](../small_link/check.py) deploys four stateless helpers on a fresh local Prague chain. It then simulates the controller constructor with one wrong helper address at a time. All twelve substitutions across the three builds reverted before reading the duty contract. These checks do not exercise enrollment or deliver the signed update.

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
