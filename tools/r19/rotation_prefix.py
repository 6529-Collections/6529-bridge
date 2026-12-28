"""Offline Trial 03 BLS prefix and the two native day-setup encodings.

Preflight checks public material and commitments. Only replay in a fresh
local BlsWindow verifies the old proposals, votes and roster authorization.
The second day additionally requires SHS consensus through its fixing block.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx, root as tree_root, top
from identity.verify import member
from reader.codec import blob, check, num, parse, u, uint
from . import native_relay as wire
from . import shs_fixture, shs_frames
from .daily_cost import chain
from .native_delivery import LATEST, receipt_events
from .sepolia import ROOT
from .shs_archive import entries, frames
from .shs_cost import Lab
from .shs_fixture import tagged
from .shs_frontier import append, idle_context
from .shs_prefix import LAYOUT, save
from .shs_register import record

SETUP = f"({shs_fixture.DAY},bytes32[],{wire.ENTRY}[],bytes,bytes)"
PRIOR = shs_frames.BUNDLE[:2]
DAY = 288
FIRST = 20747
ANCHOR = blob("0xb816f79dd1ae643bcd1c31617a5fadcfaddbb79c99eb041964cda7a6b29050a8")
CONFIG = blob("0xbf41e3f30404715cab489017f0061c36bd74eaa6b69010307bf0b93728cfb1b8")
PROFILE = blob("0xeea94233f8475fd2571760544d97930893d481d7a99ea513f320f442f2207284")
FIX = blob("0xeb0d56ac10d3f89d9e9270a53514be701dca32f2a3eef8604783a33c57ad0a47")
HEAD = blob("0x65af75b3cf856622643e2e21ba91728a6353f6acf60668224a4108ea9d279d1f")
MANIFEST = blob("0xd4c425965a5cbf9afd503ca981b21f0888c121019941afc7c7e55c6a15fc0128")
HASHES = {
    "profile.json": "e2137279077af41500cdd7d37c8e4fc6f1aae79c1a4ba98e4e429a3281313963",
    "blocks.bin": "5d418388117503b66878b1808a0820ee865c9599acdd13a2cb1dae455bc746bc",
    "handover.json": "ce1ac9b8fb935b3c9330e8f42e7e926493115c8c594f8c88e30113b7b6cb75ed",
    "manifest.json": "96df902087613866fcff021e0ad455922706add8bec8b45cf22241a2584e0471",
    "rosters.json": "d9f7f9e67a4bb5e266c4d1697e4cd6df89c244447ee085b3a2dc3959795c2e19",
    "states.json": "ac318fde736b52dde0e4ace85ace62dc7dc0e281c215fdd00d72b3b1aaf9a8a5",
}
OUTPUTS = {
    "prefix": "9d8516b367a65c80224607f2db3e73975d0250c3cfac555e827c39c7fcbeb981",
    "prior": "092781b5635004ed888e4889ee41dc32e49f4a53ea0ff8e8c7a8f547984f475f",
    "day1": "9526b756e785fea2d57a46482ccadcdeb05cf72a8b63e0fc682ca622b57b5a28",
}


def fixed(path):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == HASHES.get(path.name), "wrong trial input " + path.name)
    return data


def _state_bytes(state):
    return encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state])


def _roster(roster, day):
    """Derive the native root, counts and vote denominators from the supplied entries."""
    rows = entries(roster)
    check(roster["day"] == day and len(rows) == (5 if day == FIRST + 1 else 6), "wrong trial roster")
    leaves = []
    active = first = 0
    for account, a, f, key, _, _, w in rows:
        check(w > 0, "zero roster weight")
        leaves.append((h("ChainRosterLeaf.v1", key, account, w, f, a), w))
        active += w * a
        first += w * f
    digest, total = top(leaves, lambda left, right: (h("MerkleSumNode.v1", *left, *right), left[1] + right[1]))
    root = h("ChainRosterRoot.v1", day, len(rows), digest, total, active, first)
    accounts = len({r[0] for r in rows})
    derived = dict(root=hx(root), top=hx(digest), keys=len(rows), accounts=accounts, w=total, x=active, f=first)
    check(total < 2**64 and all(roster.get(k, v) == v for k, v in derived.items()), "different roster")
    value = root + digest + u(len(rows), 4) + u(accounts, 4) + u(total) + u(active) + u(first)
    return rows, value


def _anchor(profile):
    """Rebuild the unsigned genesis and local bootstrap pin before any replay."""
    initial = wire.start(profile)
    files, activation, root, release, schedule, header, state = initial
    network = state[0]
    check(all(map(any, (files, network, root, release, *schedule))) and state[1:3] == (1, 0)
          and state[4] == 0 and state[12:14] == (bytes(32), 0) and state[16] == schedule[0],
          "wrong genesis fields")
    _, roster = _roster(profile["firstRoster"], FIRST - 1)
    check(state[11] == roster[:32], "wrong genesis roster")
    check(418 <= len(header) <= 618 and len(header) == 418 + 25 * num(header[318:322])
          and header[:40] == bytes.fromhex("41010001") + network + u(1, 4)
          and not any(header[40:216] + header[-96:]) and header[216:248] == keccak(_state_bytes(state)),
          "wrong genesis header")
    fields = h("BlockHeaderFields.v1", network, 1, 0, 0, bytes(32), bytes(32), keccak(bytes(96)),
               header[248:280], header[280:312], num(header[312:316]), num(header[316:318]), keccak(header[318:-96]))
    check(root == h("BlockRoot.v1", 1, header[216:248], fields)
          and activation == h("ChainActivation.v1", network, root), "wrong genesis commitment")
    return initial


def preflight(data):
    """Check the independent public commitments frozen before Trial 03 signing."""
    check(sha256(data).hexdigest() == HASHES["profile.json"] and keccak(data) == PROFILE, "different profile")
    profile = parse(data)
    initial = _anchor(profile)
    files, activation, _, _, schedule, header, state = initial
    check(profile["fixture"] is True and profile["format"] == "synthetic-old-activation-03"
          and profile["trialId"] == 3 and profile["trialFamily"] == "0x0c28"
          and (profile["fixSlot"], profile["activationSlot"], profile["rotationFixSlot"],
               profile["rotationSlot"], profile["grantSlotCount"]) == (264, 288, 552, 576, DAY),
          "different rehearsal")
    check(state[3] == profile["activationMs"] and blob(profile["anchorCommitment"]) == header[216:248]
          and blob(profile["anchorMix"]) == h("ChainRandaoAnchor.v1", state[0], files), "different anchor")
    leaves = []
    for rule in profile["schedule"]:
        params = blob(rule["params"], None)
        digest = h("RuleParams.v1", keccak(params))
        slot = rule["activationSlot"]
        start = state[3] + slot * 300000
        check(params.startswith(bytes.fromhex("41100001")) and digest == blob(rule["paramsHash"])
              and start == rule["startMs"], "different schedule entry")
        leaves.append(h("RuleSchedule.v2", rule["version"], digest, slot, start, blob(rule["programIdsRoot"])))
        check(tree_root("RuleScheduleRoot.v2", leaves) == blob(rule["activatedRoot"]), "different schedule")
    check(schedule[-1] == blob(profile["scheduleRoot"]) and wire.pin(initial) == ANCHOR
          and h("NativeShsConfig.v1", state[0], activation, schedule[-1], DAY, 1, 1)
          == blob(profile["configPin"]) == CONFIG, "different bootstrap or config")
    return initial


def _manifest(manifest, roster_root, rows):
    check(manifest["format"] == "native-shs-subset-v1" and manifest["synthetic"] is True
          and uint(manifest["wire_version"]) == 1 and manifest["trial_id"] == 3, "wrong trial")
    c = manifest["config"]
    config = (blob(c["network"]), blob(c["activation"]), blob(c["schedule_root"]), uint(c["cutover_slot"]),
              uint(c["domain_version"]), uint(c["suite_id"]))
    cfg = tagged("6529.NativeShsConfig.v1", [shs_fixture.CONFIG], [config])
    check(config[3:] == (DAY, 1, 1) and cfg == blob(c["pin"]) == CONFIG, "different config")
    grant = manifest["grant"]
    day = uint(grant["day"], 32)
    start = (day - FIRST + 1) * DAY
    check(day in (FIRST, FIRST + 1) and blob(grant["roster_root"]) == roster_root
          and len(grant["rows"]) == len(rows), "wrong grant roster")
    grants, heads, pins = [], [], []
    roles = set()
    for i, (g, row) in enumerate(zip(grant["rows"], rows, strict=True)):
        keys = tuple(blob(g[role], 40) for role in ("vote", "proposal", "randao"))
        head = blob(g["opening_head"])
        check(uint(g["index"]) == i and blob(g["key_id"]) == row[3] and any(head)
              and all(map(any, keys)), "different role assignment")
        check((uint(g["first_slot"]), uint(g["slot_count"])) == (start, DAY), "wrong duty window")
        roles.update(keys)
        grants.append((row[3], start, DAY, keys))
        heads.append(head)
        pins.append(h("NativeShsGrant.v1", row[3], start, DAY, *map(keccak, keys)))
    check(len(roles) == 3 * len(rows), "repeated role key")
    assignment = tagged("6529.NativeShsDay.v1", ["bytes32", "uint32", "bytes32", "bytes32[]"],
                        [cfg, day, roster_root, pins])
    check(assignment == blob(grant["pin"]), "wrong grant pin")
    op = manifest["openings"]
    interval = (uint(op["first_epoch"]), uint(op["epochs"]))
    check(interval == (start // 8, DAY // 8), "wrong opening window")
    openings = tagged("6529.TrialOpenings.v1", ["bytes32", "uint64", "uint64", "bytes32[]"],
                      [assignment, *interval, heads])
    check(openings == blob(op["pin"]), "different openings")
    check(h("TrialManifest.v1", cfg, assignment, openings, blob(manifest["parent"]), 1)
          == blob(manifest["manifest_pin"]), "different manifest")
    value = cfg + roster_root + assignment + openings + u(len(rows), 4) + u(start) + u(start + DAY)
    return (day, roster_root, tuple(grants)), tuple(heads), value


def _proof(data):
    proof = blob(data, None, limit=24000) if isinstance(data, str) else data
    check(type(proof) is bytes and 550 <= len(proof) <= 24000 and proof[:6] == bytes.fromhex("411400010001"),
          "wrong native state proof")
    return proof


def setup(manifest, roster, roster_proof, registration_proof):
    """Pack RotationDuties.Setup. The caller must authenticate the fixing block and parent."""
    day = uint(manifest["grant"]["day"], 32)
    rows, roster_value = _roster(roster, day)
    grants, heads, expected = _manifest(manifest, roster_value[:32], rows)
    proof, registration = _proof(roster_proof), _proof(registration_proof)
    check(proof[:458] == registration[:458], "different fixing blocks")
    state = shs_frames.unpack(proof[38:458])
    rule = day - FIRST + 1
    start = rule * DAY
    fix = start - 24
    check(state[:5] == (blob(manifest["config"]["network"]), rule, fix,
                        (FIRST - 1) * 86400000 + fix * 300000, fix // 8)
          and state[12:14] == (roster_value[:32], start), "wrong native fix")
    packed = _state_bytes(state)
    words = tuple(packed[i:i+32] for i in range(0, len(packed), 32))
    key = u(day, 4)
    # member authenticates and strips the native 4-byte family/version.
    stored = member(hx(proof), proof[6:38], words, bytes.fromhex("0c17") + key)
    check(len(stored) == 97 and stored[:96] == roster_value and stored[96] <= 3
          and roster.get("flags", stored[96]) == stored[96], "different roster record")
    enrolled = member(hx(registration), proof[6:38], words, bytes.fromhex("0c28") + key)
    check(enrolled == expected, "different registration")
    return grants, heads, tuple(rows), proof, registration


def _priors(batch, states):
    """Open the exact ancestral fields and the idle history frontier at 287."""
    previous, peaks = [], []
    for height, (block, state, _, _, _, txs) in enumerate(batch, 1):
        row = states[height]
        end = 422 + 25 * num(block[322:326])
        context = idle_context(block[end:])
        check(not txs and row["slot"] == row["height"] == height
              and block[60:92] == blob(states[height - 1]["root"]) and context[32:96] == block[60:124]
              and context[96:] == blob(row["randaoMix"]), "different prefix branch")
        check(append(peaks, height, context) == state[15], "different history")
        ancestor = shs_frames.prior(batch, height, row["root"])
        check(ancestor[1] == blob(row["fieldsHash"]), "different header commitment")
        if height in (264, 272, 280, 287):
            previous.append(ancestor)
    check(len(previous) == 4 and len(batch) == 287, "incomplete old prefix")
    return tuple(previous), tuple(peaks)


def _enrollment(batch, states, hand, manifest, roster):
    auth = hand["authorization"]
    fix, _, _ = record(batch, states, 264)
    key = bytes.fromhex("0c28") + u(FIRST, 4)
    check(fix.root == blob(auth["root"]) == FIX and blob(auth["key"], 6) == key
          and auth["height"] == auth["slot"] == 264, "different authorization")
    day = setup(manifest, roster, auth["nextRosterProof"], auth["stateProof"])
    # Bind both matching proof headers in setup() to the actual block at 264.
    check(bytes.fromhex("0c280001") + fix.value(key, day[4]) == blob(auth["value"], 152),
          "wrong registration bytes")
    check(manifest["parent"] == states[287]["root"] == hand["last"]["root"] == hx(HEAD)
          and manifest["manifest_pin"] == hand["manifestPin"] == hx(MANIFEST)
          and day[0][0] == FIRST, "different first parent")
    realized, _, _ = record(batch, states, 280)
    seen = hand["realized"]
    view = realized.value(bytes.fromhex("0c1a"), _proof(seen["stateProof"]))
    check(realized.root == blob(seen["root"]) and seen["height"] == seen["slot"] == 280
          and len(view) == 145 and view[81:121] == u(33) + fix.root
          and seen["finalizedEpoch"] == 33 and blob(seen["finalizedRoot"]) == fix.root,
          "different finality realization")
    return day, view


def _ffg_bytes(ffg):
    bits, previous, current, finalized, old, new, oldest = ffg
    return (u(bits, 1) + b"".join(u(epoch) + root for epoch, root in (previous, current, finalized))
            + u(old) + u(new) + u(oldest))


def replay(lab, initial, rosters, batch, states, hand, view):
    """Derive the fixing block's authority entirely from the old electorate."""
    name = "BlsWindow"

    def read(method, *args):
        return lab.call(name, method, *args)

    def post(method, *args, seat=0):
        lab.push(name, method, *args, seat=seat)
        bill = lab.receipts[-1]
        bill["events"] = receipt_events(lab.rpc("eth_getTransactionReceipt", bill["tx"]))
        return bill["events"]

    post("constructor", ANCHOR, initial, bytes(32))
    check(read("bootstrap") == ANCHOR and read("grantPin") == bytes(32) and read("configPin") == CONFIG,
          "wrong deployment mode")
    post("openRoster", FIRST - 1, entries(rosters[0]), seat=1)
    begin = 0
    for end in (*range(12, 277, 12), 279, 280, 287):
        events = post("relay", batch[begin:end], seat=1 + begin // 12 % 2)
        check([e for e in events if e[0] == "relayed"] ==
              [("relayed", i, i, states[i]["root"]) for i in range(begin + 1, end + 1)], "different old history")
        check(read("head") == blob(states[end]["root"]) and read("mix") == blob(states[end]["randaoMix"]),
              "different old branch")
        if end == 279:
            check(read("authorized", FIRST) == bytes(32) and decode(LATEST, read("latest"))[3] < 264,
                  "early enrollment")
        if end == 280:
            check(("final", 33, states[264]["root"], 264) in events and
                  ("authorized", FIRST, rosters[1]["root"], states[264]["root"]) in events,
                  "missing old authority")
            check(_ffg_bytes(decode([wire.FFG], read("finality"))[0]) == view, "different native finality")
        begin = end
    check(decode(LATEST, read("latest")) == (blob(states[264]["root"]), 33, 264, 264, 1, batch[263][1][3])
          and read("authorized", FIRST) == blob(rosters[1]["root"]), "different final checkpoint")
    post("openRoster", FIRST, entries(rosters[1]), seat=2)
    for e in (34, 35):
        included = [i for i, row in enumerate(rosters[0]["entries"])
                    if decode(["bool"], read("seen", e, blob(row["keyId"])))[0]]
        check(included == hand["participation"][str(e)], "different participation")
    for e in (35, 36, 37):
        check(read("initialSeed", e) == blob(hand["seedMix"][str(e)]), "different seed")
    ffg, = decode([wire.FFG], read("finality"))
    check(ffg[3] == (33, blob(states[264]["root"])) and ffg[-1] == 34, "different retained checkpoint")


def build(source, artifacts):
    initial = preflight(fixed(source / "profile.json"))
    states, rosters, hand, manifest = [parse(fixed(source / (name + ".json")))
                                       for name in ("states", "rosters", "handover", "manifest")]
    archive = source / "blocks.bin"
    check(blob(hand["profileKeccak"]) == PROFILE and blob(hand["blocksKeccak"]) == keccak(fixed(archive)),
          "different archive")
    check(hand["fixture"] is True and blob(hand["activation"]) == initial[1]
          and blob(hand["network"]) == initial[-1][0] and hand["cutoverSlot"] == DAY
          and hand["last"]["height"] == 287, "different handover")
    check(len(states) == hand["states"] == 288 and len(rosters) == 2 and initial[2] == blob(states[0]["root"])
          and initial[-1][11] == _roster(rosters[0], FIRST - 1)[1][:32], "different starting branch")
    batch = frames(archive, [s["state"] for s in states[1:]])
    for row, state in zip(states, [initial[-1], *(frame[1] for frame in batch)], strict=True):
        check(shs_frames.unpack(blob(row["stateCE"], 420)) == state and row["epoch"] == state[4]
              and keccak(_state_bytes(state)) == blob(row["stateRoot"]), "different compact state")
    check(hand["targets"] == {str(e): states[e * 8]["root"] for e in (33, 34, 35)}, "different targets")
    check(batch[-1][1][15] == blob(hand["last"]["txHistory"]), "different history frontier")
    prior = _priors(batch, states)
    day, view = _enrollment(batch, states, hand, manifest, rosters[1])
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        replay(lab, initial, rosters, batch, states, hand, view)
    outputs = dict(prefix=encode(LAYOUT, [initial, *map(entries, rosters), batch]),
                   prior=encode(PRIOR, prior), day1=encode([SETUP], [day]))
    check({k: sha256(v).hexdigest() for k, v in outputs.items()} == OUTPUTS, "different Trial 03 ABI")
    return outputs, lab.receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="public synthetic trial folder")
    parser.add_argument("output", type=Path, nargs="?", help="omit for unsigned profile check only")
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/shs-link-out")
    args = parser.parse_args()
    if args.output is None:
        initial = preflight((args.source / "profile.json" if args.source.is_dir() else args.source).read_bytes())
        print("preflight only", hx(wire.pin(initial)), hx(CONFIG))
        return
    outputs, receipts = build(args.source, args.artifacts)
    args.output.mkdir(exist_ok=True)
    for key, data in outputs.items():
        name = key + "-03.abi"
        save(args.output / name, data)
        print(name, len(data), sha256(data).hexdigest())
    report = (json.dumps(receipts, indent=2, sort_keys=True) + "\n").encode()
    save(args.output / "receipts03.json", report)
    print("accepted", len(receipts), "local transactions", sum(item["gas"] for item in receipts), "gas")


if __name__ == "__main__":
    main()
