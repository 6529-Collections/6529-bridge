"""Check fixed packet formats and error provenance on the local pinned verifier."""
from eth_abi import decode, encode
from eth_hash.auto import keccak

from .compile_lab import check
from .replay import selector
from .state_machine import ZERO, event, expect_error, raw, word

PREVIEW = "verifyStage3(bytes32,bytes32,bytes32,uint256,uint256,bytes)"
TYPES = ["bytes32"] * 3 + ["uint256", "uint256", "bytes"]
KECCAK = "P128KeccakGkrModule"
AIR = "P128Stage3AirModule"
# P128KeccakGkrModule's wire format uses 876 big-endian 16-byte words.
# After the first word come two rounds, then a 44-word batch and 25 final words.
# Keep the individual sections from the native wire even for equal-size groups.
ROUND = ((30, 48, 20, 25), (24, 64, 25, 5, 5), (36, 96, 25))
GROUPS = ((1,), *ROUND, *ROUND, (12, 32), (25,))
NONCANONICAL = bytes.fromhex("fffffffffffffffffffffff700000001")


def preview_cases(args):
    """Keep the ABI valid. Each example changes one field in a known packet."""
    values = list(decode(TYPES, args))
    proof = values[-1]
    check(encode(TYPES, values) == args and len(proof) > 30008, "unexpected preview encoding")

    def replace(index, val):
        row = values.copy()
        row[index] = val
        return encode(TYPES, row)

    for pin in (1, 2):
        yield f"missing pin {pin}", replace(pin, ZERO), "Burst", "InvalidPins"
    for half in (3, 4):
        yield f"oversize input {half}", replace(half, 1 << 192), "Burst", "InvalidFieldElement"
    yield "missing last section", replace(-1, proof[:30008]), "Burst", "InvalidProof"

    pos = 32
    for i, group in enumerate(GROUPS):
        for j, width in enumerate(group):
            sample = proof[:pos] + NONCANONICAL + proof[pos + 16:]
            yield f"encoding {i}.{j}", replace(-1, sample), KECCAK, "InvalidFieldElement"
            pos += width * 16
        if i in (1, 2, 3, 8):
            # Known incomplete packets with the last word of one group zero-filled.
            sample = proof[:pos - 16] + bytes(16) + proof[pos:]
            check(sample != proof, "fixture already zero")
            yield f"omission {i}", replace(-1, sample), KECCAK, "InvalidProof"
    check(pos == 14048, "Keccak section width")
    for offset in (27736, 30008 - 16):
        sample = proof[:offset] + NONCANONICAL + proof[offset + 16:]
        yield f"AIR encoding {offset}", replace(-1, sample), AIR, "InvalidFieldElement"


def check_origin(tree, addresses, module, reason):
    """Require the precise error at the leaf and the gate, including its propagation."""
    check(tree["to"] == addresses["Burst"], "unexpected gate")
    failure = tree
    while True:
        check(failure.get("error") and failure.get("output") == "0x" + selector(reason + "()").hex(),
              "unexpected failure result")
        children = [c for c in failure.get("calls", []) if c.get("error")]
        if not children:
            break
        call = "CALL" if module in ("Initial", "P128WhirModule") else "STATICCALL"
        check(len(children) == 1 and children[0]["type"] == call, "ambiguous module failure")
        failure = children[0]
    check(failure["to"] == addresses[module], f"wrong failing module for {module}")


def check_previews(rpc, addresses, sender, args):
    return check_cases(rpc, addresses, sender, selector(PREVIEW), preview_cases(args))


def check_cases(rpc, addresses, sender, method, cases):
    count = 0
    for label, packet, module, reason in cases:
        req = {"from": sender, "to": addresses["Burst"], "data": "0x" + (method + packet).hex()}
        try:
            expect_error(lambda: rpc("eth_call", req, "latest"), reason)
            tree = rpc("debug_traceCall", req, "latest", {"tracer": "callTracer"})
            check(tree["input"] == req["data"], "different calldata")
            check_origin(tree, addresses, module, reason)
        except (ValueError, AssertionError) as exc:
            raise AssertionError(label) from exc
        count += 1
    return count


