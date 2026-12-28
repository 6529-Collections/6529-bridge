"""Recheck ordinary native evidence and compare two fresh local Prague deployments."""
import json
from time import sleep

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19 import compact, recovery_cost as rc
from tools.r19.compact_cost import SEE, Local, send_update, tx_record
from tools.r19.sepolia import calldata, raw
from research.long_link.archive import HELPER, Sparse
from research.long_link.build import PIN
from research.long_link.meter import (
    ZERO, RUNTIME, attest, local, mutated, prior_controls, refuses, test_bad_deploy,
)
from research.long_link.run import epochs

FIRST = 20746
SLIM = "0xb2a24e2887957f2d483522128eefd906bc2c271f4339a469e51d2b4e22703f16"
MAX256 = 1 << 256


class Reopen(Sparse):
    """Installed records preserve identifiers only. Always reopen both needed lists."""

    def link(self, old, e, installed):
        # The base builder omits the second list if both frames use one day.
        return super().link(old, e, set())


def newer(before, after):
    return sum(int(x, 16) != 0 and int(before.get(k, "0x0"), 16) == 0 for k, x in after.items())


def growth(rpc, tx):
    delta = rpc("debug_traceTransaction", tx, {"tracer": "prestateTracer", "tracerConfig": {"diffMode": True}})
    pre, post = [delta[phase].get(SEE, {}).get("storage", {}) for phase in ("pre", "post")]
    return {"new": newer(pre, post), "cleared": newer(post, pre), "changed": len(pre.keys() | post.keys())}


def slot(v, name):
    rows = v.contract["storageLayout"]["storage"]
    (item,) = [i for i in rows if i["label"] == name]
    return int(item["slot"])


def offset(n, base):
    return int.from_bytes(keccak(rc.word(n) + rc.word(base)), "big")


def load(v, pos):
    return raw(v.rpc("eth_getStorageAt", SEE, hex(pos % MAX256), "latest"))


def roster(v, b, day):
    entries = b.lists[day]["entries"]
    root = raw(b.lists[day]["root"])
    check(v.call("installed", day) == root, "verified root differs")
    pos = offset(day, slot(v, "rosters"))
    check(load(v, pos) == root and load(v, pos + 1) == rc.word(len(entries)), "wrong identifier list")
    start = int.from_bytes(keccak(rc.word(pos + 1)), "big")
    for i, item in enumerate(entries):
        check(load(v, start + i) == raw(item["keyId"]), "key ID differs")


def participation(v, e):
    # The six-member fixture has zero bytes for absence and one byte
    # for a present bitmap. Read the exact observed tags on both runs.
    if e + 2 < 72:
        return []
    tags = {keccak(rc.word(1) + rc.word(i)): i for i in range(64)}
    tags[keccak(rc.word(0) + rc.word(0))] = None
    return [tags[load(v, offset(i, slot(v, "observed")))] for i in range(e - 5, e)]


def read_abi(data, stage, tag):
    if stage:
        actual, links = decode(["bytes32", compact.LINK + "[]"], raw(data)[4:])
    else:
        (proof,) = decode(["bytes"], raw(data)[4:])
        actual = proof[:32]
        (links,) = decode([compact.LINK + "[]"], proof[32:])
    check(actual == tag and len(links) == 1, "wrong scope")
    return links[0]


def fail_midway(v, data, seat):
    # Mine one deliberately invalid terminal proof. A receipt alone
    # cannot show rollback, so verify both logs and the storage diff.
    rpc = v.rpc
    check(rpc("eth_chainId") == hex(31337), "wrong chain")
    sender = rpc("eth_accounts")[seat]
    tx = rpc("eth_sendTransaction", {"from": sender, "to": SEE, "data": data, "gas": hex(rc.RATE)})
    for _ in range(100):
        receipt = rpc("eth_getTransactionReceipt", tx)
        if receipt:
            break
        sleep(0.05)
    check(receipt and receipt["status"] == "0x0" and receipt["from"] == sender
          and receipt["to"] == SEE and not receipt["logs"] and receipt["transactionHash"] == tx,
          "bad terminal proof did not revert")
    check(growth(rpc, tx)["changed"] == 0, "reverted call mutated storage")
    return tx_record(receipt, "bad terminal proof", data)


