"""Independent role controls with the pinned historical prefix and signed native duties."""

import json
from pathlib import Path
from sys import argv
from eth_hash.auto import keccak

from reader.codec import blob, check, ZERO
from research.descriptor_keys.checks import pinned
from research.ordered_roles.checks import Small
from research.ordered_roles.install import permutation
from research.thousand_prefix.source import fixed
from research.thousand_roles.checks import signature, votes, controls, SUFFIX
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import ROOT, calldata
from tools.r19.shs_fixture import tagged
from .build import guard
from .install import WIN, NAME, HEAD, inputs, install


class Audit(Small):
    def push(self, name, method, *args, **kwargs):
        if name == NAME and method == "startVerifier":
            data = calldata(self.artifacts[NAME], "constructor", self.addresses[WIN], self.addresses[WIN])
            self.rpc("eth_call", {"from": self.users[0], "data": data, "gas": hex(16_000_000)},
                     "latest", expected_error=hx(keccak(b"BadSetup()")[:4]))
            self.cases["mismatched helper"] = "BadSetup()"
            self.reject("no verifier", "BadSetup()", "register", self.table.hashes, self.table.heads, self.proof)
            self.reject("wrong verifier creation", "WrongVerifier()", method, args[0][:-1])
            check(self.call(NAME, "verifier") == ZERO, "failed creation persisted")
        answer = super().push(name, method, *args, **kwargs)
        if name == NAME and method == "startVerifier":
            self.reject("repeat verifier", "BadSetup()", method, *args)
        return answer


def run(archive, companion, old, new, output, modular=False):
    if modular:
        from research.small_prefix import install as prior
    else:
        from research.reweight_prefix import install as prior
    guard(output)
    suffix = pinned(archive / "suffix.json", SUFFIX)
    manifest = json.loads(fixed(archive / "manifest.json"))
    network = blob(manifest["config"]["network"])
    with chain() as rpc:
        lab = Audit(rpc, old)
        lab.cases = {}
        lab.table, lab.proof, _ = inputs(archive)
        lab.order, lab.contract = permutation(lab.table.pages), NAME
        checked = prior(lab, archive, companion, seats=1000)
        first = len(lab.receipts)
        lab.out = new
        pin = install(lab, archive)
        check(pin == blob(suffix["manifest_pin"]), "wrong signed registration")
        last = len(lab.receipts)
        parent, previous = HEAD, lab.call(WIN, "mix")
        seeds = {e: lab.call(WIN, "initialSeed", e) for e in (36, 37)}
        blocks = suffix["blocks"]
        checkpoints, count = {}, 0
        for slot, b in zip(range(288, 321), blocks, strict=True):
            epoch, i, root = slot // 8, b["proposer_index"], blob(b["root"])
            check(b["slot"] == slot and b["epoch"] == epoch and b["day"] == 20747
                  and blob(b["parent"]) == parent and blob(b["previous_mix"]) == previous
                  and blob(b["seed_mix"]) == seeds[epoch], "wrong branch")
            if slot % 8 == 0:
                checkpoints[epoch] = root
            digest = tagged("6529.ChainProposal.v1", ["bytes32", "uint64", "bytes32"], [network, slot, root])
            proposal = (slot, seeds[epoch], i, root, signature(manifest["grant"], b["proposal"], 2, slot, slot, i, digest))
            check(lab.call(NAME, "checkProposal", *proposal) == b"", "wrong proposal")
            digest = tagged("6529.ChainRandao.v1", ["bytes32", "uint64"], [network, epoch])
            reveal = (slot, i, blob(b["opening"]), previous, signature(manifest["grant"], b["randao"], 3, slot, slot, i, digest))
            previous = lab.call(NAME, "revealed", *reveal)
            check(previous == blob(b["mix"]), "wrong mix")
            parent = root
            if slot % 8 == 7:
                seeds[epoch + 2] = previous
            if slot > 288:
                target = (slot - 1) // 8
                group, _ = votes(lab, manifest["grant"], checked["weights"], b, seeds[target], network, checkpoints[target])
                count += len(group[2])
                if slot == 313:
                    controls(lab, proposal, reveal, group)
        check(count == 3999, "missing votes")
        check(len(lab.cases) == 54, "missing controls")
        answer = dict(manifest=hx(pin), proposals=33, reveals=33, votes=count, controls=lab.cases,
                      enrollment=lab.receipts[first:last], dutySamples=lab.receipts[last:])
        if modular:
            check(first == 76, "incomplete prefix")
            answer["prefixCalls"] = first
        guard(output)
        with output.open("x", encoding="utf8") as stream:
            json.dump(answer, stream, indent=2)
        print(hx(pin), count, len(lab.cases), flush=True)


if __name__ == "__main__":
    modular = argv[1:2] == ["--modular"]
    run(*map(Path, argv[2:] if modular else argv[1:]), modular=modular)
