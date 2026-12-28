"""From-scratch local journal for the 2,000- or 4,096-seat modular variant."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.small_pages.__main__ import artifacts
from .space import guard, budget
from research.thousand_delivery import __main__ as direct
from research.thousand_delivery.profiles import Trial
from research.shs_quorum.report import totals
from tools.r19.sepolia import ROOT, raw
from .install import install as roles
from .audit import audit, sha


def downstream(lab, old, archive, data, trial, paths, captured):
    from research.small_link import install as link
    from research.small_facts import install as facts
    before = len(lab.receipts)
    artifacts(lab, captured)
    lab.out = paths["roles"]
    manifest = roles(lab, archive, trial.seats)
    artifacts(lab, captured)
    enrolled = len(lab.receipts)
    check(manifest == data["manifest"] and old["head"] == data["roots"][287]
          and len(old["weights"]) == trial.seats
          and data["voteCounts"] == [trial.seats // 8 - 1] + [trial.seats // 8]*8, "different handover")
    hashes = [keccak(raw(lab.rpc("eth_getCode", lab.addresses[n], "latest")))
              for n in ("BlsWindow", trial.duties)]
    pin = direct.tagged("6529.SliceLink.v1", ["bytes32"] * 4, [old["plan"], manifest, *hashes])
    lab.out = paths["link"]
    address = link(lab, lab.addresses[trial.duties], pin, data["prior"])
    check(address == lab.addresses[trial.bridge] and lab.call(trial.bridge, "bootstrap") == pin
          and lab.call(trial.bridge, "roster") == old["roster"], "different link")
    artifacts(lab, captured)
    lab.out = paths["reader"]
    facts(lab, address, pin)
    artifacts(lab, captured)
    check(lab.call(direct.APP, "SUBJECT") == direct.NIC[3:35], "wrong subject")
    print("setup", before, enrolled, len(lab.receipts), direct.hx(pin), flush=True)
    return before, enrolled, pin, old["weights"]


def run(root, archive, companion, seats):
    from research.wide_small_prefix import install as predecessor
    root = root.resolve(strict=True)
    budget(root, 38)
    guard(root)
    work = root / f"n{seats}"
    prefix = root.parent / f"wide-small-prefix/n{seats}/work/foundry-out"
    paths = dict(prefix=prefix, roles=root / f"b{seats}/work/foundry-out",
                 link=root.parent / f"small-many-link/n{seats}/work/foundry-out",
                 reader=root.parent / "small-facts/final/out")
    captured = {}
    trial = Trial(seats, True)
    data = trial.package(archive)
    work.mkdir()
    with direct.chain() as rpc:
        lab = direct.Lab(rpc, prefix)
        old = predecessor(lab, archive, companion, seats=seats)
        before, enrolled, pin, weights = downstream(lab, old, archive, data, trial, paths, captured)
        start = len(lab.receipts)
        delivery = direct.Delivery(lab, work, data, weights, trial)
        delivery.submit(32, True, False, archive, 32)
        receipts = lab.receipts
        success = [r for r in receipts[start:] if r["accepted"]]
        failed = [r for r in receipts[start:] if not r["accepted"]]
        check([r["action"] for r in failed] == list(direct.REFUSALS), "missing controls")
        metrics = dict(prefix=totals(receipts[:before]), enrollment=totals(receipts[before:enrolled]),
                       reader=totals(receipts[enrolled:start]), update=totals(success),
                       frames=totals([r for r in success if "offset" not in r]),
                       voting=totals([r for r in success if "offset" in r]), refusals=totals(failed),
                       maxGas=max(r["gas"] for r in success), maxBytes=max(r["size"] for r in success))
        native, = decode(["address"], lab.call(trial.duties, "verifier"))
        inner, = decode(["address"], raw(rpc("eth_call", {"to": native,
                          "data": direct.hx(keccak(b"verifier()")[:4])}, "latest")))
        nested = {"NativeShs": native, "TrialXmss": inner}
        check(keccak(raw(rpc("eth_getCode", inner, "latest"))).hex()
              == "d3ac6a26159bcd73f8cca31bc226f7d03d16c3ade23630c7f7f2073e1a85a560", "wrong leaf verifier")
        result = dict(callsSha256=direct.transcript(lab, work), companionSha256=sha(companion),
                      linkSha256=sha256(data["evidence"]).hexdigest(), profile=trial.version, sliced=True,
                      seats=seats, handoff=delivery.handoff, selected=direct.hx(delivery.e), target=direct.hx(delivery.t),
                      bootstrap=direct.hx(pin), manifest=direct.hx(data["manifest"]), state=direct.hx(delivery.latest()[2]),
                      omitted=data["omitted"], absentWeight=weights[data["omitted"]], weights=data["weights"],
                      late=data["late"], score=36, raters=1, size=32, addresses=lab.addresses, metrics=metrics,
                      receipts=receipts, terminal=direct.hx(data["roots"][320]), artifactSha256=captured,
                      nested=nested, nestedInitSha256=sha(ROOT / "fixtures/r19/lean-xmss/init.bin"),
                      runtimeSha256={k: sha256(raw(rpc("eth_getCode", addr, "latest"))).hexdigest()
                                     for k, addr in {**lab.addresses, **nested}.items()})
        (work / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    verified = audit(work, trial, data, weights)
    (work / "audit.json").write_text(json.dumps(verified, indent=2) + "\n", encoding="utf8")
    print(json.dumps(verified["split"]), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("seats", type=int, choices=(2000, 4096))
    for key in ("root", "archive", "companion"):
        p.add_argument(key, type=Path)
    run(**vars(p.parse_args()))