def controls(v, b, data, stage, tag, seat, reopens, midway):
    link = read_abi(data, stage, tag)
    method = "prepare" if stage else "advance"

    def reject(candidate, reason):
        params = (tag, [candidate]) if stage else (tag + b.encode([candidate]),)
        refuses(v, method, params, reason, seat)
        return calldata(v.contract, method, *params)

    damaged = mutated(link, 5, mutated(link[5], 8, link[5][7]))
    bad = reject(damaged, "WrongBlock()")
    if reopens:
        check(len(link[3]) == 6 and len(link[4]) == (6 if stage else 0), "unexpected list count")
        # A root in installed(day) is never sufficient on its own.
        for index in ((3, 4) if stage else (3,)):
            reject(mutated(link, index, []), "WrongRoster()")
            rows = link[index]
            for field, edit, reason in (
                (6, rows[0][6] + 1, "WrongRoster()"),
                (1, not rows[0][1], "WrongRoster()"),
                (4, rows[0][4][:-1], "WrongRoster()"),
                (5, rows[0][5][:-1], "InvalidPoint()"),
            ):
                changed = mutated(rows, 0, mutated(rows[0], field, edit))
                reject(mutated(link, index, changed), reason)
        if not stage:
            reject(mutated(link, 4, link[3]), "BadRoster()")
    if midway:
        return fail_midway(v, bad, 1 - seat)
    return None


def facts(v, day):
    return (rc.origin(v), v.call("publishedThrough"), rc.progress(v, day), rc.progress(v, day+1),
            v.call("installed", day), v.call("installed", day+1), v.call("authorized", day+1))


def logs(tx):
    return [{k: row[k] for k in ("address", "topics", "data")} for row in tx["logs"]]


def public(v, b, through, staged):
    check(v.call("publishedThrough") == rc.word(FIRST + through), "wrong public range")
    for day in range(FIRST, FIRST + len(b.lists)):
        root = raw(b.lists[day]["root"])
        check(v.call("authorized", day) == (root if day <= FIRST + through else ZERO), "authorization range")
        if day <= FIRST + through or not staged:
            check(rc.progress(v, day) == (0, ZERO, ZERO), "stale progress")


def sequence(interrupt, days=30):
    check(days in (30, 365, 366) and (not interrupt or days == 30), "unsupported route")
    for e in epochs(days)[:-1]:
        yield e, True
    if interrupt:
        # Publish just day seven, then exercise the previous-day and
        # mixed-day participation masks. Re-prepare under the new scope.
        for e in range(252, 260):
            yield e, False
        for e in epochs(30)[7:-1]:
            yield e, True
    yield 36 * days, False
    if interrupt:
        # Require one authority never prepared during the original outage.
        yield 1113, True
        yield 1116, False


