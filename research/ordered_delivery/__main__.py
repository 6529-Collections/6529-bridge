"""Single-run private adapter. Reuse the frozen stage, vote, delivery and audit logic."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

from reader.codec import check
from research.ordered_roles.install import install as enroll
from research.reweight_prefix import install as predecessor
from research.thousand_delivery import __main__ as direct
from research.thousand_delivery.audit import audit
from research.thousand_delivery.profiles import Trial
from research.shs_quorum.report import totals

MIB = 1 << 20


def budget(root, extra):
    check(shutil.disk_usage(root).free > 19 * (1 << 30) + extra, "disk guard")
    check(sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) + extra < 100 * MIB, "output cap")


def guard(root):
    def check_write(event, args):
        if event == "open":
            name, mode, _ = args
            if isinstance(name, str) and mode and any(k in mode for k in "wax+"):
                path = Path(name).resolve()
                if path.is_relative_to(root):
                    budget(root, (36 if path.name == "calls.jsonl" else 1) * MIB)
    sys.addaudithook(check_write)


class Ordered(Trial):
    def prefix(self, lab, archive, companion=None):
        return predecessor(lab, archive, companion, self.seats)

    def roles(self, lab, archive):
        return enroll(lab, archive, self.seats)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(root, archive, companion, seats, swap=False):
    root = root.resolve(strict=True)
    work = root / f"n{seats}"
    budget(root, 40 * MIB)
    guard(root)
    trial = Ordered(seats, True)
    inputs = root.parent
    opts = SimpleNamespace(archive=archive, companion=companion,
                           prefix=inputs / f"reweight-prefix/work{seats}/work/foundry-out",
                           roles=inputs / f"ordered-roles/b{seats}/work/foundry-out",
                           link=inputs / f"many/sliced/n{seats}/work/foundry-out",
                           reader=inputs / "seats04/clean01/reader")
    artifacts = {}
    for group, names in [(opts.prefix, ("BlsWindow", "SeatBook", "ShortProofs")),
                         (opts.roles, (trial.duties,)), (opts.link, (trial.bridge,)),
                         (opts.reader, ("StateFacts", direct.APP))]:
        for name in names:
            artifacts[name] = digest(group / (name + ".sol") / (name + ".json"))
    data = trial.package(archive)
    work.mkdir()
    with direct.chain() as rpc:
        lab = direct.Lab(rpc, opts.prefix)
        before, enrolled, pin, weights = direct.install(lab, opts, data, trial)
        start = len(lab.receipts)
        delivery = direct.Delivery(lab, work, data, weights, trial)
        delivery.submit(32, True, swap, archive, 32)
        receipts = lab.receipts
        success = [r for r in receipts[start:] if r["accepted"]]
        failed = [r for r in receipts[start:] if not r["accepted"]]
        check([r["action"] for r in failed] == list(direct.REFUSALS), "missing controls")
        metrics = dict(prefix=totals(receipts[:before]), enrollment=totals(receipts[before:enrolled]),
                       reader=totals(receipts[enrolled:start]), update=totals(success),
                       frames=totals([r for r in success if "offset" not in r]),
                       voting=totals([r for r in success if "offset" in r]), refusals=totals(failed),
                       maxGas=max(r["gas"] for r in success), maxBytes=max(r["size"] for r in success))
        result = dict(callsSha256=direct.transcript(lab, work), companionSha256=digest(companion),
                      linkSha256=sha256(data["evidence"]).hexdigest(), profile=trial.version,
                      sliced=True, seats=seats, handoff=delivery.handoff, selected=direct.hx(delivery.e),
                      target=direct.hx(delivery.t), bootstrap=direct.hx(pin), manifest=direct.hx(data["manifest"]),
                      state=direct.hx(delivery.latest()[2]), omitted=data["omitted"],
                      absentWeight=weights[data["omitted"]], weights=data["weights"], late=data["late"],
                      score=36, raters=1, size=32, addresses=lab.addresses, metrics=metrics, receipts=receipts,
                      terminal=direct.hx(data["roots"][320]), artifactSha256=artifacts,
                      runtimeSha256={k: sha256(direct.raw(rpc("eth_getCode", addr, "latest"))).hexdigest()
                                     for k, addr in lab.addresses.items()})
        (work / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    checked = audit(work, trial, data, weights)
    (work / "audit.json").write_text(json.dumps(checked, indent=2) + "\n", encoding="utf8")
    print(json.dumps(metrics), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    for key in ("root", "archive", "companion"):
        parser.add_argument(key, type=Path)
    parser.add_argument("seats", type=int, choices=[1000, 2000, 4096])
    parser.add_argument("--swap", action="store_true")
    run(**vars(parser.parse_args()))
