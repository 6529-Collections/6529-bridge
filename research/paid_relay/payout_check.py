"""Read back the two local delivery formats against the same native payout terms."""
import argparse
from pathlib import Path
import json

from eth_abi import encode
from eth_hash.auto import keccak
import rlp
from trie import HexaryTrie

from research.indexed.compile_lab import HERE
from research.indexed.state_machine import Step
from .cycle import TOPIC, check, raw, word
from .emissions import UNIT
from .native_market import DAY, Fact, Ledger, Target

RUNTIMES = {
    "dictionary": "3df46ebd8241dd47bb5c363251de31f3bfa2d14b925af4394b3447d671d85798",
    "ordered12": "cfcd126662c8e9723c9fe631aab1bbf102240e340328c50dde779e7bb305b8a1",
    "ordered14": "2f6e124327cb5dd11e595e08c5dc2f07f39fc99e073b84b47ea55e9d70c7c5bc",
    "ordered16": "ed8b8d5cedbea1f97f838b8dee417d72f460f053cf407741a6986fb4a847680e",
    "compact": "09ab9d07e80f5af443bfd80c13e9c7fca1da5e094ae9ec9936c7ee823b4e7d7c",
    "separate": "da7fda1aaf49f1afd34d0ae4d9fb58b28eccc91b7d387f2fc003f5a497672bb3",
    "integrated": "14cfea48ba5372f2d4e7b2501954afcdfcc02725f8c88bc11726346a7acfcdf7",
}


ROUTES = {
    "dictionary": "eeeea4dc61c419a6a51630c80b743a1501b4ac03b4002f3ed1e3172cb7c2a87e",
    "ordered12": "05dfafaf7205f863996db712eb175112e1d8474654e802e8c72073b53183a291",
    "ordered14": "ffe2c1bec7383d9ed7cba697958c8e93a19d50135997516a4271bee67b4f46b8",
    "ordered16": "6f665093546b5d24ffaf635b2bddaa1100cd5161ae293a2bae873d51117ce42d",
    "compact": "e95ce786fae63e98745c3bb55d75b2ef00cc7bfee70151bd8c92071269ca69ec",
    "separate": "0194bd458c82fdd72b94588453f5be6aa798ad9654bb791617c11f8ce759a875",
    "integrated": "0a1278351e20aabcfb7d75f8da959e42b86c08428a96cec36a3fe9b7205a2d62",
}


GATE = "0x0165878a594ca255338adfa4d48449f69242eb8f"
# Local Prague experiments. The path module hash is part of the domain,
# so a different authenticated page layout needs its own parent and statement.
ORDERED = {
    "ordered12": (
        "0x05224f23364b03eeae6f1ad0b3f725a2604de687facdcd5e90c51bf3e42f95bf",
        "0xe5679c36c323ef17621a475fa3691ad95f7a2a3a8228e8d4d3b28d257892956a",
    ),
    "ordered14": (
        "0xde71588cf3d2671431707c15456c76112d67870439617a5b618e7caaadd21332",
        "0xb75f2347734504eced4ec468b73911ed936e4c6f8932ee0e75218998a5fc3476",
    ),
    "ordered16": (
        "0xd0886a3eea2c7cc815016572dc01a8ec2ed154ebd23653809bb3e17c198632f6",
        "0x0785fd0aa7221e271bb46dbda7bce4558f582f80dbf824d9e5d5a7a0881e0d34",
    ),
}
ENDPOINTS = {**dict.fromkeys(ORDERED, GATE), "dictionary": GATE,
             "compact": GATE, "integrated": GATE, "separate": "0x610178da211fef7d417bc0e6fed39f05609ad788"}
PARENT = "0xebfe42bb006c28b229b1a28b57f1b13a6ae616bcb6b99c70e72039b45f12e72c"
STATEMENT = "0xcad6d48f29267702e492e409505ab47cd1e16aa3604f0837386ad5e8e4f19a28"


