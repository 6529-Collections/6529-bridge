"""Match a complete, uncolored Forge 1.7.1 transcript to the checked-in invariant suites."""
import argparse
from pathlib import Path
import re
import tomllib

if __package__:
    from .check_rules import ROOT, index_tests
else:
    from check_rules import ROOT, index_tests

SUITE = re.compile(r"Ran \d+ tests? for (test/[^:]+):(\w+)$")
PASS = re.compile(r"\[PASS\] (invariant_\w+)\(\) \(runs: (\d+), calls: (\d+), reverts: (\d+)\)$")


def verify(lines, expected, runs, depth):
    seen = set()
    suite = None
    total = 0
    for line in lines:
        line = line.strip().replace("\\", "/")
        if m := SUITE.fullmatch(line):
            suite = m.groups()
        if m := PASS.fullmatch(line):
            if not suite:
                raise ValueError("invariant outside suite")
            filename, contract = suite
            name = f"{contract}.{m[1]}"
            if expected.get(name) != filename or name in seen:
                raise ValueError(f"unexpected or duplicate invariant {name}")
            if tuple(map(int, m.groups()[1:])) != (runs, runs * depth, 0):
                raise ValueError(f"incomplete campaign or handler revert at {name}")
            seen.add(name)
            total += int(m[3])
    if not seen or seen != set(expected):
        raise ValueError(f"missing invariant results {sorted(set(expected) - seen)}")
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    index, required = index_tests(ROOT)
    expected = {n: index[n][0].rsplit(":", 1)[0] for n in required if ".invariant_" in n}
    if len(expected) < 49 or any(len(index[n]) != 1 for n in expected):
        raise ValueError("missing or ambiguous campaign inventory")
    config = tomllib.loads((ROOT / "foundry.toml").read_text())["profile"]["default"]["invariant"]
    with args.log.open(encoding="utf-8-sig") as stream:
        total = verify(stream, expected, config["runs"], config["depth"])
    print(f"{len(expected)} invariant campaigns matched, {total:,} calls, zero handler reverts")


if __name__ == "__main__":
    main()
