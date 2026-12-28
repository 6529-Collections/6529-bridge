"""Independent checks of a public indexed vote export, without signing.

The Python reader binds each message, position and leaf. Run the module's
command as well to verify each raw signature through pinned lean_xmss.
"""

from hashlib import sha256
import math

from eth_abi import encode
from eth_hash.auto import keccak

from checked_schedule import stock_population as stock
from finality.codec import h, number, raw
from reader.codec import array, check, parse
from tools.r19.shs_transition import (
    Binding, Block, Era, Pins, Point, VoteFields, native_digest, shs_message,
)

# Deterministic public stock_population and stock_votes outputs. The SHS
# manifest digests instead come from the caller for each fresh generation.
POPULATION = {
    1000: "afee6e7ac6a471099405e3ee6a3d30526cd2dc3585e40f4a578ee03b1d647cd3",
    2000: "86a304bc4c1ee252f8733b9ab45a068f0d70747de258a3428c31636e4c4b32b2",
    4096: "805f38c459b90f85ed186b2f67326010ddcdd41423c15a5776fd0ea12e5f1c9f",
}
POSITIONS = {
    1000: "1c1f7b365eb083a0b7e45087140140a659a73695e122f4d128b62fc811ed5c4d",
    2000: "66d16cd92b585e29f7a1a1ced9b30a54ac688cf8826713c8c594ad91a0fef08f",
    4096: "459b301709e947923d1b1153ee09d3928251b3c4e7094c70bf93e4124dc3d4f6",
}
VOTES = {
    1000: "ecc0e663007f87f38e439bed816f6e71df327464d3eede83c4aed4a55756f43d",
    2000: "a7f9eea1f2cc5b497f31df90a8c9b65e6579dcc1ae7c0bf35d584166175ac9b1",
    4096: "820821cd8343372dcee4bcf4225cd8ef4e04c10e826c9ca3e770e271e5156eb5",
}
FIRST, DAY, SLOTS = 3208, 20747, 8
GRANT, RECORD = 136, 2352


def checked(path, pin, limit=2_000_000):
    with path.open("rb") as source:
        data = source.read(limit + 1)
    check(len(data) <= limit and sha256(data).hexdigest() == pin, f"size or SHA-256 mismatch for {path.name}")
    return data


def load_stock(population, n):
    check(n in POPULATION, "unsupported roster")
    name = f"{n}.json"
    doc = parse(checked(population / name, POPULATION[n]))
    pos = parse(checked(population / "positions" / name, POSITIONS[n]))
    doc["positions"] = pos.pop("positions")
    check(all(doc[k] == v for k, v in pos.items()), "different position header")
    packed = stock.validate(doc, n)
    check(checked(population / f"{n}.bin", doc["packedSha256"]) == packed, "different packed entries")
    return doc, packed


def _match(actual, expected):
    for key, value in expected.items():
        check(type(actual.get(key)) is type(value) and actual[key] == value, f"different {key}")


def _summary(actual, expected, timings):
    check(actual.keys() == expected.keys() | set(timings), "unexpected manifest fields")
    _match(actual, expected)
    for field in timings:
        value = actual[field]
        check(type(value) in (int, float) and math.isfinite(value) and value >= 0, "invalid timing")


def _chunks(data, size, count):
    check(len(data) == size * count, "wrong number of records")
    return [data[i:i + size] for i in range(0, len(data), size)]


def _configuration(net):
    activation = h("StockVotes.Activation.v1", net, FIRST)
    schedule = h("StockVotes.Schedule.v1", net, FIRST, SLOTS, 30000)
    binding = Binding(net, activation, schedule, FIRST, 1, 1)
    return Pins(h("StockVotes.Bootstrap.v1", net), net, activation, DAY * 86400000 - FIRST * 30000,
                30000, SLOTS, (Era(1, schedule, 0, 2),), FIRST + SLOTS + 1, binding, binding.commitment())


def _grants(pins, roster, entries, grants, seen):
    rows = []
    for entry, grant in zip(entries, grants, strict=True):
        key, public = entry[:32], grant[32:72]
        check(grant[:32] == key and any(public) and public not in seen, "invalid vote key assignment")
        seen.add(public)
        roles = [h("StockVotes.WithheldRole.v1", pins.network, roster, key, r) for r in (2, 3)]
        check(grant[72:] == b"".join(roles), "wrong withheld role commitment")
        rows.append(h("NativeShsGrant.v1", key, FIRST, SLOTS, keccak(public), *roles))
    # Include the domain in the ABI tuple. This puts the dynamic array at byte 160.
    return keccak(encode(["bytes32", "bytes32", "uint32", "bytes32", "bytes32[]"],
                         [keccak(b"6529.NativeShsDay.v1"), pins.config_pin, DAY, roster, rows]))


def _native(item, ids, expected, bls, slot):
    _match(item, dict(indices=ids, slot=slot["slot"], included=slot["included"],
                      digest="0x" + slot["nativeDigest"], first=len(expected),
                      delta=slot["activeWeight"], credited=slot["eligible"]))
    # The native counts are u16 values immediately before the 96-byte signature.
    data = raw(item["wire"], None)[-96 - len(ids) * 2:-96]
    counts = [number(x) for x in _chunks(data, 2, len(ids))]
    check(counts == [0 if i == bls["absent"] else 2 if i == bls["doubled"] else 1 for i in ids],
          "different BLS multiplicity")
    check(expected == sorted(i for i, c in zip(ids, counts, strict=True) if c), "different BLS voters")


