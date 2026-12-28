"""Install only the synthetic 1,000-seat role table on a checked local prefix."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import ZERO, blob, check, parse, u
from tools.r19.daily_cost import hx
from tools.r19.native_delivery import LATEST
from tools.r19.sepolia import ROOT
from tools.r19.shs_fixture import tagged

HEAD = blob("0x3ce724ee1ca7f3ac14043633a608e851a59925e940bbab585d0492d41b6ff0bb")
MANIFEST = blob("0x5f7d37a8b1812e1a5aaaaed06733f189bf01bffbd42c05ecfaff73f882eb246e")
WIN, NAME = "BlsWindow", "ThousandDuties"
COUNT, PAGE = 1000, 100
REGISTER = hx(keccak(b"Registered(bytes32,bytes32,bytes32)"))
OPEN = hx(keccak(b"Opened(uint32,bytes32)"))
READY = hx(keccak(b"Ready(bytes32)"))


@dataclass(frozen=True)
class Table:
    config: bytes
    roster: bytes
    assignment: bytes
    openings: bytes
    pin: bytes
    hashes: tuple
    heads: tuple
    pages: tuple
    commitments: tuple

    def record(self):
        return (bytes.fromhex("0c280001") + self.config + self.roster + self.assignment + self.openings
                + u(COUNT, 4) + u(288) + u(352))


def rows(doc, cfg, head):
    """Compute the complete native ABI hashes before splitting into public pages."""
    check(doc["format"] == "native-shs-subset-v1" and doc["synthetic"] is True
          and doc["trial_id"] == 5 and doc["wire_version"] == 1 and blob(doc["parent"]) == head,
          "wrong SHS trial")
    c = doc["config"]
    pin = tagged("6529.NativeShsConfig.v1", ["bytes32"] * 3 + ["uint64", "uint16", "uint16"],
                 [blob(c["network"]), blob(c["activation"]), blob(c["schedule_root"]),
                  c["cutover_slot"], c["domain_version"], c["suite_id"]])
    check(pin == cfg == blob(c["pin"]), "different SHS clock or network")
    d = doc["grant"]
    root = blob(d["roster_root"])
    check(d["day"] == 20747 and len(d["rows"]) == COUNT, "wrong registration count or day")
    ordered, heads, public, compact, parts = [], [], set(), [], []
    previous = ZERO
    for index, row in enumerate(d["rows"]):
        kid = blob(row["key_id"])
        keys = [blob(row[k], 40) for k in ("vote", "proposal", "randao")]
        opening = blob(row["opening_head"])
        check((row["index"], row["first_slot"], row["slot_count"]) == (index, 288, 64)
              and kid > previous and opening != ZERO and bytes(40) not in keys, "wrong duty row")
        previous = kid
        public.update(keys)
        ordered.append(tagged("6529.NativeShsGrant.v1", ["bytes32", "uint64", "uint64"] + ["bytes32"] * 3,
                              [kid, 288, 64, *map(keccak, keys)]))
        heads.append(opening)
        if index % PAGE == 0:
            compact.append(bytearray())
            parts.append(ZERO)
        compact[-1].extend(kid + b"".join(keys) + opening)
        parts[-1] = keccak(parts[-1] + ordered[-1] + opening)
    check(len(public) == 3 * COUNT, "reused role key")
    assignment = tagged("6529.NativeShsDay.v1", ["bytes32", "uint32", "bytes32", "bytes32[]"],
                        [cfg, 20747, root, ordered])
    openings = tagged("6529.TrialOpenings.v1", ["bytes32", "uint64", "uint64", "bytes32[]"],
                      [assignment, 36, 8, heads])
    check(assignment == blob(d["pin"]) and doc["openings"] == dict(pin=hx(openings), first_epoch=36, epochs=8),
          "wrong assignment or opening")
    manifest = tagged("6529.TrialManifest.v1", ["bytes32"] * 4 + ["uint16"], [cfg, assignment, openings, head, 1])
    check(manifest == blob(doc["manifest_pin"]) == MANIFEST, "wrong role manifest")
    return Table(cfg, root, assignment, openings, manifest, tuple(ordered), tuple(heads),
                 tuple(map(bytes, compact)), tuple(parts))


def inputs(archive):
    from research.thousand_prefix.source import CONFIG, fixed
    archive = Path(archive)
    table = rows(parse(fixed(archive / "manifest.json")), CONFIG, HEAD)
    hand = parse(fixed(archive / "handover.json"))
    auth = hand["authorization"]
    check(auth["height"] == auth["slot"] == 264 and blob(auth["key"], 6) == bytes.fromhex("0c28") + u(20747, 4)
          and blob(auth["value"], 152) == table.record() and blob(hand["manifestPin"]) == table.pin,
          "different native registration")
    return table, blob(auth["stateProof"], None), blob(auth["root"])


def _event(lab, item, topic, key, data=b""):
    check(item["address"] == lab.addresses[NAME] and not item["removed"]
          and item["transactionHash"] == lab.receipts[-1]["tx"]
          and item["blockHash"] == lab.receipts[-1]["block"]
          and item["topics"] == [topic, hx(key)] and item["data"] == hx(data), "different role event")


def install(lab, archive):
    """Run only after the old history and ordered rosters pass in this Lab."""
    from research.thousand_prefix.source import ANCHOR, PLAN
    table, proof, root = inputs(archive)
    state = decode(LATEST, lab.call(WIN, "latest"))
    check(state[:5] == (root, 33, 264, 264, 1) and lab.call(WIN, "head") == HEAD
          and lab.call(WIN, "authorized", 20747) == table.roster and lab.call(WIN, "bootstrap") == ANCHOR
          and lab.call(WIN, "plan") == PLAN and lab.call(WIN, "grantPin") == ZERO,
          "wrong registration authority")
    init = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    lab.push(NAME, "constructor", lab.addresses[WIN], init)
    check(lab.call(NAME, "manifest") == ZERO and lab.call(NAME, "authority") == root
          and lab.call(NAME, "configPin") == table.config and lab.call(NAME, "roster") == table.roster
          and decode(["address"], lab.call(NAME, "prefix")) == (lab.addresses[WIN],), "different enrollment")
    _, (log,) = lab.push(NAME, "register", table.hashes, table.heads, proof, seat=1, preview=2)
    _event(lab, log, REGISTER, root, table.assignment + table.openings)
    check(lab.call(NAME, "manifest") == ZERO, "premature manifest")
    lab.receipts[-1].update(registrationSha256=sha256(proof).hexdigest(), registrationBlockRoot=hx(root),
                            registrationHeight=264, manifestPending=hx(table.pin))
    # Deliver the last page first and alternate senders. Every page must
    # authenticate independently, with the manifest unavailable until complete.
    for step, page in enumerate((9, 0, 8, 1, 7, 2, 6, 3, 5, 4), start=1):
        seat = 1 + step % 2
        _, events = lab.push(NAME, "openPage", page, table.pages[page], seat=seat, preview=3 - seat)
        done = step == len(table.pages)
        check(len(events) == (2 if done else 1) and lab.receipts[-1]["size"] <= 125000
              and lab.call(NAME, "opened") == u(step, 32)
              and lab.call(NAME, "manifest") == (table.pin if done else ZERO), "wrong role installation")
        _event(lab, events[0], OPEN, u(page, 32), table.commitments[page])
        lab.receipts[-1].update(page=page, commitment=hx(table.commitments[page]))
        if done:
            _event(lab, events[1], READY, table.pin)
            lab.receipts[-1].update(manifest=hx(table.pin))
    return table.pin
