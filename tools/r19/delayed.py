"""Assemble one 30-second delayed endorsement from independently replayed native inputs.

Only the on-chain verifier accepts a checkpoint. The local screen identifies
potential packages and permits no new roster to authenticate its own day.
"""

import argparse
from pathlib import Path

from eth_abi import encode

from reader.codec import check

from . import compact
from . import native_relay as wire
from .sepolia import raw

START = "ccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427"
LINK = f"({compact.POINT},{compact.POINT},bytes[2],{wire.ENTRY}[],bytes[],bytes[],{wire.FRAME}[])"


def key(family, e):
    return compact.hx(family.to_bytes(2, "big") + e.to_bytes(8, "big"))


def checkpoint_key(witness, e, t):
    if e == t - 2:
        return b""
    k = key(0x0C18, e)
    proof = raw(witness[k])
    pos = 503 + len(raw(k))
    check(len(proof) > pos and proof[503:pos] == raw(k) and proof[pos] in (0, 1), "wrong checkpoint opening")
    # Pruned keys are unnecessary. The verifier checks the native retention floor
    # and the E-to-parent history path regardless of this local selection.
    return proof if proof[pos] else b""


class Builder(compact.Builder):
    def __init__(self, data, material, *, limit=None):
        super().__init__(data, material, slot_ms=wire.STOCK_SLOT_MS)
        check(wire.pin(self.start).hex() == START, "different trial")
        self.limit = compact.read(data / "summary.json")["height"] if limit is None else limit
        check(type(self.limit) is int and 0 < self.limit < 18 * 2880, "wrong archive height")

    def boundary(self, e, *, exact=False):
        path = self.material / f"{e}.json"
        if not exact and not path.is_file():
            path = self.material / f"h{e}.json"
        check(path.is_file(), "missing boundary")
        data = compact.read(path)
        h = data["height"]
        check(1 < h <= self.limit, "missing support")
        row = self.row(h)
        check(
            data["epoch"] == row["epoch"] == e
            and data["root"] == row["root"]
            and data["slot"] == row["slot"]
            and (not exact or row["slot"] == 8 * e)
            and self.row(h - 1)["epoch"] == e - 1,
            "unsupported boundary",
        )
        return row, raw(data["proofs"]["0x0c1a"])

    def plan(self, e):
        check(e >= 2 and e in self.records, "no final record")
        r = self.records[e]
        selected = self.row(r["height"])
        check(
            selected["root"] == r["root"] and r["slot"] == selected["slot"] == e * 8, "skipped selected start"
        )
        t, rem = divmod(r["seenAtSlot"], 8)
        check(not rem and e + 2 <= t <= e + 4, "unsupported realization")
        target, proof = self.boundary(t, exact=True)
        check(
            target["height"] == r["seenAtHeight"]
            and target["finalizedEpoch"] == e
            and target["finalizedRoot"] == selected["root"],
            "different realization",
        )
        day = selected["day"]
        roster = self.lists[day]
        parent = self.row(target["height"] - 1)
        check(parent["finalizedEpoch"] < e and parent["day"] == target["day"] == day, "different parent")
        starts = [target]
        proofs = [proof]
        for step in (1, 2):
            end, proof = self.boundary(t + step)
            check(end["day"] == day, "support crosses a day")
            row = self.row(end["height"] - 1)
            weight = row["currTargetWeight" if step == 1 else "prevTargetWeight"]
            starts.append(end)
            proofs.append(proof)
            if compact.justified(weight, roster):
                check(end["bits"] & step, "missing native justification bit")
                return selected, parent, starts, proofs, weight
        raise ValueError("no native endorsement")

    def link(self, old, e, installed):
        selected, parent, starts, proofs, _ = self.plan(e)
        t = starts[0]["epoch"]
        check(old < selected["height"], "expected an advance")
        opening = compact.read(self.material / f"p{t}.json")
        check(
            opening["height"] == parent["height"] and opening["root"] == parent["root"], "wrong parent proofs"
        )
        values = opening["proofs"]
        keys = compact.proofkeys(t, slot_ms=self.slot_ms)
        base = [raw(values[k]) for k in keys]
        base[7:7] = [raw(values[key(0x0C19, t - 2)]), checkpoint_key(values, e, t)]
        frames = [wire.frame(self.row(h)) for h in range(starts[0]["height"], starts[-1]["height"] + 1)]
        day = selected["day"]
        return (
            compact.point(selected),
            compact.point(parent),
            (self.history(old, selected["height"]), self.history(selected["height"], parent["height"])),
            [] if day in installed else wire.entries(self.lists[day]),
            base,
            proofs,
            frames,
        )

    def payload(self, old, e, installed):
        return encode([LINK], [self.link(old, e, installed)])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rows", type=Path)
    p.add_argument("openings", type=Path)
    p.add_argument("epoch", type=int)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    b = Builder(args.rows, args.openings)
    body = b.payload(0, args.epoch, set())
    with args.output.open("xb") as f:
        f.write(encode([wire.START, "bytes"], [b.start, body]))


if __name__ == "__main__":
    main()
