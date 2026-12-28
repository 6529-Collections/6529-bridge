"""Recreate transaction openings for the optional, offline signed trial."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.r20_compact.replay import evidence
from research.r20_compact.source import history, make_link
from research.r20_reuse import outbound
from research.r20_reuse.result import proof
from tools.r19.daily_cost import hx


def inputs(source):
    loaded, _ = outbound.load(source)
    clock, _, _, lists, frames, paths = loaded
    rows = []
    for tx in frames.transactions:
        height = tx["height"]
        header, inclusion, paired = proof(frames[height - 1], tx)
        rows.append(
            {
                "height": height,
                "header": hx(header),
                "inclusion": hx(inclusion),
                "paired": hx(paired),
                "ancestry": {
                    str(end): hx(history(frames, height, end)) for end in outbound.SLOTS
                },
            }
        )
    # The bundled session has already installed the new day at the fix.
    link = make_link(
        clock, lists, frames, paths, outbound.FIX, outbound.SLOTS[0], installed=True
    )
    data = {"seal": outbound.CLOSED, "transactions": rows, "bundle": hx(evidence(link))}
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    output = args.output.resolve()
    check(not output.is_relative_to(source), "keep the sealed source read-only")
    check(
        not output.is_relative_to(Path(__file__).resolve().parents[2]),
        "use private scratch",
    )
    data = inputs(source)
    with output.open("xb") as stream:
        stream.write(data)
    print(sha256(data).hexdigest(), len(data))


if __name__ == "__main__":
    main()
