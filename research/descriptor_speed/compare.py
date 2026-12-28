"""Check both closed chains against the previous deployment and signed profiles."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from eth_hash.auto import keccak
from reader.codec import check
from tools.r19.sepolia import raw
from research.descriptor_keys.build import role
from research.descriptor_keys.checks import pinned, READER

BASE = "d7cb3d627b961b5dca4e88b06efbcb0862c0f564a5a07a8dcde6b9f3eca12d1b"
READER_CREATION = "0xef30b09f64db8bc65afe054af51549f13df96b4cd7ffecb57a40456fa39b57d3"
SOURCE = "ccaf4055c07df40a9694d7dfcd23cc14e8436b1f6e6c4ebcd62996c9b30b9d28"


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def artifact(output, name):
    return output / (name + ".sol") / (name + ".json")


def gas(data):
    calls = [frame["receipt"]["gas"] for frame in data["frames"]]
    setup = data["contracts"][READER]["gas"]
    return dict(deploy=setup, nine=sum(calls), peak=max(calls), total=setup + sum(calls))


def compare(legacy, output, receipt, trial, size, pin):
    name = role(size)
    old = pinned(legacy / ("verify" + trial + ".json"), pin["checksSha256"])
    new = json.loads(receipt.read_bytes())
    check(old["contracts"] == pin["contracts"], "different reference")
    original = legacy / ("v" + str(size))
    for file, expected in pin["sourcesSha256"].items():
        check(sha(original / "research/descriptor_keys" / file) == expected, "different source")
    before = original / "work/foundry-out"
    check(sha(artifact(before, name)) == sha(artifact(output, name)), "different role artifact")
    reader = json.loads(artifact(output, READER).read_bytes())
    check(reader["abi"] == json.loads(artifact(before, READER).read_bytes())["abi"], "different reader ABI")
    check("0x" + keccak(raw(reader["bytecode"]["object"])).hex() == READER_CREATION
          == new["contracts"][READER]["creation"], "wrong reader")
    check(old["contracts"][name] == new["contracts"][name], "changed role deployment")
    check(old["contracts"][READER]["address"] == new["contracts"][READER]["address"], "wrong order")
    for key in ["manifest", "profileSha256", "controls"]:
        check(old[key] == new[key], "different " + key)
    for a, b in zip(old["frames"], new["frames"], strict=True):
        for key in ["slot", "digest", "weight"]:
            check(a[key] == b[key], "different frame " + key)
        for key in ["number", "sender", "contract", "action", "size", "nonzero", "calldata",
                    "accepted", "seat", "preview", "refused"]:
            check(a["receipt"][key] == b["receipt"][key], "different transaction " + key)
    old_gas, new_gas = gas(old), gas(new)
    return dict(contracts=new["contracts"], checksSha256=sha(receipt), configSha256=new["profileSha256"],
                baseline=old_gas, measured=new_gas, saved=old_gas["total"] - new_gas["total"],
                controls=len(new["controls"]), frames=len(new["frames"]))


def run(legacy, output, receipts, destination):
    check(sha(Path(__file__).with_name("DescriptorKeys.sol")) == SOURCE, "wrong reader source")
    pins = pinned(legacy / "pins.json", BASE)
    result = dict(baselineSha256=BASE, sourceSha256=SOURCE, artifactSha256=sha(artifact(output, READER)))
    for trial, size in [("05", 1000), ("06", 2000)]:
        receipt = receipts / ("replay" + trial + ".json")
        result[trial] = compare(legacy, output, receipt, trial, size, pins[trial])
        print(trial, result[trial]["measured"], result[trial]["saved"])
    with destination.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
    print(sha(destination))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
