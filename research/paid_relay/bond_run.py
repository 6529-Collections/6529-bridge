"""Replay five h32 histories. Load the prepared checkpoint proof after award."""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
from dataclasses import replace
import sys

from eth_hash.auto import keccak

from research.indexed.compile_lab import build, check
from research.indexed.replay import install, local, selector
from research.indexed.state_machine import START, SLOT, Step, raw, word
from .bonded import Auction, Admission, BOND, BondedLedger, PENALTY
from .bond_messages import messages, auction_terms, quote_digest
from .combined import compile_gate, PINS
from .cycle import verify_receipt, verify_storage
from .emissions import UNIT
from .finalized import check_rows, heads
from .joined_log import USERS as REQUESTERS, COURIER
from .native_market import DAY, Target, Fact
from .native_pair import recorder
from .payout_check import GATE, PARENT, STATEMENT, ROUTES, RUNTIMES, read_fact
from .settled import Offer
from .trial import Trial


HIGH = "0x" + "71"*20
CLEANER = REQUESTERS[0]
USERS = dict(zip(REQUESTERS, (300*UNIT, 200*UNIT, 500*UNIT)))
RESULT_COST = {"absence": 3814912, "storage": 4093440, "receipt": 4718336}
SOURCE = START + 304 * SLOT
TARGET = Target(raw(ROUTES["integrated"]), raw(PARENT), raw(STATEMENT), 304, SOURCE)


