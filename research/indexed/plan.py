"""Compare supported checkpoint routes for the fixed synthetic trial. Never submit a call."""
import argparse
import json

from .compile_lab import HERE, check
from .state_machine import SLOT, START, Step


def plan(manifest, published, exact, minimum, age_limit, *, now=None, delay=0):
    """Estimate incremental gas for one common read time, given an installed gate.

    Prefix heights identify a path only because this fixture has one root per
    height. The known predecessor, pinned packet and native clock matter too.
    """
    check(exact or minimum, "specify an exact or minimum height")
    check(all(type(v) is int and v > 0 for v in (*published, *exact, *minimum, age_limit)),
          "heights and maximum age must be positive integers")
    check(type(delay) is int and delay >= 0 and (now is None or type(now) is int and now >= START),
          "invalid use clock")
    roots, prefixes = {}, {}
    candidates = []
    for route, test in manifest["tests"].items():
        path = []
        gas = 0
        for row in test["steps"]:
            step = Step.load(row, test["latest"])
            height = step.height
            check(not path or height > path[-1], "non-increasing route")
            check(roots.setdefault(height, step.root) == step.root, "ambiguous root at height")
            path.append(height)
            cost = row["gas"]
            check(type(cost) is int and cost > 0, "missing update cost")
            identity = (tuple(row["inputs"]), cost)
            check(prefixes.setdefault(tuple(path), identity) == identity, "ambiguous route prefix")
            if len(path) > len(published):
                gas += cost
            if path[:len(published)] != list(published):
                continue
            if not set(exact).issubset(path) or any(height < h for h in minimum):
                continue
            # The fixture is gapless. The gate requires 24 slots after the native block.
            earliest = step.native_ms // 1000 + 24 * SLOT
            use_at = max(now or START, earliest) + delay
            required = set(exact) | ({height} if minimum else set())
            answers = [dict(height=h, root="0x" + roots[h].hex(), ageSeconds=use_at - (START + h * SLOT))
                       for h in sorted(required)]
            if any(answer["ageSeconds"] > age_limit for answer in answers):
                continue
            candidates.append(dict(route=route, publish=path[len(published):], gas=gas,
                                   earliestUseSeconds=use_at, answers=answers))
    check(not published or tuple(published) in prefixes, "unsupported published history")
    if not candidates:
        return None
    return min(candidates, key=lambda row: (row["gas"], len(row["publish"]), row["route"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    parser.add_argument("--published", nargs="+", type=int, default=[], help="all prior published heights in order")
    parser.add_argument("--exact", action="append", type=int, default=[], help="require this fixture root")
    parser.add_argument("--minimum", action="append", type=int, default=[], help="accept any root at or above this height")
    parser.add_argument("--max-age", type=int, required=True, help="inclusive maximum age in seconds at use")
    parser.add_argument("--now", type=int, help="synthetic Unix time in seconds, defaults to earliest possible")
    parser.add_argument("--delay", type=int, default=0, help="additional seconds before use, including finality wait")
    args = parser.parse_args()
    manifest = json.loads((HERE / (args.profile + ".json")).read_bytes())
    try:
        result = plan(manifest, args.published, args.exact, args.minimum,
                      args.max_age, now=args.now, delay=args.delay)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(dict(profile=args.profile, scope="synthetic-installed-gate", plan=result,
                          status="candidate" if result else "no-supported-route"), indent=2))


if __name__ == "__main__":
    main()
