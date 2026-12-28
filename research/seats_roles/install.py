"""Trial 04. Install registered role keys on the disposable, checked BLS prefix."""

from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import ZERO, blob, check, parse, u
from research.seats_prefix.source import ANCHOR, CONFIG, HEAD, PLAN, fixed
from tools.r19.daily_cost import hx
from tools.r19.native_delivery import LATEST
from tools.r19.sepolia import ROOT
from tools.r19.shs_fixture import tagged

MANIFEST = blob("0x613ac9b195cf618d8ab0f2d3be98f8b9579e6658c75cbd9c93696928ec49a458")


def rows(doc):
    """Rebuild all three nested commitments before packing the 184-byte rows."""
    check(doc["format"] == "native-shs-subset-v1" and doc["synthetic"] is True
          and doc["trial_id"] == 4 and doc["wire_version"] == 1 and blob(doc["parent"]) == HEAD,
          "wrong SHS trial")
    c = doc["config"]
    cfg = tagged("6529.NativeShsConfig.v1", ["bytes32"] * 3 + ["uint64", "uint16", "uint16"],
                 [blob(c["network"]), blob(c["activation"]), blob(c["schedule_root"]),
                  c["cutover_slot"], c["domain_version"], c["suite_id"]])
    check(cfg == CONFIG == blob(c["pin"]), "different SHS clock or network")
    d = doc["grant"]
    root = blob(d["roster_root"])
    check(d["day"] == 20747 and len(d["rows"]) == 64, "wrong registration count or day")
    ordered, heads, public, compact = [], [], set(), bytearray()
    previous = ZERO
    for index, row in enumerate(d["rows"]):
        kid = blob(row["key_id"])
        keys = [blob(row[k], 40) for k in ("vote", "proposal", "randao")]
        head = blob(row["opening_head"])
        check((row["index"], row["first_slot"], row["slot_count"]) == (index, 288, 64)
              and kid > previous and head != ZERO and bytes(40) not in keys, "wrong duty row")
        previous = kid
        public.update(keys)
        ordered.append(tagged("6529.NativeShsGrant.v1", ["bytes32", "uint64", "uint64"] + ["bytes32"] * 3,
                              [kid, 288, 64, *map(keccak, keys)]))
        heads.append(head)
        compact.extend(kid + b"".join(keys) + head)
    check(len(public) == 192, "reused role key")
    assignment = tagged("6529.NativeShsDay.v1", ["bytes32", "uint32", "bytes32", "bytes32[]"],
                        [cfg, 20747, root, ordered])
    opening = tagged("6529.TrialOpenings.v1", ["bytes32", "uint64", "uint64", "bytes32[]"],
                     [assignment, 36, 8, heads])
    check(assignment == blob(d["pin"]) and doc["openings"] == dict(pin=hx(opening), first_epoch=36, epochs=8),
          "wrong assignment or opening")
    manifest = tagged("6529.TrialManifest.v1", ["bytes32"] * 4 + ["uint16"], [cfg, assignment, opening, HEAD, 1])
    check(manifest == MANIFEST == blob(doc["manifest_pin"]), "wrong role manifest")
    value = bytes.fromhex("0c280001") + cfg + root + assignment + opening + u(64, 4) + u(288) + u(352)
    return bytes(compact), value


def inputs(archive):
    archive = Path(archive)
    profile = parse(fixed(archive / "profile.json"))
    check(blob(profile["configPin"]) == CONFIG, "different bootstrap profile")
    compact, value = rows(parse(fixed(archive / "manifest.json")))
    auth = parse(fixed(archive / "handover.json"))["authorization"]
    check(auth["height"] == auth["slot"] == 264 and blob(auth["key"], 6) == bytes.fromhex("0c28") + u(20747, 4)
          and blob(auth["value"], 152) == value, "different native registration")
    return compact, blob(auth["stateProof"], None), blob(auth["root"]), value[36:68]


def install(lab, archive):
    """Call after the frozen old history and both ordered rosters are checked."""
    window, duty = "BlsWindow", "SeatsDuties"
    compact, registration, root, roster = inputs(archive)
    state = decode(LATEST, lab.call(window, "latest"))
    check(state[:5] == (root, 33, 264, 264, 1) and lab.call(window, "head") == HEAD
          and lab.call(window, "authorized", 20747) == roster and lab.call(window, "bootstrap") == ANCHOR
          and lab.call(window, "plan") == PLAN and lab.call(window, "grantPin") == ZERO,
          "wrong registration authority")
    init = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    lab.push(duty, "constructor", lab.addresses[window], compact, init, registration)
    check(lab.call(duty, "manifest") == MANIFEST and lab.call(duty, "roster") == roster
          and decode(["address"], lab.call(duty, "prefix")) == (lab.addresses[window],), "different enrollment")
    lab.receipts[-1].update(registrationSha256=sha256(registration).hexdigest(), registrationBlockRoot=hx(root),
                            registrationHeight=264, manifest=hx(MANIFEST), roleTableSha256=sha256(compact).hexdigest())
    return MANIFEST
