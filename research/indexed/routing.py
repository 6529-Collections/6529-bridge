"""Dispatch and historical record checks on a fresh, isolated replay."""
import json
import time

from eth_abi import decode, encode
from eth_hash.auto import keccak

from research.paid_relay.wire19 import expand
from research.thousand_input.wire import META, PRIOR
from .compile_lab import HERE, check, compile_units, gate_sources, verified
from .conformance import ADVANCE, PREPARE
from .read_paths import OPENINGS, SUBJECT
from .replay import install, local, selector
from .state_machine import Step, ZERO, expect_error, raw, split_words, word

STATE = "(bytes32,bytes32,bytes32,uint64,uint64,uint64,uint64,uint32,bytes32,bytes32,bytes32,uint32)"


def packet(method, types, values):
    return selector(method + "(" + ",".join(types) + ")") + encode(types, values)


def historical(call, sample, end, earlier, last):
    # Recover the actual 296 -> 304 TxHistory opening from the continuation.
    body = expand(decode(ADVANCE, last.first[4:])[3])
    link, prior = decode([META, PRIOR], body[4:])
    query = encode([PRIOR, PRIOR, "bytes", "bytes"], [link[0], prior, link[3][0], b""])
    proof = verified(HERE / "fixtures/open-296.bin", OPENINGS[296])[:740]

    def inspect(anchor):
        return call(sample, packet("inspect", [STATE, "bytes32", "bytes", "bytes32", "bytes"],
                                   [decode([STATE], anchor)[0], earlier.root, query, SUBJECT, proof]))

    check(end == last.state, "terminal checkpoint")
    check(inspect(end) == earlier.state + word(1) + word(36) + word(1), "historical record")
    old = keccak(b"6529.Pilot.AzLinked.Direct.R5.v1")[:4]
    expect_error(lambda: inspect(end[:-4] + old), "WrongHistoricalState")


def cached_head(rpc, gate, domain, first):
    # Only choice has a recorded 288 proof. Seed this one cached dispatch test
    # with its public head, recomputing the ID for the cached installation.
    state = split_words(first.state)
    packed = 1 | 288 << 8 | first.native_ms << 72 | 2 << 136 | int.from_bytes(state[11], "big") << 168
    values = {1: keccak(domain + ZERO + first.claim), 2: first.claim[32:64],
              3: first.claim[64:96], 4: state[1], 5: state[2], 6: state[9], 7: state[10],
              9: word(packed), int.from_bytes(keccak(first.root + word(8)), "big"): word(first.native_ms)}
    for slot, value in values.items():
        rpc("anvil_setStorageAt", gate, hex(slot), "0x" + value.hex())


def exercise(rpc, profile, spec, code, diagnostic):
    users = rpc("eth_accounts")

    def call(to, data):
        return raw(rpc("eth_call", {"to": to, "data": "0x" + data.hex(), "gas": hex(16000000)}, "latest"))

    def send(data, sender, to=None):
        check(len(data) <= 125000, "input size")
        req = {"from": users[sender], "gas": hex(16000000), "data": "0x" + data.hex()}
        if to:
            req["to"] = to
        tx = rpc("eth_sendTransaction", req)
        deadline = time.monotonic() + 15
        while (rc := rpc("eth_getTransactionReceipt", tx)) is None:
            check(time.monotonic() < deadline, "missing receipt")
            time.sleep(0.02)
        check(rc and rc["status"] == "0x1" and rc["transactionHash"] == tx, "routing transaction")
        return rc["contractAddress"], int(rc["gasUsed"], 16)

    addresses, cost = install(profile, spec, code, send)
    check(cost == spec["tests"]["two"]["setup"], "setup")
    gate = addresses["Burst"]
    sample, _ = send(diagnostic, 0)

    def read(fn):
        return call(gate, selector(fn + "()"))

    def steps(test):
        return [Step.load(row, test["latest"]) for row in test["steps"]]

    first, middle, _ = steps(json.loads((HERE / "choice.json").read_bytes())["tests"]["both"])
    entry, terminal = steps(spec["tests"]["two"])
    enrollment = decode(PREPARE, entry.first[4:])
    advance = decode(ADVANCE, terminal.first[4:])
    initial304 = entry.first[:4] + encode(PREPARE, [enrollment[0], [advance[3]],
                                                  [enrollment[2][0], advance[4]], *advance[-2:]])
    expect_error(lambda: call(gate, initial304), "Mismatch")
    check(read("depth") == ZERO, "unsupported entry")
    if profile == "choice":
        send(first.first, 0, gate)
        send(first.last, 1, gate)
    else:
        cached_head(rpc, gate, read("domain"), first)
    check(read("latest") == first.state, "288 head")
    accepted = read("accepted")
    check(accepted == keccak(read("domain") + ZERO + first.claim), "288 identifier")

    # Use this profile's own 296 opening and proof. The native claim is shared.
    args = decode(ADVANCE, middle.first[4:])
    report, proof = decode(["bytes", "bytes"], entry.last[4:])
    check(report == decode(["bytes", "bytes"], middle.last[4:])[0], "296 report")
    once = packet("advanceOnce", ADVANCE[:-1], [*args[:-2], proof])
    check(len(once) <= 125000, "advanceOnce size")
    try:
        call(gate, once)
    except ValueError as exc:
        err = exc.args[0]
        check(isinstance(err, dict) and err.get("code") == 3 and
              raw(err["data"])[:4] == selector("OpeningRequired(uint256,bytes)"), "missing opening")
    else:
        raise AssertionError("missing opening accepted")
    send(middle.first[:4] + encode(ADVANCE, [*args[:-2], *enrollment[-2:]]), 1, gate)
    check(read("accepted") == accepted, "preparation published")
    snapshot = rpc("evm_snapshot")
    send(once, 2, gate)
    once_id = read("accepted")
    check(read("latest") == middle.state, "advanceOnce")
    check(rpc("evm_revert", snapshot), "restore preparation")
    send(entry.last, 2, gate)
    check(read("accepted") == once_id and read("latest") == middle.state, "confirm")
    check(advance[0] == report, "continuation parent")
    send(terminal.first[:4] + encode(ADVANCE, [report + accepted, *advance[1:]]), 1, gate)
    send(terminal.last, 2, gate)
    historical(call, sample, read("latest"), middle, terminal)
    origin = "seeded" if profile == "cached" else "published"
    print(profile, origin, "288 -> 296 -> 304 and historical read passed", flush=True)


def verify(profile, spec, code):
    sources = gate_sources(profile, spec, current=True)
    unit = {"HistoricalSamples": "research/indexed/Historical.sol"}
    sample = compile_units("0.8.37", sources, unit)["HistoricalSamples"]
    with local() as rpc:
        exercise(rpc, profile, spec, code, sample)