def read_fact(row, block_hash, kind):
    """Header hashes must come from an independent source in any real consumer."""
    parent, target = ORDERED.get(kind, (PARENT, STATEMENT))
    check(row["chainId"] == 31337 and row["gate"] == GATE and row["endpoint"] == ENDPOINTS[kind]
          and row["parent"] == parent and row["statement"] == target, "wrong trial")
    header = raw(row["header"])
    check(keccak(header) == block_hash == raw(row["blockHash"]), "wrong block")
    fields = rlp.decode(header)
    check(len(fields) == 21 and fields[3] == raw(row["stateRoot"]) and fields[5] == raw(row["receiptsRoot"])
          and int.from_bytes(fields[8], "big") == row["blockHeight"]
          and int.from_bytes(fields[11], "big") == row["blockTime"], "header fields")

    def get(root, path, nodes):
        return HexaryTrie.get_from_proof(root, path, [rlp.decode(raw(x)) for x in nodes])

    address = raw(row["endpoint"])
    account = get(fields[3], keccak(address), row["accountProof"])
    _, _, storage, runtime = rlp.decode(account)
    check(runtime == raw(RUNTIMES[kind]) == raw(row["runtimeHash"]), "destination runtime")
    route, statement = raw(row["route"]), raw(row["statement"])
    check(route == raw(ROUTES[kind]) and len(address) == 20, "wrong route")
    slot = keccak(statement + word(0))
    check(slot == raw(row["slot"]), "delivery slot")
    value = get(storage, keccak(slot), row["storageProof"])
    if not value:
        check(row["event"] is None and row["courier"] is None and row["deliveredAt"] == 0
              and raw(row["value"]) == word(0), "absence")
        return Fact(route, statement, row["blockTime"])
    event = row["event"]
    receipt = get(fields[5], rlp.encode(event["transactionIndex"]), event["receiptProof"])
    check(receipt == raw(event["receipt"]) and receipt[0] == 2, "typed receipt")
    status, _, _, logs = rlp.decode(receipt[1:])
    log = logs[event["logIndex"]]
    check(status == b"\x01" and log == [raw(event["address"]), list(map(raw, event["topics"])),
                                        raw(event["data"])], "log position")
    output, courier, time = raw(row["output"]), raw(row["courier"]), row["deliveredAt"]
    check(time == row["blockTime"] and log == [
        address, [TOPIC, statement, output, encode(["address"], [courier])], word(time)], "delivery event")
    expected = keccak(encode(["bytes32", "address", "uint64"], [output, courier, time]))
    check(rlp.decode(value).rjust(32, b"\0") == raw(row["value"]) == expected, "delivery commitment")
    return Fact(route, statement, time, output, courier, time)


