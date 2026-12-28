"""Exercise the same verifier across a change of sender and a fresh archive reader."""

import json
from time import perf_counter

from reader.codec import check
from research.long_link.evidence import receipts
from research.long_link.meter import local, mutated
from research.stock_index import Index
from research.stock_windows import Reader
from research.stock_windows.select import FIRST, ZERO
from tools.r19 import delayed_cost
from tools.r19.compact import hx
from tools.r19.compact_cost import elapsed, send_update, tx_record
from tools.r19.sepolia import calldata, raw

from .builder import Builder
from .meter import NONE, Feed, confirm, save


def charge(items):
    return {
        "calls": len(items),
        "gas": sum(r["gas"] for r in items),
        "inputBytes": sum(r["size"] for r in items),
        "peakGas": max(r["gas"] for r in items),
    }


def prior(route, i, start):
    if i == 0:
        return (start[2], 0, 0)
    item = route["handover"][i - 1]
    return raw(item["root"]), item["height"], item["epoch"]


def controls(v, b, route, terminal):
    """Run a bounded set of read-only, selector-specific refusals before relay."""
    labels = []
    n = len(route["handover"])
    selected = route["handover"][0] if n else terminal
    state = v.snapshot(FIRST)
    link = b.link(selected, prior(route, 0, b.start))

    def refuse(label, data, error):
        v.refuse(data, error, 1)
        labels.append(label)

    refuse("direct verify", calldata(v.contract, "verify", bool(n), link), "BadLink()")
    refuse("no old list", v.data(mutated(link, 3, []), bool(n)), "WrongRoster()")
    refuse(
        "extra origin path",
        v.data(mutated(link, 7, link[2][0]), bool(n)),
        "BadOpening()",
    )
    for j, label in enumerate(("no genesis path", "no parent path")):
        refuse(
            label,
            v.data(mutated(link, 2, mutated(link[2], j, b"")), bool(n)),
            "BadWitness()",
        )
    end = b.link(terminal, prior(route, n, b.start))
    refuse("prepare terminal", v.data(end, True), "BadLink()")
    if n:
        refuse("no final day authority", v.data(end, False), "BadRoster()")
    if n >= 2:
        following = b.link(route["handover"][1], prior(route, 1, b.start))
        refuse("skip first day", v.data(following, True), "BadRoster()")
    check(
        v.snapshot(FIRST) == state and (not n or v.origin(FIRST + n) == NONE),
        "control changed state",
    )
    return labels


def failed(v, work, data, day, seat, reason, label):
    snap = v.snapshot(day)
    root = v.storage()
    v.refuse(data, reason, seat)
    loss = delayed_cost.Local.repeat(v, data, seat)
    check(
        v.snapshot(day) == snap and v.storage() == root, "failed delivery changed state"
    )
    loss.update(
        action=label, seat=seat, storageBeforeAndAfter=root, acceptedHeight=snap[0][5]
    )
    return save(v.rpc, work, loss, error=reason)


def missing_authority(work, b, route, terminal, artifacts):
    """Mine two bounded diagnostics on a separate fresh instance."""
    (work / "transactions").mkdir(parents=True)
    with local() as rpc:
        v = Feed(b, rpc, artifacts)
        deploy = [save(rpc, work, item) for item in v.receipts]
        n = len(route["handover"])
        attempts = [(terminal, n, "terminal without preparations")]
        if n >= 2:
            attempts.append((route["handover"][1], 1, "skipped first roster"))
        failed_calls = []
        for item, day, label in attempts:
            link = b.link(item, prior(route, day, b.start))
            data = v.data(link, day != n)
            failed_calls.append(
                failed(v, work, data, item["day"], 1, "BadRoster()", label)
            )
        report = {
            "bootstrap": hx(v.pin),
            "transactions": deploy + failed_calls,
            "refused": charge(failed_calls),
            "receipts": receipts(deploy + failed_calls),
        }
        (work / "run.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return {
            "gas": [r["gas"] for r in failed_calls],
            "actions": [r["action"] for r in failed_calls],
        }


