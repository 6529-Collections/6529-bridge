"""A finite scheduler for exact midnight targets on the closed Prague marker."""

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter, sleep

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.archive import bootstrap
from research.long_link.build import PIN
from research.long_link.meter import ZERO, fingerprint
from tools.r19 import recovery_cost as rc
from tools.r19.compact import hx, read
from tools.r19.compact_cost import RATE, SEE, Local, elapsed, tx_record
from tools.r19.sepolia import arg_type, raw

from .source import choose

BASE = 20746
EMPTY = (0, ZERO, ZERO)
MARKER = read(Path(__file__).parent.parent / "long_link/year.json")["deployments"][
    "marker"
]
ARTIFACTS = {
    "RecoveryLink": (
        "1ece45800c5b4ad76c47827093a24884c0d632e67d68deeb8e1923694e68789c",
        "40427494ef0f33d49ccbc88fcd9c8a01ac8586172c0cde63d246f5473f9a908c",
    ),
    "LinkProofs": (
        "8d0715414b477a178be56c9c5b5ff6417c5dee72f050237259461dee443b5742",
        "3b07e841b790a9ee68024058794e2bf03781800e2028b32029039663ecad2acd",
    ),
}


def artifact(path, name):
    item = read(path / (name + ".sol") / (name + ".json"))
    check(
        (fingerprint(item["abi"]), fingerprint(item["bytecode"]["object"]))
        == ARTIFACTS[name],
        "unrecognized local build",
    )
    return item


class Attached:
    """Read-only interface to the preselected verifier. No deployment or cursor."""

    call = Local.call
    latest = Local.latest

    def __init__(self, rpc, artifacts, anchor):
        self.rpc = rpc
        self.pin = raw(PIN)
        self.contract = artifact(artifacts, "RecoveryLink")
        (getter,) = [m for m in self.contract["abi"] if m.get("name") == "latest"]
        self.output = arg_type(getter["outputs"][0])
        check(rpc("eth_chainId") == "0x7a69", "expected local Anvil")
        contracts = MARKER["contracts"]
        for info in contracts.values():
            code = raw(rpc("eth_getCode", info["address"], "latest"))
            check(hx(keccak(code)) == info["runtimeHash"], "wrong runtime")
        check(
            contracts["meter"]["address"] == SEE
            and self.call("bootstrap") == self.pin
            and self.call("network") == anchor.start[-1][0]
            and hx(self.call("verifier")[-20:]) == contracts["evidence"]["address"]
            and hx(self.call("openings")[-20:]) == contracts["helper"]["address"],
            "wrong deployment",
        )
        check(
            all(self.call("schedule", i) == r for i, r in enumerate(anchor.start[4])),
            "wrong schedule",
        )


@dataclass(frozen=True)
class Plan:
    scope: bytes
    published: int
    prepared: int
    target: int

    @property
    def next(self):
        if self.published >= self.target:
            return None
        if self.prepared == self.target:
            return (36 * self.target, False)
        return (36 * self.prepared + 33, True)

    def summary(self):
        return {
            "scope": hx(self.scope),
            "published": self.published,
            "preparedThrough": self.prepared,
            "nextEpoch": self.next[0] if self.next else None,
            "pending": max(0, self.target - self.prepared) + int(self.next is not None),
        }


def state(v):
    scope, tip = rc.origin(v)
    day = int.from_bytes(v.call("publishedThrough"), "big") - BASE
    check(
        0 <= day <= 366 and tip[4] == tip[5] == day * 288 and tip[3] == 36 * day,
        "outside midnight schedule",
    )
    return scope, day, tip


def discover(v, target):
    """The pinned contract requires contiguous predecessors within each scope."""
    check(target in (7, 30, 365), "unsupported target")
    for _ in range(3):
        scope, published, _ = state(v)
        lo, hi = published, target + 1
        while hi > lo + 1:
            mid = (lo + hi) // 2
            if rc.progress(v, BASE + mid) == EMPTY:
                hi = mid
            else:
                lo = mid
        if v.call("scope") == scope:
            return Plan(scope, published, lo, target)
    raise ValueError("checkpoint kept changing")


def mine(v, data, seat):
    tx = {
        "data": data,
        "to": SEE,
        "from": v.rpc("eth_accounts")[seat],
        "gas": hex(RATE),
    }
    before = raw(v.rpc("eth_call", tx, "latest"))
    txid = v.rpc("eth_sendTransaction", tx)
    if txid is None:  # Rehearsal transport lost contact after preview.
        return None
    for _ in range(100):
        r = v.rpc("eth_getTransactionReceipt", txid)
        if r is not None:
            break
        sleep(0.05)
    check(
        r
        and r["transactionHash"] == txid
        and r["from"] == tx["from"]
        and r["to"] == SEE
        and v.rpc("eth_getBlockByNumber", r["blockNumber"], False)["hash"]
        == r["blockHash"],
        "unexpected local receipt",
    )
    return r, before, tx


