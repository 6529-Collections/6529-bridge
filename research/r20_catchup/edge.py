"""Use the same signed electorate to test too little, sufficient and later support."""

import json
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.local import advance_time
from research.r20.model import commitment
from research.r20_compact.source import history, make_link
from research.r20_large.transport import envelope
from research.r20_large_input import source
from research.r20_large_meter.evidence import read
from research.r20_native.replay import describe
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import mine
from research.r20_wallet31.lab import START, load, send
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, hx, raw

from .progress import marker

RUN = "f89d421582cec3d8f42e8c9fa61a4cec17d384721f77598ff4e361da1b361690"
EXPECTED = "47cfb8a4f85357d6049c2cb4304f76bb3ca1bac7e54cadca353f51491d098e13"
E = 6064
T = 6080
DAY = 20767


def call(sig, kinds, args):
    return hx(keccak(sig.encode())[:4] + encode(kinds, args))


def branches(a, rpc, folder, run, reference):
    check(rpc("eth_chainId") == hex(31337), "local only")
    for row in run["receipts"][:-2]:
        mine(rpc, row, payload(folder, row))
    good = run["receipts"][-2]
    full = make_link(source.CLOCK, a.rows, a.frames, a.paths, 6024, E, installed=True)
    root = describe(a.frames[E - 1])[1]
    weights = source.eligibility(full, a.rows)
    from research.r20_large_roster.payload import weights as pack

    # Only the last verified opening and the included signed suffix vary.
    direct = history(a.frames, 0, E)
    bill = reference["checks"][-1]

    def packet(offset, proof, stop=None):
        current = (
            *full[:5],
            [*full[5][:8], a.paths[T + proof]["0x0c1a"], *full[5][9:]],
            full[-1][: offset + 1],
        )
        data = envelope(current, pack(a.rows[DAY]), b"", 0, stop or offset + 1)
        return call("catchUp(bytes,bytes)", ["bytes", "bytes"], [data, direct])

    check(raw(packet(6, 6)) == payload(folder, good), "exact billing")
    check(
        weights["stake"] == bill["weight7"]
        and 3 * bill["weight5"] <= 2 * bill["total"] < 3 * bill["weight6"],
        "threshold",
    )

    def peek():
        q = call("observation(bytes32)", ["bytes32"], [root])
        return rpc("eth_getProof", CONTROLLER, [], "latest")["storageHash"], rpc(
            "eth_call", {"to": CONTROLLER, "data": q}, "latest"
        )

    base = peek()
    check(base[1] == hx(bytes(32)), "already published")
    rows = []
    specs = [
        ("one short", 5, 5, None, "BadLink"),
        ("neighbor proof", 6, 5, None, "WrongBlock"),
        ("stop past evidence", 6, 6, 8, "BadSequence"),
        ("premature end", 6, 6, 6, "BadSequence"),
        ("threshold", 6, 6, None, None),
        ("full", 7, 7, None, None),
    ]
    for name, offset, proof, stop, err in specs:
        snapshot = rpc("evm_snapshot")
        if offset == 7:
            advance_time(rpc, START + (E + 23) * 300 + 60)
        data = packet(offset, proof, stop)
        tx = {
            "from": rpc("eth_accounts")[2],
            "to": CONTROLLER,
            "gas": hex(16_000_000),
            "data": data,
        }
        failure = hx(keccak((err + "()").encode())[:4]) if err else None
        response = rpc("eth_call", tx, "latest", expected_error=failure)
        receipt = send(rpc, CONTROLLER, data, 2, not err)
        after = peek()
        gas = int(receipt["gasUsed"], 16)
        if err:
            check(
                response is True and after == base and not receipt["logs"],
                "failed call mutated archive",
            )
        else:
            (state,) = read([STATE], raw(response))
            check(
                state[1] == root
                and state[4] == E
                and state[-1] == 33
                and hx(keccak(raw(response))) == good["returnHash"]
                and after[1] == hx(commitment(marker(state, 16 + offset))),
                "unexpected accepted state",
            )
            if offset == 6:
                check(
                    after[1] == reference["directClaim"] and gas == good["gas"],
                    "early selection",
                )
        rows.append(
            {
                "case": name,
                "offset": offset,
                "proof": proof,
                "stop": stop or offset + 1,
                "gas": gas,
                "bytes": len(raw(data)),
                "input": hx(keccak(raw(data))),
                "refusal": err,
                "commitment": after[1],
            }
        )
        check(rpc("evm_revert", snapshot) and peek() == base, "snapshot")
        print(name, gas, flush=True)
    return {
        "source": RUN,
        "reference": EXPECTED,
        "root": hx(root),
        "weights": {str(i): bill["weight" + str(i)] for i in (5, 6, 7)},
        "rows": rows,
    }


def main():
    cli = ArgumentParser()
    for item in ("native", "folder", "reference", "output"):
        cli.add_argument(item, type=Path)
    args = cli.parse_args()
    check(not args.output.exists(), "choose a new output")
    a = source.load(args.native)
    run = load(args.folder / "run.json", RUN)
    ref = load(args.reference, EXPECTED)
    with chain(timestamp=START) as rpc:
        result = branches(a, rpc, args.folder, run, ref)
    data = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    with args.output.open("xb") as s:
        s.write(data)
    print(sha256(data).hexdigest())


if __name__ == "__main__":
    main()