def start(name, worker, *, target=TARGET, windowed=False, early=False, row=None):
    regular = name in ("scheduled", "miss")
    opened = SOURCE + (9600 if regular else 2160 if early else 7200)
    deadline = SOURCE + (14400 if regular else 9599)
    deposits = {} if regular else USERS
    ledger = BondedLedger(target.route, {worker: 26*UNIT, HIGH: 22*UNIT, **deposits,
                        CLEANER: 22*UNIT + deposits.get(CLEANER, 0), COURIER: 30*UNIT},
                    start=opened // DAY * DAY - DAY)
    ledger.at(opened).settle_day(0)
    for owner, value in deposits.items():
        ledger.request(owner, 0, target.height, deadline + 1, value)
    boundary = opened + 5460 if early else deadline - 300 if windowed else None
    digest = None
    if row:
        terms = auction_terms(row, opened + 60, boundary or opened + 120, windowed=bool(boundary))
        digest = lambda offer: quote_digest(terms, offer)
    auction = Auction(ledger, target, deadline, opened + 60, regular,
                      bind_before=boundary, quote_digest=digest)
    check(auction.bid(Offer(HIGH, 240*UNIT, 190*UNIT, deadline)), "first bid")
    check(auction.bid(Offer(worker, 200*UNIT, 180*UNIT, deadline)), "second bid")
    check(ledger.balances[HIGH] == 22*UNIT and ledger.balances[worker] == 26*UNIT-BOND, "released runner-up")
    ledger.at(auction.choice)
    check(auction.select() == worker and ledger.ready is None, "award before proof")
    return auction


def fresh(compact):
    spec, code = build("cached")
    if compact:
        from .wire19 import compile_wire, PINS as WIRE_PINS, stage
        code = compile_wire(spec, code, modules=True)
        setup_pin, boot_pin, paid_pin, runtime_pin = WIRE_PINS["modules"]
        prep_pin = 1_472_768
    else:
        code["Burst"] = compile_gate("cached", spec)
        setup_pin, boot_pin, prep_pin, paid_pin, runtime_pin = PINS["cached"]
    test = spec["tests"]["two"]
    first = Step.load(test["steps"][0], test["latest"])
    records, jobs = {}, {}
    capture = recorder(records)
    with local(timestamp=SOURCE + 7100) as rpc:
        trial = Trial(rpc)
        addresses, setup = install("cached", spec, code, trial.send)
        gate = addresses["Burst"]
        runtime = keccak(raw(rpc("eth_getCode", gate, "latest")))
        check(gate == GATE and runtime == raw(runtime_pin), "deployment")
        route = keccak(keccak(b"6529.Checkpoint.Rehearsal.v1") + first.state[:32] + word(31337)
                       + raw(gate)*2 + runtime + trial.read(gate, "domain()"))
        check(route == raw(ROUTES["compact" if compact else "integrated"]), "pinned gate route")
        target = replace(TARGET, route=route)
        boot = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        check((setup, boot) == (setup_pin, boot_pin) and trial.read(gate, "accepted()") == TARGET.parent,
              "initial checkpoint")
        for name in ("scheduled", "accelerated", "late", "timeout", "miss"):
            snap = rpc("evm_snapshot")
            worker = "0x" + "11"*20
            auction = start(name, worker, target=target, windowed=compact)
            jobs[name] = auction
            step = auction.dispatch(worker, lambda _: Step.load(test["steps"][1], test["latest"]))
            check(keccak(trial.read(gate, "domain()") + TARGET.parent + step.claim) == TARGET.statement,
                  "wrong proof job")
            output = keccak(step.last[4:])
            at = auction.choice + 60
            auction.ledger.at(at)
            auction.submit(worker, output)
            rpc("evm_setNextBlockTimestamp", at + 1)
            prep = trial.send(stage(step.first) if compact else step.first, 1, gate)[1]
            check(prep == prep_pin and int(rpc("eth_blockNumber"), 16) == 19, "preparation")
            for _ in range(12):
                rpc("evm_mine")
            end = auction.deadline
            deliver = at + 480 if name in ("scheduled", "accelerated") else end
            rpc("evm_setNextBlockTimestamp", deliver)
            if name in ("miss", "timeout"):
                rpc("evm_mine")
                fact = Fact(target.route, target.statement,
                            verify_storage(rpc, gate, runtime, TARGET.statement, b""))
                receipt = None
            else:
                packet = selector("confirmPaid(bytes,bytes)") + step.last[4:]
                total = prep + trial.send(packet, 2, gate)[1]
                check(total == paid_pin and trial.read(gate, "latest()") == step.state, "delivery")
                receipt = trial.receipt
                fact = verify_receipt(rpc, receipt, gate, target, output, trial.users[2], combined_step=step)
            capture(name, rpc, gate, runtime, gate, step, target, output, at, end, receipt, fact)
            check(rpc("evm_revert", snap), "restore")
    return records, jobs


def settle(auction, row, head, kind, method=None):
    ledger = auction.ledger
    winner = auction.leader.worker
    block = raw(head["blockHash"])
    fact = read_fact(row, block, kind)
    check(raw(row["output"]) == ledger.ready[0] and row["committedAt"] == ledger.ready[1]
          and row["deadline"] == auction.deadline and row["height"] == TARGET.height, "terms")
    ledger.at(fact.observed + 720)
    method = method or ("storage" if fact.output else "absence")
    fee = (4844736 + RESULT_COST[method]) * 10**11
    auction.observe(Admission(block, "account", CLEANER, 4844736 * 10**11))
    auction.observe(Admission(block, "receipt" if method == "receipt" else "storage", COURIER, fee - 4844736 * 10**11), fact)
    paid = auction.settle()
    check(paid == int(row["expectedPaid"]) and not ledger.balances[auction.escrow], "unreleased bond")
    check(ledger.balances[winner] == (226*UNIT if paid else 26*UNIT-BOND), "winner")
    check(ledger.reserve == int(row["reserveBefore"]) - (paid if auction.scheduled else 0), "reserve")
    first = (0 if paid else 65*UNIT//100) - 4844736 * 10**11
    second = (0 if paid else 60*UNIT//100) - RESULT_COST[method] * 10**11
    check(ledger.balances[COURIER] == 30*UNIT + second, "second payer")
    check(ledger.balances.get("evm:" + fact.courier.hex(), 0) == (180*UNIT if paid else 0), "relayer")
    if auction.scheduled:
        check(ledger.balances[CLEANER] == 22*UNIT + first, "first payer")
    refunds = [] if auction.scheduled else [ledger.balances[owner] -
                (22*UNIT + first if owner == CLEANER else 0) for owner in USERS]
    check(refunds == ([] if auction.scheduled else [n * UNIT for n in
                                                    ((186, 124, 310) if paid else (300, 200, 500))]), "refunds")
    net = first + second
    check(net == -fee if paid else min(first, second) > 0, "evidence charge")
    check(ledger.balances[HIGH] == 22*UNIT, "runner-up")
    return dict(terms=messages(row, auction.leader, auction.choice, auction.bind_at,
                               raw(row["output"]), windowed=auction.window),
                choice=auction.choice, commit=row["committedAt"], paid=paid, fees=fee, cleanupNet=net,
                penalty=ledger.balances.get(PENALTY, 0), refunds=refunds, reserve=ledger.reserve)


def run(signed=None, miss=None, compact=False, native=None):
    check(not native or signed, "native comparison needs signed inputs")
    check(not (signed and compact), "signed fixtures have their own route")
    kind = "compact" if compact else "integrated"
    check(bool(signed) == bool(miss), "paired paths")
    if signed:
        verified = heads(signed, miss)["cases"]
        records = json.loads(signed.read_bytes())["cases"]
        records["miss"] = json.loads(miss.read_bytes())["cases"]["scheduled"]
        jobs = {}
        for name, row in records.items():
            worker = row["prover"]
            job = jobs[name] = start(name, worker, row=row)
            output = job.dispatch(worker, lambda _: raw(row["output"]))
            job.ledger.at(row["committedAt"])
            job.submit(worker, output)
    else:
        records, jobs = fresh(compact)
        verified = check_rows(records, 32, kind=kind)
    results = {name: settle(jobs[name], row, verified[name], kind) for name, row in records.items()}
    if native:
        from .bond_readback import compare
        results["nativeMatches"] = compare(native.read_text(encoding="utf8"), records, verified)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signed", type=Path)
    parser.add_argument("--miss", type=Path)
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--native", type=Path)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        report = run(args.signed, args.miss, args.compact, args.native)
    print(json.dumps(report, sort_keys=True, indent=2))
