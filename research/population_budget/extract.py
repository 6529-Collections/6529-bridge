"""Compare closed native receipt archives to the compact accounting inputs."""

import argparse
import json
from pathlib import Path

from . import FILES, INPUT, SIZES


def classify(report, size, verifier):
    """Separate reusable writes from work tied to a specific ballot or seed."""
    factory = "UnitFactory" if verifier == "UnitVote" else "PointFactory"
    actions = {
        factory + ".constructor": "factory",
        "UnitOpenings.constructor": "openings",
        "UnitLink.constructor": "link",
        "UnitRoster.append": "roster",
        "UnitRoster.prepare": "draw",
        verifier + ".verify": "votes",
        "UnitLink.advance": "advance",
        "StateFacts.constructor": "reader",
        "StateFacts.value": "query",
    }
    if verifier == "UnitVote":
        actions["UnitVote.prepare"] = "prepare"
    else:
        actions[verifier + ".append"] = "points"

    groups = {}
    items = []
    common = []
    for row in report["receipts"]:
        group = actions[row["action"]]
        if group in {"advance", "roster", "query"}:
            common.append((group, row["calldata"]))
        if not row["accepted"]:
            if group != "advance" or row["refused"] != "BadProof()":
                raise ValueError("unexpected refusal")
            group = "repeat"
        if group == "votes":
            items.append(
                tuple(row[k] for k in ("slot", "digest", "itemHash", "participants"))
            )
        gas = row["gas"]
        if not 0 < gas <= 16_000_000:
            raise ValueError("outside measured gas limits")
        totals = groups.setdefault(group, [0, 0, 0, 0])
        totals[0] += 1
        totals[1] += gas
        totals[2] += row["size"]
        totals[3] = max(totals[3], gas)

    for group in (
        "factory",
        "openings",
        "link",
        "advance",
        "repeat",
        "reader",
        "query",
    ):
        if groups[group][0] != 1:
            raise ValueError("unexpected count for " + group)
    calls = [h for name, h in common if name == "advance"]
    if calls[0] != calls[1] or groups["draw"][0] != 2:
        raise ValueError("different advance or draw count")
    if [r[0] for r in items] != list(range(63, 72)):
        raise ValueError("missing or unordered votes")
    counts = {str(r[0]): r[-1] for r in items}
    if (
        report["size"] != size
        or counts != report["counts"]
        or sum(r[-1] for r in items[1:-1]) != report["timely"]
        or sum(r[-1] for r in items[1:]) != size - 1
    ):
        raise ValueError("wrong archive population or votes")
    return groups, (report["root"], report["claim"], items, common)


def extract(directory):
    # Only the archive comparison needs the bridge Python dependencies.
    from research.scale_cached.__main__ import summary

    inputs = {}
    for size in SIZES:
        runs = {}
        for verifier, template in FILES.items():
            report = json.loads((directory / template.format(size)).read_bytes())
            groups, identity = classify(report, size, verifier)
            result = summary(report)
            if verifier == "UnitVote":
                original = result
                expected = identity
            elif identity != expected or report["comparison"] != {
                "cached": result,
                "original": original,
            }:
                raise ValueError("unexpected archive comparison")
            runs[verifier] = {
                "digest": result["digest"],
                "pin": report["pin"],
                "calls": groups,
            }
        if len({run["pin"] for run in runs.values()}) != len(FILES):
            raise ValueError("expected separate consumer pins")
        inputs[str(size)] = {
            "root": report["root"],
            "timely": report["timely"],
            "runs": runs,
        }
    return inputs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    if extract(parser.parse_args().archive) != json.loads(INPUT.read_bytes()):
        raise SystemExit("archive differs from pinned inputs")
    print("Matched nine receipt summaries and all three native ballot sets.")