CONTEXT = "(bytes32,bytes32,bytes32,bytes32)"
PREPARE = [f"(bytes,bytes,bytes,{CONTEXT}[32])", "bytes[]", "bytes32[]", "bytes", "bytes"]
ADVANCE = ["bytes", CONTEXT, "bytes", "bytes", "bytes32", "bytes", "bytes"]


def enrollment_cases(row):
    (roster, grant, prefix, groups), packets, hints, frame, evidence = row
    check(len(prefix) == 1184 and len(packets) == 1 and len(hints) == 2, "registration wire")
    for name, value in (("short table", prefix[:-1]), ("missing commitment", ZERO + prefix[32:]),
                        ("missing group", prefix[:32] + ZERO + prefix[64:]),
                        ("missing subtotal", prefix[:1056] + bytes(4) + prefix[1060:]),
                        ("decreasing total", prefix[:-4] + prefix[-8:-4]),
                        ("above total", prefix[:-4] + bytes.fromhex("ffffffff")),
                        ("below total", prefix[:-4] + (int.from_bytes(prefix[-4:], "big") - 1).to_bytes(4, "big"))):
        yield name, [(roster, grant, value, groups), *row[1:]], "RosterLite", "WrongWeights"
    yield "swapped records", [(grant, roster, prefix, groups), *row[1:]], "RosterLite", "WrongKey"
    yield "unordered groups", [(roster, grant, prefix, groups[::-1]), *row[1:]], "RosterLite", "WrongRoster"
    yield "no packets", [row[0], [], hints, frame, evidence], "Burst", "Mismatch"
    yield "missing hint", [row[0], packets, hints[:1], frame, evidence], "Burst", "Mismatch"
    yield "wrong assignment", [row[0], packets, hints[::-1], frame, evidence], "Burst", "Mismatch"


def continuation_cases(row):
    prior, context, prefix, packet, hint, frame, evidence = row
    check(len(prior) == 584 and len(prefix) == 96, "continuation wire")
    for name, index, value in (
        ("short predecessor", 0, prior[:-1]), ("another predecessor", 0, bytes(len(prior))),
        ("missing roster", 1, [ZERO, *context[1:]]), ("missing grant", 1, [context[0], ZERO, *context[2:]]),
        ("short prefix", 2, prefix[:-1]), ("missing weights", 2, ZERO + prefix[32:]),
        ("short packet", 3, packet[:13]), ("packet version", 3, bytes(4) + packet[4:]),
        ("over size limit", 3, packet[:4] + bytes.fromhex("ffffff") + packet[7:]),
        ("unaligned size", 3, packet[:6] + bytes([packet[6] + 1]) + packet[7:]),
        ("missing hint", 4, ZERO),
    ):
        yield name, [*row[:index], value, *row[index+1:]], "Burst", "Mismatch"


def state_packets(proof, key):
    """StateProof v1 field boundaries shared by registration and application records."""
    value = 503 + len(key)
    size = int.from_bytes(proof[value + 1:value + 5], "big")
    terminal = value + 5 + size
    check(proof[503:value] == key and proof[value] == 1 and proof[terminal + 2:terminal + 4] == b"\x01\x00",
          "expected a member opening")
    yield proof[:457], "InvalidProof"
    yield ZERO[:6] + proof[6:], "InvalidProof"
    yield proof[:6] + ZERO + proof[38:], "WrongBlock"
    yield proof[:502], "InvalidProof"
    yield proof[:458] + b"\x00" + proof[459:], "InvalidProof"
    yield proof[:467] + ZERO + proof[499:], "InvalidProof"
    yield proof[:value + 40], "InvalidProof"
    yield proof[:499] + bytes(4) + proof[503:], "WrongKey"
    yield proof[:503] + bytes(len(key)) + proof[value:], "WrongKey"
    yield proof[:value] + b"\x02" + proof[value + 1:], "InvalidProof"
    for n in (3, 4097):
        yield proof[:value + 1] + n.to_bytes(4, "big") + proof[value + 5:], "InvalidProof"
    yield proof[:terminal + 39], "InvalidProof"
    yield proof[:value + 5] + bytes(2) + proof[value + 7:], "InvalidProof"
    for depth, kind, other in ((257, 1, 0), (3, 0, 0), (3, 4, 0), (3, 2, 0), (3, 1, 1)):
        yield (proof[:terminal] + depth.to_bytes(2, "big") + bytes([kind, other])
               + proof[terminal + 4:]), "InvalidProof"
    yield proof[:terminal + 4] + bytes(36), "InvalidProof"


