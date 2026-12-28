"""Compare the independent example or one frozen archive against its trial vector."""

import argparse
from hashlib import sha256
from pathlib import Path

from finality.codec import hx
from reader.codec import check, parse

from . import example, projection, verify
from .fixtures import HERE


def vector(t, *, include_lists=False):
    """Include the small example lists for tests without external files."""

    def row(r):
        result = {
            "day": r.day,
            "root": hx(r.root),
            "ce": hx(r.ce),
            "count": r.count,
            "W": r.w,
            "X": r.x,
            "F": r.f,
            "flags": r.flags,
            "keysHash": hx(r.keys_hash),
            "weightsHash": hx(r.weights_hash),
            "entriesSha256": sha256(r.entries).hexdigest(),
        }
        if include_lists:
            result.update(entries=hx(r.entries), keys=hx(r.keys), weights=hx(r.weights))
        return result

    return {
        "network": hx(t.network),
        "illustrativeScheduleRoot": hx(t.schedule_root),
        "activationSlot": t.activation_slot,
        "ruleVersion": t.rule_version,
        "suite": t.suite,
        "previous": row(t.previous),
        "current": row(t.current),
        "key": hx(t.key),
        "value": hx(t.value),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--size", type=int, choices=(1000, 2000, 4096))
    args = parser.parse_args()
    check(
        (args.size is None) == (args.archive is None),
        "specify both the directory and size",
    )
    trial = example() if args.size is None else projection(args.archive, args.size)
    name = str(args.size or "example")
    vectors = parse((HERE / "vectors.json").read_bytes())
    check(
        vector(trial, include_lists=args.size is None) == vectors[name],
        "different projected bytes",
    )
    check(
        verify(trial.key, trial.value, trial.current.entries, trial.expected)
        == trial.current,
        "wrong roster",
    )
    print(
        name,
        len(trial.value),
        trial.current.keys_hash.hex(),
        trial.current.weights_hash.hex(),
    )


if __name__ == "__main__":
    main()
