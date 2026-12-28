"""Deliver a pinned native history and application proofs to a fresh local EVM.

Only test-owned senders on a new Prague Anvil. No remote endpoint.
The relay accepts evidence without identifying the sender. Gas is local.
The separate Amsterdam data floor excludes execution and deployment.
The 30 s protocol clock requires --slot-ms 30000 and the ClockRelay artifact.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, sleep, time_ns

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import native_relay as wire
from .block_readings import NIC_READ, WALLET_READ, wallet_at, nic_at
from .certified_standing import FEED, APP
from .daily_cost import chain, hx, send
from .proof_size import amsterdam_floor
from .sepolia import ROOT, calldata, raw
from .validator_window import parse_record

LATEST = ["bytes32", "uint64", "uint64", "uint64", "uint32", "uint64"]
APP_TYPES = {"tdh": (WALLET_READ, "walletAtLatest", ["uint32", "uint64", "uint64", "uint32", "uint64", "uint8"]),
             "nic": (NIC_READ, "nicAtLatest", ["bytes32", "int128", "uint64", "bool", "bool"])}
FINAL = hx(keccak(b"Finalized(uint64,bytes32,uint64)"))
TRANSFER = hx(keccak(b"RosterAuthorized(uint32,bytes32,bytes32)"))
RELAYED = hx(keccak(b"Relayed(uint64,uint64,bytes32)"))
OPENED = hx(keccak(b"ListOpened(uint32,bytes32,uint64,uint64,uint64)"))


def published_bytes(path):
    """A Windows reader can briefly share a name with the publisher's rename."""
    for delay in (0.01, 0.02, 0.04, 0.08, 0.16):
        try:
            return path.read_bytes()
        except (PermissionError, FileNotFoundError):
            sleep(delay)
    return path.read_bytes()


def load(path):
    return json.loads(published_bytes(path))


def number(data):
    return int.from_bytes(data, "big")


def stale_error(method, rule):
    """NativeStanding checks its NIC rule range before it opens a proof."""
    check(method in ("nicAtLatest", "walletAtLatest") and 1 <= rule <= 18, "unsupported native reader")
    if method == "nicAtLatest" and rule not in (6, 7):
        return "UnsupportedRule()"
    return "WrongBlock()"


def facts(summary, records, name):
    rows = [json.loads(line) for line in records.read_bytes().splitlines()]
    check(len(rows) == summary["observedRecords"] and rows[-1]["root"] == summary["finalizedRoot"],
          f"different terminal evidence for {name}")
    return rows


def openings(path, records, network):
    if not path:
        return {}
    return prepare_claims(load(path), records, network)


def prepare_claims(items, records, network):
    index = {r["epoch"]: r for r in records}
    claims = {}
    for item in items:
        metric = item["metric"]
        record = raw(item["record"])
        block = parse_record(record, network)
        target = index[block.epoch]
        check(sha256(record).hexdigest() == target["recordSha256"] and hx(block.root) == target["root"],
              "claim outside the native branch")
        types, method, response = APP_TYPES[metric]
        data = raw(item["opening"])
        reading, = decode([types], data)
        check(encode([types], [reading]) == data, "different opening encoding")
        if metric == "tdh":
            actual = (*wallet_at(block, reading), 2)
        else:
            actual = (*nic_at(block, reading), True, True)
        details = dict(metric=metric, epoch=block.epoch, root=hx(block.root), slot=block.slot,
                       height=block.height, rule=block.rule, reading=actual[1], wallet=reading[0])
        if metric == "tdh":
            details.update(day=actual[0], identity=actual[2], basis=actual[3], weight=actual[4])
        else:
            details.update(principal=hx(actual[0]), raters=actual[2])
        expected = encode(LATEST, (block.root, block.epoch, block.slot, block.height, block.rule, block.native_ms))
        claims.setdefault(target["seenAtHeight"], []).append((method, reading, expected, encode(response,actual),details))
    return claims