def check_roster(rpc, target, sender, row, claim):
    """Match the prospective roster and the ordered public inputs to the gate."""
    enrollment, _, hints = row
    method = selector("preview(" + PREPARE[0] + ")")

    def packet(fields):
        return method + encode(PREPARE[:1], [fields])

    def call(fields):
        return module_call(rpc, target, sender, packet(fields))

    reply = call(enrollment)
    node, top, table, roster, grant, opening, total, inputs = decode(
        ["bytes32"] * 6 + ["uint64", "bytes32[34]"], reply)
    prefix, groups = enrollment[2:]
    pages = prefix[:32] + keccak(prefix[32:1056]) + word(total)
    check(table == claim[32:64] and prefix[:32] == claim[64:96] and total == 4030384128
          and keccak(roster + grant + opening + top + keccak(pages)) == claim[96:128],
          "prospective roster context")
    check(node == keccak(keccak(b"6529.AzDutyNode.v1") + hints[0]), "registration hint")
    previous = 0
    for i, (stake, seats, grants, heads) in enumerate(groups):
        indices = keccak(b"".join(word(n) for n in range(i * 128, (i + 1) * 128)))
        weights = prefix[32 + 32*i:64 + 32*i]
        end = int.from_bytes(prefix[1056 + 4*i:1060 + 4*i], "big")
        check(inputs[i] == keccak(keccak(b"6529.AzSeatPage.v1") + stake + seats + indices
                                  + weights + grants + heads + word(previous) + word(end)), "seat page")
        previous = end
    for i, digest in enumerate((grant, opening)):
        vector = keccak(b"".join(group[2 + i] for group in groups))
        check(inputs[32 + i] == keccak(keccak(b"6529.AzRegVector.v1") + digest + vector), "grant vector")
    for i, family in enumerate(("0c17", "0c28")):
        key = bytes.fromhex(family) + (20747).to_bytes(4, "big")
        for proof, reason in state_packets(enrollment[i], key):
            candidate = list(enrollment)
            candidate[i] = proof
            expect_error(lambda: call(candidate), reason)
    empty_revert(rpc, target, sender, packet(enrollment), 1)
    empty_revert(rpc, target, sender, packet(enrollment)[:-32])


def check_reader(rpc, addresses, sender, preview, claim):
    """Check the actual reader request with and without its eight-word trailer."""
    req = {"from": sender, "to": addresses["Burst"], "data": "0x" + preview.hex()}
    tree = rpc("debug_traceCall", req, "latest", {"tracer": "callTracer"})
    reader = addresses["Trial"]
    helper = addresses["RosterLite"]
    child, = [c for c in tree["calls"] if c["to"] == reader]
    data = raw(child["input"])
    body, tail = data[:-256], data[-256:]
    check(child["type"] == "STATICCALL" and raw(child["output"]) == claim[128:]
          and tail[:32] == encode(["address"], [helper]) and keccak(tail[32:160] + keccak(tail[160:])) == claim[96:128],
          "reader handoff")
    check(module_call(rpc, helper, sender, body) == keccak(body[4:]), "reader ABI digest")
    expect_error(lambda: module_call(rpc, helper, sender, body + ZERO), "WrongAssignment")
    expect_error(lambda: module_call(rpc, reader, sender, body + ZERO + tail[32:]), "BadSequence")
    for pos in range(32, 256, 32):
        packet = body + tail[:pos] + ZERO + tail[pos + 32:]
        expect_error(lambda: module_call(rpc, reader, sender, packet), "BadSeat")
    for target, packet in ((helper, body), (reader, data)):
        empty_revert(rpc, target, sender, packet, 1)
        empty_revert(rpc, target, sender, packet[:4])


