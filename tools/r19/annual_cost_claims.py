"""Measure standalone fact reads on a fresh local Prague chain.

Fixed bridges isolate reading costs. Two other runs consume signed
CompactLink updates under the separate experimental bootstrap assumptions.
There is no endpoint option, key access or call to a live network.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check

from .annual_cost_local import FOURTH, THIRD, artifact, bill
from .relay_fixture import BOOTSTRAP, PACKAGE_SHA
from .certified_standing import APP, FEED
from .compact import PACKAGE
from .compact import pin as link_pin
from .daily_cost import chain, hx, send
from .native_relay import state as state_fields
from .sepolia import ROOT, arg_type, calldata, raw
from .validator_window import parse_record

FIXTURES = ROOT / "fixtures/r19"
STANDING = "(bytes32,uint64,uint64,uint8)"
NATIVE_TYPES = ["bytes", "address", "bytes32", "bytes32", "bytes[]", f"({STANDING},uint32,bytes32[])"]
PIN = keccak(b"Read-only fixture. No finality authority.")
ZERO = bytes(32)


def result_types(contract, method):
    (item,) = [row for row in contract["abi"] if row.get("name") == method]
    check(item["stateMutability"] in {"view", "pure"}, "read-only methods only")
    return [arg_type(v) for v in item["outputs"]]


def measure(rpc, reader, method, arguments, expected, to=APP):
    data = calldata(reader, method, *arguments)
    return dict(method=method, **bill(rpc, data, to, expected=encode(result_types(reader, method), expected)))


def number(data):
    return int.from_bytes(data, "big")


def record(key, proof):
    """Expected fixture value for comparing Solidity results, not proof validation."""
    check(proof.startswith(bytes.fromhex("411400010001")) and len(proof) >= 504, "bad fixture")
    check(number(proof[499:503]) == len(key) and proof[503 : 503 + len(key)] == key, "different key")
    suffix = proof[503 + len(key) :]
    check(suffix and suffix[0] in (0, 1), "missing tag")
    if suffix[0] == 0:
        return b""
    size = number(suffix[1:5])
    check(4 <= size <= 4096 and len(suffix) >= size + 5, "bad record size")
    return suffix[5 : 5 + size]


def snapshot(root, state, slot, proof):
    """Extract the fixture's metadata. The contract reopens the fields against both roots."""
    return (
        proof[38:70],
        root,
        state,
        number(proof[90:98]),
        slot,
        number(proof[74:82]),
        number(proof[82:90]),
        number(proof[70:74]),
        proof[426:458],
        proof[290:322],
        ZERO,
        1,
    )


def generic(keys, proofs):
    answers = [record(k, p) for k, p in zip(keys, proofs, strict=True)]
    return ("values", (keys, proofs), (answers,))


def native(profile="proofnic"):
    check(profile in ("proofnic", "prooflive"), "unknown proof fixture")
    positive = profile == "prooflive"
    blob = (FIXTURES / f"state/{profile}.abi").read_bytes()
    pin = json.loads((FIXTURES / f"state/{profile}.pin.json").read_bytes())
    record_bytes, wallet, principal, category, proofs, leaf = decode(NATIVE_TYPES, blob)
    check(sha256(record_bytes).hexdigest() == pin["recordSha256"], "different observed record")
    block = parse_record(record_bytes, proofs[0][38:70])
    check(
        (block.height, block.epoch, hx(block.root))
        == (pin["finalizedHeight"], pin["finalizedEpoch"], pin["finalizedRoot"]),
        "different snapshot",
    )
    state = snapshot(block.root, keccak(record_bytes[-576:]), block.slot, proofs[0])
    check(state[3] == block.epoch, "wrong native epoch")
    keys = list(map(raw, pin["stateKeys"]))
    check(len(keys) == len(proofs) == 12, "unexpected key count")
    day = record(keys[1], proofs[1])
    cycle = number(record(keys[0], proofs[0])[4:])
    standing, index, siblings = leaf
    check(standing[1:] == (24540, 24540, 1), "different TDH opening")
    rating = (17, 1, True) if positive else (0, 0, False)
    claims = {
        "wallet_and_consolidated_tdh": (
            "walletTdh",
            (wallet, (*proofs[:2], standing, index, siblings)),
            (cycle, day[12:44], standing),
        ),
        "identity_and_binding": ("identity", (wallet, proofs[3:5]), (principal, True)),
        "nic": ("rating", (principal, 2, ZERO, proofs[6]), (36, 1, True)),
        "rep" if positive else "rep_absent": ("rating", (principal, 1, b"\xff" * 32, proofs[7]), rating),
        "category_rep" if positive else "category_rep_absent": (
            "rating",
            (principal, 1, category, proofs[8]),
            rating,
        ),
        "one_record": ("value", (keys[4], proofs[4]), (True, record(keys[4], proofs[4]))),
        "five_records": generic(keys[3:5] + keys[6:9], proofs[3:5] + proofs[6:9]),
        "twelve_records": generic(keys, proofs),
    }
    if positive:
        art = json.loads((FIXTURES / "state/prooflive-art-rating.pin.json").read_bytes())
        check({**art, "stateKeys": pin["stateKeys"]} == pin, "different Art rating checkpoint")
        (key,) = map(raw, art["stateKeys"])
        proof = (FIXTURES / "state/prooflive-art-rating.bin").read_bytes()
        value = record(key, proof)
        check(
            key[:2] == b"\x07\x01" and key[34:] == b"\x01\x01" + principal + category, "wrong personal rating"
        )
        check(value[:4] == b"\x07\x01\x00\x01" and number(value[4:12]) == 17, "different rating")
        claims["individual_art"] = ("value", (key, proof), (True, value))
        claims["thirteen_records"] = generic([*keys, key], [*proofs, proof])
    return state, claims


