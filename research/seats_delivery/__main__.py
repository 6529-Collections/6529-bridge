"""Pin the synthetic 64-seat handover and consume the NIC claim on loopback."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.seats_input import FRAME, package
from research.seats_prefix import install as prefix
from research.seats_roles.install import install as roles
from research.shs_quorum.rehearse import READ, mined, transcript
from research.shs_quorum.report import totals
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import ADVANCED, NIC, STATE, Lab, check_snapshot, tagged
from tools.r19.shs_link_cost import ENDORSED

BRIDGE = "SeatsLink"
APP = "QuorumRead"
STAGED = hx(keccak(b"Staged(bytes32,uint64,bytes32,bytes32)"))
HASH = "b8baeb69e52ea3cef395b9c48ff57ffa3f397727cea11c7c8d96fa1cbee719cc"
REFUSALS = {
    "unknown-head": "BadSequence()",
    "wrong-ancestor": "WrongHistory()",
    "wrong-parent-opening": "InvalidProof()",
    "duplicate-voter": "BadVote()",
    "wrong-key": "BadVote()",
    "wrong-sig": "InvalidSignature()",
    "wrong-finality": "InvalidProof()",
    "wrong-opening": "BadReveal()",
    "wrong-proposal": "InvalidSignature()",
    "duplicate-stage": "BadSequence()",
    "advance-too-early": "BadSequence()",
    "out-of-order": "BadSequence()",
    "missing-terminal": "BadSequence()",
    "wrong-claim": "InvalidProof()",
    "wrong-nic": "WrongClaim()",
    "wrong-count": "WrongClaim()",
    "duplicate-final": "BadSequence()",
}


def install(lab, args, data):
    old = prefix(lab, args.archive)
    before = len(lab.receipts)
    lab.out = args.roles
    manifest = roles(lab, args.archive)
    check(
        manifest == data["manifest"] and sum(old["weights"]) == 2204448,
        "different handover",
    )
    check(
        old["weights"][1] == 28557 and data["voteCounts"] == [7] + 8 * [8],
        "missing voter",
    )
    hashes = [
        keccak(raw(lab.rpc("eth_getCode", lab.addresses[n], "latest")))
        for n in ("BlsWindow", "SeatsDuties")
    ]
    pin = tagged("6529.SeatsLink.v1", ["bytes32"] * 4, [old["plan"], manifest, *hashes])
    lab.out = args.link
    lab.push(BRIDGE, "constructor", lab.addresses["SeatsDuties"], pin, data["prior"])
    check(
        lab.call(BRIDGE, "bootstrap") == pin
        and lab.call(BRIDGE, "roster") == old["roster"],
        "wrong pin",
    )
    lab.out = args.reader
    lab.push("StateFacts", "constructor", lab.addresses[BRIDGE], pin)
    lab.push(APP, "constructor", lab.addresses["StateFacts"], pin)
    check(lab.call(APP, "SUBJECT") == NIC[3:35], "different subject")
    print("installed", before, len(lab.receipts), hx(pin), flush=True)
    return before, pin


def event(log, address, topics, data):
    check(
        log["address"] == address
        and log["topics"] == topics
        and log["data"] == hx(data),
        "wrong event",
    )


def replace(row, index, value):
    changed = list(row)
    changed[index] = value
    return tuple(changed)


def changed(buf):
    return buf[:-1] + bytes([buf[-1] ^ 1])


def run(args):
    work = args.work
    work.mkdir(parents=True)
    data = package(args.archive)
    check(sha256(data["evidence"]).hexdigest() == HASH, "different SHS evidence")
    link, roots, claim = data["link"], data["roots"], data["claim"]
    frames = link[-1]
    e, t = roots[296], roots[312]
    widths = [1] * 9 if args.single else [4, 4, 1]
    with chain() as rpc:
        lab = Lab(rpc, args.prefix)
        before, pin = install(lab, args, data)
        setup = len(lab.receipts)
        address = lab.addresses[BRIDGE]

        def current():
            return decode([STATE], lab.call(BRIDGE, "latest"))[0]

        def storage():
            return (
                current(),
                rpc("eth_getProof", address, [], "latest")["storageHash"],
            )

        def reject(label, name, method, *params):
            original = storage()
            payload = calldata(lab.artifacts[name], method, *params)
            check(len(raw(payload)) <= 125000, "refusal over transport cap")
            tx = {
                "from": lab.users[1],
                "to": lab.addresses[name],
                "data": payload,
                "gas": hex(16_000_000),
            }
            error = REFUSALS[label]
            rpc("eth_call", tx, "latest", expected_error=hx(keccak(error.encode())[:4]))
            row = mined(lab, work, name, label, payload, 1, False)
            row["refused"] = error
            check(original == storage(), "refusal changed bridge")

        def deliver(head, batch):
            return encode(["bytes32", FRAME + "[]"], [head, batch])

        first = current()
        check_snapshot(first, data["prior"][0], roots[264], 6)
        if args.controls:
            small = (*link[:-1], frames[:1])
            reject("unknown-head", BRIDGE, "resume", roots[312], frames[1:2])
            reject(
                "wrong-ancestor",
                BRIDGE,
                "begin",
                replace(small, 3, replace(link[3], 0, changed(link[3][0]))),
            )
            reject(
                "wrong-parent-opening",
                BRIDGE,
                "begin",
                replace(small, 4, replace(link[4], 0, changed(link[4][0]))),
            )
            row = frames[0]
            for label, altered in [
                ("duplicate-voter", replace(row, 5, replace(row[5], 1, row[5][0]))),
                ("wrong-key", replace(row, 5, replace(row[5], 0, 1))),
                ("wrong-sig", replace(row, 6, replace(row[6], 0, changed(row[6][0])))),
                ("wrong-finality", replace(row, 7, changed(row[7]))),
                ("wrong-opening", replace(row, 2, changed(row[2]))),
                ("wrong-proposal", replace(row, 4, changed(row[4]))),
            ]:
                reject(label, BRIDGE, "begin", (*link[:-1], [altered]))
        offset = 0
        head = None
        for i, width in enumerate(widths):
            batch = frames[offset : offset + width]
            offset += width
            last = 311 + offset
            if last == 320:
                payload = deliver(head, batch)
                if args.controls:
                    reject(
                        "missing-terminal",
                        APP,
                        "deliver",
                        deliver(head, []),
                        claim,
                        36,
                        1,
                    )
                    reject(
                        "wrong-claim", APP, "deliver", payload, changed(claim), 36, 1
                    )
                    reject("wrong-nic", APP, "deliver", payload, claim, 35, 1)
                    reject("wrong-count", APP, "deliver", payload, claim, 36, 2)
                value, logs = lab.push(
                    APP, "deliver", payload, claim, 36, 1, seat=2, preview=1
                )
                expected = encode(["int128", "uint64"], [36, 1])
                check(value == e + expected and len(logs) == 3, "wrong app response")
                accepted = current()
                check_snapshot(accepted, link[0][0], e, 6)
                event(
                    logs[0],
                    address,
                    [ENDORSED, hx(e), hx(t)],
                    encode(["uint64", "uint64"], [1967043, 1906284]),
                )
                event(
                    logs[1],
                    address,
                    [ADVANCED, hx(e), hx((296).to_bytes(32, "big"))],
                    encode(["bytes32", "uint64"], [accepted[2], accepted[6]]),
                )
                event(
                    logs[2], lab.addresses[APP], [READ, hx(e), hx(NIC[3:35])], expected
                )
                check(
                    lab.call(APP, "read", e, claim) == expected,
                    "subsequent read failed",
                )
            else:
                seat = 1 + (i % 2)
                method = (
                    ("begin", (*link[:-1], batch)) if not i else ("resume", head, batch)
                )
                head, logs = lab.push(BRIDGE, *method, seat=seat, preview=3 - seat)
                check(
                    current() == first and head == roots[last] and len(logs) == 1,
                    "unexpected partial publication",
                )
                event(
                    logs[0],
                    address,
                    [STAGED, hx(head), hx(e), hx(t)],
                    encode(["uint64"], [last]),
                )
            receipt = lab.receipts[-1]
            receipt.update(through=last, frames=width)
            print(
                "delivered through", last, receipt["gas"], receipt["size"], flush=True
            )
            check(receipt["size"] <= 125000, "oversize delivery")
            if i == 0 and args.controls:
                reject("duplicate-stage", BRIDGE, *method)
                reject(
                    "advance-too-early",
                    APP,
                    "deliver",
                    deliver(head, frames[offset : offset + 1]),
                    claim,
                    36,
                    1,
                )
                reject(
                    "out-of-order",
                    BRIDGE,
                    "resume",
                    head,
                    frames[offset + 1 : offset + 2],
                )
        reject("duplicate-final", APP, "deliver", payload, claim, 36, 1)
        rows = lab.receipts
        successes = [r for r in rows[setup:] if r["accepted"]]
        check(
            [r["frames"] for r in successes] == widths and current() == accepted,
            "unexpected delivery",
        )
        metrics = {
            "prefix": totals(rows[:before]),
            "install": totals(rows[before:setup]),
            "deliver": totals(successes),
            "refusals": totals([r for r in rows if not r["accepted"]]),
        }
        result = {
            "callsSha256": transcript(lab, work),
            "evidenceSha256": HASH,
            "pin": hx(pin),
            "selected": hx(e),
            "target": hx(t),
            "state": hx(accepted[2]),
            "profile": 6,
            "weights": data["weights"],
            "late": data["late"],
            "score": 36,
            "raters": 1,
            "addresses": lab.addresses,
            "metrics": metrics,
            "receipts": rows,
        }
        (work / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        print(metrics, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "prefix", "roles", "link", "reader", "work"):
        p.add_argument(name, type=Path)
    p.add_argument("--controls", action="store_true")
    p.add_argument("--single", action="store_true")
    run(p.parse_args())