def check_preparation(rpc, addresses, sender, step):
    initial = step.height == 296
    name, types = ("prepare", PREPARE) if initial else ("advance", ADVANCE)
    method = selector(name + "(" + ",".join(types) + ")")
    row = decode(types, step.first[4:])
    check(step.first == method + encode(types, row), "noncanonical preparation")
    # The read-only entrypoints must produce the same complete claim as the
    # independent report decoder before any record or candidate is stored.
    view = "inspect" if initial else "follow"
    preview = selector(view + "(" + ",".join(types[:-2]) + ")") + encode(types[:-2], row[:-2])
    gate = addresses["Burst"]
    check(module_call(rpc, gate, sender, preview) == step.claim, "wrong prospective claim")
    if initial:
        check_roster(rpc, addresses["RosterLite"], sender, row[:-2], step.claim)
    check_reader(rpc, addresses, sender, preview, step.claim)
    for request in (preview, step.first):
        empty_revert(rpc, gate, sender, request[:4])
        empty_revert(rpc, gate, sender, request[:-32])
        empty_revert(rpc, gate, sender, request, 1)
    cases = list(enrollment_cases(row) if initial else continuation_cases(row))
    frame, evidence = row[-2:]
    check(frame and evidence, "missing fixture opening")
    cases.append(("missing frame", [*row[:-2], b"", evidence], "Burst", "Mismatch"))
    module = "Initial" if initial else "P128WhirModule"
    cases.append(("short frame", [*row[:-2], frame[:-1], evidence], module, "InvalidProof"))
    encoded = ((label, encode(types, args), origin, reason) for label, args, origin, reason in cases)
    return check_cases(rpc, addresses, sender, method, encoded)


def empty_revert(rpc, target, sender, data, value=0):
    """Require a local, selector-free rejection from the dispatcher or packet reader."""
    local_revert(rpc, target, sender, data, value, "0x")


def local_revert(rpc, target, sender, data, value, expected):
    """Both RPC views must agree on the exact return bytes and a local REVERT."""
    req = {"to": target, "from": sender, "data": "0x" + data.hex(), "value": hex(value)}
    try:
        rpc("eth_call", req, "latest")
    except ValueError as exc:
        error = exc.args[0]
        if not isinstance(error, dict) or error.get("code") != 3 or error.get("data") != expected:
            raise
    else:
        raise AssertionError("expected ABI refusal")
    log = rpc("debug_traceCall", req, "latest", {"disableStack": True, "disableMemory": True,
                                                  "disableStorage": True})
    check(log["failed"] and log["returnValue"] == expected and log["structLogs"][-1]["op"] == "REVERT"
          and all(step["depth"] == 1 for step in log["structLogs"]), "not a local ABI refusal")


def module_call(rpc, target, sender, data):
    request = {"to": target, "from": sender, "data": "0x" + data.hex()}
    return raw(rpc("eth_call", request, "latest"))


def check_offsets(rpc, target, sender, packet, *indices, memory_index=None):
    """Every dynamic argument needs an in-range offset, length word and payload."""
    for index in indices:
        head = 4 + 32 * index
        size = 4 + int.from_bytes(packet[head:head + 32], "big")
        check(size + 32 <= len(packet), "offset fixture")
        for loc in (head, size):
            # Solidity allocates a memory argument before copying its payload.
            # A size above the allocator limit gives Panic(0x41). Offsets and
            # calldata-only lengths use the dispatcher's empty revert.
            bad = packet[:loc] + word(1 << 64) + packet[loc + 32:]
            if index == memory_index and loc == size:
                local_revert(rpc, target, sender, bad, 0, "0x" + (selector("Panic(uint256)") + word(0x41)).hex())
            else:
                empty_revert(rpc, target, sender, bad)


