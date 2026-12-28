"""Paid draws against the closed synthetic inputs, on local Prague only."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import _unique, blob, check, num
from research.r20_account_cost.__main__ import (
    PINS,
    bill,
    reference_modules,
    run_case,
    write,
)
from research.r20_bindings import compare
from research.r20_list import projection
from research.r20_list.codec import ENTRY
from research.r20_vote_only.__main__ import CASES
from research.r20_weights.replay import _hex, _refuse, _runtime

from .build import build

WINNER = "(uint32,bytes32,bytes32)"
DRAW = "EpochDraw"


def installed(out, old_build, rpc, lab_type, install, archive, companion, transition):
    """Prior account binding first, then close the baseline's seed getter gate."""
    c = compare(transition)

    class WithBinding(lab_type):
        interval = None

        def push(self, name, method, *args, **kwargs):
            if (
                name == "BlsWindow"
                and method == "openRoster"
                and args[:2] == (20747, 0)
            ):
                check(self.interval is None, "duplicate binding")
                start = len(self.receipts)
                self.out = out
                run_case(self, c, "v2")
                self.out = old_build
                self.interval = (start, len(self.receipts))
            return super().push(name, method, *args, **kwargs)

    lab = WithBinding(rpc, old_build)
    signed = install(lab, archive, companion, seats=transition.current.count)
    check(
        signed["roster"] == transition.current.root and lab.interval,
        "different old window",
    )
    lab.out = out
    i, j = lab.interval
    setup = {
        "predecessor": bill(lab.receipts[:i]),
        "binding": bill(lab.receipts[i:j]),
        "baselineForSeed": bill(lab.receipts[j:]),
    }
    lab.push(
        DRAW,
        "constructor",
        lab.addresses["AccountBinding"],
        _runtime(lab, "AccountBinding"),
    )
    setup["calculator"] = bill(lab.receipts[-1:])
    check(
        lab.call(DRAW, "rosterRoot") == signed["roster"]
        and lab.call(DRAW, "network") == transition.network,
        "incorrect authenticated draw context",
    )
    return lab, setup, signed["head"]


def choose(entries, order, draw):
    # Independent interval sum. Every key in these sealed trials was active.
    total = sum(entries[i][3] for i in order)
    check(total > 0, "empty set")
    rank = draw % total
    upper = 0
    for i in order:
        upper += entries[i][3]
        if rank < upper:
            return i, entries[i][0], entries[i][2]
    raise ValueError("no weighted winner")


def native(directory, count, head, seed, network, roster, entries):
    label, digest, _ = CASES[count]
    data = (directory / ("seats-" + label) / "suffix.json").read_bytes()
    check(sha256(data).hexdigest() == digest, "different frozen suffix")
    d = json.loads(data, object_pairs_hook=_unique)
    check(
        d["synthetic"] is True
        and (d["W"], d["X"], d["F"]) == (roster.w, roster.x, roster.f),
        "different projected roster",
    )
    result = []
    for slot, r in zip(range(288, 296), d["blocks"][:8], strict=True):
        header = blob(r["header"], 468)
        check(
            header[:4] == bytes.fromhex("41010001")
            and header[4:36] == network
            and num(header[36:40]) == r["rule"] == 2
            and num(header[40:48])
            == num(header[48:56])
            == slot
            == r["height"]
            == r["slot"]
            and r["epoch"] == 36
            and r["day"] == 20747
            and header[56:88] == blob(r["parent"]) == head
            and blob(r["roster"]) == roster.root
            and blob(r["seed_mix"]) == seed,
            "different native context",
        )
        fields = h(
            "BlockHeaderFields.v1",
            network,
            2,
            slot,
            slot,
            head,
            header[88:120],
            keccak(header[120:216]),
            header[248:280],
            header[280:312],
            num(header[312:316]),
            num(header[316:318]),
            keccak(header[318:-96]),
        )
        head = h("BlockRoot.v1", 1, header[216:248], fields)
        check(
            head == blob(r["root"]) and fields == blob(r["header_fields_hash"]),
            "different native block",
        )
        winner = choose(
            entries, range(count), num(h("ChainProposer.v1", network, slot, seed))
        )
        check(
            winner[0] == r["proposer_index"]
            and winner[1] == header[88:120] == blob(r["proposer_id"]),
            "different signed draw",
        )
        result.append(winner)
    return tuple(result)


def projected(entries, network, seed, roster):
    order = sorted(range(len(entries)), key=lambda i: (entries[i][2], entries[i][0]))
    offset = num(h("ChainRosterSlot.v1", network)[:8])
    point = (9 * 0x9E3779B97F4A7C15 + offset) % (1 << 64)
    owner = choose(entries, order, roster.w * point >> 64)
    allowed = [i for i, r in enumerate(entries) if r[2] != owner[2]]
    backup = choose(
        entries, allowed, num(h("ChainBackupProposer.v1", network, 289, seed))
    )
    check(owner[2] != backup[2], "same account selected twice")
    return b"".join(i.to_bytes(2, "big") for i in order), (owner, backup)


