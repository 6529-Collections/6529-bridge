"""Local consistency checks using the pinned comparison inputs without re-execution."""

from copy import deepcopy

from eth_abi import decode, encode

from .evidence import ENVELOPE, reconstruct
from .meter import check, priority, source


def controls():
    priority()
    _, report, frames = source("split")
    outcome = reconstruct("split", report, frames)
    check(len(outcome["windows"]) == 23, "all windows")

    def reject(r, f, expected):
        try:
            reconstruct("split", r, f)
        except ValueError as exc:
            check(str(exc) == expected, "unexpected refusal " + str(exc))
        else:
            raise ValueError("negative control accepted")

    changed = deepcopy(report)
    changed["history"][0]["observed"] = "0x" + "00" * 32
    reject(changed, frames, "published roots")

    changed = deepcopy(report)
    changed["eligibility"][0]["current"] = "0x0"
    reject(changed, frames, "voting weights")

    first = outcome["windows"][0]["advance"]
    i = next(j for j, (r, _) in enumerate(frames) if r["number"] == first)
    r, data = frames[i]
    altered = list(frames)
    altered[i] = (dict(r, preview=r["seat"]), data)
    reject(report, altered, "replacement")

    (wire,) = decode(["bytes"], data[4:])
    links, weights, memo, start, stop = decode(ENVELOPE, wire)
    altered_memo = memo[:-1] + bytes([memo[-1] ^ 1])
    wire = encode(ENVELOPE, [links, weights, altered_memo, start, stop])
    altered[i] = (r, data[:4] + encode(["bytes"], [wire]))
    reject(report, altered, "handoff event")

    altered[i] = (dict(r, logsHash=r["returnHash"]), data)
    reject(report, altered, "publication events")
    print("23 windows matched and all five offline controls refused")


if __name__ == "__main__":
    controls()