def identity():
    old = json.loads((FIXTURES / "identity/vectors.json").read_bytes())["initial"]
    fields = ("bindingA", "principalA", "repA", "categoryA", "nicA")
    keys = [raw(old[k]["key"]) for k in fields]
    proofs = [raw(old[k]["stateProof"]) for k in fields]
    state = snapshot(raw(old["blockRoot"]), raw(old["stateCommitment"]), old["slot"], proofs[0])
    principal = keys[1][2:]
    claims = {"identity_and_binding": ("identity", (keys[0][2:], proofs[:2]), (principal, True))}
    for label, i in (("rep", 2), ("category_rep", 3), ("nic", 4)):
        answer = old[fields[i]]["answer"]
        claims[label] = (
            "rating",
            (principal, keys[i][35], keys[i][36:], proofs[i]),
            (int(answer["sum"]), int(answer["raters"]), True),
        )
    claims["five_records"] = generic(keys, proofs)
    return state, claims


def historical(directory, bridge):
    """Compare the same NIC key under two earlier, specifically finalized roots."""
    earlier = artifact(directory, "EarlierFacts", "EarlierFacts")
    state, _ = native()
    blob = (FIXTURES / "state/proofnic.abi").read_bytes()
    record_bytes, _, _, _, proofs, _ = decode(NATIVE_TYPES, blob)
    fields = state_fields(hx(record_bytes[-576:]))
    pin = json.loads((FIXTURES / "state/proofnic.pin.json").read_bytes())
    key = raw(pin["stateKeys"][6])
    prior = raw("dbf8b35f353369d78abf291bc23be4b3613616e412f10af75fb87d7e75504014")
    older = raw("d147c92229b61c9ce8b2f942d3c993db69bec25d1fc5c0f80d110664ad5dbc0c")
    source = FIXTURES / "state"
    direct = (state[1], b"\x01\x00", proofs[11], (source / "prior-nic.bin").read_bytes())
    ancestor = (
        prior,
        (source / "prior-history.bin").read_bytes(),
        (source / "prior-finality.bin").read_bytes(),
        (source / "prior-older-nic.bin").read_bytes(),
    )
    with chain() as rpc:
        send(rpc, "fixture", calldata(bridge, "constructor", state, PIN), FEED)
        deployment = send(rpc, "earlier", calldata(earlier, "constructor", FEED, PIN), APP)
        rows = {}
        for root, epoch, height, ms, nic, evidence in (
            (prior, 235, 1879, 1793018400000, 27, direct),
            (older, 233, 1863, 1793013600000, 31, ancestor),
        ):
            value = b"\x07\x04\x00\x01" + nic.to_bytes(16, "big") + (1).to_bytes(8, "big")
            expected = ((epoch, height, ms, 7, True, value),)
            rows[f"nic_at_{height}"] = measure(
                rpc, earlier, "value", (state[1], fields, root, key, evidence), expected
            )
    return deployment, {"root": hx(state[1]), "rows": rows}


def network():
    encoded = (FIXTURES / "state/network-decision.abi").read_bytes()
    root, proposal, _, *tail = decode(["bytes32"] * 3 + ["bytes"] * 6, encoded)
    proofs, header, state = tail[:4], tail[4], tail[5]
    fields = snapshot(root, keccak(state), number(header[40:48]), proofs[0])
    check(fields[4:6] == (442, 18) and fields[7] == 19, "wrong checked-network scope")
    keys = [b"\x01\x0b" + proposal, b"\x01\x3d" + proposal, b"\x0f\x01" + bytes(8), b"\x0e\x06\x00\x02"]
    decision = record(keys[0], proofs[0])
    check(decision[:4] == b"\x01\x0b\x00\x02", "wrong proposal version")
    return fields, {
        "proposal": ("value", (keys[0], proofs[0]), (True, decision)),
        "four_records": generic(keys, proofs),
    }