def prices(lab, winners, order, hypothetical):
    def paid(method, args, types, expected):
        answer, logs = lab.push(DRAW, method, *args, seat=1, preview=2)
        check(not logs and decode(types, answer) == expected, "wrong winner " + method)
        return bill(lab.receipts[-1:])

    for slot in (287, 296):
        _refuse(lab, DRAW, "one", (slot,), "WrongSlot()")
    single = [
        paid("one", (slot,), [WINNER], (expected,))
        for slot, expected in enumerate(winners, 288)
    ]
    total = bill(lab.receipts[-8:])
    scan = paid("eight", (False,), [WINNER + "[8]"], (winners,))
    upper = paid("eight", (True,), [WINNER + "[8]"], (winners,))
    merged = paid("merged", (), [WINNER + "[8]"], (winners,))
    _refuse(lab, DRAW, "hypotheticalCached", (), "MissingOrder()")
    for bad in (
        order[2:],
        order[:2] + order[:-2],
        order[2:4] + order[:2] + order[4:],
        b"\xff\xff" + order[2:],
    ):
        _refuse(lab, DRAW, "bindOrder", (bad,), "InvalidOrder()")
        _refuse(lab, DRAW, "hypothetical", (bad,), "InvalidOrder()")
    fresh = paid("hypothetical", (order,), [WINNER, WINNER], hypothetical)
    lab.push(DRAW, "bindOrder", order, seat=2, preview=1)
    setup = bill(lab.receipts[-1:])
    _refuse(lab, DRAW, "bindOrder", (order,), "AlreadyBound()")
    saved = paid("hypotheticalCached", (), [WINNER, WINNER], hypothetical)
    check(fresh["gas"] > saved["gas"], "no per-call saving")
    return {
        "one": single,
        "eightSeparate": total,
        "eightScans": scan,
        "eightCumulative": upper,
        "eightMerged": merged,
        "hypothetical": {
            "fresh": fresh,
            "bind": setup,
            "saved": saved,
            "firstSaving": setup["gas"] // (fresh["gas"] - saved["gas"]) + 1,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("previous_build", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("count", type=int, choices=tuple(CASES))
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    for path in (args.reference, args.previous_build, args.directory):
        check(not work.is_relative_to(path.resolve()), "keep outputs separate")
    n = args.count
    trial = CASES[n][0][:2]
    archive = args.directory / ("seats-" + CASES[n][0])
    companion = args.directory / "old-openings-279" / ("seats-" + trial + ".json")
    out = build(work)
    transition = projection(archive, n)
    roster = transition.current
    entries = list(ENTRY.iter_unpack(roster.entries[4:]))
    check(
        len(entries) == n and all(r[3] > 0 and r[4:] == (0, 1) for r in entries),
        "wrong trial flags",
    )
    install, chain, lab_type = reference_modules(args.reference.resolve())
    check(disk_usage(work).free > 19 * 2**30, "insufficient reserve")
    with chain() as rpc:
        lab, setup, head = installed(
            out,
            args.previous_build,
            rpc,
            lab_type,
            install,
            archive,
            companion,
            transition,
        )
        seed, network = lab.call(DRAW, "seed"), transition.network
        winners = native(args.directory, n, head, seed, network, roster, entries)
        order, hypothetical = projected(entries, network, seed, roster)
        gas = prices(lab, winners, order, hypothetical)
        runtime = {name: _hex(_runtime(lab, name)) for name in lab.addresses}
    for module in tuple(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and Path(path).is_relative_to(args.reference.resolve()):
            key = Path(path).relative_to(args.reference.resolve()).as_posix()
            check(
                PINS["modules"].get(key)
                == sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                "different predecessor dependency " + key,
            )
    result = {
        "n": n,
        "accounts": len({r[2] for r in entries}),
        "setup": setup,
        "costs": gas,
        "runtime": runtime,
        "suffixSha256": CASES[n][1],
        "orderKeccak": _hex(keccak(order)),
        "roster": _hex(roster.root),
        "seed": _hex(seed),
        "network": _hex(network),
        "parent": _hex(head),
        "positions": [r[0] for r in winners],
        "hypotheticalPositions": [r[0] for r in hypothetical],
    }
    write(work / "receipts.json", lab.receipts)
    write(work / "prices.json", result)
    print(n, result["positions"], gas, flush=True)


if __name__ == "__main__":
    main()
