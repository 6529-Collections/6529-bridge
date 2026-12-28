"""Rebuild each source link and ancestry opening from the sealed native fixture."""

from argparse import ArgumentParser
from pathlib import Path

from reader.codec import check
from research.r20_catchup.compare import checked, expectations, qualify
from research.r20_compact.source import history
from research.r20_large_input import source
from research.r20_resume.__main__ import save
from research.r20_tail_resume.archive import load
from tools.r19.shs_cost import hx

from .archive import LARGE_REFERENCE, REFERENCE, VERSIONS, case, profile


def derive(base, folder, oracle, large_build=None, *, version=35, seats=None):
    seats = seats or (1024 if large_build else 256)
    groups, _, _ = profile(base, version, seats, large_build)
    reference = checked(oracle, LARGE_REFERENCE if seats == 1024 else REFERENCE)
    native = source.load(folder)
    links = expectations(native, reference, version)
    qualified = {}
    paths = {}
    for group, digest in groups.items():
        group_summary = load(base / group / "summary.json", digest)
        for mode in group_summary["cases"]:
            trace, _, pin, path, stamp = case(
                base, group, mode, large_build, version=version, seats=seats
            )
            check(native.pin.hex() == pin["bootstrap"][2:], "anchor")
            qualify(native, links, path, trace, version, mode)
            qualified[group + "/" + mode] = stamp
            height = pin["previousHeight"]
            if str(height) not in paths:
                paths[str(height)] = hx(history(native.frames, height, 6064))
    _, link, _, weights = links[6064]
    return {
        "archives": qualified,
        "anchor": hx(native.pin),
        "fullLink": hx(link),
        "rows": hx(weights),
        "paths": paths,
        "blocks": len(native.frames),
        "records": len(native.final),
        "handovers": len(links) - 1,
    }


def main():
    p = ArgumentParser(description=__doc__)
    for name in ("base", "archive", "oracle", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--large-build", type=Path)
    p.add_argument("--version", type=int, choices=VERSIONS, default=35)
    p.add_argument("--seats", type=int, choices=(256, 1024))
    args = p.parse_args()
    result = derive(
        args.base,
        args.archive,
        args.oracle,
        args.large_build,
        version=args.version,
        seats=args.seats,
    )
    print(save(args.output.parent, args.output.name, result))


if __name__ == "__main__":
    main()
