"""Map local replay PC traces to the unmodified, optimized lab runtimes."""
import argparse
from bisect import bisect_left
from collections import defaultdict
import json
from pathlib import Path

from .compile_lab import HERE, MODULES, build, check, digest

CONTRACTS = (*MODULES, "Initial", "RosterLite", "Trial", "Burst")
METRICS = ("instructions", "jumpiSuccessors", "sourceStartLines")


def verify_runtime(obj, encoded):
    """Only solc's declared immutable sites may differ from the template."""
    template = bytes.fromhex(obj["object"])
    check(encoded.startswith("0x"), "runtime encoding")
    actual = bytes.fromhex(encoded[2:])
    check(len(template) == len(actual) > 0, "runtime length")
    expected = bytearray(template)
    used = set()
    for refs in obj["immutableReferences"].values():
        values = set()
        for ref in refs:
            start = ref["start"]
            end = start + ref["length"]
            region = range(start, end)
            check(0 <= start < end <= len(template) and used.isdisjoint(region), "immutable range")
            used.update(region)
            expected[start:end] = actual[start:end]
            values.add(actual[start:end])
        check(len(values) == 1, "inconsistent immutable")
    check(actual == expected, "runtime template mismatch")
    return actual


def locations(obj, files, runtime):
    # A compressed row corresponds to one opcode. PUSH payload bytes have no row.
    newlines = {i: [j for j, v in enumerate(data) if v == 10] for i, (_, data) in files.items()}
    generated = {g["id"] for g in obj["generatedSources"]}
    check(generated.isdisjoint(files), "ambiguous source ID")
    pc = 0
    previous = [-1, -1, -1]
    mapping = {}
    check(obj["sourceMap"], "empty source map")
    for row in obj["sourceMap"].split(";"):
        check(pc < len(runtime), "source map exceeds runtime")
        for i, part in enumerate(row.split(":")[:3]):
            if part:
                previous[i] = int(part)
        offset, length, source = previous
        if source == -1 or source in generated:
            mapping[pc] = None
        else:
            check(source in files, "unknown source ID")
            size = len(files[source][1])
            check(0 <= offset < size and 0 <= length <= size - offset, "source byte span")
            mapping[pc] = (source, 1 + bisect_left(newlines[source], offset))
        op = runtime[pc]
        pc += 1 + (op - 0x5f if 0x60 <= op <= 0x7f else 0)
    # The pinned compilers append a 0xfe separator and data (which can
    # resemble executable instructions). Never attribute these to Solidity.
    check(pc == len(runtime) or (pc < len(runtime) and runtime[pc] == 0xfe), "source map boundary")
    return mapping, len(runtime) - pc


def conditional_edges(runtime, branches, hits, edges):
    seen = set()
    for src, dst in edges:
        check(type(src) is int and type(dst) is int and src in hits and dst in hits, "edge endpoints")
        check(src in branches and (dst == src + 1 or runtime[dst] == 0x5b), "invalid JUMPI edge")
        seen.add((src, dst == src + 1))
    check({src for src, _ in seen} == branches & hits, "incomplete JUMPI trace")
    return seen


def measure(obj, files, trace):
    runtime = verify_runtime(obj, trace["runtime"])
    mapping, tail = locations(obj, files, runtime)
    hits = set(trace["pcs"])
    check(all(type(pc) is int for pc in trace["pcs"]) and hits <= mapping.keys(), "invalid PC")
    check(not hits or 0 in hits, "no runtime entry")
    branches = {pc for pc in mapping if runtime[pc] == 0x57}
    edges = conditional_edges(runtime, branches, hits, trace["edges"])
    lines, executed = defaultdict(set), defaultdict(set)
    unmapped = set()
    for pc, location in mapping.items():
        if location is None:
            unmapped.add(pc)
            continue
        source, line = location
        lines[source].add(line)
        if pc in hits:
            executed[source].add(line)

    sources = {}
    for i, starts in lines.items():
        path, data = files[i]
        sources[path] = {
            "sha256": digest(data),
            "sourceStartLines": [len(executed[i]), len(starts)],
            "missedLines": sorted(starts - executed[i]),
            "jumpiStartLines": {
                pc: mapping[pc][1] for pc in sorted(branches)
                if mapping[pc] is not None and mapping[pc][0] == i
            },
        }
    return {
        "runtimeSha256": digest(runtime),
        "excludedTailBytes": tail,
        "instructions": [len(hits), len(mapping)],
        "unmappedInstructions": [len(hits & unmapped), len(unmapped)],
        "jumpiSuccessors": [len(edges), 2 * len(branches)],
        "sourceStartLines": [sum(map(len, executed.values())), sum(map(len, lines.values()))],
        "missedPCs": sorted(mapping.keys() - hits),
        "missedNextPCs": sorted(pc for pc in branches if (pc, True) not in edges),
        "missedOtherPCs": sorted(pc for pc in branches if (pc, False) not in edges),
        "sources": sources,
    }


def report(profile, metadata, trace):
    check(trace["profile"] == profile, "wrong profile")
    check(trace["contracts"].keys() == metadata.keys() == set(CONTRACTS), "module inventory")
    contracts = {n: measure(*metadata[n], trace["contracts"][n]) for n in CONTRACTS}
    return {
        "profile": profile, "contracts": contracts,
        "transactions": trace["transactions"], "reverted": trace["reverted"], "reads": trace["reads"],
    }


def check_floors(result, floors):
    check(result["contracts"].keys() == floors.keys() == set(CONTRACTS), "floor inventory")
    issues = []
    for name, contract in result["contracts"].items():
        misses = ("missedNextPCs", "missedOtherPCs")
        check(floors[name].keys() == {*METRICS, "runtimeSha256", *misses}, f"{name} floor metrics")
        check(floors[name]["runtimeSha256"] == contract["runtimeSha256"], f"{name} runtime digest")
        # Equal counts can conceal the loss of one path and a gain elsewhere.
        for key in misses:
            baseline = floors[name][key]
            check(all(type(pc) is int and pc >= 0 for pc in baseline)
                  and sorted(set(baseline)) == baseline, f"{name} invalid {key}")
            lost = set(contract[key]) - set(baseline)
            if lost:
                issues.append(f"{name} new {key}: {sorted(lost)}")
        floor, count = floors[name]["jumpiSuccessors"]
        check(sum(len(floors[name][key]) for key in misses) == count - floor,
              f"{name} inconsistent conditional baseline")
        for metric in METRICS:
            hits, total = contract[metric]
            minimum, expected = floors[name][metric]
            check(type(minimum) is int and type(expected) is int and 0 <= minimum <= expected,
                  f"{name} invalid floor")
            if hits < minimum or total != expected:
                issues.append(f"{name} {metric} {hits}/{total}, expected >= {minimum} of {expected}")
    check(not issues, "\n".join(issues))


def main():
    from . import read_paths
    from .trace_runtime import collect

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", choices=("choice", "cached"))
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    metadata = {}
    spec, code = build(args.profile, metadata=metadata)
    trace = collect(args.profile, spec, code, extras=(read_paths.run,), campaign_seed=0x6529)
    result = report(args.profile, metadata, trace)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(args.profile, *METRICS)
    for name, contract in result["contracts"].items():
        print(name, *("%d/%d" % tuple(contract[m]) for m in METRICS))
    floors = json.loads((HERE / "coverage_floors.json").read_bytes())
    check_floors(result, floors[args.profile])


if __name__ == "__main__":
    main()
