"""Keep the tester guide and checkpoint costs in sync with executable inputs."""
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def verify_campaigns(config, text):
    profiles = tomllib.loads(config)["profile"]
    for name, fuzz, runs, depth in (("default", 256, 256, 128), ("nightly", 10000, 2000, 256)):
        settings = profiles[name]
        inv = settings["invariant"]
        require(settings["fuzz"]["runs"] >= fuzz and inv["runs"] >= runs
                and inv["depth"] >= depth and inv["fail_on_revert"] is True,
                f"{name} test campaign below minimum")
        row = f'| {name} | {settings["fuzz"]["runs"]:,} | {inv["runs"]:,} | {inv["depth"]:,} |'
        require(text.splitlines().count(row) == 1, f"update docs/testing.md with {row}")


def verify_routes(profiles, text):
    rows = []
    targets = {"choice": {"both": [288, 296, 304], "jump": [288, 304], "two": [296, 304]},
               "cached": {"two": [296, 304]}}
    for name, routes in targets.items():
        spec = profiles[name]
        require(len(spec["creation"]) == 8, f"{name} creation set")
        require(set(spec["tests"]) == set(routes), f"{name} routes")
        for route, heights in routes.items():
            test = spec["tests"][route]
            steps = test["steps"]
            require([s["height"] for s in steps] == heights, f"{name}/{route} heights")
            require(all(type(s["gas"]) is int and s["gas"] > 0 for s in steps), "gas receipts")
            seq = ", ".join(map(str, heights))
            rows.append(f'| {name}, {route} | {test["setup"]:,} | {seq} | {steps[-1]["gas"]:,} |')
    actual = [line for line in text.splitlines() if re.match(r"^\| (choice|cached),", line)]
    require(actual == rows, "review research/indexed/README.md costs and order against the replay manifests")
    tests = profiles["choice"]["tests"]
    for route in ("both", "jump"):
        total = sum(step["gas"] for step in tests[route]["steps"][1:])
        require(f"{total:,} gas" in text, f"post-288 {route} total")


def verify_keccak(floors, text):
    metrics = ("instructions", "jumpiSuccessors", "sourceStartLines")

    def cells(contracts):
        return " | ".join(" / ".join(f"{sum(c[m][i] for c in contracts):,}" for i in (0, 1))
                          for m in metrics)

    rows = {}
    for profile in ("choice", "cached"):
        modules = floors[profile]
        require(len(modules) == 8, f"{profile} runtime count")
        rows[f"Publication gate, {profile}"] = cells([modules["Burst"]])
        rows[f"All eight modules, {profile}"] = cells(modules.values())
        name = "Keccak GKR, either profile"
        core = cells([modules["P128KeccakGkrModule"]])
        require(rows.setdefault(name, core) == core, "split the Keccak GKR row by profile")
    for label, values in rows.items():
        matches = [line for line in text.splitlines() if line.startswith(f"| {label} |")]
        require(matches == [f"| {label} | {values} |"], f"update docs/testing/keccak.md for {label}")


def main():
    folder = ROOT / "research/indexed"
    profiles = {k: json.loads((folder / f"{k}.json").read_bytes()) for k in ("choice", "cached")}
    verify_routes(profiles, (folder / "README.md").read_text(encoding="utf-8"))
    verify_campaigns((ROOT / "foundry.toml").read_text(encoding="utf-8"),
                     (ROOT / "docs/testing.md").read_text(encoding="utf-8"))
    verify_keccak(json.loads((folder / "coverage_floors.json").read_bytes()),
                  (ROOT / "docs/testing/keccak.md").read_text(encoding="utf-8"))
    print("Matched replay routes, costs, both Foundry campaigns and Keccak coverage.")


if __name__ == "__main__":
    main()
