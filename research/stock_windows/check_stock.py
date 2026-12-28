"""Verify the first signed stock handover and all earlier sealed prefix limits."""

import argparse
from pathlib import Path

from reader.codec import check
from research.stock_index import Pin

from . import Reader, plan, terminal

SEALS = (
    Pin(72, "e22635f2186d898f09ba178941e34e7a030ad2706ac15a623e40ab39cc9979c7"),
    Pin(2640, "d6dced01d15b1a23abe7b728e08f41a6cc541d6c28ef4aa9f9835273cfbd0350"),
    Pin(2880, "7ad976f7a91ac0a47f66b3e3db0801e6d5f64b6262212ecc3726a3473ff18611"),
    Pin(2928, "8bbffcb036cd7b51ad21712587bca9e49ec7504a47aaf335f0d34ce15e18a001"),
    Pin(2952, "dc97459cd91fb93263d9f6114dfc6bba29ab6932e016760c08d88a7b839d550b"),
)


def rejects(fn, reason):
    try:
        fn()
    except ValueError as exc:
        check(str(exc) == reason, "different refusal")
        return
    raise ValueError("missing refusal " + reason)


def verify(directory):
    check((directory / "rows/2952.json").is_file(), "need the closed slot-2952 tip")
    previous = None
    for i, pin in enumerate(SEALS):
        s = Reader.open(directory, pin, earlier=SEALS[:i])
        for h in s._manifest:
            s.row(h)
        route = plan(s, 1)
        if pin.slot < 2952:
            rejects(lambda s=s: s.row(2952), "outside sealed heights")
        if pin.slot == 72:
            origin = plan(s, 0)
            check(terminal(s, origin)["height"] == 16, "different first checkpoint")
            rejects(
                lambda s=s, origin=origin: terminal(s, origin, epoch=7),
                "no terminal match: end-of-prefix",
            )
        if pin.slot < 2880:
            check(
                not route["handover"]
                and route["stop"]["reason"] == "missing-finalized-record",
                "accepted a future handover",
            )
            continue
        rejects(lambda s=s: s.row(1000), "outside-export-window")
        (choice,) = route["handover"]
        check(
            (
                choice["epoch"],
                choice["height"],
                choice["targetEpoch"],
                choice["supportEpoch"],
                choice["weight"],
                choice["participants"],
            )
            == (330, 2640, 332, 333, 5, 47),
            "different preparation",
        )
        if pin.slot == 2880:
            rejects(
                lambda s=s, route=route: terminal(s, route),
                "no terminal match: missing-finalized-record",
            )
            continue
        end = terminal(s, route)
        check(
            end == terminal(s, route, epoch=360) == terminal(s, route, height=2880),
            "terminal coordinates disagree",
        )
        check(
            (
                end["targetEpoch"],
                end["supportEpoch"],
                end["weight"],
                end["participants"],
                end["elapsedMs"],
            )
            == (362, 363, 5, 31, 86_400_000)
            and end["root"]
            == "0x5ba62d0d455f195880d7128e3cee44b610109b09acf633fe0b9b1453d5eef74f",
            "different publication",
        )
        if previous:
            check(previous == (route, end), "prefix changed an earlier choice")
        previous = route, end
    print(
        "Verified five immutable prefixes, unavailable future rows and the exact 24-hour checkpoint."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    verify(parser.parse_args().directory)
