"""Join the reserve, competitive selection and verified delivery on isolated histories."""
import argparse
from dataclasses import dataclass
from itertools import permutations
import json
from pathlib import Path

from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE
from research.indexed.state_machine import Step
from .emissions import UNIT, windows
from .finalized import CASES, check_rows, heads
from .native_market import DAY, Ledger, Target
from .payout_check import check, job_id, raw, read_fact


@dataclass(frozen=True)
class Offer:
    worker: str
    proving: int
    delivery: int
    expiry: int

    @property
    def total(self):
        return self.proving + self.delivery


def choose(offers, budget, at):
    """Independent price comparison for one authenticated bid per address in this trial."""
    check(all(len(raw(o.worker)) == 20 and raw(o.worker) != bytes(20) for o in offers), "worker address")
    check(len({raw(o.worker) for o in offers}) == len(offers), "duplicate worker")
    eligible = [o for o in offers if o.expiry > at and min(o.proving, o.delivery) > 0 and o.total <= budget]
    check(eligible, "no eligible bid")
    return min(eligible, key=lambda o: (o.total, raw(o.worker)))


def run_case(name, row, head, *, wallets):
    scheduled = name in ("scheduled", "miss")
    won = name in ("scheduled", "accelerated")
    worker = "0xb15ea696bf94b11fa6f013b66d39ad0c9798777e" if wallets else "0x" + "11"*20
    test = json.loads((HERE / "cached.json").read_bytes())["tests"]["two"]
    step = Step.load(test["steps"][1], test["latest"])
    check(row["height"] == step.height and raw(row["network"]) == step.state[:32] and
          raw(row["output"]) == keccak(step.last[4:]), "native target")
    target = Target(raw(row["route"]), raw(row["parent"]), raw(row["statement"]), step.height,
                    step.native_ms // 1000)
    now = target.source + (9600 if scheduled else 7200)
    cutoff = target.source + (14400 if scheduled else 9599)
    at = now + 120
    check(row["committedAt"] == at and row["deadline"] == cutoff and
          row["funding"] == ("reserve" if scheduled else "deposits"), "job terms")
    deposits = {} if scheduled else {"0x" + pair*20: count * UNIT
                                     for pair, count in zip(("22", "33", "44"), (300, 200, 500))}
    check(row["deposits"] == [dict(owner=k, amount=str(v)) for k, v in deposits.items()], "deposits")
    ledger = Ledger(target.route, deposits, start=now // DAY * DAY - DAY)
    day = ledger.at(now).settle_day(0)
    check(day["bridge"] == ledger.reserve == int(row["reserveBefore"]) and
          ledger.issued == day["total"], "issuance")
    for i, (owner, deposit) in enumerate(deposits.items()):
        body = ((target.height - i).to_bytes(8, "big") + (cutoff*1000).to_bytes(8, "big")
                + deposit.to_bytes(16, "big"))
        ledger.submit(owner, 0, body)
    budget = ledger.open(target, cutoff, at, scheduled=scheduled)
    check(budget == (windows(day["bridge"])[1] if scheduled else sum(deposits.values())), "budget")
    bids = [Offer("0x" + "71"*20, 240*UNIT, 190*UNIT, cutoff),
            Offer(worker, 200*UNIT, 180*UNIT, cutoff),
            Offer("0x" + "72"*20, 1400*UNIT, 200*UNIT, cutoff),
            Offer("0x" + "73"*20, 160*UNIT, 160*UNIT, at)]
    winner = choose(bids, budget, at)
    check(all(choose(p, budget, at) == winner for p in permutations(bids)), "bid order")
    check(winner.worker == worker == row["prover"] and
          (winner.proving, winner.delivery) == (int(row["proverAmount"]), int(row["courierAmount"])),
          "worker terms")
    ledger.at(at - 60)
    for bid in sorted(bids, key=lambda o: raw(o.worker)):
        if bid.expiry > at and bid.total <= budget:
            ledger.bid(bid.worker, bid.proving, bid.delivery)
    check(ledger.best == (worker, winner.proving, winner.delivery), "ledger selection")
    ledger.at(at).commit(worker, raw(row["output"]))
    ledger.at(cutoff).park()
    check(target.statement in ledger.pending, "liability")
    check(head["blockHeight"] == row["blockHeight"] == 32 and
          all(head[k] == row[k] for k in ("blockHash", "stateRoot", "receiptsRoot", "blockTime")), "head")
    fact = read_fact(row, raw(head["blockHash"]), "integrated")
    check((row["event"] is None) == (name in ("miss", "timeout")), "event presence")
    check(fact.observed == (now + 600 if won else cutoff), "delivery clock")
    if wallets and fact.output:
        check(fact.courier.hex() == "ca51db667102c8bd13b60702c0767d04f39b89f8", "courier")
    # Allow for the native head age even when a job misses the deadline.
    paid = ledger.at(max(cutoff, fact.observed + 720)).reconcile(fact)
    check(paid == int(row["expectedPaid"]) == (winner.total if won else 0), "payment")
    check(ledger.balances.get(worker, 0) == (winner.proving if won else 0)
          and ledger.balances.get("evm:" + fact.courier.hex(), 0) == (winner.delivery if won else 0), "split")
    check(ledger.reserve == day["bridge"] - (paid if scheduled else 0)
          and not ledger.pending and not ledger.locked and not ledger.requests, "custody")
    refunds = [ledger.balances[k] for k in deposits]
    check(refunds == ([] if scheduled else [n * UNIT for n in
                                            ((186, 124, 310) if won else (300, 200, 500))]), "refunds")
    ledger.audit()
    try:
        ledger.reconcile(fact)
    except ValueError as error:
        check(str(error) == "unknown statement", "duplicate")
    else:
        raise AssertionError("duplicate payment")
    return dict(job="0x" + job_id(row).hex(), blockHash=head["blockHash"], winner=worker,
                budget=budget, prover=winner.proving if won else 0, relay=winner.delivery if won else 0,
                reserve=ledger.reserve, returned=sum(refunds), locked=ledger.locked)


def run(path, missed=None, rust_log=None, cleanup_log=None):
    check(not cleanup_log or rust_log, "cleanup requires a primary comparison")
    rows = json.loads(path.read_bytes())["cases"]
    if missed:
        verified = heads(path, missed)["cases"]
        rows["miss"] = json.loads(missed.read_bytes())["cases"]["scheduled"]
    else:
        verified = check_rows(rows, 32)
    check(rows.keys() == verified.keys() == CASES | {"miss"}, "case inventory")
    results = {name: run_case(name, rows[name], verified[name], wallets=bool(missed)) for name in sorted(rows)}
    if rust_log:
        from .joined_log import compare, compare_carry, compare_cleanup, read_log
        check(missed is not None, "use signed fixtures with the native log")
        log = rust_log.read_text(encoding="utf8")
        net = compare(log, rows, verified, results)
        report = dict(outcomes=results, courierAfterEvidenceFees=net)
        if cleanup_log:
            extra = cleanup_log.read_text(encoding="utf8")
            report["cleanupFees"] = compare_cleanup(extra, read_log(log))
            report["afterSevenDays"] = compare_carry(extra)
        return report
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--miss", type=Path)
    parser.add_argument("--rust-log", type=Path)
    parser.add_argument("--cleanup-log", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.path, args.miss, args.rust_log, args.cleanup_log), sort_keys=True, indent=2))
