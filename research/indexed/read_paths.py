"""Prove application, registration and weight reads against two Keccak checkpoints."""

import argparse
import time
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from .compile_lab import HERE, build, check, verified
from .conformance import (
    PREVIEW, check_preparation, check_previews, check_record, empty_revert, install_page, replay_modules,
    state_packets,
)
from .replay import install, local, selector
from .state_machine import (
    FINALIZED, PREPARED, ZERO, Model, Step, check_state, event, expect_error, raw, word,
)

WEIGHTS = "0885501aecf1a553fedee33a7d37f69e776360adb719da10d08d3476ff8de1f3"
OPENINGS = {
    296: "8c94b4a0cd39b0e489f1dc2155aba6f94fd6e48775fa344db98022200a2baac0",
    304: "aacce89b48f63ac03fe6215de162e5fe777bcae501740eec916efd0163558cff",
}
SUBJECT = raw("c08bd623d2be33093dad3e6b4c9a76ae507231fe4d9c50a3b42930cf3aae5d9c")
NIC = raw("070401") + SUBJECT + b"\x02" + ZERO
NEIGHBOR = raw("070401") + word(21) + b"\x02" + ZERO
VALUE = raw("07040001") + (36).to_bytes(16, "big", signed=True) + (1).to_bytes(8, "big")
OPEN = "open(bytes32,bytes,bytes,uint64,bool)"
WEIGHT = "weightAt(bytes,uint32)"
ATOMIC = "confirmAndOpen(bytes,bytes,bytes32,bytes,bytes,uint64)"
IV = raw("063a7a6d171bcbaef6cac2e9f5bbc2f5b04704e2db51089c3012973bbb0f989c")
PROGRAM = {
    "choice": raw("376d9c8ec08168137e6f65d7eb1f21fe7b3cf6275cd5134baf1e76da1545f336"),
    "cached": raw("cc235c37734069fd490c0e1ff96ea80844a8d0c3e286228337393219e6753f6d"),
}
STAGES = {
    296: raw("5e8e3dc104e061c9945918ef7a0edebed7519d96cebf292aa2bc2004a217f9f6"),
    304: raw("ea8072329512103d61fbe8ddf477c682a36c2bae75c91747bcb151aaa2f6200f"),
}


def installation(rpc, addresses, profile, read):
    """Check both module ABIs against their distinct pinned public settings."""
    check(read("PROGRAM_BUNDLE()") == PROGRAM[profile] and read("IV()") == IV, "wrong program")
    for getter, name in (("source()", "RosterLite"), ("nativeReader()", "Trial"), ("paths()", "P128WhirModule")):
        check(read(getter) == encode(["address"], [addresses[name]]), getter)

    def roster(getter):
        request = {"to": addresses["RosterLite"], "data": "0x" + selector(getter + "()").hex()}
        value = raw(rpc("eth_call", request, "latest"))
        check(len(value) == 32, getter)
        return value

    network, anchor, config, schedule, count = map(
        roster, ("network", "authority", "configPin", "activationSchedule", "count"))
    expected_profile = keccak(keccak(b"6529.Pilot.ShsHistoryAnchor.v1") + network + anchor + config
                              + schedule + count + IV)
    request = {"to": addresses["Trial"], "data": "0x" + selector("profile()").hex()}
    check(raw(rpc("eth_call", request, "latest")) == expected_profile and count == word(4096), "reader profile")
    check(roster("previousRoster") == raw("7c29a058809408dae08379da385bdb8a3a3181f39b3a145cd6ce30ab4fcf8a7b"),
          "previous roster")
    for name, width, queries, limit, digest in (
        ("Initial", 31, [24, 20, 17, 14, 13], 28, "7f13f6a6ca2af86951338392db641c1ecc01ae6187d10cf8658505ee343d24d2"),
        ("P128WhirModule", 35, [17, 14, 13, 13, 13], 32, "4e9f6e17ad49853d0e4e7ee3ca83dcdde7059d71deea38cdf0d051b889e18a68"),
    ):
        def query(signature, args=b""):
            tx = {"to": addresses[name], "data": "0x" + (selector(signature) + args).hex()}
            return raw(rpc("eth_call", tx, "latest"))

        expected = [23, width, 2, 2, 2, 2, 28, 26, 26, 26, 26, *queries, 10, 18, 16]
        check(query("stage3Config()") == b"".join(map(word, expected)), "stage configuration")
        # These digests cover the public constants in ABI word order.
        values = [query("omegaOfOrder(uint256)", word(i)) for i in range(13, limit + 1)]
        check(all(len(v) == 32 for v in values) and sha256(b"".join(values)).hexdigest() == digest, name)
        for index in (12, limit + 1):
            expect_error(lambda: query("omegaOfOrder(uint256)", word(index)), "InvalidProof")


