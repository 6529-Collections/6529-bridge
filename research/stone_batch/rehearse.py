"""Compare the same historical native update and NIC read using one proof per SHS duty."""

import argparse
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.shs_quorum.rehearse import EXPECTED, E, compare, mined, rename, transcript
from research.shs_quorum.report import totals
from research.stone_duty.rehearse import RECORDED, VERIFIED, changed, flip, status
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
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

from .inputs import Series, selected
from .triples import Triples, tuple_args

APP = "QuorumRead"


def install(lab, prior, table, label):
    _, day, heads = decode(
        OPENINGS, fixed(PREFIX.with_name("trial-02.abi"), REGISTERED.day_sha)
    )
    grant = fixed(PREFIX.with_name("registration-02.abi"), REGISTERED.registration_sha)
    lab.push(
        "TrialDuties",
        "constructor",
        lab.addresses["BlsWindow"],
        ZERO,
        day,
        heads,
        lab.addresses[table],
        grant,
    )
    domain = lab.call(table, "domain")
    check(
        lab.call("TrialDuties", "manifest") == REGISTERED.manifest
        and lab.call("TrialDuties", "receipt")[-20:] == raw(lab.addresses[table]),
        "different enrollment",
    )
    pin = tagged(
        label,
        ["bytes32"] * 3,
        [lab.call("BlsWindow", "plan"), REGISTERED.manifest, domain],
    )
    lab.push("ShsLink", "constructor", lab.addresses["TrialDuties"], pin, prior[0])
    lab.push("StateFacts", "constructor", lab.addresses["ShsLink"], pin)
    lab.push(APP, "constructor", lab.addresses["StateFacts"], pin)
    state = decode([STATE], lab.call("ShsLink", "latest"))[0]
    check(
        state[3:6] == (33, 264, 264) and lab.call("StateFacts", "bootstrap") == pin,
        "different start",
    )
    return pin, domain


def record(lab, task, domain, seat, table, triple):
    name, args, ev, claim, memory = task
    selected = [tuple_args(d) for d in args[0]] if triple else [args]
    statements = []
    for row in selected:
        statement = lab.call(table, "statement", *row)
        check(
            statement
            == keccak(
                encode(
                    ["bytes32", "bytes", "bytes", "uint32", "bytes32"], [domain, *row]
                )
            )
            and lab.call(table, "proved", statement) == ZERO,
            "different duty or preexisting fact",
        )
        statements.append(statement)
    result, logs = lab.push(table, "record", *args, ev, seat=seat, preview=3 - seat)
    observed = [v for v in logs if v["address"] == lab.addresses["DutyVerifier"]]
    written = [v for v in logs if v["address"] == lab.addresses[table]]
    check(
        result == b""
        and len(observed) == 1
        and len(written) == len(selected)
        and observed[0]["topics"] == [VERIFIED, claim, memory],
        "wrong execution receipt",
    )
    for expected_id, params, log in zip(statements, selected, written, strict=True):
        check(
            log["topics"]
            == [
                RECORDED,
                hx(expected_id),
                hx(params[-1]),
                hx(raw(lab.users[seat]).rjust(32, b"\0")),
            ]
            and lab.call(table, "proved", expected_id) == (1).to_bytes(32, "big"),
            "wrong cached duty",
        )
    receipt = lab.receipts[-1]
    receipt.update(
        duty=name,
        statements=[hx(s) for s in statements],
        claim=claim,
        memoryHash=memory,
    )
    check(receipt["size"] <= 125000 and receipt["gas"] < 16000000, "oversize proof")
    print(name, receipt["gas"], receipt["size"], flush=True)
    return receipt