def _record(row, index, leaf, public, message):
    check(number(row[:4]) == index, "wrong roster position")
    check(number(row[4:8]) == number(row[88:92]) == leaf, "wrong expected or physical leaf")
    check(row[8:48] == public and row[48:88] == message, "wrong key or vote message")


def validate(public, population, n, pin, *, votes=None, seen=None):
    """Check one manifest, all file pins and the signing policy. No signature verification here."""
    folder = public / str(n)
    signed = parse(checked(folder / "manifest.json", pin, 65536))
    doc, packed = load_stock(population, n)
    bls = parse(checked(votes / f"{n}.json", VOTES[n])) if votes is not None else None
    net, roster = raw(doc["network"]), raw(doc["root"])
    pins = _configuration(net)
    entries = _chunks(packed, 73, n)
    table = checked(folder / "grants.bin", signed["grantsSha256"], GRANT * n)
    grants = _chunks(table, GRANT, n)
    grant = _grants(pins, roster, entries, grants, set() if seen is None else seen)
    check(signed["grantPin"] == grant.hex(), "wrong canonical day grant")
    groups = [[i for committee in row for i in committee] for row in doc["committees"]]
    weight, omitted, missing_slot = min((number(entries[i][64:72]), i, FIRST + j)
                                       for j, ids in enumerate(groups[:-1]) for i in ids if entries[i][72] == 2)
    _match(signed["omitted"], dict(index=omitted, slot=missing_slot, weight=weight))

    def block(slot):
        return h("StockVotes.Block.v1", net, roster, slot)

    source, target = Point(400, block(3200)), Point(401, block(FIRST))
    seen_ids = set()
    count = total = timely = 0
    slots = array(signed["slots"], SLOTS, SLOTS)
    for leaf, (item, ids) in enumerate(zip(slots, groups, strict=True)):
        duty = FIRST + leaf
        inclusion = Block(pins.bootstrap, net, duty + 1, 1, pins.binding.full_schedule)
        voting = pins.select(inclusion, "vote", vote_slot=duty)
        vote = native_digest(voting, vote=VoteFields(block(duty), source, target, roster))
        expected = sorted(i for i in ids if i != omitted)
        wire = checked(folder / f"{duty}.bin", item["sha256"], len(expected) * RECORD)
        rows = _chunks(wire, RECORD, len(expected))
        delta = eligible = 0
        for i, row in zip(expected, rows, strict=True):
            check(i not in seen_ids, "repeated position")
            seen_ids.add(i)
            message = shs_message(pins.config_pin, grant, "vote", duty, entries[i][:32], leaf, vote)
            _record(row, i, leaf, grants[i][32:72], message)
            if entries[i][72] == 2:
                delta += number(entries[i][64:72])
                eligible += 1
        total += delta
        count += eligible
        if leaf < SLOTS - 1:
            timely = total
        _summary(item, dict(slot=duty, included=duty + 1, leaf=leaf, head=block(duty).hex(),
                            nativeDigest=vote.hex(), due=len(ids), signed=len(rows), eligible=eligible,
                            activeWeight=delta, cumulativeActiveWeight=total, signatureBytes=len(rows) * 2264,
                            wireBytes=len(wire), sha256=sha256(wire).hexdigest()), ("signMs", "verifyMs"))
        if bls is not None:
            _native(bls["items"][leaf], ids, expected, bls, item)
    check(seen_ids == set(range(n)) - {omitted} and total + weight == doc["x"], "different participation")
    minimum = doc["minimumVote"]
    if bls is not None:
        _match(bls, dict(synthetic=True, absent=omitted, absentWeight=weight, first=n-1, credited=count,
                         root=doc["root"], network=doc["network"], total=total, timely=timely, late=total-timely,
                         minimumVote=minimum, justifiedBefore=timely >= minimum, justifiedAfter=total >= minimum))
    _summary(signed, dict(
        synthetic=True, keys=n, oracleSha256=POPULATION[n], day=DAY, network=net.hex(), roster=roster.hex(),
        activation=pins.activation.hex(), schedule=pins.binding.full_schedule.hex(), cutoverSlot=FIRST,
        domainVersion=1, suiteId=1, sourceEpoch=400, sourceRoot=source.root.hex(), targetEpoch=401,
        targetRoot=target.root.hex(), configPin=pins.config_pin.hex(), firstSlot=FIRST, slotCount=SLOTS,
        grantPin=grant.hex(), grantsSha256=sha256(table).hexdigest(), workerThreads=2, w=doc["w"],
        x=doc["x"], f=doc["f"], minimumVote=minimum, omitted=dict(index=omitted, slot=missing_slot, weight=weight),
        votes=n-1, signatureBytes=(n-1)*2264, wireBytes=(n-1)*RECORD, timelyWeight=timely,
        timelyJustified=timely >= minimum, afterLate=total, afterLateJustified=total >= minimum, slots=slots,
    ), ("keyMs", "grantMs", "signMs", "verifyMs"))
    return signed