def preview_args(step):
    """Use the same staged proof as confirm, with the gate's two little-endian halves."""
    _, proof = decode(["bytes", "bytes"], step.last[4:])
    digest = keccak(IV + step.claim[:32])
    return encode(["bytes32"] * 3 + ["uint256", "uint256", "bytes"], [
        STAGES[step.height],
        raw("2a0ed15ecffe67b185bcad5f81a56a6d61074cdd4fe253822167719c82ae3f8c"),
        raw("5febc29705915886c2410529d9c5c5ef0a83c77517f2e47d066e4d9bf21a18b4"),
        int.from_bytes(digest[:16], "little"), int.from_bytes(digest[16:], "little"), proof,
    ])


@dataclass(frozen=True)
class Opening:
    key: bytes
    proof: bytes
    value: bytes


def openings(height):
    """Unpack the shared state header and derive a neighboring absence witness."""
    data = verified(HERE / "fixtures" / f"open-{height}.bin", OPENINGS[height])
    app = data[:740]
    reg = data[:458] + data[740:]
    check(app[503:571] == NIC and app[576:604] == VALUE, "rating total")
    check(reg[503:510] == raw("0c1a0100000095"), "finality record header")
    record = reg[510:659]
    check(record[:4] == raw("0c1a0001") and int.from_bytes(record[85:93], "big") == height // 8 - 2,
          "native finalized epoch")
    # The 07 fixture has a single leaf below this three-bit prefix. Its
    # authenticated siblings also prove absence for a different subject.
    path_tag = keccak(b"6529.StatePath.v1")
    path = keccak(path_tag + NIC)
    check(app[604:608] == raw("00030100"), "expected a present leaf at depth three")
    check(keccak(path_tag + NEIGHBOR)[0] >> 5 == path[0] >> 5, "neighbor path")
    absent = app[:503] + NEIGHBOR + raw("0000030301") + path + keccak(VALUE) + app[608:]
    return Opening(NIC, app, VALUE), Opening(NEIGHBOR, absent, b""), Opening(raw("0c1a"), reg, record)


def read_args(step, opening, *, latest=True, age=0):
    return encode(["bytes32", "bytes", "bytes", "uint64", "bool"],
                  [step.root, opening.key, opening.proof, step.native_ms + age, latest])


def atomic(step, opening, *, root=None, age=0):
    report, proof = decode(["bytes", "bytes"], step.last[4:])
    return encode(["bytes", "bytes", "bytes32", "bytes", "bytes", "uint64"],
                  [report, proof, root or step.root, opening.key, opening.proof, step.native_ms + age])


def check_opening_formats(rpc, gate, sender, read, step, present, missing):
    """Distinguish the one authenticated absence from incomplete path encodings."""
    def reject(key, proof, reason="InvalidProof"):
        args = read_args(step, Opening(key, proof, b""))
        expect_error(lambda: read(OPEN, args), reason)

    for proof, reason in state_packets(present.proof, present.key):
        reject(present.key, proof, reason)
    for key in (b"", bytes(129), bytes.fromhex("0c1a")):
        reject(key, present.proof)
    # With the three siblings in this fixture, 0xe0 is the exact high-bit mask.
    proof = present.proof
    check(proof[608:644] == b"\xe0" + bytes(31) + (3).to_bytes(4, "big"), "NIC sibling list")
    for mask, count in ((0xf0, 3), (0xe0, 4), (0xc0, 3), (0xe0, 2)):
        reject(NIC, proof[:608] + bytes([mask]) + bytes(31) + count.to_bytes(4, "big")
               + proof[644:644 + 32 * count])
    reject(NIC, proof[:644] + ZERO + proof[676:])
    reject(NIC, proof[:644] + proof[676:708] + proof[644:676] + proof[708:])

    # terminal=2 carries no neighbor. Here an empty subtree would have a
    # different root because the rating is present at the shared prefix.
    absent = missing.proof
    reject(NEIGHBOR, absent[:574] + b"\x02\x00" + absent[640:])
    reject(NEIGHBOR, absent[:639] + absent[640:])
    reject(NEIGHBOR, absent[:576] + bytes(64) + absent[640:])
    path = keccak(keccak(b"6529.StatePath.v1") + NEIGHBOR)
    for other in (path, bytes([path[0] ^ 128]) + path[1:]):
        reject(NEIGHBOR, absent[:576] + other + absent[608:])

    packet = selector(OPEN) + read_args(step, present)
    for start, value in ((100, 1 << 64), (132, 2)):
        empty_revert(rpc, gate, sender, packet[:start] + word(value) + packet[start + 32:])
    empty_revert(rpc, gate, sender, packet, 1)
    empty_revert(rpc, gate, sender, packet[:-32])


