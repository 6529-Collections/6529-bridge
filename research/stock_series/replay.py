"""Compare actual publications from one locally mined year of preparation calls."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from eth_abi import decode

from reader.codec import check
from research.long_link.evidence import receipts
from research.stock_index.__main__ import verify
from research.stock_recovery.audit import retained, suffix
from research.stock_recovery.builder import LINK, encode_link
from research.stock_recovery.meter import Feed, confirm, save
from research.stock_recovery.run import charge, failed
from research.stock_refresh.producer import DAYS, ORIGIN, ROUTE, START, SWITCH, digest
from research.stock_refresh.replay import MIDNIGHT, frontier, read_reference
from research.stock_small.archive import Archive
from research.stock_windows import stock_start
from tools.r19.compact import hx
from tools.r19.compact_cost import send_update, tx_record
from tools.r19.daily_cost import chain
from tools.r19.sepolia import raw

from .links import LATER, STEPS, A, B, C, D, directory, write

INPUTS = "830c23980e13d0eb5faa2d5b87ebda3cbbd465ab55c15ba8756647d42d413873"
PREP = "02124ed53e379c5137641744b408fb7195a37770a54b40a90a448a3faffb7fcf"
PATHS = {"single": (C,), "early": (A, C), "middle": (B, C), "all": (A, B, C, D)}


def read_links(folder):
    content = (folder / "inputs.json").read_bytes()
    check(sha256(content).hexdigest() == INPUTS, "unrecognized link set")
    manifest = json.loads(content)
    links = {}
    for epoch, bases in STEPS.items():
        entry = manifest["items"][str(epoch)]
        s = entry["selection"]
        for old in bases:
            data = (folder / f"{old}-{epoch}.bin").read_bytes()
            meta = entry["links"][str(old)]
            check(
                len(data) == meta["length"]
                and sha256(data).hexdigest() == meta["sha256"],
                "unexpected advance payload",
            )
            (link,) = decode([LINK], data)
            check(
                encode_link(link) == data and s["frames"] == len(link[6]) == 9,
                "noncanonical link",
            )
            suffix(link[6], s)
            end, parent = link[0][1], link[1][1]
            verify(link[2][0], raw(meta["accepted"]), old * 8, end[2], end[15])
            verify(link[2][1], raw(s["root"]), end[2], parent[2], parent[15])
            verify(
                link[7],
                raw(manifest["origin"][0]),
                manifest["origin"][1],
                end[2],
                end[15],
            )
            links[old, epoch] = link
    return manifest, links


def deliver(feed, path, link, s, initial, seat, at, stage):
    row = Archive.row(link, s)
    origin = feed.origin(s["day"])
    data = feed.data(link, stage)
    check(
        len(raw(data)) <= 125000 and at >= MIDNIGHT + (s["supportSlot"] - START) * 30,
        "oversize or premature",
    )
    feed.rpc("evm_setNextBlockTimestamp", at)
    preview, receipt = send_update(feed.rpc, data, seat)
    item = tx_record(receipt, "prepare" if stage else "advance", data)
    confirm(feed, row, s, receipt, preview, item, stage, initial)
    item.update(
        epoch=s["epoch"],
        height=s["height"],
        seat=seat,
        day=s["day"],
        originHeight=origin[1],
        originRoot=hx(origin[0]),
        supportSlot=s["supportSlot"],
    )
    saved = save(feed.rpc, path, item)
    check(saved["timestamp"] == at and saved["status"] == 1, "wrong time or status")
    return saved


def prepare(feed, reference, work, manifest):
    (work / "transactions").mkdir()
    deploy = [save(feed.rpc, work, r) for r in feed.receipts]
    initial = feed.latest()
    original = read_reference(reference)
    route = json.loads((reference / "run.json").read_bytes())["route"]
    check(
        digest(route) == manifest["route"] == ROUTE
        and hx(initial[1]) == manifest["genesis"],
        "different plan or genesis",
    )
    body = sha256()
    rows = []
    for i, (old, s) in enumerate(zip(original, route["handover"], strict=True)):
        payload = retained(reference, old)
        body.update(len(payload).to_bytes(4, "big") + payload)
        (link,) = decode([LINK], decode(["bytes"], payload[4:])[0])
        check(raw(feed.data(link, True)) == payload, "changed staging payload")
        suffix(link[6], s)
        record = deliver(
            feed,
            work,
            link,
            s,
            initial,
            int(i >= SWITCH),
            MIDNIGHT - (DAYS - 1 - i) * 12,
            True,
        )
        check(
            record["gas"] == old["gas"] and record["sha256"] == old["sha256"],
            "different preparation",
        )
        rows.append(record)
        if len(rows) % 50 == 0:
            print("prepared", len(rows), flush=True)
    check(body.hexdigest() == PREP and len(rows) == DAYS, "preparation digest")
    end = frontier(feed)
    check(
        [end["root"], end["height"], end["epoch"]] == manifest["origin"]
        and end["day"] == ORIGIN,
        "wrong prepared origin",
    )
    result = {
        "contracts": feed.contracts,
        "digest": PREP,
        "route": ROUTE,
        "frontier": end,
        "storage": feed.storage(),
        "deploy": charge(deploy),
        "prepare": charge(rows),
        "receipts": receipts(deploy + rows),
        "transactions": deploy + rows,
    }
    write(work / "prepared.json", result)
    print("prepared", result["prepare"], flush=True)
    return result


def controls(feed, links, old, epoch, seat):
    link = links[old, epoch]
    store = feed.storage()
    errors = []
    for broken, error in [
        ((*link[:-1], b""), "BadOpening()"),
        ((*link[:2], (b"", link[2][1]), *link[3:]), "BadWitness()"),
    ]:
        feed.refuse(feed.data(broken, False), error, seat)
        errors.append(error)
    if old:
        stale = links[0, epoch]
        check(len(stale[2][0]) != len(link[2][0]), "expected distinct proof lengths")
        feed.refuse(feed.data(stale, False), "BadPath()", seat)
        errors.append("BadPath()")
    check(store == feed.storage(), "control changed state")
    return errors


def advance(feed, work, epochs, manifest, links, common):
    (work / "transactions").mkdir(parents=True)
    initial = feed.latest()
    check(
        feed.storage() == common["storage"]
        and frontier(feed) == common["frontier"]
        and feed.rpc("eth_getBlockByNumber", "latest", False)["hash"]
        == common["transactions"][-1]["block"],
        "different starting state",
    )
    origin = feed.origin(ORIGIN)
    rows = []
    old = 0
    for i, epoch in enumerate(epochs):
        entry = manifest["items"][str(epoch)]
        s = entry["selection"]
        link = links[old, epoch]
        seat = i % 2
        tip = feed.latest()
        check(
            tip[1] == raw(entry["links"][str(old)]["accepted"]) and tip[5] == old * 8,
            "wrong accepted root",
        )
        errors = controls(feed, links, old, epoch, seat)
        cut = LATER.slot if epoch == D else s["supportSlot"]
        at = MIDNIGHT + (cut - START) * 30 + 12
        item = deliver(feed, work, link, s, initial, seat, at, False)
        check(
            feed.origin(ORIGIN) == origin
            and (not rows or item["sender"] != rows[-1]["sender"]),
            "origin changed or relay did not switch",
        )
        item.update(
            previous=old, previousRoot=hx(tip[1]), controls=errors, sourceCut=cut
        )
        rows.append(item)
        old = epoch
        print(work.name, epoch, item["gas"], item["size"], flush=True)
    duplicate = failed(
        feed, work, feed.data(link, False), ORIGIN, 1 - seat, "BadLink()", "duplicate"
    )
    check(
        duplicate["sha256"] == rows[-1]["sha256"] and not duplicate["logs"],
        "wrong duplicate",
    )
    positive = [r for r in rows if r["epoch"] <= C]
    result = {
        "transactions": rows + [duplicate],
        "throughC": charge(positive),
        "rootC": positive[-1]["acceptedRoot"],
        "stateC": positive[-1]["acceptedState"],
        "receipts": receipts(common["transactions"] + rows + [duplicate]),
    }
    write(work / "branch.json", result)
    return result


def run(public, artifacts, reference, folder, work):
    manifest, links = read_links(folder)
    _, start = stock_start(public)
    builder = SimpleNamespace(
        start=start,
        source=SimpleNamespace(index=SimpleNamespace(pin=SimpleNamespace(profile="y"))),
    )
    directory(work, public, artifacts, reference, folder)
    with chain(timestamp=MIDNIGHT - 12 * (DAYS + 2)) as rpc:
        rpc("anvil_setBlockTimestampInterval", 12)
        feed = Feed(builder, rpc, artifacts)
        common = prepare(feed, reference, work, manifest)
        results = {}
        for label, epochs in PATHS.items():
            if epochs[-1] == C:
                snapshot = rpc("evm_snapshot")
            results[label] = advance(
                feed, work / label, epochs, manifest, links, common
            )
            if epochs[-1] == C:
                check(rpc("evm_revert", snapshot), "restore failed")
        check(
            len({(r["rootC"], r["stateC"]) for r in results.values()}) == 1,
            "different shared destination",
        )
        summary = {label: r["throughC"] for label, r in results.items()}
        write(work / "compare.json", summary)
        print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "artifacts", "reference", "links", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    run(*(path.resolve() for path in vars(args).values()))
