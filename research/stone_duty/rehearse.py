"""Compare one Stone-authenticated SHS vote with 24 direct checks on a private 31337 chain."""

import argparse
import json
from pathlib import Path
from time import sleep

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.shs_quorum.rehearse import (
    EXPECTED,
    LINK,
    E,
    compare,
    mined,
    rename,
    test_case,
    transcript,
)
from research.shs_quorum.report import totals
from tools.r19.compact_cost import tx_record
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import ROOT, calldata, raw
from tools.r19.shs_cost import (
    OPENINGS,
    PREFIX,
    REGISTERED,
    STATE,
    ZERO,
    Lab,
    _install,
    check_snapshot,
    fixed,
    tagged,
)

from .wire import ZERO_CASE, Stone

RECORDED = hx(keccak(b"Recorded(bytes32,bytes32,address)"))
VERIFIED = hx(keccak(b"Verified(bytes32,bytes32)"))


def changed(values, position, new):
    return (*values[:position], new, *values[position + 1 :])


def flip(data):
    return bytes([data[0] ^ 1]) + data[1:]


def form(link, value):
    frame = changed(link[6][2], 6, value)
    return encode([LINK], [changed(link, 6, changed(link[6], 2, frame))])


def setup(lab, trial, prior, stone):
    config, day, heads = decode(
        OPENINGS, fixed(PREFIX.with_name("trial-02.abi"), trial.day_sha)
    )
    window = lab.addresses["BlsWindow"]
    init = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    grant = fixed(PREFIX.with_name("registration-02.abi"), trial.registration_sha)
    check(
        day[2][4][3][0] == stone.args[0] and day[2][4][1:3] == (288, 64),
        "wrong role key",
    )
    lab.push(
        "TrialDuties",
        "constructor",
        window,
        ZERO,
        day,
        heads,
        init,
        grant,
        lab.addresses["DutyReceipt"],
    )
    check(
        lab.call("TrialDuties", "manifest") == trial.manifest
        and lab.call("BlsWindow", "configPin")
        == tagged(
            "6529.NativeShsConfig.v1",
            ["bytes32"] * 3 + ["uint64", "uint16", "uint16"],
            config,
        ),
        "enrollment",
    )
    domain = lab.call("DutyReceipt", "domain")
    pin = tagged(
        "6529.StoneLink.v1",
        ["bytes32"] * 3,
        [lab.call("BlsWindow", "plan"), trial.manifest, domain],
    )
    lab.push("ShsLink", "constructor", lab.addresses["TrialDuties"], pin, prior[0])
    lab.push("StateFacts", "constructor", lab.addresses["ShsLink"], pin)
    lab.push("QuorumRead", "constructor", lab.addresses["StateFacts"], pin)
    (initial,) = decode([STATE], lab.call("ShsLink", "latest"))
    check(
        initial[3:6] == (33, 264, 264) and lab.call("StateFacts", "bootstrap") == pin,
        "unauthenticated start",
    )
    return pin


def status(lab, name):
    return lab.rpc("eth_getProof", lab.addresses[name], [], "latest")["storageHash"]


def reject_record(lab, label, args, evidence, statement):
    sender = lab.users[1]
    data = calldata(lab.artifacts["DutyReceipt"], "record", *args, evidence)
    check(
        len(raw(data)) < 125000 and lab.rpc("eth_chainId") == "0x7a69", "record bounds"
    )
    names = ("DutyReceipt", "MemoryPageFactRegistry", "ShsLink")
    before = [status(lab, n) for n in names]
    tx = {
        "to": lab.addresses["DutyReceipt"],
        "from": sender,
        "gas": hex(16000000),
        "data": data,
        "value": "0x0",
    }
    txid = lab.rpc("eth_sendTransaction", tx)
    for _ in range(100):
        r = lab.rpc("eth_getTransactionReceipt", txid)
        if r is not None:
            break
        sleep(0.02)
    check(
        r
        and r["status"] == "0x0"
        and not r["logs"]
        and r["from"] == sender
        and int(r["gasUsed"], 16) < 16000000
        and r["transactionHash"] == txid,
        f"{label} expected rejection, status={r and r['status']} gas={r and r['gasUsed']}",
    )
    check(
        [status(lab, n) for n in names] == before
        and lab.call("DutyReceipt", "proved", statement) == ZERO,
        "partial verifier state",
    )
    row = tx_record(r, label, data)
    row.update(accepted=False, seat=1)
    lab.receipts.append(row)