def install_page(rpc, target, sender, data, depth, submit):
    """Check each page against the pinned install packet before and after mining."""
    method = selector("install(uint256,bytes,bytes32[])")
    types = ["uint256", "bytes", "bytes32[]"]
    index, hashes, path = decode(types, data[4:])
    check(data == method + encode(types, [index, hashes, path]), "page ABI")
    count = 1 << (depth - 9)
    check(index < count and len(hashes) == 16384 and len(path) == depth - 9, "page dimensions")

    def call(packet):
        return module_call(rpc, target, sender, packet)

    lookup = selector("fixedPage(uint256)") + word(index)
    check(call(selector("PAGE_BITS()")) == word(depth) and call(lookup) == ZERO, "page already installed")
    if index == 0:
        for row in ((count, hashes, path), (0, hashes[:-1], path), (0, hashes, (*path, ZERO)),
                    (0, hashes[32:] + hashes[:32], path)):
            packet = method + encode(types, row)
            expect_error(lambda: call(packet), "InvalidProof")
        empty_revert(rpc, target, sender, data, 1)
        empty_revert(rpc, target, sender, data[:-32])
        check_offsets(rpc, target, sender, data, 1, 2)
        empty_revert(rpc, target, sender, lookup, 1)
        empty_revert(rpc, target, sender, selector("PAGE_BITS()"), 1)
        check(call(lookup) == ZERO, "page visible before install")

    receipt = submit()
    address, = decode(["address"], call(lookup))
    check(raw(rpc("eth_getCode", address, "latest")) == b"\x00" + hashes, "wrong installed page")
    nodes = [hashes[i:i+32] for i in range(0, len(hashes), 32)]
    while len(nodes) > 1:
        nodes = [keccak(a + b) for a, b in zip(nodes[::2], nodes[1::2], strict=True)]
    event(receipt, target, [keccak(b"Ready(uint256,address,bytes32)"), word(index)],
          encode(["address", "bytes32"], [address, nodes[0]]))
    expect_error(lambda: call(data), "InvalidProof")
    return receipt


def check_record(rpc, addresses, sender, step, receipt=None):
    """A direct preview is transient. Preparation stores exactly one opening ID."""
    initial = step.height == 296
    target = addresses["Initial" if initial else "P128WhirModule"]
    frame, evidence = decode(PREPARE if initial else ADVANCE, step.first[4:])[-2:]
    method = selector("record(bytes,bytes)")
    frame_id = keccak(frame)
    size = 24 if initial else 17
    check(len(frame) == 128 + 68 * size, "wrong staged frame")

    def record(body, proof):
        return method + encode(["bytes", "bytes"], [body, proof])

    def call(data):
        return module_call(rpc, target, sender, data)

    opened = selector("opened(bytes32)") + frame_id
    packet = record(frame, evidence)
    if receipt is not None:
        event(receipt, target, [keccak(b"Recorded(bytes32,uint256)"), frame_id], word(size))
        check(call(opened) == word(1), "recorded ID missing")
        expect_error(lambda: call(packet), "AlreadyRecorded")
        return

    check(call(opened) == ZERO and call(packet) == frame_id, "record preview")
    for body, proof in ((b"", evidence), (frame + bytes(68), evidence),
                        (frame, evidence[:-32]), (frame, evidence + ZERO)):
        expect_error(lambda: call(record(body, proof)), "InvalidProof")
    # The frame header contains three roots followed by strictly increasing BE32 indices.
    empty_revert(rpc, target, sender, record(frame[:100] + frame[96:100] + frame[104:], evidence))
    if initial:
        empty_revert(rpc, target, sender, record(frame[:96] + bytes.fromhex("10000000") + frame[100:], evidence))
    for data in (b"", selector(PREVIEW), method, packet[:-32]):
        empty_revert(rpc, target, sender, data)
    empty_revert(rpc, target, sender, packet, 1)
    check_offsets(rpc, target, sender, packet, 0, 1, memory_index=0)
    empty_revert(rpc, target, sender, opened, 1)
    check(call(opened) == ZERO, "record preview persisted")