def batch(rows, start, slots, end, stops):
    """Collect a contiguous slice. Keep a roster transition and requested reads visible."""
    check(0 < slots <= 16 and 1 <= start <= end, "bad replay range")
    selected = []
    for height in range(start, min(start + slots, end+1)):
        row = load(rows / f"{height}.json")
        check(row["height"] == height, "wrong source position")
        if selected and row["day"] != selected[0]["day"]:
            break
        selected.append(row)
        if height in stops:
            break
    return selected


def receipt_events(receipt):
    """Retain enough of each public EVM receipt to match every native event in order."""
    result = []
    for i, log in enumerate(receipt["logs"]):
        check(log["address"].lower() == hx(FEED) and log["transactionHash"] == receipt["transactionHash"]
              and log["blockHash"] == receipt["blockHash"] and int(log["logIndex"], 16) == i
              and not log.get("removed"), "different local event")
        topic, *values = log["topics"]
        data = log["data"]
        if topic == FINAL:
            event = ("final", int(values[0], 16), values[1], int(data, 16))
        elif topic == TRANSFER:
            event = ("authorized", int(values[0], 16), values[1], data)
        elif topic == RELAYED:
            event = ("relayed", int(values[0], 16), int(values[1], 16), values[2])
        elif topic == OPENED:
            event = ("opened", int(values[0], 16), values[1], *decode(["uint64"] * 3, raw(data)))
        else:
            raise ValueError("unknown relay event")
        result.append(event)
    return result


def replay(directory, expected, *, claims=None, handover=150, limit=12, artifacts=ROOT / "work/foundry-out",
           slot_ms=wire.DEFAULT_SLOT_MS):
    summary = load(directory / "summary.json")
    records = facts(summary, directory / "records.jsonl", directory.name)
    calls = openings(claims, records, raw(load(directory / "profile.json")["network"]))
    check(1 <= handover < summary["height"], "handover outside history")
    return follow(directory, expected, [(summary, records, calls)], handover, limit, artifacts, slot_ms=slot_ms)