def stage(lab, stone, statement):
    result, logs = lab.push(
        "DutyReceipt", "record", *stone.args, stone.evidence, seat=2, preview=1
    )
    vt = [v for v in logs if v["address"] == lab.addresses["DutyVerifier"]]
    rt = [v for v in logs if v["address"] == lab.addresses["DutyReceipt"]]
    key, message, digest = stone.args
    outputs = [
        int.from_bytes(v, "big")
        for v in (key[:20], key[20:], message[:20], message[20:])
    ]
    outputs.extend(
        [25, int.from_bytes(digest[:16], "big"), int.from_bytes(digest[16:], "big")]
    )
    check(
        result == b""
        and len(vt) == len(rt) == 1
        and vt[0]["topics"]
        == [
            VERIFIED,
            hx(keccak(encode(["uint256[7]"], [outputs]))),
            hx(stone.w["p"][20].to_bytes(32, "big")),
        ]
        and rt[0]["topics"]
        == [
            RECORDED,
            hx(statement),
            hx(digest),
            hx(raw(lab.users[2]).rjust(32, bytes(1))),
        ],
        "wrong proof receipt",
    )
    check(
        lab.call("DutyReceipt", "proved", statement) == (1).to_bytes(32, "big")
        and lab.call("DutyReceipt", "verify", key, message, 25, digest)
        == (1).to_bytes(32, "big"),
        "missing vote",
    )
    saved = lab.receipts[-1]
    before = status(lab, "DutyReceipt")
    lab.push(
        "DutyReceipt",
        "record",
        *stone.args,
        stone.evidence,
        seat=1,
        refused="AlreadyProved()",
    )
    check(
        status(lab, "DutyReceipt") == before
        and lab.receipts[-1]["calldata"] == saved["calldata"],
        "repeat",
    )
    return saved


