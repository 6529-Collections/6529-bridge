"""Run the historical-cost comparison in a dedicated process with the old trial reader."""

import json
import sys
from hashlib import sha256
from pathlib import Path

import research
from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_list import projection

from .build import verify

HERE = Path(__file__).resolve().parent
TABLE = ["bytes32", "bytes32", "uint32", "uint64", "uint64", "uint64"]


def _hex(data):
    return "0x" + data.hex()


def _runtime(lab, name):
    code = lab.rpc("eth_getCode", lab.addresses[name], "latest")
    return keccak(bytes.fromhex(code.removeprefix("0x")))


def _refuse(lab, name, method, args, error):
    from tools.r19.sepolia import calldata
    data = calldata(lab.artifacts[name], method, *args)
    tx = dict(to=lab.addresses[name], data=data, gas=hex(16_000_000), **{"from": lab.users[1]})
    lab.rpc("eth_call", tx, "latest", expected_error=_hex(keccak(error.encode())[:4]))


def _validate(lab, name, roster):
    day, data = roster.day, roster.weights
    for bad in (data[:-1], data + bytes(1), data[:-1] + bytes([data[-1] ^ 1])):
        _refuse(lab, name, "open", (day, bad), "BadWeightTable()")
    _refuse(lab, name, "packed", (day,), "Unavailable()")
    lab.push(name, "open", day, data, seat=2, preview=1)
    _refuse(lab, name, "open", (day, data), "AlreadyOpen()")
    expected = (roster.count, roster.w, roster.x, roster.f)
    check(decode(TABLE[2:], lab.call(name, "totals", day)) == expected, "different totals")
    check(decode(["bytes"], lab.call(name, "packed", day)) == (data,), "different stored table")
    for i in sorted({0, 1, 127, 128, 999, 2047, 2048, roster.count - 1}):
        if i >= roster.count:
            continue
        result = decode(["uint64", "bool", "bool"], lab.call(name, "row", day, i))
        value = int.from_bytes(data[9*i:9*i + 8], "big")
        check(result == (value, False, True), "different selected weight")
    _refuse(lab, name, "row", (day, roster.count), "Unavailable()")


def replay(reference, previous_build, archive, companion, count, out, destination):
    check(count in (1000, 2000, 4096), "different synthetic projection")
    verify(out)
    # Local-only compatibility lane. The newer predecessor reader lives in
    # a separate private checkout and is never copied to this worktree.
    reference = reference.resolve()
    archive_pins = json.loads((HERE / "reference.json").read_bytes())
    for relative, digest in archive_pins["modules"].items():
        data = (reference / relative).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == digest, "different predecessor dependency " + relative)
    pins = archive_pins["sizes"][str(count)]
    sys.path.insert(0, str(reference))
    research.__path__.append(str(reference / "research"))
    from research.reweight_prefix import install
    from tools.r19.daily_cost import chain
    from tools.r19.shs_cost import Lab

    case = projection(archive, count)
    old, new = case.previous, case.current
    check(old.keys == new.keys and count == old.count == new.count, "different historical electorate")
    check(not destination.exists(), "choose a new result directory")
    with chain() as rpc:
        lab = Lab(rpc, previous_build)
        signed = install(lab, archive, companion, seats=count)
        check(signed["roster"] == new.root and signed["weights"] ==
              [int.from_bytes(new.weights[i:i+8], "big") for i in range(0, len(new.weights), 9)],
              "different signed predecessor")
        base = list(lab.receipts[-((count + 127) // 128):])
        at = len(lab.receipts)
        lab.out = out
        lab.push("Projection", "constructor", count)
        for r in (old, new):
            actual = decode(TABLE, lab.call("Projection", "table", r.day))
            check(actual == (r.keys_hash, r.weights_hash, r.count, r.w, r.x, r.f), "different two-hash projection")
        check(_hex(signed["anchor"]) == pins["bootstrap"] and _hex(old.keys_hash) == pins["oldDigest"]
              and _hex(new.weights_hash) == pins["weights"] and _hex(_runtime(lab, "Projection")) == pins["projection"]
              and _hex(_runtime(lab, "BlsWindow")) == pins["window"], "wrong historical program")
        source = (lab.addresses["Projection"], signed["anchor"], bytes.fromhex(pins["projection"][2:]))
        previous = (lab.addresses["BlsWindow"], bytes.fromhex(pins["window"][2:]))
        lab.push("R20Weights", "constructor", *source)
        _validate(lab, "R20Weights", new)
        name = "R20LegacyWeights"
        lab.push(name, "constructor", *source, *previous)
        _refuse(lab, name, "open", (new.day, new.weights), "Unavailable()")
        lab.push(name, "bindLegacy", seat=1, preview=2)
        _refuse(lab, name, "bindLegacy", (), "AlreadyOpen()")
        check(lab.call(name, "legacyHash") == old.keys_hash
              and int.from_bytes(lab.call(name, "legacyCount"), "big") == count, "different old key commitment")
        _validate(lab, name, new)
        runtime = {n: _hex(_runtime(lab,n)) for n in lab.addresses}
        charges = lab.receipts[at:]
    records = {r["action"]: dict(gas=r["gas"], size=r["size"]) for r in charges}
    check(len(records) == len(charges) == 6, "different cost breakdown")
    loaded = {str(Path(m.__file__).relative_to(reference)).replace(chr(92), "/"):
            sha256(Path(m.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for m in tuple(sys.modules.values())
            if getattr(m, "__file__", None) and Path(m.__file__).is_relative_to(reference)}
    check(all(archive_pins["modules"].get(k) == v for k, v in loaded.items()), "unexpected private dependencies")
    result = dict(count=count, anchor=_hex(signed["anchor"]), root=_hex(new.root), keys=_hex(old.keys_hash),
                  weights=_hex(new.weights_hash), runtime=runtime, gas=records,
                  referenceGas=sum(b["gas"] for b in base), referenceSize=sum(b["size"] for b in base),
                  referenceModules=loaded)
    destination.mkdir()
    for n, value in (("receipts", lab.receipts), ("summary", result)):
        (destination / (n + ".json")).write_bytes((json.dumps(value, indent=2, sort_keys=True)+"\n").encode())
    print(count, result["referenceGas"], records, flush=True)
