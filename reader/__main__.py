"""Run a pinned native replay and simulate the two approved destination calls."""

import argparse
from pathlib import Path

from .codec import ZERO, check, word
from .execution import Rehearsal, TOKEN_HASH


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("replay", type=Path, help="native replay JSON from the local Rust example")
    parser.add_argument("--registries", type=Path, help="compare all eight exported authority states")
    args = parser.parse_args()
    with args.replay.open("rb") as source:
        bridge = Rehearsal(source.read(5_000_001))
    record = bridge.history
    print("Verified offline test history")
    for i, (signed, total, count) in enumerate(record.weights, 1):
        print(f"Epoch {i}  {signed}/{total} weight  {count} signatures")
    print(f"Tip 0x{record.tip.hex()}")
    print(f"State 0x{record.state.hex()}")
    if args.registries:
        for epoch, expected in enumerate(record.registries, 1):
            with (args.registries / f"registry-{epoch}.bin").open("rb") as file:
                check(file.read(len(expected) + 1) == expected, f"incorrect registry at epoch {epoch}")
        print("All eight authority states match the independent reconstruction.")
    for nonce, code, result in [(1, ZERO, b''), (2, TOKEN_HASH, word(1))]:
        effect = bridge.deliver(nonce, record.timestamp, code, result)
        print(f"Simulated delivery {nonce}  {effect.wei} wei  {effect.token_units} token units")
    print("No transactions submitted.")


if __name__ == "__main__":
    main()
