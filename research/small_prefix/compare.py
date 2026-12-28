"""Differential controls against the pinned raw 1k ordered delivery and the first fresh split trial."""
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
from .build import capacity, OUT, WORK, ROOT, BASE, HELPERS, artifact, bytecodes
from .replay import install


class ControlLab(Lab):
    controls = 0

    def push(self, name, method, *args, **options):
        if name == "BlsWindow" and method in ("prepare", "complete"):
            index = 2 if method == "prepare" else 1
            frames = args[index]
            for pos in range(4):
                block, state, randao, proposal, votes, transactions = frames[pos]
                check(len(votes) == 1, "expected one vote group")
                other = frames[(pos+1) % 4]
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
    check(WORK != ROOT and not (WORK / "calls.jsonl").exists(), "use an unused reproduction directory")
    previous = BASE / "work/foundry-out"
    reference, first = load(ROOT.parent / "ordered-delivery/n1000",
                            "4cad79e918e1b2ef35a065937f029dd35148367c452a4da108ede2240ceb86ab")
    split, second = load(ROOT, "5d1fae07a6d5ed98d233dd2327d63a9f81a912b138e0f4d01d050c8790dc0a07")
    a, b = signature(previous), signature(OUT)
    check(a.keys() - b.keys() == {"startProofs"} and all(a[k] == b[k] for k in a.keys() & b.keys()), "different API")
    check(bootstrap(previous, reference[0]) == bootstrap(OUT, split[len(HELPERS)])[:3], "different public bootstrap")
    stage = {}
    for name in ("BlsWindow.prepare", "BlsWindow.complete"):
        expected, = [r for r in reference if r["action"] == name]
        actual, = [r for r in split if r["action"] == name]
        check(actual["input"] == expected["input"] and expected["from"] == actual["from"], "changed stage")
        stage[name] = {"sha256":sha256(raw(actual["input"])).hexdigest(), "bytes":len(raw(actual["input"]))}
    def outputs(report):
        return [item for r in report["receipts"] if r["action"].startswith("BlsWindow.") for item in r.get("events", [])]
    check(outputs(first) == outputs(second) and len(outputs(second)) == 6, "different event")
    with chain() as rpc:
        lab = ControlLab(rpc, OUT)
        case = install(lab, closed / "seats-05-through-320", closed / "old-openings-279/seats-05.json")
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