def hidden(v, b, low, high):
    count = 0
    for d in range(BASE + low + 1, BASE + high + 1):
        check(v.call("authorized", d) == ZERO, "exposed preparation")
        installed = v.call("installed", d)
        if installed != ZERO:
            check(hx(installed) == b.lists[d]["root"], "wrong cached day")
            count += 1
    return count


def play(rpc, start, artifacts, sources, target, seat):
    begin = perf_counter()
    anchor = bootstrap(start)
    v = Attached(rpc, artifacts, anchor)
    plan = discover(v, target)
    report = {
        "target": target,
        "seat": seat,
        "initial": plan.summary(),
        "readMs": elapsed(begin),
        "attempts": [],
        "events": [],
        "deliveries": [],
    }
    if plan.next is None:
        return report | {"status": "current"}
    b = choose(anchor, sources, report["attempts"])
    if b is None:
        return report | {"status": "waiting"}
    _, published, tip = state(v)
    check(
        tip[1] == (raw(b.row(tip[5])["root"]) if published else b.start[2]),
        "other published root",
    )
    check(
        hx(v.call("authorized", BASE + published)) == b.lists[BASE + published]["root"],
        "published list",
    )
    plan = discover(v, target)
    report["resume"] = plan.summary()
    report["readyMs"] = elapsed(begin)
    for _ in range(2 * target + 8):
        if plan.next is None:
            break
        epoch, staging = plan.next
        t = perf_counter()
        data, old, row = rc.from_archive(b, v, epoch, staging)
        built = elapsed(t)
        check(len(raw(data)) <= 130000, "input too large")
        if v.call("scope") != plan.scope:
            plan = discover(v, target)
            report["events"].append({"beforePreview": plan.summary()})
            continue
        sent = perf_counter()
        try:
            result = mine(v, data, seat)
        except ValueError as exc:
            # Replan a preview race only when public progress really changed.
            current = discover(v, target)
            if str(exc) != "failed local eth_call" or current == plan:
                raise
            plan = current
            report["events"].append({"previewChanged": plan.summary()})
            continue
        if result is None:
            return report | {"status": "lost", "delayed": hx(keccak(raw(data)))}
        receipt, before, tx = result
        success = receipt["status"] == "0x1"
        action = ("prepare" if staging else "publish") if success else "stale"
        detail = tx_record(receipt, action, data) | {
            "epoch": epoch,
            "old": old,
            "scope": hx(plan.scope),
            "buildMs": built,
            "sendMs": elapsed(sent),
            "receiptSha256": fingerprint(receipt),
            "sinceStartMs": elapsed(begin),
        }
        report["deliveries"].append(detail)
        if not success:
            check(
                receipt["status"] == "0x0" and not receipt["logs"],
                "unexpected failed delivery",
            )
            v.rpc("eth_call", tx, "latest", expected_error=rc.SEQUENCE)
            previous = plan
            plan = discover(v, target)
            check(plan != previous, "unchanged failed proof")
            event = {"replan": plan.summary()}
            if (
                not staging
                and plan.published < plan.target
                and plan.scope != previous.scope
            ):
                # A diagnostic preview only. Verify that changing the label cannot
                # turn the old path into a valid new one on the shorter publication.
                check(
                    previous.prepared == target and plan.prepared == plan.published,
                    "unsupported race",
                )
                check(data.count(previous.scope.hex()) == 1, "ambiguous tag")
                retagged = data.replace(previous.scope.hex(), plan.scope.hex())
                v.rpc(
                    "eth_call",
                    dict(tx, data=retagged),
                    "latest",
                    expected_error=rc.SEQUENCE,
                )
                check(
                    all(
                        rc.progress(v, BASE + d) == EMPTY
                        for d in range(plan.published + 1, target + 1)
                    ),
                    "stale path",
                )
                event.update(
                    retagRefused=True,
                    cached=hidden(v, b, plan.published, target),
                    firstNewDay=plan.prepared + 1,
                )
            report["events"].append(event)
            continue
        detail["votes"] = rc.verify_logs(
            b, receipt, b.records[epoch], staging, plan.scope
        )
        tag, day, tip = state(v)
        if staging:
            d = row["day"] + 1
            check(
                before == b""
                and tag == plan.scope
                and day == plan.published
                and d == BASE + plan.prepared + 1
                and v.call("authorized", d) == ZERO
                and rc.progress(v, d)
                == (row["height"], raw(row["root"]), raw(b.lists[d]["root"])),
                "unexpected staged authority",
            )
            plan = Plan(tag, day, d - BASE, target)
        else:
            check(
                day == target
                and tag != plan.scope
                and decode([v.output], before)[0] == tip
                and hx(tip[1]) == row["root"]
                and hx(tip[2]) == row["stateCommitment"],
                "wrong endpoint",
            )
            plan = discover(v, target)
    check(plan.next is None, "recovery budget exhausted")
    for d in range(BASE, BASE + target + 1):
        check(
            hx(v.call("authorized", d)) == b.lists[d]["root"]
            and rc.progress(v, d) == EMPTY,
            "published history mismatch",
        )
    check(v.call("authorized", BASE + target + 1) == ZERO, "excess authority")
    return report | {
        "status": "published",
        "final": plan.summary(),
        "root": hx(v.latest()[1]),
    }