def settle(row, fact, *, worker="0x" + "11" * 20):
    """The trial pins the offer, allocation and addresses independently of the event."""
    regular = row["funding"] == "reserve"
    accounts = {} if regular else {"0x" + pair * 20: n * UNIT
                                    for pair, n in zip(("22", "33", "44"), (300, 200, 500))}
    check(row["deposits"] == [dict(owner=k, amount=str(v)) for k, v in accounts.items()], "payer list")
    now = row["committedAt"] - 120
    check(row["prover"] == worker and row["proverAmount"] == str(200 * UNIT)
          and row["courierAmount"] == str(180 * UNIT), "terms")
    test = json.loads((HERE / "cached.json").read_bytes())["tests"]["two"]
    step = Step.load(test["steps"][1], test["latest"])
    check(raw(row["network"]) == step.state[:32] and row["height"] == step.height and
          raw(row["output"]) == keccak(step.last[4:]), "different job")
    target = Target(raw(row["route"]), raw(row["parent"]), raw(row["statement"]), step.height,
                    step.native_ms // 1000)
    ledger = Ledger(target.route, accounts, start=now // DAY * DAY - DAY)
    ledger.at(now).settle_day(0)
    check(ledger.reserve == int(row["reserveBefore"]), "reserve")
    for key, deposit in accounts.items():
        ledger.request(key, 0, 304, row["deadline"], deposit)
    ledger.open(target, row["deadline"], now + 60, scheduled=regular)
    ledger.bid(worker, 200*UNIT, 180*UNIT)
    ledger.at(row["committedAt"]).commit(worker, raw(row["output"]))
    ledger.at(row["deadline"]).park()
    paid = ledger.at(row["deadline"] + 3600).reconcile(fact)
    check(paid == int(row["expectedPaid"]) and not ledger.pending and not ledger.locked, "resolution")
    try:
        ledger.reconcile(fact)
    except ValueError as error:
        check(str(error) == "unknown statement", "duplicate")
    else:
        raise AssertionError("duplicate payout")
    ledger.audit()
    return dict(paid=paid, reserve=ledger.reserve, balances=ledger.balances)


def compare_files(separate, integrated):
    cases = {"scheduled", "accelerated", "timeout", "late"}
    check(set(separate) == set(integrated) == cases, "case inventory")
    results = {}
    for name in sorted(cases):
        rows = separate[name], integrated[name]
        a, b = rows
        check(a["endpoint"] != b["endpoint"] == b["gate"] and a["route"] != b["route"], "different routes")
        for key in ("network", "chainId", "statement", "parent", "height", "output", "committedAt", "deadline",
                    "funding", "prover", "courier", "deliveredAt", "blockTime", "slot", "value"):
            check(a[key] == b[key], key)
        check(a["height"] == 304 and a["chainId"] == 31337 and
              a["funding"] == ("reserve" if name == "scheduled" else "deposits"), "trial scope")
        check(job_id(a) == job_id(b), "one job across endpoints")
        # These two fixtures are independent snapshots. The test assumes both headers.
        x, y = [settle(r, read_fact(r, raw(r["blockHash"]), k))
                for r, k in zip(rows, ("separate", "integrated"))]
        check(x == y and x["paid"] == (380 * UNIT if name in ("scheduled", "accelerated") else 0),
              "payout difference")
        results[name] = x
    return results


def controls(rows, kind):
    """Exercise both proven-empty encodings and reject inconsistent evidence."""
    row = rows["scheduled"]
    pin = raw(row["blockHash"])
    log = row["event"]
    changes = [dict(runtimeHash="0x" + "ff" * 32), dict(slot=row["statement"]), dict(value=row["statement"]),
               dict(event=dict(log, logIndex=0)), dict(event=dict(log, data="0x")), dict(output=row["statement"]),
               dict(courier=row["prover"]), dict(blockTime=row["deadline"]), dict(route=row["parent"]),
               dict(chainId=1), dict(endpoint=row["prover"]), dict(gate=row["prover"]),
               dict(parent=row["statement"]), dict(statement=row["parent"])]
    for change in changes:
        try:
            read_fact(dict(row, **change), pin, kind)
        except ValueError:
            continue
        raise AssertionError("inconsistent delivery")
    try:
        read_fact(rows["timeout"], pin, kind)
    except ValueError:
        return
    raise AssertionError("wrong header")


def job_id(row):
    tag = keccak(b"6529.CheckpointJob.v1")
    return keccak(encode(["bytes32", "bytes32", "uint256", "bytes32"],
                         [tag, raw(row["network"]), row["chainId"], raw(row["statement"])]))


def rust_results(log, cases, results):
    """Compare the isolated Validator settlement instrument with the eight exports."""
    expected = {}
    roots = {}
    for label, rows in zip(("wrapper", "integrated"), cases):
        for name, row in rows.items():
            trial = results[name]
            job = job_id(row)
            paid = trial["paid"]
            courier = row["courier"] if paid else "0x" + "00" * 20
            returned = sum(trial["balances"][p["owner"]] for p in row["deposits"])
            amounts = (trial["balances"].get(row["prover"], 0),
                       trial["balances"].get("evm:" + courier[2:], 0), returned, trial["reserve"])
            for path in ("receipt", "storage") if row["event"] else ("absence",):
                expected[label, name, path] = ["0x" + job.hex(), *map(str, amounts), courier]
    check(len(expected) == 14, "reference inventory")
    for line in log.splitlines():
        if not line.startswith("SETTLED|"):
            continue
        _, label, name, path, *fields = line.split("|")
        check(expected.pop((label, name, path), None) == fields[:6], "native settlement")
        states = fields[6:]
        check(len(states) == 2 and all(len(raw(v)) == 32 for v in states), "state roots")
        check(states == roots.setdefault((label, name), states), "receipt and storage results differ")
    check(not expected, "missing settlement evidence")


def wallet_pair(rows, log):
    """Compare the isolated signed-spend exercise, separate from the two default addresses."""
    prover = "0xb15ea696bf94b11fa6f013b66d39ad0c9798777e"
    courier = "0xca51db667102c8bd13b60702c0767d04f39b89f8"
    check(set(rows) == {"scheduled", "accelerated", "timeout", "late"}, "wallet cases")
    controls(rows, "integrated")
    for name, row in rows.items():
        check(row["courier"] == (None if name == "timeout" else courier), "fixture courier")
        check(row["funding"] == ("reserve" if name == "scheduled" else "deposits"), "wallet funding")
        fact = read_fact(row, raw(row["blockHash"]), "integrated")
        result = settle(row, fact, worker=prover)
        success = name in {"scheduled", "accelerated"}
        for address, amount in ((prover, 200), ("evm:" + courier[2:], 180)):
            check(result["balances"].get(address, 0) == (amount * UNIT if success else 0), "wallet credit")
    # Only count the Validator's admitted, signed transfers. The Rust test
    # checks their order and that both balances originate in settlement.
    fees = {prover: 40_648 * UNIT // 100_000, courier: 39_032 * UNIT // 100_000}
    remaining = (199 * UNIT - fees[prover], 179 * UNIT - fees[courier])
    expected = {(name, path) for name, row in rows.items()
                for path in (("receipt", "storage") if row["event"] else ("absence",))}
    refunds = {"accelerated": 620, "late": 1000, "timeout": 1000}
    roots = {}
    seen = set()
    for line in log.splitlines():
        if line.startswith("SIGNERS|"):
            _, name, method, job, state, p, c = line.split("|")
            check((name, method) in expected and raw(job) == job_id(rows[name]), "signed job")
            expected.remove((name, method))
            check(len(raw(state)) == 32 and roots.setdefault(name, state) == state, "signed roots")
            paid = name in {"accelerated", "scheduled"}
            check((int(p), int(c)) == (remaining if paid else (0, 0)), "worker balances")
        if line.startswith("REQUESTS|"):
            _, name, amount, job, state = line.split("|")
            check(name in refunds and int(amount) == refunds.pop(name) * UNIT
                  and raw(job) == job_id(rows[name]) and len(raw(state)) == 32, "signed deposits")
        if not line.startswith("SPENT|"):
            continue
        _, address, admitted, before, fee, after = line.split("|")
        if admitted == "true" and address in (prover, courier):
            credit = (200 if address == prover else 180) * UNIT
            check(int(before) == credit and int(fee) == fees[address]
                  and int(after) == credit - UNIT - int(fee), "signed spend")
            seen.add(address)
    check(not expected and not refunds, "incomplete wallet comparison")
    check(seen == {prover, courier}, "missing signed worker transfer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("separate", type=Path)
    parser.add_argument("integrated", type=Path)
    parser.add_argument("--rust-log", type=Path)
    parser.add_argument("--wallet-pair", type=Path)
    args = parser.parse_args()
    if args.wallet_pair and not args.rust_log:
        parser.error("--wallet-pair requires --rust-log")
    cases = [json.loads(p.read_bytes())["cases"] for p in (args.separate, args.integrated)]
    for rows, kind in zip(cases, ("separate", "integrated")):
        controls(rows, kind)
    results = compare_files(*cases)
    if args.rust_log:
        log = args.rust_log.read_text(encoding="utf8")
        rust_results(log, cases, results)
        if args.wallet_pair:
            wallet_pair(json.loads(args.wallet_pair.read_bytes())["cases"], log)
    print(json.dumps(results, indent=2))