WHIR = ["bytes32"] * 4 + ["uint256[]", "uint256[3]", "bytes"]
CONFIG = "(uint8,uint8,uint8[4],uint8[5],uint16[5],uint8,uint8,uint8)"


def check_terminal(rpc, target, sender, child, root, proof, air):
    """Compare the implicit and explicit public configuration calls to the gate."""
    state, evaluations, claims = decode(["bytes32", "uint256[23]", "uint256[3]"], air)
    tail = proof[30008:]
    fields = [state, root, proof[:32], proof[14056:14088], evaluations, claims, tail]
    method = selector("verifyWhir3Stage3(" + ",".join(WHIR) + ")")
    packet = method + encode(WHIR, fields)
    check(child["type"] == "STATICCALL" and not child.get("error")
          and raw(child["input"]) == packet and raw(child["output"]) == word(len(tail)), "terminal call")

    def call(data):
        return module_call(rpc, target, sender, data)

    explicit_types = [CONFIG, *WHIR]
    explicit = selector("verifyWhir3Config(" + ",".join(explicit_types) + ")")
    config, = decode([CONFIG], call(selector("stage3Config()")))
    encoded = explicit + encode(explicit_types, [config, *fields])
    check(call(packet) == call(encoded) == word(len(tail)), "terminal bytes consumed")
    # Both runtimes reject incompatible dimensions before reading the proof.
    for variables, width in ((19, config[1]), (26, config[1]), (23, 26), (23, 32)):
        other = (variables, width, *config[2:])
        request = explicit + encode(explicit_types, [other, *fields])
        expect_error(lambda: call(request), "InvalidProof")
    short = [*fields[:4], evaluations[:-1], claims, tail]
    expect_error(lambda: call(method + encode(WHIR, short)), "InvalidProof")
    extended = method + encode(WHIR, [*fields[:-1], tail + ZERO])
    expect_error(lambda: call(extended), "InvalidProof")
    for request in (method, packet[:-32], explicit, encoded[:-32]):
        empty_revert(rpc, target, sender, request)
    empty_revert(rpc, target, sender, packet, 1)
    empty_revert(rpc, target, sender, encoded, 1)
    # The inline config occupies 19 words. Its two fixed arrays have
    # different element widths, checked by the typed external decoder.
    check_offsets(rpc, target, sender, packet, 4, 8, memory_index=4)
    check_offsets(rpc, target, sender, encoded, 19 + 4, 19 + 8, memory_index=19 + 4)
    for index, width in ((0, 8), (2, 8), (6, 8), (11, 16), (18, 8)):
        loc = 4 + 32 * index
        empty_revert(rpc, target, sender, encoded[:loc] + word(1 << width) + encoded[loc + 32:])
    empty_revert(rpc, target, sender, selector("stage3Config()"), 1)
    empty_revert(rpc, target, sender, selector("omegaOfOrder(uint256)") + word(13), 1)


def check_gkr_format(rpc, target, sender, method, types, state, part):
    """Exercise both halves of packed words and the second round's group ends."""
    def reject(sample, reason):
        packet = method + encode(types, [state, sample])
        expect_error(lambda: module_call(rpc, target, sender, packet), reason)

    pos = 0
    for i, group in enumerate(GROUPS):
        for width in group:
            if width in (5, 25):
                # The existing gate examples check the first (high) 16-byte
                # scalar. The next scalar is the low half of the same word.
                reject(part[:pos + 16] + NONCANONICAL + part[pos + 32:], "InvalidFieldElement")
            pos += 16 * width
        if i in (4, 5, 6):
            sample = part[:pos - 16] + bytes(16) + part[pos:]
            check(sample != part, "fixture already zero")
            reject(sample, "InvalidProof")
    check(pos == len(part), "direct GKR packet size")