def run(work, public, pin, artifacts, days, epoch=None, *, index=None):
    started = perf_counter()
    if index:
        path, digest = index
        idx = Index.load(public, pin, path, digest)
    else:
        idx = Index.open(public, pin)
        path = work / "index.bin"
        digest = idx.save(path)
    b = Builder(Reader(public, pin, idx, profile=pin.profile))
    scan = elapsed(started)
    t = perf_counter()
    route, end = b.route(days, epoch=epoch)
    planning = elapsed(t)
    actions = route["handover"] + [end]
    (work / "transactions").mkdir()
    switch = max(1, (days + 1) // 2) if days else 0
    restart = None
    with local() as rpc:
        v = Feed(b, rpc, artifacts)
        initial = v.latest()
        deploy = [save(rpc, work, item) for item in v.receipts]
        tests = controls(v, b, route, end)
        success = []
        repeats = []
        for i, item in enumerate(actions):
            stage = i < days
            d = item["day"]
            origin = v.origin(d)
            check(
                d == FIRST + i
                and origin == prior(route, i, b.start)
                and v.call("authorized", d) == raw(item["roster"])
                and v.origin(d + 1) == NONE
                and v.call("authorized", d + 1) == ZERO,
                "out of sequence",
            )
            t = perf_counter()
            link = b.link(item, origin)
            data = v.data(link, stage)
            build = elapsed(t)
            check(len(raw(data)) <= 130000, "calldata budget")
            seat = int(i >= switch)
            if i == switch and days:
                # The new reader gets no prepared payloads or cached private rows.
                t = perf_counter()
                b = Builder(
                    Reader(
                        public,
                        pin,
                        Index.load(public, pin, path, digest),
                        profile=pin.profile,
                    )
                )
                fresh, finish = b.route(days, epoch=epoch)
                check(fresh == route and finish == end, "changed cold selection")
                rebuilt = b.link((fresh["handover"] + [finish])[i], v.origin(d))
                rebuilt_data = v.data(rebuilt, stage)
                check(rebuilt_data == data, "different takeover bytes")
                link, data = rebuilt, rebuilt_data
                restart = {"after": i, "nextEpoch": item["epoch"], "ms": elapsed(t)}
            if not stage and days:
                snap = v.snapshot(d)
                v.refuse(v.data(mutated(link, 7, b""), False), "BadOpening()", 0)
                changed = link[7][:-1] + bytes([link[7][-1] ^ 1])
                v.refuse(v.data(mutated(link, 7, changed), False), "WrongHistory()", 0)
                check(snap == v.snapshot(d), "bad authority control")
                tests.extend(["no prior authority path", "wrong prior authority path"])
            t = perf_counter()
            before, tx = send_update(rpc, data, seat)
            submit = elapsed(t)
            detail = tx_record(tx, "prepare" if stage else "advance", data)
            row = b.source.row(item["height"])
            confirm(v, row, item, tx, before, detail, stage, initial)
            roster = b.source.lists[d]
            detail.update(
                epoch=item["epoch"],
                height=item["height"],
                day=d,
                seat=seat,
                originHeight=origin[1],
                originRoot=hx(origin[0]),
                counts=[item["weight"], roster["w"], roster["x"], roster["f"]],
                paths=[len(p) for p in (*link[2], link[7])],
                buildMs=build,
                submitMs=submit,
            )
            success.append(save(rpc, work, detail))
            duplicate = failed(v, work, data, d, 1 - seat, "BadLink()", "duplicate")
            check(duplicate["calldata"] == detail["calldata"], "different duplicate")
            repeats.append(duplicate)
        for j, item in enumerate(actions):
            check(
                v.origin(FIRST + j) == prior(route, j, b.start)
                and v.call("authorized", FIRST + j) == raw(item["roster"]),
                "lost authority",
            )
        check(
            sum(i["acceptedHeight"] != 0 for i in success) == 1,
            "unexpected publication",
        )
        txs = sorted(deploy + success + repeats, key=lambda item: item["number"])
        check(int(rpc("eth_blockNumber"), 16) == len(txs), "extra local transactions")
        report = {
            "slot": pin.slot,
            "tipSha256": pin.tip_sha256,
            "indexSha256": digest,
            "inputs": {
                k: idx.tip[k]
                for k in (
                    "inputsSha256",
                    "profileSha256",
                    "rowsSha256",
                    "openingsSha256",
                    "rostersSha256",
                    "recordListSha256",
                    "leavesSha256",
                )
            },
            "historySha256": idx.tip["historySha256"],
            "bootstrap": hx(v.pin),
            "contracts": v.contracts,
            "days": days,
            "route": route,
            "terminal": end,
            "controls": tests,
            "takeover": restart,
            "scanMs": scan,
            "selectionMs": planning,
            "setup": charge(deploy),
            "success": charge(success),
            "duplicates": charge(repeats),
            "receipts": receipts(txs),
            "transactions": txs,
        }
    report["wallMs"] = elapsed(started)
    if days:
        report["missingAuthority"] = missing_authority(
            work / "negative", b, route, end, artifacts
        )
    return report


def record(work, result):
    (work / "run.json").write_text(
        json.dumps(result, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    end = result["terminal"]
    print(
        "days",
        result["days"],
        "terminal",
        end["epoch"],
        end["height"],
        "ms",
        end["elapsedMs"],
        "success",
        result["success"],
        "duplicates",
        result["duplicates"],
        "wall ms",
        result["wallMs"],
        flush=True,
    )
