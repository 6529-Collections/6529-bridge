"""Compare authenticated delivery histories to the Validator trial's signed payments."""
from collections import defaultdict
from .bond_messages import base_terms, job_id
from .bonded import ACCOUNT_BOUNTY, RESULT_BOUNTY, BOND, PENALTY
from .bond_run import RESULT_COST, start, settle, CLEANER, COURIER, USERS, UNIT
from .payout_check import check, raw


def compare(log, rows, heads):
    grouped = defaultdict(lambda: defaultdict(list))
    for line in log.splitlines():
        if line.startswith("BOND_"):
            key, label, *fields = line.split("|")
            if label.startswith(("bonded-", "window-")):
                grouped[label][key[5:]].append(fields)
    expected = {f"bonded-{case}-{method}": (case, method)
                for case in ("scheduled", "accelerated", "late", "miss", "timeout")
                for method in (("absence",) if case in ("miss", "timeout") else ("receipt", "storage"))}
    expected["window-accelerated"] = "accelerated", "receipt"
    check(grouped.keys() == expected.keys(), "coverage")
    for name, (case, method) in expected.items():
        history = grouped[name]
        early = name == "window-accelerated"
        row = dict(rows[case])
        if early:
            row["committedAt"] += 60
        a = start(case, row["prover"], row=row, early=early)
        output = a.dispatch(row["prover"], lambda _: raw(row["output"]))
        a.ledger.at(row["committedAt"])
        a.submit(row["prover"], output)
        result = settle(a, row, heads[case], "integrated", method)
        job = "0x" + job_id(row).hex()
        terms, quote, binding = result["terms"]
        check(history["BID"] == [[job, "0x" + base_terms(row, a.choice).hex(), terms, quote,
                                  a.leader.worker, *map(str, (a.leader.proving, a.leader.delivery,
                                  a.deadline, a.choice-60, a.choice, a.bind_at, a.deadline, BOND))]], "bid " + name)
        paid = result["paid"]
        locked = 380*UNIT if a.scheduled else 1000*UNIT
        check(history["BOUND"] == [[job, binding, row["output"], str(result["commit"]),
                                    str(a.deadline), str(locked)]], "binding " + name)
        one, two = history["INPUT"]
        costs = [4844736 * 10**11, RESULT_COST[method] * 10**11]
        for part, payer, fee, trie, entry in (("account", CLEANER, costs[0], 1, one),
                                              ("result", COURIER, costs[1], 3 if method == "receipt" else 2, two)):
            check(entry[:3] == [part, payer, str(fee)] and len(raw(entry[3])) == 32 and
                  entry[4:] == [str(trie), "32", heads[case]["blockHash"]], "native fees " + name)
        check(one[3] != two[3], "distinct admissions")
        awards = [200*UNIT, 180*UNIT, locked-paid, BOND, 0, 0] if paid else [
            0, 0, locked, 0, ACCOUNT_BOUNTY, RESULT_BOUNTY]
        (closing,) = history["SETTLED"]
        balances = result["refunds"] or list(USERS.values())
        check(closing[:-2] == [job, *map(str, awards + [result["penalty"]]), CLEANER, COURIER,
                               *map(str, costs + [result["reserve"]] + balances)], "balances " + name)
        (restart,) = history["RESTART"]
        check(restart[0] == "9" and restart[2] == restart[3] and restart[-1] == closing[-1]
              and all(len(raw(x)) == 32 for x in closing[-2:] + restart[-2:]), "restart " + name)
    check_controls(log, rows)
    return len(expected)


def check_controls(log, rows):
    controls = {}
    for line in log.splitlines():
        if line.startswith(("BOND_CLEANUP|", "BOND_REPEATED|", "BOND_NO_OUTPUT|")):
            tag, name, *fields = line.split("|")
            check((tag, name) not in controls, "duplicate control")
            controls[tag, name] = fields
    check(len(controls) == 8, "control count")
    bounty = ACCOUNT_BOUNTY + RESULT_BOUNTY
    for which, wallet, initial, locked, refund in (
            ("requester", CLEANER, 22, 1000, 300),
            ("volunteer", "0xb78acb2c80d83af2aa05e76053e00a88308d98b6", 22, 380, 0),
            ("worker", rows["miss"]["prover"], 23, 380, 0)):
        record = controls["BOND_CLEANUP", which]
        fee = 8470848*10**11
        end = (initial+refund)*UNIT + bounty-fee
        check(record[:-1] == [wallet, *map(str, (initial*UNIT, locked*UNIT, fee, bounty, end, BOND-bounty))]
              and len(raw(record[-1])) == 32, "same-payer cleanup " + which)
    for method in ("receipt", "storage"):
        record = controls["BOND_REPEATED", "repeat-" + method]
        check(record[:-1] == [CLEANER, COURIER, str(4844736*10**11), str(RESULT_COST[method]*10**11),
                              str(BOND-bounty)] and len(raw(record[-1])) == 32, "first submitters")
    for case, early in (("scheduled", False), ("accelerated", False), ("accelerated", True)):
        row = rows[case]
        record = controls["BOND_NO_OUTPUT", f"no-output-{case}-{str(early).lower()}"]
        a = start(case, row["prover"], row=row, early=early)
        when = a.bind_at + (0 if early else 30)
        a.ledger.at(when)
        a.expire()
        check(record[:-2] == ["0x" + job_id(row).hex(), str(a.bind_at), str(when*1000),
                             str((380 if a.scheduled else 1000)*UNIT), str(a.ledger.balances[PENALTY])]
              and all(len(raw(x)) == 32 for x in record[-2:]), "unbound refund")