def samples(directory):
    sample = artifact(directory, "StateFactFixture", "StateFactSamples")
    with chain() as rpc:
        send(rpc, "fixture", sample["bytecode"]["object"], FEED)
        answer = rpc("eth_call", {"to": hx(FEED), "data": calldata(sample, "sample")}, "latest")
    state, keys, records, proofs = decode(result_types(sample, "sample"), raw(answer))
    check(len(keys) == len(records) == len(proofs) == 8, "wrong example count")
    return state, {
        "main_stage": ("mainStage", (proofs[3],), (records[3][4:], True)),
        "vote_outcome": (
            "outcome",
            (keys[5][2:34], number(keys[5][34:]), proofs[5]),
            (keccak(b"template"), 32, [(keccak(b"entry"), 1, -4)], True),
        ),
        "asset_balance": ("balance", (1, keys[6][3:35], keys[6][35:], proofs[6]), (109, True)),
        "nft_unit": ("unit", (keys[7][2:34], 1, 5, proofs[7]), (keys[0][2:], 1, 0, True)),
    }


def reads(rpc, reader, packed, state, inputs, reader_address, packed_address):
    rows = {}
    for label, (method, args, expected) in inputs.items():
        rows[label] = measure(rpc, reader, method, (state[1], *args), expected, reader_address)
        if method == "values":
            tx = {"to": hx(packed_address), "data": calldata(packed, "pack", *args)}
            (packet,) = decode(["bytes"], raw(rpc("eth_call", tx, "latest")))
            measured = measure(rpc, packed, method, (state[1], args[0], packet), expected, packed_address)
            rows[label + "_packed"] = dict(packet_bytes=len(packet), **measured)
    return {"root": hx(state[1]), "rows": rows}


def linked(directory, reader, packed, profile):
    """Read the same inputs after a direct signed update on the correct devnet."""
    state, inputs = native(profile)
    if profile == "prooflive":
        package = FIXTURES / "state/prooflive-link.abi"
        expected = "aca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c"
        bootstrap = raw("ae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1")
        start_height = 1743
    else:
        package = FIXTURES / "compact/proofnic.abi"
        expected, bootstrap, start_height = PACKAGE_SHA, BOOTSTRAP, 1847
    source = package.read_bytes()
    check(sha256(source).hexdigest() == expected, "changed link evidence")
    start, initial, evidence = decode(PACKAGE, source)
    check(initial[1][2] == start_height and initial[1][0] == state[0], "wrong link anchor")
    helper = artifact(directory, "LinkProofs", "LinkProofs")
    link = artifact(directory, "CompactLink", "CompactLink")
    with chain() as rpc:
        deploy = {"helper": send(rpc, "helper", helper["bytecode"]["object"], FEED)}
        code = raw(rpc("eth_getCode", hx(FEED), "latest"))
        check(link_pin(start, initial, keccak(code)) == bootstrap, "wrong link pin")
        data = calldata(link, "constructor", bootstrap, start, initial, FEED)
        deploy["link"] = send(rpc, "verifier", data, APP)
        deploy["reader"] = bill(rpc, calldata(reader, "constructor", APP, bootstrap), None)
        deploy["packed"] = bill(rpc, calldata(packed, "constructor", THIRD), None, created=FOURTH)
        update = bill(rpc, calldata(link, "advance", evidence), APP, seat=1)
        tx = {"to": hx(APP), "data": calldata(link, "latest")}
        (accepted,) = decode(result_types(link, "latest"), raw(rpc("eth_call", tx, "latest")))
        check(
            accepted[:10] == state[:10] and accepted[10] != ZERO and accepted[11] == state[11],
            "wrong accepted state",
        )
        measured = reads(rpc, reader, packed, accepted, inputs, THIRD, FOURTH)
        return dict(
            **measured, start_height=start_height, bootstrap=hx(bootstrap), deployments=deploy, advance=update
        )


def run(directory):
    bridge = artifact(directory, "StateFactFixture", "FixedFactBridge")
    reader = artifact(directory, "StateFacts", "StateFacts")
    packed = artifact(directory, "PackedFacts", "PackedFacts")
    groups = {}
    for label, (state, inputs) in (
        ("rule7", native()),
        ("rule7_positive", native("prooflive")),
        ("identity_vectors", identity()),
        ("rule19_network", network()),
        ("handbuilt", samples(directory)),
    ):
        with chain() as rpc:
            send(rpc, "fixture", calldata(bridge, "constructor", state, PIN), FEED)
            reader_deploy = send(rpc, "reader", calldata(reader, "constructor", FEED, PIN), APP)
            packed_deploy = bill(rpc, calldata(packed, "constructor", APP), None)
            groups[label] = reads(rpc, reader, packed, state, inputs, APP, THIRD)
    historical_deploy, groups["rule7_history"] = historical(directory, bridge)
    links = {}
    for profile, label in (("proofnic", "rule7"), ("prooflive", "rule7_positive")):
        result = linked(directory, reader, packed, profile)
        check(result["root"] == groups[label]["root"], "different root")
        for key, value in groups[label]["rows"].items():
            check(value["call_sha256"] == result["rows"][key]["call_sha256"], "different read calldata")
        links[profile] = result
    return {
        "scope": "Local Prague, independent fixed snapshots and two signed CompactLink trials",
        "reader_deploy": reader_deploy,
        "packed_deploy": packed_deploy,
        "earlier_deploy": historical_deploy,
        "snapshots": groups,
        "links": links,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/foundry-out")
    args = parser.parse_args()
    print(json.dumps(run(args.artifacts), indent=2))
