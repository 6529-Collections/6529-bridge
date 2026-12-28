"""Exercise the complete archive and separately pinned body on the signed older regression."""

import sys
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import chain, hx
from tools.r19.native_fixture import FIRST, TYPES
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import Lab

from .build import ROOT, Clock, external_body, forge, generate
from .replay import install
from .source import package


def run(dest):
    clock = Clock(20746, 300000, tuple((i + 1, 288 * i) for i in range(18)), 18)
    initial, old, new, frames, _ = decode(
        TYPES, (ROOT / "fixtures/r19/native-votes.abi").read_bytes()
    )
    lists = [
        {
            "day": day,
            "entries": [
                {
                    "account": hx(a),
                    "active": b,
                    "first": c,
                    "keyId": hx(d),
                    "pubkey": hx(e),
                    "weight": g,
                }
                for a, b, c, d, e, _, g in rows
            ],
        }
        for day, rows in ((20746, old), (20747, new))
    ]
    staged, recovered = package(
        clock, initial, lists, ((f[0], f[1], f[-1]) for f in frames)
    )
    check(
        tuple(staged[20746]) == old
        and tuple(staged[20747]) == new
        and tuple(recovered) == frames,
        "CE round trip differs",
    )
    if not dest.exists():
        work = generate(dest, clock)
        external_body(work, FIRST)
        forge(work, "build", "test/r19/native/R20Relay.sol")
    with chain() as rpc:
        lab = Lab(rpc, dest / "work/foundry-out")
        result = install(lab, clock, FIRST, initial, {20746: old, 20747: new}, frames)
        check(
            result["authorizations"][20747][2:] == (280, 279),
            "different first authorization",
        )
        check(list(result["observations"])[-1] == 39, "different final epoch")
        old_day = initial[-1][11]
        new_day = frames[286][1][11]
        check(
            old_day != new_day
            and result["observations"][34][1:] == (288, 288, old_day)
            and result["observations"][35][1:] == (296, 296, new_day)
            and result["observations"][35][0][9] == old_day,
            "wrong support across midnight",
        )
        relay = lab.artifacts["R20Relay"]

        def refuse(err, method, *args):
            tx = {"data": calldata(relay, method, *args)}
            if method != "constructor":
                tx["to"] = lab.addresses["R20Relay"]
            rpc("eth_call", tx, "latest", expected_error=hx(keccak(err.encode())[:4]))

        for at_slot, version in (
            (0, 1),
            (57, 1),
            (264, 1),
            (287, 1),
            (288, 2),
            (328, 2),
        ):
            check(
                decode(
                    ["uint32", "bytes32"],
                    lab.call("R20Relay", "effectiveRule", at_slot),
                )
                == (version, initial[4][version - 1]),
                "wrong independent rule prefix",
            )
        refuse("WrongBranch()", "effectiveRule", 329)
        refuse("WrongBranch()", "effectiveRule", 18 * 288)
        refuse("BadBody()", "constructor", FIRST, initial, lab.users[0])
        refuse(
            "WrongBootstrap()",
            "constructor",
            bytes(32),
            initial,
            lab.addresses["R20Body"],
        )
        observed = result["observations"][33]
        refuse(
            "NoFinality()", "verifyRealization", (observed[0], 281, *observed[2:]), b""
        )
        refuse("InvalidProof()", "verifyRealization", observed, b"")
        lab.push("R20Relay", "relay", frames[-1:], seat=1, refused="WrongBranch()")
        print(
            "Legacy fixture",
            len(result["observations"]),
            "observations",
            len(lab.receipts),
            "receipts including final duplicate refusal.",
            flush=True,
        )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
