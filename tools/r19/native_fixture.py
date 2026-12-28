"""Make the native relay's small public regression fixture from a synthetic export."""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode

from reader.codec import check
from . import native_relay as wire
from .block_readings import WALLET_READ
from .native_delivery import load, raw, facts, openings

FIRST = bytes.fromhex("e2d18d5e2b2183edc0231607414afcd6650ec87966c053ddc1eff25157ec4d8e")
TYPES = [wire.START, wire.ENTRY + "[]", wire.ENTRY + "[]", wire.FRAME + "[]", WALLET_READ + "[]"]
EPOCHS = (3, 8, 36, 39)


def fixture(directory, claims):
    initial = wire.start(load(directory / "profile.json"))
    check(wire.pin(initial) == FIRST, "wrong bootstrap")
    lists = {r["day"]: r for r in load(directory / "rosters.json")}
    records = facts(load(directory / "summary.json"), directory / "records.jsonl", "fixture")
    visible = openings(claims, records, initial[-1][0])
    readings = {details["epoch"]: reading for group in visible.values()
                for method, reading, _, _, details in group if method == "walletAtLatest"}
    frames = [wire.frame(load(directory / f"{h}.json")) for h in range(1, 328)]
    encoding = encode(TYPES, [initial, wire.entries(lists[20746]), wire.entries(lists[20747]),
                              frames, [readings[epoch] for epoch in EPOCHS]])
    check(encoding == encode(TYPES, decode(TYPES, encoding)), "different ABI encoding")
    return encoding


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("claims", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    body = fixture(args.directory, args.claims)
    if args.output.exists():
        check(args.output.read_bytes() == body, "differs from the saved fixture")
    else:
        with args.output.open("xb") as file:
            file.write(body)
    print(len(body), sha256(body).hexdigest())
