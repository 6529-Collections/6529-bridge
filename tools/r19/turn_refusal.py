"""Pin only the synthetic proofturn prefix through the first new-day block.

The reference relay requires finalized roster authorization before using
a new list. The next day starts at slot 288, but the first checkpoint
carrying the new list reaches finality at slot 296. This fixture ends at
height 247 and includes the real signed frame that triggers the refusal.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import encode

from reader.codec import check, parse
from . import native_relay as wire


PIN = bytes.fromhex("c2759b6ea1882790ea891971fc4138c3fd48477ac4e0fad1f078370477793bce")
HISTORY = "3d59fbf4ebed53364bbccad1ccdedc32d026b7317f69b58856f3427f8549bcf7"
LAYOUT = [wire.START, wire.ENTRY + "[]", wire.ENTRY + "[]", wire.FRAME + "[]"]


def fixture(directory):
    initial = wire.start(parse((directory / "profile.json").read_bytes()))
    check(wire.pin(initial) == PIN, "wrong proofturn start")
    rosters = parse((directory / "rosters.json").read_bytes())
    first, second = [wire.entries(r) for r in rosters if r["day"] in (20746, 20747)]
    archive = sha256()
    frames = []
    for height in range(1, 248):
        row = parse((directory / f"{height}.json").read_bytes())
        frame = wire.frame(row)
        block, fields = frame[:2]
        check(height == row["height"] == fields[2], "wrong height")
        archive.update(len(block).to_bytes(8, "big") + block)
        frames.append(frame)
    check(archive.hexdigest() == HISTORY, "different signed prefix")
    check(frames[228][1][12] == bytes(32), "unexpected earlier announcement")
    announced = frames[229][1][12]
    check(announced != bytes(32) and frames[229][1][13] == 288, "missing announcement")
    check(frames[245][1][12] == announced == frames[246][1][11], "different incoming roster")
    return encode(LAYOUT, [initial, first, second, frames])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = fixture(args.directory)
    if args.output.exists():
        check(args.output.read_bytes() == data, "different existing fixture")
    else:
        with args.output.open("xb") as stream:
            stream.write(data)
    print(len(data), sha256(data).hexdigest())
