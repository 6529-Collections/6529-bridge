"""Rebuild every saved checkpoint and compare it with the claim that the verifier accepted."""
import json
import sys
from pathlib import Path

if __package__:
    from .reader import Reader, abi
else:
    from reader import Reader, abi

INDEXED = Path(__file__).resolve().parents[1] / "indexed"
RECORDED = Path(__file__).resolve().parents[1] / "paid_relay/range_cost.json"
STATE = "network block state epoch height slot time rule schedule roster history version".split()
NAMES = (["joint root", "seat table", "weight commitment", "context", "statement", "-", "-"]
         + [f"boundary {i}" for i in range(4)] + [f"early weight {i}" for i in range(4)]
         + [f"late weight {i}" for i in range(4)] + [f"state {k} {n}" for k in range(3) for n in STATE] + ["manifest"])


def table():
    return (INDEXED / "fixtures/weights-07.bin").read_bytes()


def calls(step):
    return [(INDEXED / "fixtures" / (name + ".abi")).read_bytes() for name in step["inputs"]]


def routes():
    for profile in ("choice", "cached"):
        for route, test in json.loads((INDEXED / (profile + ".json")).read_bytes())["tests"].items():
            yield profile, route, test["steps"]


def accepted(report):
    """The 584-byte report of the confirmation, by position in the 56-word claim."""
    if len(report) != 584:
        raise ValueError("expected a 584-byte confirmation")
    order = (0, 1, 2, 3, 4, 7, 8, 9, 20, 21, 28, 29, 32, 33, 41, 55)
    out = {i: report[32 * k:32 * k + 32] for k, i in enumerate(order)}

    def small(i, at, size):
        out[i] = report[at:at + size].rjust(32, b"\0")
    for k, i in enumerate((11, 12, 15, 16)):
        small(i, 512 + 8 * k, 8)
    for k in (0, 1):
        small(23 + 12 * k, 544 + 16 * k, 8)
        small(25 + 12 * k, 552 + 16 * k, 8)
        small(26 + 12 * k, 576 + 4 * k, 4)
    return out


def differences(claim, report):
    return [NAMES[i] for i, value in accepted(report).items() if claim[32 * i:32 * i + 32] != value]


def main():
    bad, recorded = 0, json.loads(RECORDED.read_bytes())["terminal"]["publicInput"]
    saved = list(routes())
    expected = {("choice", "both"): [288, 296, 304], ("choice", "jump"): [288, 304],
                ("choice", "two"): [296, 304], ("cached", "two"): [296, 304]}
    if len(saved) != len(expected) or {
        (p, name): [step["height"] for step in steps] for p, name, steps in saved
    } != expected:
        raise ValueError("unexpected saved routes")
    for profile, route, steps in saved:
        reader = Reader(table())
        for step in steps:
            first, last = calls(step)
            window, claim, pins = reader.update(first)
            report, _ = abi(("b", "b"), last[4:])
            wrong = differences(claim, report)
            if "0x" + window.root.hex() != "0x" + step["root"].removeprefix("0x"):
                wrong.append("published root")
            if window.e == 304 and [f"0x{p:032x}" for p in pins] != recorded:
                wrong.append("recorded public inputs")
            bad += len(wrong)
            print(profile, route, window.e, "differences:", wrong or "none", "| duties", window.count,
                  "| committees redrawn", reader.log["committees"], "| public inputs", *(f"{p:032x}" for p in pins))
    return bad


if __name__ == "__main__":
    sys.exit(bool(main()))
