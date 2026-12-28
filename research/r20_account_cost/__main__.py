"""Compare two additive account checks at one authenticated pre-opening snapshot."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage

from eth_abi import decode
from eth_hash.auto import keccak

import research
from reader.codec import blob, check
from research.r20_bindings import compare, examples
from research.r20_list import projection
from research.r20_weights.replay import TABLE, _hex, _refuse, _runtime, _validate

from .build import HERE, build

PINS = json.loads((HERE.parent / "r20_weights/reference.json").read_bytes())


def check_examples():
    # Check the four-row fixture used by the Solidity controls against
    # the independent account-move projection. No operational authority.
    c = compare(examples()["changed-account"])
    a, b = c.previous, c.current
    check(
        a.keys_hash == b.keys_hash
        and a.roster.weights == b.roster.weights
        and a.pairs_hash != b.pairs_hash,
        "different account example",
    )
    source = (HERE / "FourSeats.sol").read_text(encoding="utf-8")
    for digest in (
        a.roster.root,
        b.roster.root,
        a.keys_hash,
        a.weights_hash,
        a.pairs_hash,
        b.pairs_hash,
    ):
        check(_hex(digest) in source, "different account control")


def reference_modules(path):
    # Read-only previous signed interpreter and pinned compiler outputs.
    for relative, digest in PINS["modules"].items():
        data = (path / relative).read_bytes().replace(b"\r\n", b"\n")
        check(
            sha256(data).hexdigest() == digest,
            "different predecessor dependency " + relative,
        )
    sys.path.insert(0, str(path))
    research.__path__.append(str(path / "research"))
    from research.reweight_prefix import install

    from tools.r19.daily_cost import chain
    from tools.r19.shs_cost import Lab

    class BeforeSuccessor(Lab):
        before = None

        def push(self, name, method, *args, **kwargs):
            if (
                name == "BlsWindow"
                and method == "openRoster"
                and args[:2] == (20747, 0)
            ):
                check(self.before is None, "duplicate old branch")
                self.before = self.rpc("evm_snapshot")
            return super().push(name, method, *args, **kwargs)

    return install, chain, BeforeSuccessor


def bill(receipts):
    return {
        "gas": sum(r["gas"] for r in receipts),
        "size": sum(r["size"] for r in receipts),
        "calls": len(receipts),
    }


def run_case(lab, comparison, lane):
    a, b = comparison.previous, comparison.current
    n = a.roster.count
    has_pairs = lane in ("v2", "firstPairs")
    first = lane in ("firstKeys", "firstPairs")
    cache = (
        ("LegacyPairs" if has_pairs else "R20LegacyWeights") if first else "R20Weights"
    )
    table = "PairProjection" if has_pairs else "Projection"
    pins = PINS["sizes"][str(n)]
    window = lab.addresses["BlsWindow"], blob(pins["window"])
    check(
        _runtime(lab, "BlsWindow") == window[1]
        and lab.call("BlsWindow", "authorized", 20747) == b.roster.root
        and lab.call("SeatBook", "progress", 20747) == bytes(32),
        "different authorized prior state",
    )
    lab.push("Projection", "constructor", n)
    check(
        _runtime(lab, "Projection") == blob(pins["projection"]),
        "different projected v1 provider",
    )
    if has_pairs:
        lab.push("PairProjection", "constructor", lab.addresses["Projection"])
        check(
            lab.call(table, "roots") == a.roster.root + b.roster.root,
            "different projection roots",
        )
    for side in (a, b):
        r = side.roster
        digest = side.pairs_hash if has_pairs else side.keys_hash
        check(
            decode(TABLE, lab.call(table, "table", r.day))
            == (digest, r.weights_hash, n, r.w, r.x, r.f),
            "different projected table",
        )
    args = (lab.addresses[table], blob(pins["bootstrap"]), _runtime(lab, table))
    lab.push(cache, "constructor", *args, *(window if first else ()))
    lab.push(
        "AccountBinding",
        "constructor",
        *window,
        lab.addresses[cache],
        _runtime(lab, cache),
        has_pairs,
    )
    _refuse(lab, "AccountBinding", "bind", (), "Unavailable()")
    if first:
        _refuse(lab, cache, "open", (20747, b.roster.weights), "Unavailable()")
        lab.push(cache, "bindLegacy", seat=1, preview=2)
        check(
            lab.call(cache, "legacyHash")
            == (a.pairs_hash if has_pairs else a.keys_hash)
            and int.from_bytes(lab.call(cache, "legacyCount"), "big") == n,
            "different ordered legacy pairs",
        )
        _refuse(lab, cache, "bindLegacy", (), "AlreadyOpen()")
    _validate(lab, cache, b.roster)
    check(
        lab.call("AccountBinding", "boundRoot") == bytes(32), "premature account reuse"
    )
    _, logs = lab.push("AccountBinding", "bind", seat=1, preview=2)
    check(
        lab.call("AccountBinding", "boundRoot") == b.roster.root
        and len(logs) == 1
        and logs[0]["topics"] == [_hex(keccak(b"Bound(bytes32)")), _hex(b.roster.root)],
        "wrong binding",
    )
    _refuse(lab, "AccountBinding", "bind", (), "AlreadyBound()")
    check(
        lab.call("SeatBook", "progress", 20747) == bytes(32),
        "unexpected prior successor pages",
    )
    return {
        name: _hex(_runtime(lab, name))
        for name in ("BlsWindow", table, cache, "AccountBinding")
    }


def measure(lab, comparison, lane):
    start = len(lab.receipts)
    names = set(lab.addresses)
    snapshot = lab.rpc("evm_snapshot")
    runtime = run_case(lab, comparison, lane)
    receipts = lab.receipts[start:]
    check(lab.rpc("evm_revert", snapshot), "could not restore isolated state")
    for name in set(lab.addresses) - names:
        del lab.addresses[name], lab.artifacts[name]
    del lab.receipts[start:]
    operations = [r for r in receipts if not r["action"].endswith(".constructor")]
    return {
        "runtime": runtime,
        "prices": {r["action"]: bill([r]) for r in receipts},
        "incremental": bill(operations),
    }, receipts


def moved_account(chain, lab_type, out, pairs):
    """Measure only the failure path for the separate four-seat illustration."""
    c = compare(examples()["changed-account"])
    a, b = c.previous, c.current
    with chain() as rpc:
        lab = lab_type(rpc, out)
        lab.push("FourSeats", "constructor", True, pairs, False)
        for side in (a, b):
            r = side.roster
            digest = side.pairs_hash if pairs else side.keys_hash
            check(
                decode(TABLE, lab.call("FourSeats", "table", r.day))
                == (digest, r.weights_hash, r.count, r.w, r.x, r.f),
                "different moved-account table",
            )
        check(
            lab.call("FourSeats", "roots") == a.roster.root + b.roster.root,
            "different moved-account roots",
        )
        addr = lab.addresses["FourSeats"]
        pin = _runtime(lab, "FourSeats")
        lab.push(
            "R20Weights", "constructor", addr, lab.call("FourSeats", "bootstrap"), pin
        )
        lab.push(
            "AccountBinding",
            "constructor",
            addr,
            pin,
            lab.addresses["R20Weights"],
            _runtime(lab, "R20Weights"),
            pairs,
        )
        lab.push(
            "R20Weights",
            "open",
            20747,
            b.roster.weights,
            seat=2,
            refused="DifferentKeys()" if pairs else None,
        )
        if pairs:
            _refuse(lab, "AccountBinding", "bind", (), "Unavailable()")
        else:
            lab.push("AccountBinding", "bind", seat=1, refused="WrongRoot()")
        check(
            lab.call("AccountBinding", "boundRoot") == bytes(32), "reused moved account"
        )
        return bill(lab.receipts[3:]), lab.receipts


def write(path, data):
    with path.open("xb") as target:
        target.write((json.dumps(data, sort_keys=True, indent=2) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("previous_build", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("companion", type=Path)
    parser.add_argument("count", type=int, choices=(1000, 2000, 4096))
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    for p in (args.reference, args.previous_build, args.archive, args.companion.parent):
        check(
            not work.is_relative_to(p.resolve()),
            "choose fresh output separate from inputs",
        )
    check_examples()
    n = args.count
    transition = projection(args.archive, n)
    c = compare(transition)
    check(c.previous.pairs == c.current.pairs, "expected stable ordered membership")
    out = build(work)
    ref = args.reference.resolve()
    install, chain, lab_type = reference_modules(ref)
    result = {
        "count": n,
        "pairs": _hex(c.current.pairs_hash),
        "keys": _hex(c.current.keys_hash),
        "weights": _hex(c.current.weights_hash),
        "prior": _hex(c.previous.roster.root),
        "successor": _hex(c.current.roster.root),
    }
    check(disk_usage(work).free > 19 * 2**30, "insufficient reserve")
    with chain() as rpc:
        lab = lab_type(rpc, args.previous_build)
        signed = install(lab, args.archive, args.companion, seats=n)
        check(
            signed["roster"] == transition.current.root
            and signed["anchor"] == blob(PINS["sizes"][str(n)]["bootstrap"])
            and signed["weights"]
            == [
                int.from_bytes(transition.current.weights[i : i + 8], "big")
                for i in range(0, n * 9, 9)
            ],
            "different reference",
        )
        history = {"reference": list(lab.receipts)}
        prior = lab.receipts[-((n + 127) // 128) :]
        check(
            all(r["action"] == "BlsWindow.openRoster" for r in prior), "wrong baseline"
        )
        result["baseline"] = bill(prior)
        check(
            lab.before is not None and rpc("evm_revert", lab.before),
            "did not restore prior state",
        )
        lab.out = out
        for lane in ("v1", "v2", "firstKeys", "firstPairs"):
            result[lane], history[lane] = measure(lab, c, lane)
            print(n, lane, result[lane]["incremental"], flush=True)
    for lane, pairs in (("movedV1", False), ("movedV2", True)):
        result[lane], history[lane] = moved_account(chain, lab_type, out, pairs)
        print("four seats", lane, result[lane], flush=True)
    for module in tuple(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and Path(path).is_relative_to(ref):
            key = Path(path).relative_to(ref).as_posix()
            check(
                PINS["modules"].get(key)
                == sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                "different reference dependency " + key,
            )
    write(work / "receipts.json", history)
    write(work / "prices.json", result)


if __name__ == "__main__":
    main()
