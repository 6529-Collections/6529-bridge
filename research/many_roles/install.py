"""Registered duty checks for the larger synthetic roster trials."""

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import ZERO, blob, check, u
from research.thousand_roles.install import OPEN, READY, REGISTER, Table as ThousandTable
from tools.r19.daily_cost import hx
from tools.r19.native_delivery import LATEST
from tools.r19.sepolia import ROOT
from tools.r19.shs_fixture import tagged

WIN, NAME = "BlsWindow", "ManyDuties"
PUBLISHED = hx(keccak(b"Published(bytes32,address)"))


class Table(ThousandTable):
    def record(self):
        return (bytes.fromhex("0c280001") + self.config + self.roster + self.assignment + self.openings
                + u(len(self.hashes), 4) + u(288) + u(352))


def source(size):
    if size == 1000:
        from research.thousand_prefix.source import ANCHOR, CONFIG, HEAD, PLAN
        return SimpleNamespace(anchor=ANCHOR, config=CONFIG, head=HEAD, plan=PLAN)
    from research.many_prefix.source import profile
    return profile(size)


def inputs(archive, size):
    if size == 1000:
        from research.thousand_roles.install import inputs as previous
        return previous(archive)
    from research.many_prefix.source import read
    pins = source(size)
    archive = Path(archive)
    doc = read(archive / "manifest.json", size)
    hand = read(archive / "handover.json", size)
    auth, grant = hand["authorization"], doc["grant"]
    check(doc["format"] == "native-shs-subset-v1" and doc["synthetic"] is True
          and doc["trial_id"] == pins.trial and doc["wire_version"] == 1
          and blob(doc["parent"]) == pins.head and grant["day"] == 20747
          and len(grant["rows"]) == size, "different signed trial")
    cfg = doc["config"]
    config = tagged("6529.NativeShsConfig.v1", ["bytes32"] * 3 + ["uint64", "uint16", "uint16"],
                    [blob(cfg[k]) for k in ("network", "activation", "schedule_root")]
                    + [cfg["cutover_slot"], cfg["domain_version"], cfg["suite_id"]])
    check(config == pins.config == blob(cfg["pin"]), "wrong network or schedule")
    hashes, heads, pages, parts = [], [], [], []
    keys = set()
    prev = ZERO
    for i, row in enumerate(grant["rows"]):
        kid = blob(row["key_id"])
        role = tuple(blob(row[k], 40) for k in ("vote", "proposal", "randao"))
        head = blob(row["opening_head"])
        check((row["index"], row["first_slot"], row["slot_count"]) == (i, 288, 64)
              and kid > prev and head != ZERO and bytes(40) not in role, "wrong key or slot")
        keys.update(role)
        prev = kid
        hashes.append(tagged("6529.NativeShsGrant.v1", ["bytes32", "uint64", "uint64"] + ["bytes32"] * 3,
                             [kid, 288, 64, *map(keccak, role)]))
        heads.append(head)
        if i % 100 == 0:
            pages.append(bytearray())
            parts.append(ZERO)
        pages[-1].extend(kid + b"".join(role) + head)
        parts[-1] = keccak(parts[-1] + hashes[-1] + head)
    check(len(keys) == size * 3, "reused role key")
    roster = blob(grant["roster_root"])
    assignment = tagged("6529.NativeShsDay.v1", ["bytes32", "uint32", "bytes32", "bytes32[]"],
                        [config, 20747, roster, hashes])
    openings = tagged("6529.TrialOpenings.v1", ["bytes32", "uint64", "uint64", "bytes32[]"],
                      [assignment, 36, 8, heads])
    manifest = tagged("6529.TrialManifest.v1", ["bytes32"] * 4 + ["uint16"],
                      [config, assignment, openings, pins.head, 1])
    table = Table(config, roster, assignment, openings, manifest, tuple(hashes), tuple(heads),
                  tuple(map(bytes, pages)), tuple(parts))
    check(auth["height"] == auth["slot"] == 264 and blob(auth["key"], 6) == bytes.fromhex("0c28") + u(20747, 4)
          and blob(auth["value"], 152) == table.record() and assignment == blob(grant["pin"])
          and doc["openings"] == dict(first_epoch=36, epochs=8, pin=hx(openings))
          and manifest == blob(doc["manifest_pin"]) == blob(hand["manifestPin"]), "wrong registered record")
    return table, blob(auth["stateProof"], None), blob(auth["root"])


def chunks(table):
    for i in range(0, len(table.hashes), 300):
        data = b"".join(table.hashes[i:i + 300] + table.heads[i:i + 300])
        yield keccak(data), data


def install(lab, archive, size):
    pins = source(size)
    table, proof, root = inputs(archive, size)
    state = decode(LATEST, lab.call(WIN, "latest"))
    check(state[:5] == (root, 33, 264, 264, 1) and lab.call(WIN, "head") == pins.head
          and lab.call(WIN, "authorized", 20747) == table.roster and lab.call(WIN, "bootstrap") == pins.anchor
          and lab.call(WIN, "plan") == pins.plan and lab.call(WIN, "grantPin") == ZERO,
          "wrong old authority")
    lab.push(NAME, "constructor", lab.addresses[WIN], (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes())
    check(lab.call(NAME, "manifest") == ZERO and lab.call(NAME, "authority") == root
          and lab.call(NAME, "configPin") == table.config and lab.call(NAME, "roster") == table.roster
          and lab.call(NAME, "COUNT") == u(size, 32) and decode(["address"], lab.call(NAME, "prefix"))
          == (lab.addresses[WIN],), "different duty checker")

    def submit(method, *args, seat):
        _, events = lab.push(NAME, method, *args, seat=seat, preview=3 - seat)
        receipt = lab.receipts[-1]
        check(receipt["size"] <= 125000 and receipt["gas"] <= 16000000, "oversize receipt")
        for log in events:
            check(log["address"] == lab.addresses[NAME] and not log["removed"]
                  and log["transactionHash"] == receipt["tx"] and log["blockHash"] == receipt["block"],
                  "wrong duty event source")
        return [(e["topics"], e["data"]) for e in events]

    materials = list(chunks(table))
    for i, (digest, data) in enumerate(reversed(materials)):
        event, = submit("publish", data, seat=1 + i % 2)
        location = lab.call(NAME, "chunks", digest)
        check(event == ([PUBLISHED, hx(digest)], hx(location)) and
              lab.rpc("eth_getCode", hx(location[-20:]), "latest") == hx(b"\0" + data)
              and lab.call(NAME, "manifest") == ZERO, "different or premature chunk")
    event, = submit("register", [digest for digest, _ in materials], proof, seat=1)
    check(event == ([REGISTER, hx(root)], hx(table.assignment + table.openings))
          and lab.call(NAME, "manifest") == ZERO, "wrong registration")
    lab.receipts[-1].update(registrationSha256=sha256(proof).hexdigest(), registrationBlockRoot=hx(root))
    for step, page in enumerate(reversed(range(len(table.pages))), start=1):
        events = submit("openPage", page, table.pages[page], seat=1 + step % 2)
        expected = [([OPEN, hx(u(page, 32))], hx(table.commitments[page]))]
        done = step == len(table.pages)
        if done:
            expected.append(([READY, hx(table.pin)], "0x"))
        check(events == expected and lab.call(NAME, "opened") == u(step, 32)
              and lab.call(NAME, "manifest") == (table.pin if done else ZERO), "different commitment")
        lab.receipts[-1].update(page=page, commitment=hx(table.commitments[page]))
    return table.pin