def follow(directory, expected, windows, handover, limit=12, artifacts=ROOT / "work/foundry-out", progress=None,
           *, slot_ms=wire.DEFAULT_SLOT_MS):
    """Feed a sequence of advancing native prefixes to one isolated reference verifier."""
    profile = load(directory / "profile.json")
    initial = wire.start(profile, slot_ms=slot_ms)
    check(wire.pin(initial) == expected, "different bootstrap")
    check(handover >= 1 and 1 <= limit <= 16, "bad delivery settings")
    relay = "ClockRelay" if slot_ms == wire.STOCK_SLOT_MS else "NativeRelay"
    feed = load(artifacts / f"{relay}.sol/{relay}.json")
    reader = load(artifacts / "NativeStanding.sol/NativeStanding.json")
    end = expected_views = 0
    windows = iter(windows)
    takeover = None
    bills, confirmed, activated, views = [], [], [], []
    with chain() as rpc:
        def call(contract, address, method, *args):
            payload = calldata(contract, method, *args)
            return raw(rpc("eth_call", {"to":hx(address), "data":payload}, "latest"))

        def source(*args):
            return call(feed, FEED, *args)

        def fails(payload, error, address=FEED):
            rpc("eth_call", {"to":hx(address), "data":payload}, "latest", expected_error=hx(keccak(error.encode())[:4]))

        def deliver(label, payload, destination=None, sender=0):
            started = time_ns() // 1000000
            bill = send(rpc, label, payload, destination, seat=sender)
            mined = time_ns() // 1000000
            header = rpc("eth_getBlockByNumber", "latest", False)
            check(len(header["transactions"]) == 1, "not the isolated transaction")
            tx, = header["transactions"]
            rec = rpc("eth_getTransactionReceipt", tx)
            check(rec["blockHash"] == header["hash"] and int(rec["gasUsed"],16)==bill["gas"],
                  "unexpected receipt")
            bill.update(tx=tx, block=rec["blockHash"], number=int(rec["blockNumber"], 16),
                        sentMs=started, receiptMs=mined,
                        account=rec["from"], dataHash=hx(keccak(raw(payload))), events=receipt_events(rec))
            if destination is None:
                bill["dataFloor"] = amsterdam_floor(bill["size"])
            for event in bill["events"]:
                if event[0] == "final":
                    confirmed.append(event[1:])
                elif event[0] == "authorized":
                    activated.append(event[1:])
            bills.append(bill)
            return bill

        deliver("feed",calldata(feed,"constructor",expected,initial),FEED)
        deliver("reader",calldata(reader,"constructor",hx(FEED),expected),APP)
        check(source("bootstrap")==expected and source("head")==initial[2],"wrong initial source")
        fails(calldata(feed,"latest"),"NoFinality()")
        last_payload = None
        last_requests = {}
        rejected = []
        while True:
            before = number(source("height"))
            if before == end:
                if end:
                    check(source("head")==raw(summary["head"]),"wrong selected tip")
                    check(confirmed==[(r["epoch"],r["root"],r["height"]) for r in records],
                          "different finalized sequence")
                    check(len(views)==expected_views,"missing application result")
                    if progress is not None:
                        progress(summary, bills, views)
                window = next(windows, None)
                if window is None:
                    break
                summary, records, calls = window
                end = summary["height"]
                check(end > before and all(before < h <= end for h in calls), "non-advancing delivery")
                expected_views += sum(len(group) for group in calls.values())
                lists = {r["day"]: r for r in load(directory / "rosters.json")}
                stops = set(calls) | {handover}
            sender = int(before >= handover)
            beginning = perf_counter()
            # The new sender receives no progress file or signature from the old one.
            # Recompute its next job from public history and the accepted prefix.
            if before == handover:
                check(source("bootstrap")==expected and source("head")==raw(load(directory/f"{before}.json")["root"]),
                      "unexpected handover")
                fails(last_payload,"WrongBranch()")
            rows = batch(directory, before+1, limit, end, stops)
            day = rows[0]["day"]
            meta = lists[day]
            roster = source("roster",day)
            if number(roster[:32]) == 0:
                correct = wire.entries(meta)
                changed = [(*correct[0][:-1], correct[0][-1]+1), *correct[1:]]
                fails(calldata(feed,"openRoster",day,changed),"WrongRoster()")
                opened = deliver("roster",calldata(feed,"openRoster",day,correct),sender=sender)
                check(opened["events"] == [("opened", day, meta["root"], meta["w"], meta["x"], meta["f"])],
                      "different list opening")
                opened.update(day=day)
                roster = source("roster",day)
            check(roster == encode(["bytes32","uint256","uint64","uint64","uint64"],
                                  [raw(meta["root"]),len(meta["entries"]),meta["w"],meta["x"],meta["f"]]),
                  "different weighted list")
            payload = calldata(feed,"relay",[wire.frame(row) for row in rows])
            build_ms = (perf_counter()-beginning)*1000
            if before == handover:
                # The first operator prepares a valid call but never broadcasts.
                # The second derives the identical job from public data.
                rpc("eth_call", {"from":rpc("eth_accounts")[0], "to":hx(FEED), "data":payload},"latest")
                takeover = dict(first=before+1, primary=rpc("eth_accounts")[0], dataHash=hx(keccak(raw(payload))))
                rebuilt = batch(directory, number(source("height"))+1, limit, end, stops)
                payload = calldata(feed,"relay",[wire.frame(row) for row in rebuilt])
                check(hx(keccak(raw(payload)))==takeover["dataHash"],"different recovery payload")
            if rows[0]["height"] == handover + 1 and len(rows)>1:
                fails(calldata(feed,"relay",[wire.frame(row) for row in rows[1:]]),"WrongBranch()")
            try:
                bill = deliver("relay",payload,sender=sender)
            except ValueError as exc:
                raise ValueError(f"failed to deliver heights {before+1} through {rows[-1]['height']}") from exc
            last_payload = payload
            last = rows[-1]
            if before == handover:
                check(bill["account"]!=takeover["primary"] and bill["dataHash"]==takeover["dataHash"],
                      "relay switch failed")
                fails(payload, "WrongBranch()")
                takeover.update(alternate=bill["account"], accepted=bill["tx"], redeliveryRejected=True)
            check([event[1:] for event in bill["events"] if event[0] == "relayed"] ==
                  [(row["height"], row["slot"], row["root"]) for row in rows],
                  "different signed block sequence")
            check(source("head")==raw(last["root"]) and source("mix")==raw(last["randaoMix"]) and
                  number(source("height"))==last["height"] and number(source("slot"))==last["slot"],
                  "destination did not advance to the signed header")
            check(source("authorized",day)==raw(meta["root"]),"day not authorized")
            state = wire.matches(source("finality"),last)
            bill.update(first=before+1,height=last["height"],slot=last["slot"],epoch=state[3][0],
                        buildMs=round(build_ms,3))
            if state[3][0]:
                check(source("latest")[:32] == state[3][1],"unfinalized state exposed")
            for method, reading, target, answer, details in calls.get(last["height"],[]):
                check(source("latest")==target,"missed requested checkpoint")
                for old_method, (old_root, old_data) in list(last_requests.items()):
                    if old_root == details["root"]:
                        continue
                    reason = stale_error(old_method, details["rule"])
                    fails(old_data, reason, APP)
                    rejected.append(dict(method=old_method, old=old_root, current=details["root"],
                                         rule=details["rule"], reason=reason))
                    del last_requests[old_method]
                result = call(reader,APP,method,*reading)
                check(result==answer and call(reader,APP,method,*reading)==result,"inconsistent app read")
                last_requests[method] = (details["root"],calldata(reader,method,*reading))
                views.append(dict(**details,seenAt=last["height"],sender=sender,delivery=bill["tx"]))
        check(confirmed and takeover and last_payload, "missing finalized update or relay switch")
        fails(last_payload,"WrongBranch()")
        check(len(activated)==len({v[0] for v in activated}) and activated[0][2]==hx(initial[2]),
              "unexpected roster commitments")
        finalized_roots = {r[1] for r in confirmed}
        for day, roster_root, origin in activated[1:]:
            check(origin in finalized_roots and roster_root==lists[day]["root"],"unauthenticated handover")
        check(source("head")==raw(summary["head"]),"wrong selected tip")
        return dict(bootstrap=hx(expected), slotMs=slot_ms, heights=end, final=confirmed[-1], finalized=len(confirmed),
                    handover=handover, takeover=takeover, receipts=bills, views=views, authorizations=activated,
                    rejectedReadings=rejected,
                    skipped=number(source("skipped")), backups=number(source("backups")),
                    gas=sum(b["gas"] for b in bills), size=sum(b["size"] for b in bills),
                    relayGas=sum(b["gas"] for b in bills if b["action"]=="relay"),
                    floor=sum(b.get("dataFloor",0) for b in bills))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("pin",type=raw)
    parser.add_argument("--claims",type=Path)
    parser.add_argument("--handover",type=int,default=150)
    parser.add_argument("--limit",type=int,default=12)
    parser.add_argument("--slot-ms", type=int, choices=wire.SLOT_MS, default=wire.DEFAULT_SLOT_MS,
                        help="native protocol milliseconds per slot (default 300000)")
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/foundry-out")
    arguments = parser.parse_args()
    print(json.dumps(replay(arguments.directory,arguments.pin,claims=arguments.claims,
                            handover=arguments.handover, limit=arguments.limit, artifacts=arguments.artifacts,
                            slot_ms=arguments.slot_ms)))
