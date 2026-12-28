"""Downstream Prague control only. Never an Amsterdam deployment measurement."""

from pathlib import Path
from sys import argv

from research.reweight_prefix import install
from research.thousand_delivery import __main__ as direct
from research.thousand_delivery.profiles import Trial
from research.ordered_delivery.__main__ import guard, budget, MIB
from .__main__ import downstream


def exercise(work, archive, companion, prefix, roles, link, reader):
    root = work.resolve().parent
    budget(root, 8*MIB)
    guard(root)
    work.mkdir()
    trial = Trial(1000, True)
    data = trial.package(archive)
    with direct.chain() as rpc:
        lab = direct.Lab(rpc, prefix)
        old = install(lab, archive, companion, seats=1000)
        paths = dict(roles=roles, link=link, reader=reader)
        _, _, pin, weights = downstream(lab, old, archive, data, trial, paths, {})
        delivery = direct.Delivery(lab, work, data, weights, trial)
        delivery.submit(32, True, False, archive, 32)
        print("Prague control only", pin.hex(), delivery.handoff, flush=True)


if __name__ == "__main__":
    exercise(*map(Path, argv[1:]))
