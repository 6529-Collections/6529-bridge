"""Check the bridge review catalogue using only the Python standard library."""

import argparse
import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = "docs/spec/README.md"
# Preserve published rule numbers when a prototype retires.
SERIES = {"KCK": 40, "SHS": 9, "FFG": 9, "PAY": (30, *range(33, 103)), "APP": 8, "OLD": 6, "SYM": 12,
          "GAP": 3, "UI": 7, "MSG": 7, "GW": 8, "ESC": 8, "NET": 9, "ID": 7, "VAULT": 8}
OPEN = {"GAP-1", "GAP-2", "GAP-3"}
# The runners are Python functions exercised directly by the workflow, not unittests.
RUNNERS = {
    "research/indexed/conformance.py": {"check_previews", "check_origin", "check_preparation", "replay_modules",
                                        "install_page", "check_record", "check_terminal", "check_roster",
                                        "check_reader", "check_offsets", "check_gkr_format"},
    "research/indexed/test_conformance.py": set(),
    "research/indexed/archive.py": {"lookup", "exercise"},
    "research/indexed/test_archive.py": set(),
    "research/paid_relay/proving_cost.py": {"costs", "report"},
    "research/paid_relay/test_proving_cost.py": set(),
    "research/paid_relay/cycle.py": {"verify_receipt", "verify_storage", "compare", "run"},
    "research/paid_relay/combined.py": {"exercise"},
    "research/paid_relay/finalized.py": {"check_rows", "_controls", "verify_case"},
    "research/paid_relay/settled.py": {"choose", "run_case"},
    "research/paid_relay/test_settled.py": set(),
    "research/paid_relay/test_bonded.py": set(),
    "research/paid_relay/test_pack20.py": set(),
    "research/paid_relay/test_timing20.py": set(),
    "research/paid_relay/test_earlier21.py": set(),
    "research/paid_relay/test_repeat21.py": set(),
    "research/paid_relay/test_rolling.py": set(),
    "research/paid_relay/test_lifetime.py": set(),
    "research/r20_native/test_boundaries.py": set(),
    "research/paid_relay/native_pair.py": {"header_rlp", "receipt_packet", "collect"},
    "research/paid_relay/payout_check.py": {"read_fact", "settle", "compare_files", "controls"},
    "research/paid_relay/budget.py": {"simulate", "study"},
    "research/paid_relay/test_native_market.py": set(),
    "research/paid_relay/test_emissions.py": set(),
    "research/paid_relay/test_budget.py": set(),
    "research/paid_relay/test_latency.py": set(),
    "research/indexed/replay.py": {"replay"},
    "research/indexed/read_paths.py": {"run", "installation", "preview_args", "check_opening_formats"},
    "research/indexed/test_read_paths.py": set(),
    "research/indexed/test_trace_runtime.py": set(),
    "research/indexed/test_source_coverage.py": set(),
    "research/indexed/test_replay_local.py": set(),
    "research/indexed/test_plan.py": set(),
    "research/indexed/state_machine.py": {"campaign", "check_state", "event", "expect_error"},
    "tools/test_bridge_demo.py": set(),
}
MODEL_SUITES = {"MessageModelTest", "GatewayModelTest", "EtherEscrowModelTest", "TokenEscrowModelTest",
                "NetworkModelTest", "IdentityConsumerTest", "TdhConsumerTest", "VaultLedgerTest"}
