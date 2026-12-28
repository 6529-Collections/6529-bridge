"""Check that the local publication tests notice incorrect writes and events.

Use only the public synthetic 296 -> 304 packets. Every mutant must compile,
install and complete both real proof deliveries. Only a named difference in
the final checkpoint's readout or receipt can count toward the score.
"""
import argparse
import time

from eth_hash.auto import keccak

from .compile_lab import HERE, ROOT, build, check, compile_units, digest, verified
from .replay import install, local, replay, selector

UNIT = "research/indexed/Burst.sol"
# Each edit is in publication bookkeeping after proof verification. Keep the
# first delivery identical so a failed continuation cannot count as a kill.
CASES = {
    "depth": (b"++depth;", b"if(s.height!=304) ++depth;"),
    "pending": (b"delete pending[id];", b"if(s.height!=304) delete pending[id];"),
    "history time": (b"published[s.blockRoot]=s.nativeTimeMs;",
                     b"if(s.height!=304) published[s.blockRoot]=s.nativeTimeMs;"),
    "slot": (b"atSlot=s.slot;", b"if(s.height!=304) atSlot=s.slot;"),
    "native time": (b"atTime=s.nativeTimeMs;", b"if(s.height!=304) atTime=s.nativeTimeMs;"),
    "rule": (b"atRule=s.rule;", b"atRule=s.height==304 ? 0 : s.rule;"),
    "version": (b"atVersion=s.verifierVersion;", b"atVersion=s.height==304 ? 0 : s.verifierVersion;"),
    "state root": (b"current=Head(s.blockRoot,s.stateRoot,",
                   b"current=Head(s.blockRoot,s.height==304 ? current.stateRoot : s.stateRoot,"),
    "event height": (b"emit Finalized(id,s.blockRoot,s.stateRoot,s.height,",
                     b"emit Finalized(id,s.blockRoot,s.stateRoot,s.height==304 ? 296 : s.height,"),
    "event sender": (b"s.height,table,weightHash,msg.sender);",
                     b"s.height,table,weightHash,s.height==304 ? address(this) : msg.sender);"),
}
FLOORS = {"choice": 100, "cached": 100}
FINALIZED = keccak(b"Finalized(bytes32,bytes32,bytes32,uint64,bytes32,bytes32,address)")


def replace_once(data, original, changed):
    check(original != changed and data.count(original) == 1, "missing or ambiguous edit")
    return data.replace(original, changed)


def inputs(profile, spec):
    files = {}
    for key, expected in spec["sources"].items():
        path = ROOT / key
        if profile == "cached" and key == UNIT:
            path = HERE / "cached/Burst.sol"
        data = path.read_bytes()
        if profile == "cached" and key == "research/indexed/P128WhirModule.sol":
            data = replace_once(data, b"PAGE_BITS = 9;", b"PAGE_BITS = 12;")
        check(digest(data) == expected, key)
        files[key] = data
    return files


def words(value, count):
    check(value.startswith("0x") and len(value) == 2+64*count, "bad ABI size")
    data = bytes.fromhex(value[2:])
    return tuple(data[i:i+32] for i in range(0, len(data), 32))


def integer(word):
    return int.from_bytes(word, "big")


def observe(profile, spec, contracts):
    """Independent application checks, with no bytecode or gas difference scored."""
    route = spec["tests"]["two"]
    initial, final = route["steps"]
    check((initial["height"], final["height"]) == (296, 304), "wrong fixture")
    expected = words(route["latest"], 12)
    with local() as rpc:
        accounts = rpc("eth_accounts")

        def transmit(data, sender, to=None):
            tx = dict(gas=hex(16_000_000), data="0x"+data.hex())
            tx["from"] = accounts[sender]
            if to:
                tx["to"] = to
            txid = rpc("eth_sendTransaction", tx)
            deadline = time.monotonic()+15
            while (receipt := rpc("eth_getTransactionReceipt", txid)) is None:
                check(time.monotonic() < deadline, "receipt timeout")
                time.sleep(0.02)
            check(receipt["transactionHash"] == txid and int(receipt["status"], 16) == 1,
                  ("failed transaction", txid))
            return receipt

        def send(*args):
            receipt = transmit(*args)
            return receipt["contractAddress"], int(receipt["gasUsed"], 16)

        gates, _ = install(profile, spec, contracts, send)
        gate = gates["Burst"]

        def read(fn, argument=b"", size=1):
            payload = "0x"+(selector(fn)+argument).hex()
            return words(rpc("eth_call", dict(to=gate, data=payload), "latest"), size)

        for step in initial, final:
            a, b = [verified(HERE / "fixtures" / (key+".abi"), key) for key in step["inputs"]]
            transmit(a, 1, gate)
            receipt = transmit(b, 2, gate)
            current = read("latest()", size=12)
            check(current[1] == words(step["root"], 1)[0], "unexpected block")
        logs = [log for log in receipt["logs"] if log["address"].lower() == gate.lower()]
        check(len(logs) == 1, "unexpected event count")
        topics = tuple(words(t, 1)[0] for t in logs[0]["topics"])
        accepted, = read("accepted()")
        check(topics == (FINALIZED, accepted, expected[1], expected[2]), "unexpected event topics")
        height, table, weight_hash, sender = words(logs[0]["data"], 4)
        check(table == read("table()")[0] and weight_hash == read("weightHash()")[0], "metadata")
        check(all(current[i] == expected[i] for i in (0, 1, 8, 9, 10)), "unrelated latest field")
        results = {
            "depth": integer(read("depth()")[0]) == 2,
            "pending": integer(read("pending(bytes32)", accepted)[0]) == 0,
            "history time": read("published(bytes32)", expected[1])[0] == expected[6],
            "slot": current[3:6] == expected[3:6],
            "native time": current[6] == expected[6],
            "rule": current[7] == expected[7],
            "version": current[11] == expected[11],
            "state root": current[2] == expected[2],
            "event height": height == expected[5],
            "event sender": integer(sender) == int(accounts[2], 16),
        }
        check(results.keys() == CASES.keys(), "incomplete oracle")
        return {name for name, passed in results.items() if not passed}


def grade(profile, outcomes):
    check(outcomes.keys() == CASES.keys() and outcomes, "incomplete campaign")
    for name, differences in outcomes.items():
        check(differences in (set(), {name}), ("unrelated mismatch", name, differences))
    detected = sum(bool(differences) for differences in outcomes.values())
    check(detected*100 >= FLOORS[profile]*len(CASES),
          ("below floor", profile, [name for name in outcomes if not outcomes[name]]))
    return detected


def run(profile):
    spec, contracts = build(profile)
    with local() as rpc:
        replay(rpc, profile, spec, contracts, "two")
    check(not observe(profile, spec, contracts), "unhealthy baseline")
    sources = inputs(profile, spec)
    outcomes = {}
    for name, edit in CASES.items():
        variant = {**sources, UNIT: replace_once(sources[UNIT], *edit)}
        code = compile_units("0.8.37", variant, {"Burst": UNIT})
        check(code["Burst"] and code["Burst"] != contracts["Burst"], ("no change", name))
        differences = observe(profile, spec, {**contracts, **code})
        print(profile, name, "differences", sorted(differences), flush=True)
        outcomes[name] = differences
    print(profile, grade(profile, outcomes), "/", len(CASES), "publication mutations detected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=FLOORS)
    run(parser.parse_args().profile)