def exercise(source, folder, reopen, interrupt, days=30):
    reader = Reopen if reopen else Sparse
    b = reader(source)
    label = "interruption" if interrupt else source.label
    if days in (365, 366):
        check(source.label == "year" and len(b.records) == 13176 and len(b.lists) == 367,
              "unexpected annual archive")
        label = f"year-{days}"
    with local() as rpc:
        v = Local(b, rpc, 0, folder / "work/foundry-out", recovery=True)
        tag, initial = rc.origin(v)
        check(v.pin == raw(PIN) and initial[5] == 0, "wrong genesis")
        runtime = raw(rpc("eth_getCode", SEE, "latest"))
        check(compact.hx(keccak(runtime)) == (SLIM if reopen else RUNTIME["marker"])
              and len(runtime) <= 24576, "wrong runtime")
        check(compact.hx(keccak(raw(rpc("eth_getCode", compact.hx(v.call("openings")[12:]), "latest"))))
              == HELPER, "wrong helper")
        bootstrap_checks = test_bad_deploy(v, b, rpc)
        negatives = prior_controls(b, v, tag)
        actions = [rpc("eth_getTransactionByHash", tx["tx"])["input"] for tx in v.receipts]
        checks = []
        for dep in v.receipts:
            tx = rpc("eth_getTransactionReceipt", dep["tx"])
            checks.append(dict(sender=tx["from"], to=tx["to"], created=tx["contractAddress"], gas=dep["gas"],
                               calldata=dep["calldata"], height=0, logs=logs(tx)))
        seen = []
        lost = []
        rejected = []
        stale = None
        through = 0
        old_accept = initial
        public(v, b, through, False)
        for i, (e, stage) in enumerate(sequence(interrupt, days)):
            if i and i % 50 == 0:
                print(folder.name, label, i, 'prepared', flush=True)
            seat = i % 2
            if interrupt and i == 30:
                stale = decode(["bytes"], raw(rc.from_archive(b, v, 1080, False)[0])[4:])[0]
                check(stale[:32] == tag, "wrong outstanding scope")
            plan = rc.from_archive(b, v, e, stage)
            if i == days // 2 or (interrupt and i in (30, 38)):
                b = reader(source)
                check(plan == rc.from_archive(b, v, e, stage), "fresh reader differs")
            data, old, row = plan
            day = row["day"]
            if i in (0, 1, 14, 29, 30, 38, days // 2, days - 1) or not stage:
                prior = facts(v, day)
                failure = controls(v, b, data, stage, tag, seat, reopen, i == 14)
                if not reopen and i > 0:
                    # Marker already retained the list. Giving it again
                    # is refused. The slim verifier must receive it.
                    supplied = b.link(old, e, set())
                    if stage:
                        refuses(v, "prepare", (tag, [supplied]), "BadRoster()", seat)
                    else:
                        refuses(v, "advance", (tag + b.encode([supplied]),), "BadRoster()", seat)
                if failure:
                    rejected.append(failure)
                check(prior == facts(v, day), "negative controls changed progress")
            if not stage:
                public(v, b, through, True)
            preview, tx = send_update(rpc, data, seat)
            weights = rc.verify_logs(b, tx, b.records[e], stage, tag)
            item = tx_record(tx, "prepare" if stage else "advance", data)
            check(rpc("eth_getTransactionByHash", tx["transactionHash"])["input"] == data, "wrong payload")
            actions.append(data)
            now, tip = rc.origin(v)
            if stage:
                check(not preview and (now, tip) == (tag, old_accept), "early publication")
                check(v.call("publishedThrough") == rc.word(FIRST + through)
                      and v.call("authorized", day+1) == ZERO, "early authorization")
                check(rc.progress(v, day+1) == (row["height"], raw(row["root"]), raw(b.lists[day+1]["root"])),
                      "incorrect prepared state")
                if reopen:
                    roster(v, b, day+1)
            else:
                check(now != tag and decode([v.output], preview)[0] == tip, "invalid acceptance")
                check(tip[:10] == (
                    raw(row["network"]), raw(row["root"]), raw(row["stateCommitment"]), e, e * 8,
                    row["height"], row["timeMs"], row["rule"], b.start[4][row["rule"] - 1],
                    raw(b.lists[day]["root"]),
                ), "wrong published checkpoint")
                through = day - FIRST
                public(v, b, through, False)
                if stale is not None:
                    refuses(v, "advance", (stale,), "BadSequence()")
                    if e == 252:
                        refuses(v, "advance", (now + stale[32:],), "BadSequence()")
                    check(rc.origin(v) == (now, tip), "stale update changed state")
                tag, old_accept = now, tip

            if reopen:
                roster(v, b, day)
            masks = participation(v, e)
            if 252 <= e < 260 and interrupt:
                check(len(masks) == 5 and all(masks), "expected nonempty historical participation")
            item.update(growth(rpc, tx["transactionHash"]))
            item.update(epoch=e, old=old, selected=row["height"], accepted=tip[5], root=compact.hx(tip[1]),
                        seat=seat, weights=weights, masks=masks, logs=logs(tx), preview=compact.hx(preview))
            checks.append(dict(sender=tx["from"], to=tx["to"], created=None, gas=item["gas"],
                               calldata=item["calldata"], height=tip[5], root=compact.hx(tip[1]),
                               expected=preview.hex(), logs=logs(tx), new=item["new"],
                               changed=item["changed"], prepared=row["height"]))
            seen.append(item)
            if not interrupt:
                duplicate = rc.duplicate(v, data, seat, True)
                check(duplicate["calldata"] == item["calldata"] and rc.origin(v) == (now, tip), "duplicate accepted")
                lost.append(duplicate)
        attest(rpc, v.receipts + seen + rejected + lost)
        check(tip[5] == (8928 if interrupt else 288 * days), "wrong endpoint")
        stats = {k: sum(item[k] for item in seen) for k in ("size", "gas", "new", "cleared", "changed")}
        stats.update(count=len(seen), publishes=sum(item["action"] == "advance" for item in seen),
                     deployment=sum(dep["gas"] for dep in v.receipts),
                     duplicateGas=sum(tx["gas"] for tx in lost), maxGas=max(item["gas"] for item in seen),
                     finalRoot=compact.hx(tip[1]))
        report = dict(stats=stats, constructorControls=bootstrap_checks, initialControls=negatives, deployments=v.receipts,
                      rows=seen, failed=rejected, duplicates=lost)
        (folder / (label + ".json")).write_text(json.dumps(report, indent=2))
        (folder / (label + "-calls.json")).write_text(json.dumps(actions))
        (folder / (label + "-controls.json")).write_bytes(json.dumps(checks, indent=2).encode())
        print(folder.name, label, stats, flush=True)
        return report


def compare(marker, slim):
    for a, b in zip(marker["rows"], slim["rows"], strict=True):
        for key in ("epoch", "old", "selected", "accepted", "root", "weights", "masks", "logs", "preview"):
            check(a[key] == b[key], f"divergent {key} at epoch {a['epoch']}")
    check(marker["stats"]["finalRoot"] == slim["stats"]["finalRoot"], "final root differs")
