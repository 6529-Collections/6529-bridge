# Building the 2,000-seat and 4,096-seat readers

[The generator](build.py) builds separate versions of the [1,000-seat reader](../thousand_link/README.md). Each version accepts one roster size. Both use the same public methods and the same sequence of checks from the finalized block at slot 264 to the selected block at 296. The contract reports 296 only after it verifies all the evidence through slot 320.

## Reproduce the builds

Use the [repository setup](../../docs/testing/approach.md#reproduce) with Python 3.12, Foundry 1.7.1 and Solidity 0.8.37. Set `WORK` to a writable directory outside the checkout. Its `2000` and `4096` subdirectories must be new. From the repository root, run this in a POSIX shell.

```sh
python -B - <<'PY'
from pathlib import Path
from os import environ
from research.many_link.build import build
from research.many_link.check import test_build

for size in (2000, 4096):
    dest = Path(environ["WORK"]) / str(size)
    print(build(dest, size))
    test_build(dest, size)
PY
```

The build checks the [source hashes](sources.json) before transforming the reader. It leaves the checkout unchanged. Each printed directory contains `ManyLink.sol/ManyLink.json`. The generated Solidity files are in `research/many_link` under each new build directory.

The [tests](check.py) compare the body and header commitments with an independent encoder, reject duplicate and unordered voters, and check every position in the table of active weights. They use test bytes. Full signature verification and gas measurement require a signed replay.

## Effect of roster size

| Seats | Reader version | Voters in a full slot | Bitmap bytes | Maximum signatures per call |
| ---: | ---: | ---: | ---: | ---: |
| 2,000 | 10 | 250 | 250 | 46 |
| 4,096 | 11 | 512 | 512 | 39 |

The constructor checks the authorized roster root, exact seat count and number of enrolled pages. The reader obtains the active weights from the old verifier's authenticated roster. Each eight-byte value uses big-endian order. An inactive seat contributes zero. The trial requires all seats to be active.

A single grouped vote covers all committees assigned to the same slot. The bitmap identifies each voter once. Every slice repeats the ordered indices and hashes for the whole group. The verifier checks the matching raw signatures before it permits a successor. Start with 32 signatures per call and check the 125,000-byte limit again when adding a state claim.

Use the [matching prefix](../many_prefix/build.py) and [role verifier](../many_roles/README.md). Check the [signed inputs](../many_input/README.md) for each size. The generated source uses `ThousandDuties` for its interface. The actual deployment must use the matching larger role verifier. Independently check the network, initial source state and deployed code. The bootstrap hash uses the domain `6529.ManyLink.v1`, the prefix plan, the role manifest and the code hashes of the prefix and role verifiers.

These synthetic trials retain the [source execution assumptions](../thousand_link/README.md#assumptions). A successful build establishes neither enrollment nor finality.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
