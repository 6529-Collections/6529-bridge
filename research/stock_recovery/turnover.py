"""Price both wrong-day roster deliveries against the actual retained Z links."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link.evidence import receipts
from research.long_link.meter import local, mutated
from research.stock_index import Pin
from research.stock_windows import Reader
from research.stock_windows.membership import compare
from research.stock_windows.select import DAY, FIRST
from tools.r19 import native_relay as wire
from tools.r19.compact import hx, read
from tools.r19.compact_cost import send_update, tx_record
from tools.r19.sepolia import raw

from .audit import retained, summarize
from .builder import Builder, encode_link
from .meter import Feed, confirm, save
from .run import charge, failed, prior


def exercise(work, public, artifacts, reference, tip_sha256):
    pin = Pin(13 * DAY + 72, tip_sha256, profile="z")
    summary = summarize(reference, "z")
    check(
        summary["days"] == 13
        and summary["slot"] == pin.slot
        and summary["tipSha256"] == pin.tip_sha256,
        "need day 13 Z delivery",
    )
    b = Builder(Reader.open(public, pin, profile="z"))
    route, end = b.route(13)
    membership = compare(b.source)
    check(
        all(end[k] == v for k, v in membership["publication"].items())
        and all(
            route["handover"][-1][k] == v for k, v in membership["handover"].items()
        ),
        "different stock windows",
    )
    source = read(reference / "run.json")
    check(route == source["route"] and end == source["terminal"], "different route")
    old, current = (wire.entries(b.source.lists[FIRST + i]) for i in (12, 13))
    retired = end["rosterChange"]["removed"]
    check(
        len(old) == 6
        and len(current) == 5
        and len(retired) == 1
        and [e for e in old if hx(e[3]) != retired[0]] == current,
        "expected single removal",
    )
    (work / "transactions").mkdir(parents=True)
    with local() as rpc:
        v = Feed(b, rpc, artifacts)
        init = v.latest()
        deploy = [save(rpc, work, r) for r in v.receipts]
        losses, ok = [], []
        for i, item in enumerate(route["handover"] + [end]):
            day = FIRST + i
            stage = i < 13
            record = source["transactions"][2 + 2 * i]
            seat = record["seat"]
            origin = v.origin(day)
            check(origin == prior(route, i, b.start), "different authority")
            link = b.link(item, origin)
            data = v.data(link, stage)
            check(retained(reference, record) == raw(data), "different same-day input")
            if not stage:
                check(
                    sha256(encode_link(link)).hexdigest() == membership["proofSha256"],
                    "different cross-day proof",
                )
            if i in (12, 13):
                entries = current if stage else old
                label = "premature removal" if stage else "retained retired key"
                proposal = v.data(mutated(link, 3, entries), stage)
                loss = failed(v, work, proposal, day, 1 - seat, "WrongRoster()", label)
                losses.append(loss)
            preview, receipt = send_update(rpc, data, seat)
            detail = tx_record(receipt, record["action"], data)
            confirm(
                v,
                b.source.row(item["height"]),
                item,
                receipt,
                preview,
                detail,
                stage,
                init,
            )
            actual = save(rpc, work, detail)
            check(
                all(
                    actual[k] == record[k]
                    for k in (
                        "gas",
                        "size",
                        "logs",
                        "calldata",
                        "acceptedRoot",
                        "acceptedState",
                        "returnBytes",
                    )
                ),
                "different accepted result",
            )
            ok.append(actual)
        check(charge(ok) == summary["success"] and len(losses) == 2, "different totals")
        txs = sorted(deploy + ok + losses, key=lambda r: r["number"])
        result = {
            "bootstrap": hx(v.pin),
            "tipSha256": pin.tip_sha256,
            "removed": retired[0],
            "proofSha256": membership["proofSha256"],
            "priorToCurrent": membership["oldToNew"],
            "participation": membership["participation"],
            "participantMask": end["participants"],
            "receiptHashes": receipts(txs),
            "setup": charge(deploy),
            "success": charge(ok),
            "rejected": charge(losses),
            "attempts": [
                {
                    k: r[k]
                    for k in (
                        "action",
                        "gas",
                        "size",
                        "receiptSha256",
                        "revertSelector",
                        "storageBeforeAndAfter",
                    )
                }
                for r in losses
            ],
            "root": end["root"],
        }
    with (work / "run.json").open("x", encoding="utf-8", newline="\n") as f:
        f.write(
            json.dumps(result | {"transactions": txs}, indent=2, sort_keys=True) + "\n"
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--public", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--tip-sha256", required=True)
    args = parser.parse_args()
    work = args.work.resolve()
    check(
        not work.exists()
        and not work.is_relative_to(Path(__file__).resolve().parents[2])
        and not work.is_relative_to(args.public.resolve())
        and not work.is_relative_to(args.reference.resolve()),
        "fresh directory outside inputs required",
    )
    result = exercise(
        work, args.public, args.artifacts, args.reference, args.tip_sha256
    )
    with (work / "turnover.json").open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["attempts"])


if __name__ == "__main__":
    main()
