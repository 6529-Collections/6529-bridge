"""Differential controls against the pinned raw 2k and 4k ordered delivery and the first fresh split trial."""
import json
from hashlib import sha256

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.shs_quorum.rehearse import transcript
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw, calldata, arg_type
from tools.r19.shs_cost import Lab

from .__main__ import fixture_dir
from .build import SIZE, capacity, OUT, WORK, ROOT, BASE, HELPERS, artifact, bytecodes
from .replay import install


class ControlLab(Lab):
    controls = 0

    def push(self, name, method, *args, **options):
        if name == "BlsWindow" and method in ("prepare", "resume", "complete"):
            index = 2 if method == "prepare" else 1
            frames = args[index]
            for pos in range(len(frames)):
                block, state, randao, proposal, votes, transactions = frames[pos]
                check(len(votes) == 1, "expected one vote group")
                other = self.other if method == "prepare" and pos == 0 else self.first
                end = 422 + int.from_bytes(block[322:326], "big")*25
                other_end = 422 + int.from_bytes(other[0][322:326], "big")*25
                different = block[:end-96] + other[0][other_end-96:other_end] + block[end:]
                check(block != different, "expected different archive signature")
                # The first substitution keeps a matching compressed and affine pair,
                # changing only the signature over the unchanged proposal.
                for reason, candidate, reveal, signed, points in (
                    ("BadSignature()", different, randao, other[3], votes),
                    ("InvalidPoint()", block, randao[:-1], proposal, votes),
                    ("InvalidPoint()", block, randao, proposal, [votes[0][:-1]]),
                ):
                    changed = list(frames)
                    changed[pos] = (candidate, state, reveal, signed, points, transactions)
                    msg = calldata(self.artifacts[name], method, *args[:index], changed, *args[index+1:])
                    tx = {"data":msg, "from":self.users[1], "gas":hex(16_000_000), "to":self.addresses[name]}
                    self.rpc("eth_call", tx, "latest", expected_error=hx(keccak(reason.encode())[:4]))
                    self.controls += 1
        return super().push(name, method, *args, **options)


def load(root, pin=None):
    calls = (root / "calls.jsonl").read_bytes()
    report = json.loads((root / "result.json").read_bytes())
    check(sha256(calls).hexdigest() == report["callsSha256"] == pin, "different calls")
    return [json.loads(x) for x in calls.splitlines()], report


def signature(out):
    art = artifact(out, "BlsWindow")
    return {row["name"]: (tuple(map(arg_type, row["inputs"])), tuple(map(arg_type, row["outputs"])), row["stateMutability"])
            for row in art["abi"] if row["type"] == "function"}


def bootstrap(out, row):
    art = artifact(out, "BlsWindow")
    fields, = [x["inputs"] for x in art["abi"] if x["type"] == "constructor"]
    init = bytecodes(out, "BlsWindow")[0]
    msg = raw(row["input"])
    check(msg.startswith(init), "wrong controller")
    return decode(list(map(arg_type, fields)), msg[len(init):])


def run():
    closed = fixture_dir()
    capacity()
    parent = ROOT / f'n{SIZE}'
    check(WORK != parent and not (WORK / "calls.jsonl").exists(), "use an unused reproduction directory")
    previous = BASE / "work/foundry-out"
    reference, first = load(ROOT.parent / f"ordered-delivery/n{SIZE}", {
        2000:"296d8245f3e6c15960bad361a52a25d7fa8167eb33cd1a9a4b87d2111f9630f6",
        4096:"a7cade2b398abac722470426c2d141e4e5588aa8fe4e2575a605ad4f935dc67e"
    }[SIZE])
    split, second = load(parent, {
        2000:"010f77ff511b85fb2e49a382aa3ada1eb545844863d6f40f92b33189b3e4ed89",
        4096:"f729cadae26052974918997ae3c77638614c61b7b8fea88e42b322b87d069027"
    }[SIZE])
    a, b = signature(previous), signature(OUT)
    if SIZE == 4096:
        check(b["complete"][1] == ("bytes",) and a["complete"][1] == () and "publish" in b, "wrong publication")
        b["complete"] = (b["complete"][0], (), b["complete"][2])
    check(a.keys() - b.keys() == {"startProofs"} and all(a[k] == b[k] for k in a.keys() & b.keys()), "different API")
    check(bootstrap(previous, reference[0]) == bootstrap(OUT, split[len(HELPERS)])[:3], "different public bootstrap")
    stage = []
    def original_proof(rows):
        return [r for r in rows if r["action"] in ("BlsWindow.prepare", "BlsWindow.resume", "BlsWindow.complete")]
    for expected, actual in zip(original_proof(reference), original_proof(split), strict=True):
        check(actual["input"] == expected["input"] and expected["from"] == actual["from"], "changed stage")
        stage.append({"action":actual["action"], "sha256":sha256(raw(actual["input"])).hexdigest(), "bytes":len(raw(actual["input"]))})
    check(len(stage) == (4 if SIZE == 2000 else 8), "stage count")
    def outputs(report):
        return [item for r in report["receipts"] if r["action"].startswith("BlsWindow.") for item in r.get("events", [])]
    check(outputs(first) == outputs(second) and len(outputs(second)) == 6, "different event")
    with chain() as rpc:
        lab = ControlLab(rpc, OUT)
        name = {2000:"seats-06",4096:"seats-07"}[SIZE]
        first_call, second_call = original_proof(reference)[:2]
        lab.first = decode(a["prepare"][0], raw(first_call["input"])[4:])[2][0]
        lab.other = decode(a["resume"][0], raw(second_call["input"])[4:])[1][0]
        case = install(lab, closed / name, closed / f"old-openings-279/{name}.json", SIZE)
        check(lab.controls == 24 and case["weights"] == second["weights"], "bad count or weights")
        check(second["runtimeSha256"] == {k:sha256(raw(rpc("eth_getCode", addr, "latest"))).hexdigest()
                                        for k,addr in lab.addresses.items()}, "different runtime")
        digest = transcript(lab, WORK)
        rows = [json.loads(r) for r in (WORK / "calls.jsonl").read_bytes().splitlines()]
        for r, s in zip(rows, split, strict=True):
            for key in ("action", "from", "input", "to", "created", "gasUsed", "logHash", "success"):
                check(r[key] == s[key], "changed " + key)
        detail = dict(rebuild=digest, journal=second["callsSha256"], old=first["callsSha256"],
                      controlRefusals=lab.controls, equivalentCalls=len(rows), matchingEvents=len(outputs(second)),
                      matchingFunctions=len(a.keys() & b.keys()), stages=stage, runtimeSha256=second["runtimeSha256"])
        print(json.dumps(detail))
        (WORK / "comparison.json").write_text(json.dumps(detail, indent=2)+"\n")
    capacity()


if __name__ == "__main__":
    run()