def replay_modules(rpc, addresses, sender, args):
    """Check the public ABI against the actual successful nested calls."""
    req = {"from": sender, "to": addresses["Burst"], "data": "0x" + (selector(PREVIEW) + args).hex()}
    tree = rpc("debug_traceCall", req, "latest", {"tracer": "callTracer"})
    check(not tree.get("error") and tree["input"] == req["data"], "preview failed")
    proof = decode(TYPES, args)[-1]
    check_offsets(rpc, addresses["Burst"], sender, selector(PREVIEW) + args, 5)
    replies = {}
    rows = (
        (KECCAK, "verifyGkr", ["bytes32", "bytes"], proof[32:14048], 57),
        ("P128LogUpGkrModule", "verifyLogUpGkr", ["bytes32", "uint256", "uint256", "bytes"],
         proof[14088:27736], 29),
        (AIR, "verifyAir", ["uint256[89]", "bytes"], proof[27736:30008], 27),
    )
    for module, fn, types, part, words in rows:
        target = addresses[module]
        child, = [c for c in tree["calls"] if c["to"] == target]
        data = raw(child["input"])
        method = selector(fn + "(" + ",".join(types) + ")")
        fields = decode(types, data[4:])
        check(child["type"] == "STATICCALL" and not child.get("error") and fields[-1] == part
              and data == method + encode(types, fields), "module input mismatch")
        call = {"from": sender, "to": target, "data": child["input"]}
        result = rpc("eth_call", call, "latest")
        check(len(raw(result)) == words * 32 and result == child["output"], "module response mismatch")

        replies[module] = raw(result)
        # A nonzero value, missing selector, incorrect interface and truncated wire
        # must all fail before a caller can interpret any return data.
        # The last field is dynamic. End the request before its length or its last word.
        head = data[:-(32 + (len(part) + 31) // 32 * 32)]
        for packet in (b"", selector(PREVIEW), method, head, data[:-32]):
            empty_revert(rpc, target, sender, packet)
        empty_revert(rpc, target, sender, data, 1)
        check_offsets(rpc, target, sender, data, {KECCAK: 1, "P128LogUpGkrModule": 3, AIR: 89}[module])
        if module == KECCAK:
            check_gkr_format(rpc, target, sender, method, types, fields[0], part)
            for getter in ("GKR_BYTES()", "GKR_SCALARS()"):
                empty_revert(rpc, target, sender, selector(getter), 1)
        if fn == "verifyLogUpGkr":
            state, expected_sum, depth, _ = fields
            check((expected_sum, depth) == (0, 23), "LogUp profile")
            for total, width, body in ((1, 23, part), (0, 22, part), (0, 23, part[:-1])):
                empty_revert(rpc, target, sender, method + encode(types, [state, total, width, body]))
        if module == AIR:
            # Check the public input words and the actual typed replies
            # handed to AIR, including the dynamic LogUp point.
            air = fields[0]
            (point, num, den), state = decode(["(uint256[],uint256,uint256)", "bytes32"],
                                               replies["P128LogUpGkrModule"])
            check(b"".join(map(word, air[:5])) == state + args[32:160], "AIR public inputs")
            check(b"".join(map(word, air[8:64])) == replies[KECCAK][:-32], "AIR Keccak inputs")
            check(air[64:] == (*point, num, den), "AIR LogUp inputs")
            for body in (part[:-1], part + b"\x00"):
                packet = method + encode(types, [fields[0], body])
                expect_error(lambda: module_call(rpc, target, sender, packet), "InvalidProof")
            terminal, = [c for c in tree["calls"] if c["to"] in (addresses["Initial"], addresses["P128WhirModule"])]
            check_terminal(rpc, terminal["to"], sender, terminal, args[:32], proof, raw(result))
    return len(rows)
