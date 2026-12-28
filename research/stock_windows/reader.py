"""Read a finite signed stock prefix. Caller supplies the independently retained tip pin."""

import json
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.stock_index import Index
from research.stock_index.ce import block_root, context
from tools.r19 import native_relay as wire
from tools.r19.compact import hx, tag, word
from tools.r19.sepolia import raw

from .origins import Y, origin
from .select import DAY, EPOCHS, FIRST, FIX, MS, ZERO, Unsupported, fields

# Legacy imports always denote Y.
INPUTS, PROFILE, BOOTSTRAP, START = Y.inputs, Y.manifest, Y.bootstrap, Y.start


def pinned(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "different " + path.name)
    return json.loads(data)


def start_tuple(profile, *, source="y"):
    """The 30-second clock matches proofclock. The annual start and release are pinned separately."""
    release = origin(source).release
    rules = profile["schedule"]
    check(
        len(rules) == 18 and raw(profile["releaseSha256"]) == release,
        "different release",
    )
    for i, rule in enumerate(rules):
        expected = {
            "version": i + 1,
            "activationSlot": i * DAY,
            "activationEpoch": i * EPOCHS,
            "day": FIRST + i,
            "slotMs": MS,
            "slotsPerDay": DAY,
            "epochMs": 8 * MS,
            "slotsPerEpoch": 8,
            "epochsPerDay": EPOCHS,
            "finalityNum": 2,
            "finalityDen": 3,
            "floorNum": 1,
            "floorDen": 2,
            "committeeCap": 200,
            "maxCommitteesPerSlot": 16,
            "voteInclusionEpochs": 2,
            "proposerWindowEpochs": 4 if i >= 2 else 0,
            "fixSlotOffsetInDay": FIX,
            "fixEpochOffsetInDay": FIX // 8,
            "rosterFixMs": wire.FIX_MS,
            "startMs": (FIRST + i) * wire.DAY_MS,
            "blockSendMs": 7500,
            "voteDeadlineMs": 17000,
            "backupDelayAtEpochStartMs": 0,
            "backupDelayMs": 10500 if i >= 3 else 0,
        }
        check(
            all(type(rule[k]) is int and rule[k] == v for k, v in expected.items()),
            "unsupported calendar",
        )
    state = wire.state(profile["anchorState"])
    roots = tuple(raw(r["activatedRoot"]) for r in rules)
    check(
        state[:5] == (raw(profile["network"]), 1, 0, FIRST * wire.DAY_MS, 0)
        and state[11] == raw(profile["firstRoster"]["root"])
        and state[12:14] == (ZERO, 0)
        and state[16] == roots[0]
        and all(len(k) == 32 and any(k) for k in roots),
        "different genesis",
    )
    return (
        raw(profile["genesisFilesRoot"]),
        raw(profile["activationId"]),
        raw(profile["anchorRoot"]),
        release,
        roots,
        raw(profile["anchorHeader"]),
        state,
    )


def stock_start(directory, *, profile="y"):
    """Return the annual profile and exact independently pinned start tuple."""
    root = Path(directory)
    pins = origin(profile)
    boot = pinned(root / "BOOTSTRAP.json", pins.bootstrap)
    return _start(root, profile, boot)


def _start(root, source, boot):
    pins = origin(source)
    profile = pinned(root / "rows/profile.json", pins.manifest)
    inputs = pinned(root / "INPUTS.json", pins.inputs)
    start = start_tuple(profile, source=source)
    check(
        inputs["name"] == boot["name"] == profile["name"] == pins.name
        and boot["network"] == profile["network"]
        and inputs["genesisRoot"] == boot["genesisRoot"] == profile["anchorRoot"]
        and inputs["rosterRoot"] == hx(start[-1][11])
        and boot["testOnly"] is True
        and raw(inputs["releaseSha256"]) == raw(boot["releaseSha256"]) == start[3]
        and raw(boot["profileSha256"]).hex() == pins.manifest
        and wire.pin(start).hex() == pins.start,
        "different stock genesis",
    )
    return profile, start


def rosters(directory, tip):
    count = tip["rosterCount"]
    check(1 <= count <= 367, "wrong roster count")
    result, digest = {}, sha256()
    for day in range(FIRST, FIRST + count):
        data = (directory / "rosters" / f"{day}.json").read_bytes()
        digest.update(day.to_bytes(4, "big") + len(data).to_bytes(8, "big") + data)
        result[day] = json.loads(data)
        check(result[day]["day"] == day, "roster day")
    check(digest.hexdigest() == tip["rostersSha256"], "different rosters prefix")
    return result


