"""Compare all eight end-to-end Validator outcomes with the independent bridge run."""
from collections import defaultdict
from .emissions import UNIT, split, windows
from .payout_check import check, raw


COURIER = "0xca51db667102c8bd13b60702c0767d04f39b89f8"
USERS = ("0x5e1296dddcc42c90244835037ed7a2bc6ab95f1b", "0x60897b1c451d5cfcfb1cfa81bb98059c3592c525",
         "0xe97679c8e2796f6e657aec5a35b5c75a4a4bc4d4")
METHODS = {"storage": (2, 3904640), "absence": (2, 3626112), "receipt": (3, 4529536)}


def read_log(log):
    records = defaultdict(lambda: defaultdict(list))
    for line in log.splitlines():
        if line.startswith("JOIN_"):
            tag, name, *values = line.split("|")
            records[tag[5:]][name].append(values)
    return records


def head_and_supply(data, verified):
    day = split(0, 1100 * UNIT, 10, 0, 60_000 * UNIT)
    reserve = day["bridge"]
    allowances = windows(reserve)
    issued = [20746, 1100 * UNIT, day["total"], reserve, day["proposer"], day["voter"],
              1100 * UNIT + day["total"], reserve, allowances[1], allowances[-1]]
    for tag in ("HEAD", "ISSUE"):
        check(data[tag].keys() == verified.keys(), "native case coverage")
    for name, head in verified.items():
        for fields in data["HEAD"][name]:
            number, block, timestamp, state, receipts, beacon, low, enough, weight, ms = fields
            check((int(number), block, int(timestamp), state, receipts, beacon) ==
                  tuple(head[key] for key in ("blockHeight", "blockHash", "blockTime",
                                              "stateRoot", "receiptsRoot", "finalizedRoot")), "different head")
            check((int(low), int(enough), int(weight)) == (50, 75, 100), "head votes")
            check(int(ms) >= (int(timestamp) + 720) * 1000, "premature header")
        for fields in data["ISSUE"][name]:
            check(list(map(int, fields)) == issued, "issuance")
    return reserve


def check_path(data, key, row, expected, reserve):
    name, method = key.split("-")
    scheduled = name in ("scheduled", "miss")
    prover, relay = expected["prover"], expected["relay"]
    job, worker = expected["job"], expected["winner"]
    end = expected["reserve"]

    def one(tag):
        found = data[tag][key]
        check(len(found) == 1, f"missing or duplicate {tag}")
        return found[0]

    def strings(*values):
        return list(map(str, values))

    bid = one("BID")
    check(len(raw(bid[0])) == len(raw(bid[1])) == 32 and bid[0] != bid[1], "distinct bids")
    check(bid[2:] == strings(worker, row["output"], 200*UNIT, 180*UNIT, row["committedAt"] - 60,
                             row["committedAt"], row["deadline"], job), "offer")
    hold = 380*UNIT if scheduled else 0
    check(one("SELECT") == strings(job, worker, 200*UNIT, 180*UNIT, hold or expected["budget"],
                                   hold, reserve - hold), "selection")
    second, rate = METHODS[method]
    charge = (4844736 + rate) * 10**11
    proofs = data["INPUT"][key]
    check([v[:-1] for v in proofs] == [strings(COURIER, 32, i, amount * 10**11)
                                       for i, amount in ((1, 4844736), (second, rate))], "evidence fees")
    check(len({raw(v[-1]) for v in proofs}) == 2 and all(len(raw(v[-1])) == 32 for v in proofs), "tx ids")
    refunded = hold if name == "miss" else expected["returned"]
    paid = one("PAID")
    check(paid[:-2] == strings(job, worker, prover, COURIER if relay else "0x" + "00"*20, relay,
                               refunded, end, 0, charge), "settlement")
    restart = one("REPLAY")
    check(len(restart) == 3 and restart[0] == "7" and restart[-1] == paid[-1] and
          all(len(raw(x)) == 32 for x in paid[-2:] + restart[1:]), "recovery")
    users = [(v * UNIT) for v in ((186, 124, 310) if name == "accelerated" else (300, 200, 500))]
    before = {} if scheduled else dict(zip(USERS, users))
    if relay:
        before.update({worker: prover, COURIER: 100 * UNIT + relay - charge})
    fees = 0
    for address, balance, fee, after in data["SPEND"].get(key, []):
        check(before.pop(address, None) == int(balance) and int(fee) > 0 and
              int(after) == int(balance) - UNIT - int(fee), "signed spend")
        fees += int(fee)
    check(not before and one("AUDIT") == strings(charge, fees, fees + charge, end, *users), "fee accounting")
    return relay - charge


