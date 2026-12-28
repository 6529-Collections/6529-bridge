"""Read sealed, stock-clock native exports. No moving streams or node interaction."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from eth_hash.auto import keccak


NETWORK = "0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e"
GENESIS = "0x47696553d6ee42637a2a8df6f022a9d814684782d8dcaa68974c84432f51fe06"
RELEASE = "5c1569e4e8aeb896b7b0529bcfa6c7f51ae2126b3ed839062b54c104c93f561f"
FIRST_DAY = 20746
SLOT_MS = 30_000
ZERO = "0x" + "00" * 32


def check(ok, why):
    if not ok:
        raise ValueError(why)


def read(file):
    return json.loads(file.read_bytes())


def unhex(text):
    return bytes.fromhex(text.removeprefix("0x"))


def digest(data):
    return sha256(data).hexdigest()


def u64(n):
    return n.to_bytes(8, "big")


@dataclass
class History:
    rows: dict
    first: dict
    records: dict
    rosters: dict
    seal: dict

    @property
    def end(self):
        return self.rows[len(self.rows)]["slot"]


def check_record(row, rec, record_file):
    exact = (u64(rec["epoch"]) + u64(row["timeMs"]) + unhex(row["root"])
             + unhex(row["header"]) + unhex(row["state"]))
    check(record_file == exact and digest(exact) == rec["recordSha256"], "different native record bytes")


def state_fields(row, roster):
    ce = unhex(row["state"])
    check(len(ce) == 576 and keccak(ce) == unhex(row["stateCommitment"]), "different state commitment")
    words = [ce[i:i+32] for i in range(0, 576, 32)]
    check(words[0] == keccak(b"6529.State.v2") and words[1] == unhex(NETWORK)
          and words[12] == unhex(roster["root"]), "different roster or network")
    for index, key in enumerate(("rule", "height", "timeMs", "epoch"), 2):
        check(int.from_bytes(words[index], "big") == row[key], "state field mismatch " + key)
    row["next"] = "0x" + words[13].hex()
    row["effective"] = int.from_bytes(words[14], "big")


def check_header(row, raw):
    header = unhex(row["header"])
    check(raw[:4] == bytes.fromhex("41030001") and raw[4:] == header + unhex(row["body"])
          and header[:4] == bytes.fromhex("41010001") and header[4:36] == unhex(NETWORK)
          and header[36:40] == row["rule"].to_bytes(4, "big")
          and header[40:56] == u64(row["slot"]) + u64(row["height"])
          and header[56:88] == unhex(row["parent"]) and header[216:248] == unhex(row["stateCommitment"]),
          "different signed header")

    def word(n):
        return n.to_bytes(32, "big")

    fields = keccak(keccak(b"6529.BlockHeaderFields.v1") + header[4:36] + word(row["rule"])
                    + word(row["slot"]) + word(row["height"]) + header[56:120] + keccak(header[120:216])
                    + header[248:312] + word(int.from_bytes(header[312:316], "big"))
                    + word(int.from_bytes(header[316:318], "big")) + keccak(header[318:-96]))
    root = keccak(keccak(b"6529.BlockRoot.v1") + word(1) + header[216:248] + fields)
    check(root == unhex(row["root"]) and fields == unhex(row["fieldsHash"]), "block root mismatch")


def load(prefix: Path):
    archive, evidence = prefix / "archive", prefix / "evidence"
    verified = read(prefix / "verified.json")
    pins = (archive / "PIN-descendant.json").read_bytes()
    pin = json.loads(pins)
    meta = read(evidence / "summary.json")
    check(verified["pin"] == digest(pins) and all(verified[k] == v for k, v in pin.items()), "different seal")
    check(pin["slotMs"] == SLOT_MS and pin["name"] == "proofclock" and pin["genesisRoot"] == GENESIS
          and pin["releaseSha256"] == RELEASE and meta["network"] == NETWORK and meta["genesis"] == GENESIS,
          "expected stock proofclock")
    check(0 < pin["height"] <= meta["slot"] == verified["actualSlot"] < 18 * 2880
          and meta["readPortMatched"] is True and meta["reopenedMemoryStoreMatched"] is True,
          "incomplete native validation")
    for key in ("height", "head", "finalizedHeight", "finalizedRoot", "finalizedEpoch"):
        check(meta[key] == pin[key], "different " + key)
    log, lists = (evidence/"records.jsonl").read_bytes(), (evidence/"rosters.json").read_bytes()
    check(verified["recordList"] == digest(log) and verified["lists"] == digest(lists), "different index")
    rosters = {r["day"]: r for r in json.loads(lists)}
    rows, first, actual = {}, {}, {}
    for day, r in rosters.items():
        entries = r["entries"]
        check(0 < len(entries) <= 32 and all(not (v["active"] and v["first"]) for v in entries),
              f"unsupported roster for day {day}")
        check(r["w"] == sum(v["weight"] for v in entries)
              and r["x"] == sum(v["weight"] for v in entries if v["active"])
              and r["f"] == sum(v["weight"] for v in entries if v["first"]), "roster totals differ")
    checksum = sha256()
    previous, last, final = GENESIS, 0, 0
    for height in range(1, pin["height"] + 1):
        row = read(evidence / f"{height}.json")
        raw = (archive / "blocks" / f"{height}.bin").read_bytes()
        checksum.update(u64(len(raw)) + raw)
        slot, epoch, day = row["slot"], row["epoch"], row["day"]
        check_header(row, raw)
        check(raw == unhex(row["raw"])
              and row["height"] == height and row["parent"] == previous and row["network"] == NETWORK,
              "broken signed history")
        check(last < slot and slot // 8 == epoch and day == FIRST_DAY + slot // 2880
              and row["rule"] == day - FIRST_DAY + 1 and row["timeMs"] == FIRST_DAY*86_400_000 + SLOT_MS*slot,
              "different native clock")
        state_fields(row, rosters[day])
        if row["finalizedEpoch"] != final:
            check(row["finalizedEpoch"] > final, "finality regression")
            final = row["finalizedEpoch"]
            actual[final] = (height, slot, row["finalizedRoot"])
        rows[height] = row
        first.setdefault(epoch, row)
        previous, last = row["root"], slot
    check(last == meta["slot"] and previous == pin["head"]
          and checksum.hexdigest() == pin["historySha256"].removeprefix("0x"), "different signed history digest")
    records = {}
    for line in log.splitlines():
        rec = json.loads(line)
        e = rec["epoch"]
        row = rows[rec["height"]]
        next_row = rows[rec["height"] + 1]
        check(row["slot"] <= 8 * e < next_row["slot"] and rec["slot"] == row["slot"]
              and rec["root"] == row["root"] and rec["height"] < rec["seenAtHeight"]
              and actual[e] == (rec["seenAtHeight"], rec["seenAtSlot"], rec["root"]), "different checkpoint or realization")
        check_record(row, rec, (evidence/"records"/f"{e}.bin").read_bytes())
        check(e not in records, "duplicate record")
        records[e] = rec
    check(list(records) == list(actual) and len(records) == meta["observedRecords"]
          and records[final]["recordSha256"] == meta["recordSha256"] == pin["recordSha256"].removeprefix("0x"),
          "different record log")
    return History(rows, first, records, rosters, verified)