def records(directory, index):
    """Read exactly the sealed count, even when later frames have appeared."""
    tip = index.tip
    count = tip["recordCount"]
    check(0 < count <= tip["slot"] // 8, "wrong record count")
    observations, frames = sha256(), sha256()
    result = {}
    previous = last = 0
    with (
        (directory / "rows/records.jsonl").open("rb") as log,
        (directory / "records.bin").open("rb") as records,
    ):
        for _ in range(count):
            line = log.readline(8192)
            check(line.endswith(b"\n"), "incomplete finalization")
            observations.update(line)
            entry = json.loads(line)
            h, e, seen = entry["height"], entry["epoch"], entry["seenAtHeight"]
            check(
                previous < e
                and 0 < h < seen <= index.height
                and seen > last
                and index.slot(h) == entry["slot"] <= e * 8 < index.slot(h + 1)
                and index.slot(seen) == entry["seenAtSlot"],
                "wrong finalization coordinates",
            )
            length = records.read(8)
            size = int.from_bytes(length, "big")
            check(1042 <= size <= 1242, "wrong record size")
            record = records.read(size)
            frames.update(length + record)
            check(
                len(record) == size
                and sha256(record).hexdigest() == entry["recordSha256"]
                and int.from_bytes(record[:8], "big") == e
                and int.from_bytes(record[8:16], "big")
                == FIRST * wire.DAY_MS + entry["slot"] * MS
                and record[16:48] == raw(entry["root"])
                and record[52:84] == raw(tip["network"])
                and record[88:104]
                == entry["slot"].to_bytes(8, "big") + h.to_bytes(8, "big")
                and keccak(record[-576:]) == record[264:296]
                and block_root(bytes(4) + record[48:-576]) == raw(entry["root"]),
                "wrong record bytes",
            )
            result[e] = entry
            previous, last = e, seen
    check(
        (entry["height"], entry["epoch"], entry["root"], entry["recordSha256"])
        == (
            tip["finalizedHeight"],
            tip["finalizedEpoch"],
            tip["finalizedRoot"],
            tip["recordSha256"],
        ),
        "different final record",
    )
    check(
        observations.hexdigest() == tip["recordListSha256"]
        and frames.hexdigest() == tip["recordsSha256"],
        "different finality prefix",
    )
    return result


def signed_votes(row):
    """Check the exported vote metadata against every item in the ordered signed body."""
    sections = row["sections"]
    body = bytearray(bytes.fromhex("41020001") + len(sections).to_bytes(4, "big"))
    votes = []
    for s in sections:
        body += s["id"].to_bytes(2, "big") + len(s["items"]).to_bytes(4, "big")
        for item in s["items"]:
            data = raw(item)
            body += len(data).to_bytes(4, "big") + data
            if s["id"] == 3:
                votes.append(data)
    check(
        body == raw(row["body"]) and len(votes) == len(row["votes"]),
        "different vote section",
    )
    digests = set()
    for data, vote in zip(votes, row["votes"], strict=True):
        counts = vote["counts"]
        check(
            1 <= len(counts) <= 32
            and len(data) == 254 + 2 * len(counts)
            and vote["committees"] == 1,
            "unsupported committee",
        )
        expected = (
            vote["slot"].to_bytes(8, "big")
            + raw(vote["head"])
            + vote["sourceEpoch"].to_bytes(8, "big")
            + raw(vote["sourceRoot"])
            + vote["targetEpoch"].to_bytes(8, "big")
            + raw(vote["targetRoot"])
            + raw(vote["rosterRoot"])
            + b"\x00\x01"
            + len(counts).to_bytes(4, "big")
            + b"".join(n.to_bytes(2, "big") for n in counts)
            + raw(vote["signature"])
        )
        check(data == raw(vote["encoded"]) == expected, "different signed vote")
        digest = tag(
            "ChainVote",
            raw(row["network"]),
            word(vote["slot"]),
            raw(vote["head"]),
            word(vote["sourceEpoch"]),
            raw(vote["sourceRoot"]),
            word(vote["targetEpoch"]),
            raw(vote["targetRoot"]),
            raw(vote["rosterRoot"]),
        )
        check(
            digest == raw(vote["digest"]) and digest not in digests,
            "wrong or duplicate vote digest",
        )
        digests.add(digest)


def verified_row(index, height, row):
    """Check the row's signed bytes and opened state against the sealed block and history."""
    signed_votes(row)
    block = index.block(height)
    end = 422 + 25 * int.from_bytes(block[322:326], "big")
    check(
        row["height"] == height
        and row["slot"] == index.slot(height)
        and raw(row["raw"]) == block
        and block[4:end] == raw(row["header"])
        and block[end:] == raw(row["body"])
        and context(block, height) == raw(row["context"])
        and not row["txs"]
        and block[60:92] == raw(row["parent"])
        and block[220:252] == raw(row["stateCommitment"])
        and block_root(block) == raw(row["root"])
        and tag("BlockRoot", word(1), block[220:252], raw(row["fieldsHash"]))
        == raw(row["root"])
        and raw(row["state"])[512:544] == index.root(height),
        "different row or transaction history",
    )


def manifest(directory, index):
    """Hash the exact sealed sparse projection and retain only per-row digests."""
    rows = {}
    aggregate = sha256()
    for height in range(1, index.height + 1):
        within = index.slot(height) % DAY
        if 72 < within < 2616:
            continue
        data = (directory / f"{height}.json").read_bytes()
        aggregate.update(
            height.to_bytes(8, "big") + len(data).to_bytes(8, "big") + data
        )
        rows[height] = sha256(data).digest()
    check(
        len(rows) == index.tip["rowCount"]
        and aggregate.hexdigest() == index.tip["rowsSha256"],
        "different sparse row manifest",
    )
    return rows


class Reader:
    slot_ms = MS
    day_limit = 366
    terminal_limit = 367

    @staticmethod
    def _check_profile(profile, pin):
        pins = origin(profile)
        check(pin.profile == profile, "different stock profile")
        if profile == "z":
            check(pin.slot <= 19 * DAY + 72, "outside stock6529z observation period")
        return pins

    @classmethod
    def open(cls, directory, pin, *, earlier=(), profile="y"):
        cls._check_profile(profile, pin)
        earlier = tuple(earlier)
        for previous in earlier:
            cls._check_profile(profile, previous)
        return cls(
            directory, pin, Index.open(directory, pin, earlier=earlier), profile=profile
        )

    def __init__(self, directory, pin, index, *, profile="y"):
        pins = self._check_profile(profile, pin)
        root = Path(directory)
        check(
            index.pin == pin
            and index.directory.resolve() == root.resolve()
            and pin.read(root) == index.tip,
            "different sealed prefix",
        )
        self.stock_profile = profile
        self.index = index
        self.data, self.material = root / "rows", root / "openings"
        self.limit = index.height
        tip = index.tip
        check(
            tip["profileSha256"] == pins.manifest
            and tip["bootstrapSha256"] == pins.bootstrap
            and tip["inputsSha256"] == pins.inputs
            and tip["name"] == pins.name
            and raw(tip["releaseSha256"]) == pins.release,
            "unrecognized start",
        )
        boot = pinned(root / "BOOTSTRAP.json", pins.bootstrap)
        self.profile, self.start = _start(root, profile, boot)
        check(
            self.profile["network"] == tip["network"]
            and self.profile["anchorRoot"] == tip["genesisRoot"],
            "different prefix root",
        )
        if profile == "z":
            check(
                tip["targetSlot"] == boot["targetSlot"] == 19 * DAY + 72
                and tip["tdhCid"] == boot["tdhCid"] == "chain_exec::tdh::lone_cid"
                and tip["retiredKeyId"] == boot["retiredKeyId"]
                and tip["daysSha256"] == boot["daysSha256"],
                "different membership experiment",
            )
        self.lists = rosters(root, tip)
        check(self.lists[FIRST] == self.profile["firstRoster"], "wrong initial roster")
        self.records = records(root, index)
        self._manifest = manifest(self.data, index)
        self.row = lru_cache(maxsize=128)(self._row)

    def _row(self, height):
        check(
            type(height) is int and 1 <= height <= self.limit, "outside sealed heights"
        )
        if height not in self._manifest:
            raise Unsupported("outside-export-window")
        data = (self.data / f"{height}.json").read_bytes()
        check(sha256(data).digest() == self._manifest[height], "row changed after scan")
        row = json.loads(data)
        verified_row(self.index, height, row)
        fields(self, row)
        return row