def trial(work, base, reader, directory, name, pin, packed=False):
    work.mkdir()
    stone = Stone(directory, name, pin, packed)
    evidence, link = test_case()
    sig = link[6][2][6]
    check(
        link[6][2][5] == 4
        and int.from_bytes(sig[:4], "big") == 25
        and len(sig) == 2264
        and keccak(sig) == stone.args[2],
        "different signature",
    )
    shorter = form(link, keccak(sig))
    check(len(evidence) - len(shorter) == 2240, "unexpected wire length")
    with chain() as rpc:
        lab = Lab(rpc, base)
        oldpin, _, claim, _, prior = _install(lab, True, REGISTERED)
        lab.push("QuorumRead", "constructor", lab.addresses["StateFacts"], oldpin)
        shared = len(lab.receipts) - 4
        plain = calldata(lab.artifacts["QuorumRead"], "deliver", evidence, claim, 36, 1)
        direct = mined(lab, work, "QuorumRead", "direct", plain, 1, True)
        rename(lab, "QuorumRead", "directRead")
        reference = compare(lab, "ShsLink", direct)
        snapshot = lab.receipts[:]
        check(shared == 27 and direct["gas"] == 3182959, "baseline")
        for n in ["TrialDuties", "ShsLink", "StateFacts"]:
            rename(lab, n, "direct" + n)
        lab.out = reader / "out"
        stone.deploy(lab, work)
        start = len(lab.receipts)
        newpin = setup(lab, REGISTERED, prior, stone)
        check(newpin != oldpin, "wrong version")
        deployed = lab.receipts[start:]
        initial = lab.call("ShsLink", "latest")

        def deliver(row=shorter, nic=claim, score=36):
            return calldata(lab.artifacts["QuorumRead"], "deliver", row, nic, score, 1)

        def refuse(label, data, head):
            before = status(lab, "ShsLink")
            mined(lab, work, "QuorumRead", label, data, 2, False)
            check(
                before == status(lab, "ShsLink")
                and lab.call("ShsLink", "latest") == head,
                "changed on refusal",
            )

        full = deliver()
        statement = lab.call("DutyReceipt", "statement", *stone.args)
        check(lab.call("DutyReceipt", "proved", statement) == ZERO, "preexisting proof")
        refuse("unstaged", full, initial)
        refuse("raw-fallback", deliver(evidence), initial)
        refuse("omitted", deliver(form(link, b"")), initial)
        if pin == ZERO_CASE:
            reject_record(lab, "zero-proof", stone.args, stone.evidence, statement)
            refuse("still-missing", full, initial)
            save(work, lab, stone, {"negativeOnly": True})
            return
        for index, title in enumerate(["key", "message", "sidecar"]):
            wrong = changed(stone.args, index, flip(stone.args[index]))
            reject_record(lab, "wrong-" + title, wrong, stone.evidence, statement)
        reject_record(lab, "short-proof", stone.args, stone.evidence[:-32], statement)
        record = stage(lab, stone, statement)
        check(lab.call("ShsLink", "latest") == initial, "proof advanced consensus")
        refuse("different-hash", deliver(form(link, flip(keccak(sig)))), initial)
        refuse("raw-still-refused", deliver(evidence), initial)
        refuse("old-identity", deliver(score=37), initial)
        refuse("bad-record", deliver(nic=flip(claim)), initial)
        refuse("trailing-data", deliver(shorter + bytes(32)), initial)
        accepted = mined(lab, work, "QuorumRead", "proved", full, 1, True)
        latest = lab.call("ShsLink", "latest")
        (current,) = decode([STATE], latest)
        check_snapshot(current, link[0][0], E, 5)
        check(
            reference == current[:-1]
            and lab.call("QuorumRead", "read", E, claim) == EXPECTED[32:],
            "checkpoint disagreement",
        )
        check(
            [(v["topics"], v["data"]) for v in direct["events"]]
            == [(v["topics"], v["data"]) for v in accepted["events"]],
            "output disagreement",
        )
        check(
            accepted["calldata"]
            == next(x["calldata"] for x in lab.receipts if x["action"] == "unstaged")
            and accepted["sender"] != record["sender"],
            "caller dependence",
        )
        refuse("duplicate", full, latest)

        def part(span):
            return lab.receipts[slice(*span)]

        setup_rows = part(stone.setup) + deployed
        routine = part(stone.parts) + [record, accepted]
        results = {
            "shared": totals(snapshot[:shared]),
            "directSetup": totals(snapshot[shared:-1]),
            "direct": totals([direct]),
            "directTotal": totals(snapshot),
            "verifierSetup": totals(part(stone.setup)),
            "linkSetup": totals(deployed),
            "proofData": totals(part(stone.parts)),
            "proof": totals([record]),
            "application": totals([accepted]),
            "combinedUpdate": totals(routine),
            "combinedTotal": totals(snapshot[:shared] + setup_rows + routine),
            "refusals": totals([r for r in lab.receipts if not r["accepted"]]),
            "peakBytes": max(r["size"] for r in lab.receipts),
            "peakGas": max(r["gas"] for r in lab.receipts),
            "statement": hx(statement),
            "bootstrap": hx(newpin),
            "authenticated": hx(latest),
        }
        check(
            results["peakGas"] <= 16_000_000 and results["peakBytes"] <= 125000,
            "local budget",
        )
        save(work, lab, stone, results)


def save(work, lab, stone, results):
    out = {
        "summary": results,
        "source": stone.info(),
        "receipts": lab.receipts,
        "callsSha256": transcript(lab, work),
    }
    (work / "result.json").write_bytes((json.dumps(out, indent=2) + "\n").encode())
    print(json.dumps(results))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ["work", "direct", "reader", "kit"]:
        cli.add_argument(key, type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--empty", action="store_true")
    mode.add_argument("--wire-sha256")
    cli.add_argument("--packed", action="store_true")
    a = cli.parse_args()
    trial(
        a.work,
        a.direct,
        a.reader,
        a.kit,
        "refusal.json" if a.empty else "wire.json",
        ZERO_CASE if a.empty else a.wire_sha256,
        a.packed,
    )