def run(a):
    work = a.work
    packet, link, short, rows = selected(a.manifest)
    factory = Triples if a.triple else Series
    proofs = factory(a.stone, a.index, a.sha256, rows)
    count = 8 if a.triple else 24
    table = proofs.table
    label = "6529.StoneTriples.v1" if a.triple else "6529.StoneAll.v1"
    empty = a.triple and proofs.empty
    check(len(proofs.ready) == count or a.partial, "incomplete proving run")
    check(not a.partial or len(proofs.ready) < count, "unexpected full set")
    work.mkdir(parents=True)
    with chain() as rpc:
        lab = Lab(rpc, a.base)
        oldpin, _, claim, _, prior = _install(lab, True, REGISTERED)
        lab.push(APP, "constructor", lab.addresses["StateFacts"], oldpin)
        shared = len(lab.receipts) - 4
        base_data = calldata(lab.artifacts[APP], "deliver", packet, claim, 36, 1)
        direct = mined(lab, work, APP, "direct", base_data, 1, True)
        rename(lab, APP, "directRead")
        reference = compare(lab, "ShsLink", direct)
        check(shared == 27 and direct["gas"] == 3182959, "wrong baseline")
        for n in ["TrialDuties", "ShsLink", "StateFacts"]:
            rename(lab, n, "direct" + n)
        lab.out = a.build / "out"
        proofs.deploy(lab, work)
        cursor = len(lab.receipts)
        pin, domain = install(lab, prior, table, label)
        setup = lab.receipts[cursor:]
        check(pin != oldpin and len(setup) == 4, "wrong reader")
        initial = lab.call("ShsLink", "latest")

        def payload(evidence=short, nic=claim, score=36, raters=1):
            return calldata(lab.artifacts[APP], "deliver", evidence, nic, score, raters)

        def snapshot():
            return [
                status(lab, n) for n in ("ShsLink", table, "MemoryPageFactRegistry")
            ]

        def refuse(label, data, contract=APP):
            original = snapshot()
            check(len(raw(data)) <= 125000, "invalid control length")
            row = mined(lab, work, contract, label, data, 1, False)
            check(
                original == snapshot() and row["gas"] < 16000000, "changed on refusal"
            )
            return row

        def reject_fact(label, params, ev):
            return refuse(
                label, calldata(lab.artifacts[table], "record", *params, ev), table
            )

        full = payload()
        original = refuse("unstaged", full)
        refuse("direct-fallback", payload(packet))
        _, params, ev, _, _ = proofs.ready[0]
        if a.triple:
            batch = params[0]
            reject_fact("wrong-order", (batch[::-1],), ev)
            reject_fact("repeated-key", (changed(batch, 1, batch[0]),), ev)
            for i, name in enumerate(
                ["key", "message", "slot", "first", "signature-hash"]
            ):
                row = batch[1]
                different = row[i] + 1 if i in (2, 3) else flip(row[i])
                reject_fact(
                    "wrong-" + name,
                    (changed(batch, 1, changed(row, i, different)),),
                    ev,
                )
        else:
            for i, name in enumerate(
                ["key", "message", "physical-leaf", "signature-hash"]
            ):
                swapped = 24 if params[2] != 24 else 25
                altered = changed(params, i, swapped if i == 2 else flip(params[i]))
                reject_fact("wrong-" + name, altered, ev)
        reject_fact("truncated", params, ev[:-32])
        reject_fact("trailing", params, ev + bytes(32))
        recorded = []
        tasks = proofs.ready[::-1] if a.reverse else proofs.ready
        for i, task in enumerate([] if empty else tasks):
            if i == count - 1:
                refuse("missing-one", full)
            row = record(lab, task, domain, 1 + i % 2, table, a.triple)
            recorded.append(row)
            check(lab.call("ShsLink", "latest") == initial, "duty cache advanced root")
        reject_fact("zero-proof" if empty else "duplicate-fact", params, ev)
        accepted = []
        if a.partial:
            refused = refuse("partial", full)
            check(
                refused["calldata"] == original["calldata"]
                and lab.call("ShsLink", "latest") == initial,
                "incomplete proof set advanced",
            )
        else:
            refuse("bad-nic", payload(nic=flip(claim)))
            refuse("wrong-raters", payload(raters=2))
            refuse("different-score", payload(score=37))
            refuse("trailing-link", payload(short + bytes(32)))
            refuse("direct-still-refused", payload(packet))
            first = bytes.fromhex(rows["312-p"]["signatureHash"])
            other = bytes.fromhex(rows["312-r"]["signatureHash"])
            check(
                short.count(first) == 1 and short.count(other) == 1,
                "unexpected hash multiplicity",
            )
            refuse("wrong-duty", payload(short.replace(first, other)))
            accepted.append(mined(lab, work, APP, "proved", full, 1, True))
            latest = lab.call("ShsLink", "latest")
            state = decode([STATE], latest)[0]
            check_snapshot(state, link[0][0], E, 9 if a.triple else 7)
            check(
                state[:-1] == reference
                and lab.call(APP, "read", E, claim) == EXPECTED[32:],
                "read differs",
            )
            check(
                [(v["topics"], v["data"]) for v in direct["events"]]
                == [(v["topics"], v["data"]) for v in accepted[0]["events"]],
                "event disagreement",
            )
            check(
                accepted[0]["calldata"] == original["calldata"]
                and accepted[0]["sender"] != recorded[-1]["sender"],
                "wrong call or sender",
            )
            refuse("duplicate-update", full)
        receipts = lab.receipts
        verifier = receipts[slice(*proofs.setup)]
        stats = {
            "shared": totals(receipts[:shared]),
            "directSetup": totals(receipts[shared : shared + 4]),
            "direct": totals([direct]),
            "verifierSetup": totals(verifier),
            "linkSetup": totals(setup),
            "proofs": totals(recorded),
            "application": totals(accepted),
            "refusals": totals([r for r in receipts if not r["accepted"]]),
        }
        if accepted:
            stats["update"] = totals(recorded + accepted)
            stats["total"] = totals(
                receipts[:shared] + verifier + setup + recorded + accepted
            )
        result = {
            "callsSha256": transcript(lab, work),
            "indexSha256": a.sha256,
            "authenticated": hx(lab.call("ShsLink", "latest")),
            "complete": bool(accepted),
            "groupSize": 3 if a.triple else 1,
            "bootstrap": hx(pin),
            "domain": hx(domain),
            "addresses": lab.addresses,
            "runtime": {k: hx(v) for k, v in proofs.runtime.items()},
            "metrics": stats,
            "receipts": receipts,
        }
        (work / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(stats, sort_keys=True), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for x in ("base", "build", "manifest", "stone", "index", "work"):
        p.add_argument(x, type=Path)
    p.add_argument("--sha256", required=True)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--triple", action="store_true")
    p.add_argument("--reverse", action="store_true")
    run(p.parse_args())
