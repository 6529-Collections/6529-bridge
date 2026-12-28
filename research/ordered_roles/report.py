"""Compare frozen enrollment and frame evidence and record the build pins."""

import json
from pathlib import Path
from sys import argv

from reader.codec import check
from research.descriptor_keys.build import role
from research.descriptor_keys.checks import pinned, READER
from research.descriptor_speed.compare import compare, sha
from .trial07 import PROFILE

ANCHOR = "03f33f35a10cc10aa681cf4aa3fad08f1e4404af78a28a92ae87a5dbf2a157b3"
SOURCES = {
    "DescriptorKeys.sol": "01a33b7946be26eb767ccf6d491c95204b82c6f03d3d33488f060edf955dcd50",
    "GrantArrays.sol": "7ec377d5b8e3b67ff90887592d8c81c5a7f2cf0b03bc232fb207c08c4e76f157",
    "ManyDuties.sol": "e4e99820fe6ad3abf3e581a202a7210fa4ec2cdf4dcb7b8bf86d39b30762f614",
}


def audit(root, trial, size):
    name = role(size)
    base = root / ("full07.json" if trial == "07" else "verify" + trial + ".json")
    packed = root / ("rw" + trial + ".json")
    a, b = [json.loads(path.read_bytes()) for path in (base, packed)]
    for key in ("manifest", "grant", "openings", "authority", "roles", "controls", "duties", "prior"):
        check(a[key] == b[key], "changed " + key)
    check(a["contracts"][name]["runtime"] == b["contracts"][name]["runtime"], "changed role reader")
    for left, right in zip(a["receipts"], b["receipts"], strict=True):
        for key in ("action", "sender", "calldata", "preview", "accepted", "refused", "page", "commitment",
                    "registrationSha256", "orderSha256"):
            check(left.get(key) == right.get(key), "changed " + key)
    metrics = {}
    for mode, reference, variant, path in [("full", a, "b", base), ("packed", b, "r", packed)]:
        source = root / ("b" + str(size)) / "research/ordered_roles" / (name + ".sol")
        reader = root / (variant + str(size)) / ("research/descriptor_speed" if variant == "r"
                                              else "research/ordered_roles") / "DescriptorKeys.sol"
        check(reference["duties"]["votes"] == 9 * size // 8 - 1, "missing voters")
        check(reference["ordered"]["gas"] + reference["retryGas"] < reference["prior"]["gas"], "cost")
        metrics[mode] = dict(receiptSha256=sha(path), roleSourceSha256=sha(source), readerSourceSha256=sha(reader),
                             contracts=reference["contracts"], prefixCalls=reference["prefix"],
                             enrollment=reference["ordered"], retryGas=reference["retryGas"],
                             completeGas=reference["finalGas"], completeBytes=reference["finalBytes"])
    return dict(manifest=a["manifest"], grant=a["grant"], openings=a["openings"], authority=a["authority"],
                prior=a["prior"], ordered=metrics, controls=len(a["controls"]), votes=a["duties"]["votes"])


def run(root, output):
    legacy, speed = root.parent / "descriptor-keys", root.parent / "descriptor-speed"
    reference = pinned(legacy / "verify07.json", ANCHOR)
    pin = dict(checksSha256=ANCHOR, sourcesSha256=SOURCES, contracts=reference["contracts"])
    check(reference["profileSha256"] == PROFILE, "wrong signed frame profile")
    result = dict(frame07=compare(legacy, speed / "o7", speed / "replay07.json", "07", 4096, pin))
    source = Path(__file__).parent
    result["files"] = {p.name: sha(p) for p in sorted(source.iterdir()) if p.suffix in (".py", ".sol")}
    for trial, size in [("05", 1000), ("06", 2000), ("07", 4096)]:
        result[trial] = audit(root, trial, size)
        print(trial, result[trial]["votes"], "votes per branch")
    with output.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2)
    print(sha(output))


if __name__ == "__main__":
    run(*map(Path, argv[1:]))