def compare_carry(log):
    """Hold one scheduled bid across seven settlements with full validator awards."""
    carry = read_log(log)["CARRY"]
    issued = 1100 * UNIT
    first = split(0, issued, 10, 0, 60_000 * UNIT)
    issued += first["total"]
    held = first["bridge"]
    locked = 380 * UNIT
    check(set(carry) == {str(d) for d in range(20747, 20754)}, "carry days")
    for offset in range(1, 8):
        day = split(offset, issued, 10, held, 60_000 * UNIT)
        issued += day["total"]
        [result] = carry[str(20746 + offset)]
        check(list(map(int, result)) == [held, day["total"], day["bridge"],
                                        held + day["bridge"] - locked, locked, issued], "pending funds")
        held += day["bridge"]
    check(held == 60_000 * UNIT and day["bridge"] == 0, "reserve cap")
    return dict(free=held - locked, locked=locked, lastContribution=day["bridge"])


def compare_cleanup(log, primary):
    """Two independent reruns with the relayer offline and a different fee payer."""
    data = read_log(log)
    check(data["CLEANUP"].keys() == {"requester", "volunteer"}, "absence cases")
    costs = {}
    for role, name in (("requester", "timeout"), ("volunteer", "miss")):
        base = name + "-absence"
        key = "cleanup-" + role
        for tag in ("BID", "SELECT"):
            check(data[tag][key] == primary[tag][base], "changed job terms")
        [result] = data["CLEANUP"][role]
        sender, fee, returned, balance, reserve, opens, state, end = result
        expected = USERS[0] if role == "requester" else "0xcd5529042cb5ef3cff44c7b9a7e9d48f1b87daed"
        check(sender == expected and opens == "4" and len(raw(state)) == 32, "cleanup payer")
        [paid] = primary["PAID"][base]
        check((fee, returned, reserve, end) == (paid[8], paid[5], paid[6], paid[-1]), "cleanup outcome")
        proofs = data["INPUT"][key]
        check([v[:4] for v in proofs] == [[sender] + v[1:4] for v in primary["INPUT"][base]],
              "cleanup evidence")
        check(len({raw(v[4]) for v in proofs}) == 2 and all(len(raw(v[4])) == 32 for v in proofs),
              "cleanup transactions")
        credit = 300 * UNIT if role == "requester" else 0
        check(int(balance) == 100 * UNIT + credit - int(fee), "cleanup balance")
        costs[role] = int(fee)
    return costs


def compare(log, rows, verified, results):
    data = read_log(log)
    reserve = head_and_supply(data, verified)
    paths = {name + "-" + method for name in rows
             for method in (("receipt", "storage") if rows[name]["event"] else ("absence",))}
    check(len(paths) == 8, "path count")
    for tag in ("INPUT", "BID", "SELECT", "PAID", "REPLAY", "AUDIT"):
        check(data[tag].keys() == paths, "native path coverage")
    check(data["SPEND"].keys() == paths - {"miss-absence"}, "wallet coverage")
    return {key: check_path(data, key, rows[name], results[name], reserve)
            for key in sorted(paths) for name in [key.split("-")[0]]}