# Remove quoted strings, including escaped quotes, before scanning contract bodies.
LITERALS = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""", re.S)
TOKENS = re.compile(r"\b(?:abstract\s+)?contract\s+(\w+)|\bfunction\s+(\w+)\s*\([^;{}]*\)([^;{}]*)|[{}]")
REFERENCE = re.compile(r"\x60([^\x60\s]+)\x60")


def solidity_tests(source):
    """Yield concrete contract names and nonempty externally callable tests."""
    clean = LITERALS.sub(lambda m: " " + "\n" * m[0].count("\n"), source)
    depth = 0
    contract = None
    for m in TOKENS.finditer(clean):
        if m[0] == "{":
            depth += 1
        elif m[0] == "}":
            depth -= 1
            if depth == 0:
                contract = None
        elif depth == 0 and m[1]:
            contract = None if m[0].startswith("abstract") else m[1]
        elif depth == 1 and contract and m[2] and m[2].startswith(("test", "invariant_", "check_")):
            if re.search(r"\b(?:public|external)\b", m[3]) and re.match(r"\{\s*[^}\s]", clean[m.end():]):
                yield contract, m[2], clean.count("\n", 0, m.start()) + 1


def python_tests(source, allowed):
    """Never import a runner or execute test code to resolve a reference."""
    def implemented(fn):
        return (isinstance(fn, ast.FunctionDef)
                and any(not isinstance(stmt, ast.Pass) and not
                        (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))
                        for stmt in fn.body))

    for node in ast.parse(source).body:
        if implemented(node) and node.name in allowed:
            yield node.name, node.lineno
        if isinstance(node, ast.ClassDef):
            for method in node.body:
                if implemented(method) and method.name.startswith("test_"):
                    yield node.name + "." + method.name, method.lineno


def index_tests(root):
    found = defaultdict(list)
    required = set()
    for file in sorted((root / "test").rglob("*.t.sol")):
        for contract, fn, line in solidity_tests(file.read_text(encoding="utf-8")):
            name = contract + "." + fn
            found[name].append(f"{file.relative_to(root).as_posix()}:{line}")
            if contract in MODEL_SUITES or fn.startswith(("invariant_", "check_")):
                required.add(name)
    for path, allowed in RUNNERS.items():
        for name, line in python_tests((root / path).read_text(encoding="utf-8"), allowed):
            ref = path + "::" + name
            found[ref].append(f"{path}:{line}")
            required.add(ref)
    return found, required


def scan(text, found, required, series=SERIES, gaps=OPEN):
    expected = {
        f"{key}-{n}" for key, numbers in series.items()
        for n in (range(1, numbers + 1) if isinstance(numbers, int) else numbers)
    }
    errors, rules, linked, open_ids = [], {}, set(), set()
    for number, line in enumerate(text.splitlines(), 1):
        if not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().split("|")[1:-1]]
        if cells in (["ID", "Requirement", "Evidence"], ["---"] * 3):
            continue
        if len(cells) != 3 or not all(cells) or not line.rstrip().endswith("|"):
            errors.append(f"{SPEC}:{number}: malformed rule row or empty cell")
            continue
        rid, claim, evidence = cells
        if rid in rules:
            errors.append(f"{SPEC}:{number}: duplicate {rid}")
        if rid not in expected:
            errors.append(f"{SPEC}:{number}: unregistered {rid}")
        refs = REFERENCE.findall(evidence)
        if evidence == "OPEN":
            open_ids.add(rid)
        elif not refs or REFERENCE.sub("", evidence).strip() or len(set(refs)) != len(refs):
            errors.append(f"{rid}: use distinct exact references in backticks")
        for name in refs:
            if len(found.get(name, ())) != 1:
                errors.append(f"{rid}: missing or ambiguous test {name}")
            linked.add(name)
        rules[rid] = {"requirement": claim, "evidence": {ref: found.get(ref, []) for ref in refs}}
    errors.extend("missing rule " + rid for rid in sorted(expected - rules.keys()))
    errors.extend("unexpected gap " + rid for rid in sorted(open_ids - gaps))
    errors.extend("stale gap " + rid for rid in sorted(gaps - open_ids))
    errors.extend("unmapped test " + name for name in sorted(required - linked))
    return rules, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uncovered", action="store_true", help="list acknowledged gaps")
    parser.add_argument("--rule", help="locate the checks for one rule")
    parser.add_argument("--json", action="store_true", help="emit rule text and source locations")
    args = parser.parse_args()
    try:
        rules, errors = scan((ROOT / SPEC).read_text(encoding="utf-8"), *index_tests(ROOT))
    except (OSError, SyntaxError, UnicodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.rule and args.rule not in rules:
        parser.error(f"unknown rule {args.rule}")
    if args.json:
        print(json.dumps({args.rule: rules[args.rule]} if args.rule else rules, indent=2))
        return 0
    unique = set().union(*(row["evidence"] for row in rules.values()))
    print(f"{len(rules) - len(OPEN)} linked rules, {len(unique)} distinct checks, {len(OPEN)} open gaps")
    for rid, row in rules.items():
        if rid == args.rule or (args.uncovered and rid in OPEN):
            print(rid, row["requirement"])
            for ref, locations in row["evidence"].items():
                print(" ", ref, locations[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
