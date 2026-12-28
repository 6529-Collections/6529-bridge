"""Encode existing public Validator evidence for the offline native replay.

The transport needs neither an account grant nor a second signature.
The application must trust its own genesis and activated schedule roots.
The shorter protocol clock is an explicit opt-in. A local wall-clock speedup
never changes the native timestamp or the slot used for a roster transition.
"""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from .sepolia import raw

STATE = "(bytes32,uint32,uint64,uint64,uint64," + "bytes32," * 8 + "uint64,bytes32,bytes32,bytes32)"
START = f"(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes,{STATE})"
FRAME = f"(bytes,{STATE},bytes,bytes,bytes[],(bytes32,bytes)[])"
ENTRY = "(bytes32,bool,bool,bytes32,bytes,bytes,uint64)"
POINT = "(uint64,bytes32)"
FFG = f"(uint8,{POINT},{POINT},{POINT},uint64,uint64,uint64)"
FIRST_DAY = 20746
DAY_MS = 86_400_000
FIX_MS = 79_200_000  # 22:00 UTC on both schedules
DEFAULT_SLOT_MS = 300_000
STOCK_SLOT_MS = 30_000
SLOT_MS = (DEFAULT_SLOT_MS, STOCK_SLOT_MS)
STOCK_RELEASE = bytes.fromhex("5c1569e4e8aeb896b7b0529bcfa6c7f51ae2126b3ed839062b54c104c93f561f")
STOCK_PIN = bytes.fromhex("ccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427")


def slots_per_day(slot_ms=DEFAULT_SLOT_MS):
    check(type(slot_ms) is int and slot_ms in SLOT_MS, "unsupported native clock")
    return DAY_MS // slot_ms


def state(word_string):
    data = raw(word_string)
    layout = ["bytes32", STATE]
    tag, fields = decode(layout, data)
    check(tag == keccak(b"6529.State.v2") and encode(layout, [tag, fields]) == data, "wrong state commitment")
    return fields


def start(profile, *, slot_ms=DEFAULT_SLOT_MS):
    slots = slots_per_day(slot_ms)
    fix = FIX_MS // slot_ms
    rules = profile["schedule"]
    check(len(rules) == 18, "wrong release length")
    for i, r in enumerate(rules):
        expected = dict(version=i+1, activationSlot=i*slots, activationEpoch=i*(slots//8), day=FIRST_DAY+i,
                        slotMs=slot_ms, epochMs=slot_ms*8, slotsPerEpoch=8, slotsPerDay=slots,
                        committeeCap=200, maxCommitteesPerSlot=16, voteInclusionEpochs=2,
                        finalityNum=2, finalityDen=3, floorNum=1, floorDen=2,
                        proposerWindowEpochs=4 if i >= 2 else 0, fixSlotOffsetInDay=fix)
        if slot_ms == STOCK_SLOT_MS:
            expected.update(epochsPerDay=slots//8, fixEpochOffsetInDay=fix//8,
                            rosterFixMs=FIX_MS, startMs=(FIRST_DAY+i)*DAY_MS,
                            blockSendMs=7500, voteDeadlineMs=17000, backupDelayAtEpochStartMs=0,
                            backupDelayMs=10500 if i >= 3 else 0)
        check(all(type(r.get(k)) is int and r[k] == v for k, v in expected.items()),
              "unsupported rule parameters")
    release = raw(profile["releaseSha256"])
    check((release == STOCK_RELEASE) == (slot_ms == STOCK_SLOT_MS), "release does not match native clock")
    fields = state(profile["anchorState"])
    check(fields[0] == raw(profile["network"]) and fields[3] == FIRST_DAY * DAY_MS, "wrong network or time")
    initial = (raw(profile["genesisFilesRoot"]), raw(profile["activationId"]), raw(profile["anchorRoot"]),
               release, tuple(raw(r["activatedRoot"]) for r in rules), raw(profile["anchorHeader"]), fields)
    if slot_ms == STOCK_SLOT_MS:
        # Mirror ClockRelay's fixed test bootstrap. The sender cannot select its own anchor.
        check(pin(initial) == STOCK_PIN, "different stock bootstrap")
    return initial


def pin(initial):
    return keccak(encode([START], [initial]))


def entries(roster):
    return [(raw(e["account"]), e["active"], e["first"], raw(e["keyId"]), raw(e["pubkey"]),
             raw(e["uncompressed"]), e["weight"]) for e in roster["entries"]]


def frame(row):
    txs = [(raw(t["id"]), raw(t["signatures"])) for t in row["txs"]]
    return (raw(row["raw"]), state(row["state"]), raw(row["randaoUncompressed"]),
            raw(row["proposalUncompressed"]), [raw(v["uncompressed"]) for v in row["votes"]], txs)


def matches(encoded, row):
    result, = decode([FFG], encoded)
    expected = (row["bits"], (row["prevJustifiedEpoch"], raw(row["prevJustifiedRoot"])),
                (row["justifiedEpoch"], raw(row["justifiedRoot"])),
                (row["finalizedEpoch"], raw(row["finalizedRoot"])),
                row["prevTargetWeight"], row["currTargetWeight"])
    check(result[:-1] == expected, f"finality mismatch at height {row['height']}")
    return result