def run(rpc, profile, spec, code):
    """Use one fresh local chain. Revert checks cover both RPC errors and mined rollback."""
    test = spec["tests"]["two"]
    steps = [Step.load(s, test["latest"]) for s in test["steps"]]
    check([s.height for s in steps] == [296, 304], "unexpected fixture route")
    prefix = verified(HERE / "fixtures" / "weights-07.bin", WEIGHTS)
    check(all(keccak(prefix) == s.claim[64:96] for s in steps), "wrong cumulative weight hash")
    users = rpc("eth_accounts")
    tally = Counter()

    def send(data, sender, to=None, *, success=True):
        check(len(data) <= 125000, "input cap")
        tx = {"from": users[sender], "gas": hex(16_000_000), "data": "0x" + data.hex()}
        if to:
            tx["to"] = to
        txid = rpc("eth_sendTransaction", tx)
        deadline = time.monotonic() + 15
        while (receipt := rpc("eth_getTransactionReceipt", txid)) is None:
            check(time.monotonic() < deadline, "missing receipt")
            time.sleep(0.02)
        check(receipt["transactionHash"] == txid and receipt["from"] == users[sender], "wrong receipt")
        check(int(receipt["status"], 16) == success and int(receipt["gasUsed"], 16) < 16_000_000,
              ("receipt status or gas", txid))
        return receipt

    def deploy(data, sender, to=None):
        if to is None:
            receipt = send(data, sender)
        else:
            receipt = install_page(rpc, to, users[sender], data, spec["depth"], lambda: send(data, sender, to))
            tally["checked program pages"] += 1
        return receipt["contractAddress"], int(receipt["gasUsed"], 16)

    addresses, setup = install(profile, spec, code, deploy)
    gate = addresses["Burst"]
    check(setup == test["setup"], "installation gas changed")

    def read(signature, arg=b""):
        tx = {"to": gate, "from": users[2], "data": "0x" + (selector(signature) + arg).hex()}
        return raw(rpc("eth_call", tx, "latest"))

    model = Model(read("domain()"), {s.root: 0 for s in steps})
    installation(rpc, addresses, profile, read)
    check(model.domain != ZERO, "empty domain")
    check_state(read, model)

    def refuse(signature, arg, reason):
        expect_error(lambda: read(signature, arg), reason)
        tally["rejected calls"] += 1
        if signature == ATOMIC:
            receipt = send(selector(signature) + arg, 2, gate, success=False)
            check(not receipt["logs"], "failed atomic read emitted events")
            check_state(read, model)
            tally["mined rollbacks"] += 1

    def weight(index, table=prefix):
        return encode(["bytes", "uint32"], [table, index])

    def opened(step, opening, *, latest=True, age=0):
        got = read(OPEN, read_args(step, opening, latest=latest, age=age))
        check(got == encode(["bytes"], [opening.value]), ("wrong opening", step.height, opening.key.hex()))
        tally["authenticated reads"] += 1

    refuse(WEIGHT, weight(0), "Mismatch")
    for i, step in enumerate(steps):
        present, missing, finality = openings(step.height)
        other = steps[1 - i]
        wrong_block = openings(other.height)[0]
        wrong_key = Opening(NEIGHBOR, present.proof, b"")
        incomplete = Opening(NEIGHBOR, missing.proof[:-1], b"")
        refuse(OPEN, read_args(step, present), "InvalidProof")
        identifier = model.identifier(step)
        tally["preparation refusals"] += check_preparation(rpc, addresses, users[2], step)
        check_state(read, model)
        check_record(rpc, addresses, users[2], step)
        receipt = send(step.first, i, gate)
        check_record(rpc, addresses, users[2], step, receipt)
        tally["checked opening records"] += 1
        event(receipt, gate, [PREPARED, identifier, step.claim[:32], raw(users[i]).rjust(32, b"\0")], b"")
        model.pending[identifier] = True
        args = preview_args(step)
        check(read(PREVIEW, args) == word(1), "unexpected preview")
        expect_error(lambda: read(PREVIEW, ZERO + args[32:]), "InvalidPins")
        tally["verified proof previews"] += 1
        tally["matched module replies"] += replay_modules(rpc, addresses, users[2], args)
        tally["terminal configuration matches"] += 1
        tally["verified module refusals"] += check_previews(rpc, addresses, users[2], args)
        check_state(read, model)
        refuse(OPEN, read_args(step, present, latest=False), "InvalidProof")
        refuse(ATOMIC, atomic(step, present, root=other.root), "InvalidProof")
        refuse(ATOMIC, atomic(step, present, age=1), "InvalidProof")
        refuse(ATOMIC, atomic(step, wrong_block), "WrongBlock")
        refuse(ATOMIC, atomic(step, wrong_key), "WrongKey")
        refuse(ATOMIC, atomic(step, incomplete), "InvalidProof")

        # eth_call exposes the return bytes. Only a mined transaction can
        # demonstrate publication and the event emitted after a sender change.
        for item in (present, missing, finality):
            check(read(ATOMIC, atomic(step, item)) == encode(["bytes"], [item.value]), "atomic result")
            tally["atomic previews"] += 1
        check_state(read, model)
        chosen = missing if i else present
        receipt = send(selector(ATOMIC) + atomic(step, chosen), 2, gate)
        table, weights = step.claim[32:64], step.claim[64:96]
        event(receipt, gate, [FINALIZED, identifier, step.root, step.state[64:96]],
              encode(["uint64", "bytes32", "bytes32", "address"], [step.height, table, weights, users[2]]))
        model.pending[identifier] = False
        model.accepted = identifier
        model.table, model.weights, model.state = table, weights, step.state
        model.depth += 1
        model.published[step.root] = step.native_ms
        tally["atomic publications"] += 1
        check_state(read, model)
        for item in (present, missing, finality):
            opened(step, item)
            opened(step, item, latest=False, age=-1)
        refuse(OPEN, read_args(step, present, age=1), "Early")
        refuse(OPEN, read_args(step, wrong_key), "WrongKey")
        refuse(OPEN, read_args(step, wrong_block), "WrongBlock")
        refuse(OPEN, read_args(step, incomplete), "InvalidProof")
        if not i:
            check_opening_formats(rpc, gate, users[2], read, step, present, missing)
            empty_revert(rpc, gate, users[2], selector(WEIGHT) + weight(0), 1)
            empty_revert(rpc, gate, users[2], selector(WEIGHT) + weight(0)[:-32])
        for seat, amount in ((0, 646980), (1, 470355), (7, 1246563), (4095, 616365)):
            check(read(WEIGHT, weight(seat)) == word(amount), ("seat weight", seat))
            tally["weight reads"] += 1
        refuse(WEIGHT, weight(4096), "Mismatch")
        refuse(WEIGHT, weight(1, prefix[:-1]), "Mismatch")
        refuse(WEIGHT, weight(1, prefix[:-1] + bytes([prefix[-1] ^ 1])), "Mismatch")
        check_state(read, model)

    prior = steps[0]
    for item in openings(prior.height):
        opened(prior, item, latest=False)
        refuse(OPEN, read_args(prior, item), "InvalidProof")
        refuse(OPEN, read_args(prior, item, latest=False, age=1), "Early")
    check_state(read, model)
    check(read("latest()") == raw(test["latest"]), "wrong terminal state")
    return tally


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    profile = parser.parse_args().profile
    spec, code = build(profile, current=True)
    with local() as rpc:
        print(profile, dict(run(rpc, profile, spec, code)))


if __name__ == "__main__":
    main()
