"""Repack the sealed proofclock slot-2928 input for an independent compatibility check."""

import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from tools.r19 import compact
from tools.r19.native_relay import STOCK_SLOT_MS

from . import Index, Pin

VERIFIED = "03e7ca0a7f6edd218d0d71ed118d8f1ec8fe6d3c9177ff113e87d88334f91b75"
REPACKED = {
    "offsets": "71474fe032fb24e3500f55d8eb91bb3801eecc63e3f41001a662ed2c7463f0ac",
    "leaves": "f8128e7782e7f404b83ac190432954e2cc2eff473f88daa2fa647c316aae32e5",
    "slots": "9444babd2e0b5587e3c415fa02d60e3ce57c4294f70d6af459143d56f1d243ce",
}


def repack(source, work):
    data = (source / "verified.json").read_bytes()
    check(sha256(data).hexdigest() == VERIFIED, "different sealed proofclock prefix")
    tip = json.loads(data)
    rows = source / "evidence"
    check(
        sha256((rows / "records.jsonl").read_bytes()).hexdigest() == tip["recordList"],
        "different records",
    )
    b = compact.Builder(rows, rows, slot_ms=STOCK_SLOT_MS)
    (work / "tips").mkdir(parents=True)
    chunks = {s: bytearray() for s in ("blocks", "offsets", "slots", "leaves")}
    pins = []
    for h in range(1, tip["height"] + 1):
        r = b.row(h)
        block = (source / "archive/blocks" / f"{h}.bin").read_bytes()
        check(r["raw"] == compact.hx(block), "different row")
        chunks["offsets"].extend(len(chunks["blocks"]).to_bytes(8, "big"))
        chunks["slots"].extend(r["slot"].to_bytes(8, "big"))
        chunks["leaves"].extend(compact.leaf(r))
        chunks["blocks"].extend(len(block).to_bytes(8, "big") + block)
        if h in (127, tip["height"]):
            slot = r["slot"]
            fields = {k + "Sha256": sha256(chunks[k]).hexdigest() for k in REPACKED}
            fields.update(
                slot=slot,
                height=h,
                network=r["network"],
                genesisRoot=tip["genesisRoot"],
                slotMs=STOCK_SLOT_MS,
                head=r["root"],
                historySha256="0x" + sha256(chunks["blocks"]).hexdigest(),
            )
            if h == tip["height"]:
                check(
                    all(fields[k + "Sha256"] == v for k, v in REPACKED.items()),
                    "changed projection",
                )
                check(
                    slot == tip["actualSlot"]
                    and fields["historySha256"] == tip["historySha256"]
                    and fields["head"] == tip["head"],
                    "different sealed history",
                )
            payload = json.dumps(fields, sort_keys=True).encode()
            (work / "tips" / f"{slot}.json").write_bytes(payload)
            pins.append(Pin(slot, sha256(payload).hexdigest()))
    for k, packed in chunks.items():
        (work / f"{k}.bin").write_bytes(packed)
    return b, pins


def compare(source, work):
    b, pins = repack(Path(source), work)
    idx = Index.open(work, pins[-1], earlier=pins[:-1])
    saved = work / "index.bin"
    digest = idx.save(saved)
    second = Index.load(work, pins[-1], saved, digest)
    check(
        idx.slot(2518) == 2879
        and idx.slot(2519) == 2882
        and second.at_or_before(2880) == 2518,
        "skipped midnight",
    )
    for h in range(1, idx.height + 1):
        row = b.row(h)
        check(
            idx.slot(h) == row["slot"] and idx.at_or_before(row["slot"]) == h,
            "height mapping",
        )
        check(
            idx.root(h) == compact.raw(row["state"])[512:544],
            "different native prefix root",
        )
    openings = sha256()
    count = 0
    for end in (
        2563,
        1,
        2,
        3,
        4,
        5,
        7,
        8,
        9,
        17,
        33,
        127,
        128,
        129,
        255,
        511,
        512,
        513,
        1003,
        1024,
        2518,
        2519,
        2547,
    ):
        for start in sorted({0, end - 1, end // 2, end // 3, max(0, end - 24)}):
            expected = b.history(start, end)
            actual = idx.history_for(start, end, b.row(end)["state"])
            check(
                expected == actual == second.history(start, end),
                "different history encoding",
            )
            openings.update(actual)
            count += 1
    return {
        "height": idx.height,
        "slot": idx.pin.slot,
        "indexSha256": digest,
        "indexBytes": saved.stat().st_size,
        "proofs": count,
        "proofsSha256": openings.hexdigest(),
        "signedHistory": idx.tip["historySha256"],
        "verifiedSha256": VERIFIED,
    }
