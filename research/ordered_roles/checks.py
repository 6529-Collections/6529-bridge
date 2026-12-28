"""Test ordered enrollment and failover on disposable private chains."""

from hashlib import sha256
import json
from pathlib import Path
from sys import argv

from eth_hash.auto import keccak
from reader.codec import blob, check, u, ZERO
from research.descriptor_keys.build import role
from research.descriptor_keys.checks import EXPECTED, READER, context, controls, pinned
from research.descriptor_keys.install import deploy_reader
from research.many_roles.checks import signature
from research.many_roles.regression import Audit as Larger
from research.thousand_roles.checks import Audit as Smaller
from tools.r19.shs_cost import chain, hx
from tools.r19.shs_fixture import tagged
from .install import inputs, install, permutation

BASE = {
    1000: "f22b49bd599c74dbfe5c28514676c77502a9a848bb2184c7c797ad5f938f9b16",
    2000: "96902722bece68bed747224da503aece548038c97f920752596c7f9eff3a5343",
    4096: "2a191ad2a64760ebff5ce3ca8a924362a876f9f9d9e32b56f492050705272e65",
}


class OrderAudit:
    def reject(self, label, expected, method, *args):
        # Altered keys now fail the original page commitment before the final scan.
        if label in ("local duplicate", "prior page duplicate", "cross-page key", "same role key"):
            expected = "WrongPage()"
        super().reject(label, expected, method, *args)

    def push(self, name, method, *args, **kwargs):
        if name != self.contract:
            return super().push(name, method, *args, **kwargs)
        if method == "register":
            self.reject("before register", "BadSetup()", "complete", self.order)
        if method == "openPage" and args[0] == 0:
            self.reject("missing pages", "BadSetup()", "complete", self.order)
        if method == "complete":
            order, = args
            check(self.order == order and self.call(name, "manifest") == ZERO, "different order or ready")
            self.reject("read before scan", "BadSetup()", "descriptorTables")
            self.reject("use before scan", "InvalidDuty()", "revealed", 288, 0, u(1, 32), ZERO, bytes(2264))
            for label, bad in (
                ("empty order", b""),
                ("odd bytes", order[:-1]),
                ("short", order[2:]),
                ("long", order + order[:2]),
                ("out of range", order[:-2] + u(len(order) // 2, 2)),
                ("wrong order", order[2:4] + order[:2] + order[4:]),
                ("duplicate", order[2:4] + order[2:]),
                ("different end", order[:-4] + order[-2:] + order[-4:-2]),
            ):
                self.reject(label, "WrongRoleKey()", method, bad)
            # First sender supplies a duplicate in the very last position.
            super().push(name, method, order[:-2] + order[-4:-2], seat=1, refused="WrongRoleKey()")
            check(self.call(name, "manifest") == ZERO and self.call(name, "opened") == u(len(self.table.pages), 32),
                  "failed attempt changed readiness")
            self.reject("read after failed scan", "BadSetup()", "descriptorTables")
            self.reject("replace page", "WrongPage()", "openPage", 0, self.table.pages[0])
        answer = super().push(name, method, *args, **kwargs)
        if method == "complete":
            self.reject("replay", "BadSetup()", method, *args)
            check(self.receipts[-2]["sender"] != self.receipts[-1]["sender"], "no failover")
        return answer


class Small(OrderAudit, Smaller):
    pass


class Large(OrderAudit, Larger):
    pass


def verify_frames(lab, archive, expected, weights):
    size = len(weights)
    blocks = pinned(archive / "suffix.json", expected["suffixSha256"])["blocks"]
    name, network = lab.contract, lab.call(lab.contract, "network")
    votes = 0
    for slot, row in zip(range(312, 321), expected["frames"], strict=True):
        b = blocks[slot - 288]
        c, voters = context(blocks, slot)
        _, i, propseed, voteseed, root, parent, source_epoch, source, target = c
        proposal = tagged("6529.ChainProposal.v1", ["bytes32", "uint64", "bytes32"], [network, slot, root])
        sig = signature(lab.table, b["proposal"], 2, slot, slot, i, proposal)
        check(lab.call(name, "checkProposal", slot, propseed, i, root, sig) == b"", "proposal")
        reveal = tagged("6529.ChainRandao.v1", ["bytes32", "uint64"], [network, slot // 8])
        sig = signature(lab.table, b["randao"], 3, slot, slot, i, reveal)
        check(lab.call(name, "revealed", slot, i, blob(b["opening"]), blob(b["previous_mix"]), sig)
              == blob(b["mix"]), "reveal")
        duty = slot - 1
        common = (voteseed, parent, source_epoch, source, target)
        vote = tagged("6529.ChainVote.v1",
                      ["bytes32", "uint64", "bytes32", "uint64", "bytes32", "uint64", "bytes32", "bytes32"],
                      [network, duty, parent, source_epoch, source, duty // 8, target, lab.table.roster])
        sigs = [signature(lab.table, v["duty"], 1, duty, slot, v["index"], vote) for v in b["votes"]]
        for j in range(0, len(voters), 46):
            group = voters[j:j+46]
            answer = lab.call(name, "checkVotes", duty, slot, group, *common, sigs[j:j+46])
            check(answer == vote + u(sum(weights[k] for k in group), 32), "different voter result")
            votes += len(group)
        digest = blob(row["indexed32ForFrame"])
        weight = sum(weights[k] for k in voters)
        check(row["slot"] == slot and row["sidecarCount"] == len(voters) + 1 and
              lab.call(READER, "frame", c, voters) == digest + u(weight, 32), "different descriptor")
    return dict(proposals=9, reveals=9, votes=votes, descriptorControls=controls(lab, blocks, size))


def metrics(receipts):
    return dict(count=len(receipts), gas=sum(r["gas"] for r in receipts),
                data=sum(r["size"] for r in receipts), peakGas=max(r["gas"] for r in receipts),
                peakBytes=max(r["size"] for r in receipts))


def run(archive, old, new, baseline, output, size, profile=None, companion=None):
    previous = pinned(baseline, BASE[size])
    table, _, root = inputs(archive, size)
    with chain() as rpc:
        lab = (Small if size == 1000 else Large)(rpc, old)
        lab.table, lab.order, lab.cases, lab.contract = table, permutation(table.pages), {}, role(size)
        if companion is not None:
            from research.reweight_prefix import install as prefix
            prior = prefix(lab, archive, companion, size)
        elif size == 1000:
            from research.thousand_prefix import install as prefix
            prior = prefix(lab, archive)
        else:
            from research.many_prefix import install as prefix
            prior = prefix(lab, archive, size)
        first = len(lab.receipts)
        lab.out = new
        manifest = install(lab, archive, size)
        receipts = lab.receipts[first:]
        good = [r for r in receipts if r["accepted"]]
        bad, = [r for r in receipts if not r["accepted"]]
        check(good[-1]["action"].endswith(".complete") and bad["refused"] == "WrongRoleKey()", "wrong failover")
        for a, b in zip(previous["receipts"], good[:-1], strict=True):
            for key in ("action", "seat", "preview", "contract", "commitment", "registrationBlockRoot",
                        "registrationSha256", "page"):
                check(a.get(key) == b.get(key), "changed " + key)
            if not a["action"].endswith(".constructor"):
                check(a["calldata"] == b["calldata"], "different wire")
        check(all(r["size"] <= 125000 and r["gas"] < 16000000 for r in receipts), "cap exceeded")
        check(hx(manifest) == previous.get("manifest", previous["receipts"][-1].get("manifest")), "changed manifest")
        summary = dict(count=size, prefix=first, manifest=hx(manifest), authority=hx(root),
                       grant=hx(table.assignment), openings=hx(table.openings), roles=3*size, controls=lab.cases,
                       prior=metrics(previous["receipts"]), ordered=metrics(good), retryGas=bad["gas"],
                       finalGas=good[-1]["gas"], finalBytes=good[-1]["size"], receipts=receipts)
        print(summary["prior"], summary["ordered"], summary["retryGas"], flush=True)
        summary["contracts"] = deploy_reader(lab, size)
        if size in EXPECTED or profile is not None:
            from .trial07 import PROFILE
            expected = pinned(profile, PROFILE if size == 4096 else EXPECTED[size])
            check(expected["manifest"] == hx(manifest) and blob(expected["grant"]) == table.assignment, "wrong profile")
            summary["duties"] = verify_frames(lab, archive, expected, prior["weights"])
        if companion is not None:
            summary["companionSha256"] = sha256(companion.read_bytes()).hexdigest()
        with output.open("x", encoding="utf8") as f:
            json.dump(summary, f, indent=2)
        print(hx(manifest), len(lab.cases), sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    run(*map(Path, argv[1:6]), int(argv[6]), *map(Path, argv[7:]))
