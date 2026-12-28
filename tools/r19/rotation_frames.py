"""Pack the trial 03 public SHS continuation and its second enrollment.

Only the pinned, contiguous idle rehearsal is supported. This prepares the
ABI and checks commitments. The relay authenticates signatures, selected
duties, voting weight, finality and the enrollment before accepting a claim.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, root
from identity.verify import member
from reader.codec import blob, check, num, parse, u, uint
from . import native_relay as wire
from . import rotation_prefix, shs_frames, shs_paths
from .shs_frontier import idle_context, native
from .shs_prefix import LAYOUT, save

SUFFIX = [shs_frames.FRAME + "[]", "bytes", "bytes"]
FIRST, SWITCH, LAST = 288, 576, 616
CHECKPOINTS = (552, 584)
HASHES = {
    "second-manifest.json": "a32f55953ec7aceac928d4c3f6a7d0021fd15bf1a66c6e88e86a3b2de0bbbddf",
    "rotation.json": "054fc7e7d9eee85034a67d3ef60cb7dfbb48a5e76fcf485a48fcf461094c54dd",
    "suffix.json": "a697d4d43612397890eb60529194948e7cfe4dcfcb084eacbe47e4dd0e248a91",
}


def _member(row, state, key, proof):
    words = encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state])
    return member("0x" + proof.hex(), blob(row["header_fields_hash"]),
                  tuple(words[i:i + 32] for i in range(0, len(words), 32)), key)


def _nic(row, state):
    item = row["proofs"]["nic"]
    check(item["member"] is True and blob(item["key"], len(shs_frames.NIC)) == shs_frames.NIC,
          "wrong NIC key")
    proof = blob(item["state_proof"], None)
    value = _member(row, state, shs_frames.NIC, proof)
    check(value == u(36, 16) + u(1), "different NIC claim")
    return proof


def _grant(manifests, slot, index):
    check(FIRST <= uint(slot) <= LAST, "wrong duty slot")
    manifest = manifests[slot >= SWITCH]
    grants = manifest["grant"]["rows"]
    check(uint(index, 32) < len(grants), "wrong duty index")
    grant = grants[index]
    check(grant["index"] == index and grant["first_slot"] <= slot < grant["first_slot"] + grant["slot_count"],
          "different grant interval")
    return manifest, grant


def _opening(grant, slot, opening):
    value = opening
    for _ in range(grant["first_slot"] // 8, slot // 8 + 1):
        value = keccak(value)
    check(any(opening) and value == blob(grant["opening_head"]), "wrong opening chain")


def _vote(manifests, row, index):
    # Duty time controls the keys and the roster commitment. A vote from
    # slot 575 included at 576 still uses the six-key, Rule 2 enrollment.
    vote, = row["votes"]
    duty = row["slot"] - 1
    manifest, grant = _grant(manifests, duty, index)
    roster = blob(manifest["grant"]["roster_root"])
    raw = blob(vote["input"], 152)
    check(vote["slot"] == duty and vote["index"] == index and vote["duty"]["key_id"] == grant["key_id"]
          and raw[:40] == u(duty) + blob(row["parent"]) and raw[80:88] == u(duty // 8)
          and raw[120:] == blob(vote["roster_root"]) == roster, "wrong vote duty or roster")
    return b"SHV1" + u(index, 4) + raw


def _body(row, vote):
    items = [(1, blob(row["context"], 128))]
    if vote:
        items.append((3, vote))
    body = bytes.fromhex("41020001") + u(len(items), 4)
    sections = []
    for kind, data in items:
        body += u(kind, 2) + u(1, 4) + u(len(data), 4) + data
        leaf = h("BodyItem.v1", kind, keccak(data))
        sections.append(h("BodySectionLeaf.v1", kind, root("BodySection.v1", [leaf])))
    check(body == blob(row["body"], None), "different body")
    return root("BodyRoot.v1", sections)


def _descriptor(manifest, parent, frame, body):
    state, proposer, _, _, randao, _, vote, _ = frame
    context = h("TrialSidecarContext.v1", manifest, parent, state[2], proposer, body)
    signatures = [randao, vote] if vote else [randao]
    leaves = [h("NativeShsSignature.v1", i, keccak(sig)) for i, sig in enumerate(signatures)]
    return h("NativeShsSidecar.v1", 1, context, len(leaves), 2264 * len(leaves),
             root("NativeShsSignatures.v1", leaves))


def _frame(manifests, row, slot, previous_mix):
    frame = shs_frames.frame(row)
    state, proposer, opening, _, _, index, signature, finality = frame
    manifest, grant = _grant(manifests, slot, proposer)
    pin = blob(manifest["manifest_pin"])
    check(state[2] == row["height"] == row["slot"] == slot and state[1] == 1 + slot // 288
          and state[11] == blob(manifest["grant"]["roster_root"]) == blob(row["roster"])
          and row["proposer_id"] == grant["key_id"] and blob(row["active_manifest"]) == pin,
          "different duty or roster")
    _opening(grant, slot, opening)
    check(blob(row["previous_mix"]) == previous_mix
          and blob(row["mix"]) == h("ChainRandaoMix.v1", previous_mix, keccak(opening)), "different mix")
    vote = _vote(manifests, row, index) if signature else None
    body = _body(row, vote)
    descriptor = _descriptor(pin, blob(row["parent"]), frame, body)
    header = blob(row["header"], None)
    check(header[120:216] == opening + descriptor + pin and header[248:280] == body == blob(row["body_root"])
          and header[280:312] == root("TxResults.v1", []) and num(header[316:318]) == 1,
          "different header commitments")
    check(len(_member(row, state, bytes.fromhex("0c1a"), finality)) == 145, "wrong finality value")
    return frame


def _continuation(frames, rows, manifests):
    check(len(frames) == FIRST - 1 and len(rows) == LAST - FIRST + 1, "different trial duration")
    for manifest, start, count in zip(manifests, (FIRST, SWITCH), (6, 5), strict=True):
        grants, openings = manifest["grant"], manifest["openings"]
        check(grants["day"] == 20746 + start // 288 and len(grants["rows"]) == count
              and all((g["first_slot"], g["slot_count"]) == (start, 288) for g in grants["rows"])
              and (openings["first_epoch"], openings["epochs"]) == (start // 8, 36), "wrong opening window")

    history = shs_paths.build(frames, rows)
    block = frames[-1][0]
    mix = idle_context(block[422 + 25 * num(block[322:326]):])[96:]
    batch = []
    for slot, row in enumerate(rows, FIRST):
        batch.append(_frame(manifests, row, slot, mix))
        mix = blob(row["mix"])

    claims = []
    for slot in CHECKPOINTS:
        row = rows[slot - FIRST]
        i = slot - FIRST + 16
        ffg = _member(rows[i], batch[i][0], bytes.fromhex("0c1a"), batch[i][-1])
        check(ffg[81:121] == u(slot // 8) + blob(row["root"])
              and rows[i]["after"]["finalized"] == dict(epoch=slot // 8, root=row["root"]),
              "different finalized checkpoint")
        claims.append(_nic(row, batch[slot - FIRST][0]))
    return history, batch, encode(SUFFIX, [batch, *claims])


def _rotation(incoming, entries):
    check(len(incoming) == 6 and all(row[1] and not row[2] for row in incoming), "wrong old active set")
    # The scripted native fix removes sorted index 2 and increases index 0
    # by 2,500. Every other key, account, weight and flag is unchanged.
    first = incoming[0]
    expected = (first[:-1] + (first[-1] + 2500,), incoming[1], *incoming[3:])
    check(entries == expected, "different rotation")


def _enrollment(row, state, manifest, roster, roster_proof, registration_proof, incoming):
    check(row["slot"] == state[2] == CHECKPOINTS[0], "wrong fixing slot")
    setup = rotation_prefix.setup(manifest, roster, roster_proof, registration_proof)
    # setup verifies both native state memberships against the same proof
    # header. Require that header to be from the exact E=552 in this suffix.
    _, _, entries, proof, _ = setup
    check(proof[6:38] == blob(row["header_fields_hash"])
          and proof[38:458] == blob(row["proofs"]["state_fields"], 420), "wrong next-day authorization")
    _rotation(incoming, entries)
    return encode([rotation_prefix.SETUP], [setup])

def load(source):
    """Check original bytes before decoding the public synthetic documents."""
    documents = {}
    for name in ("profile.json", "handover.json", "manifest.json"):
        documents[Path(name).stem] = parse(rotation_prefix.fixed(source / name))
    for name, expected in HASHES.items():
        data = (source / name).read_bytes()
        check(sha256(data).hexdigest() == expected, "wrong trial input " + name)
        # The 329-block export exceeds the small replay reader's 5 MB cap.
        documents[Path(name).stem] = json.loads(data)
    return documents


def build(source, prefix):
    """Return checked public rows, ancestry builder, frames and both ABI files."""
    check(sha256(prefix).hexdigest() == rotation_prefix.OUTPUTS["prefix"], "different prefix ABI")
    documents = load(source)
    hand, rotation, suffix = (documents[k] for k in ("handover", "rotation", "suffix"))
    manifests = documents["manifest"], documents["second-manifest"]
    rows = suffix["blocks"]
    start, _, incoming, frames = decode(LAYOUT, prefix)
    check(wire.start(documents["profile"]) == start and wire.pin(start) == rotation_prefix.ANCHOR
          and len(frames) == FIRST - 1, "different prefix")
    check(keccak(b"".join(u(len(f[0])) + f[0] for f in frames)) == blob(hand["blocksKeccak"]),
          "different BLS archive")
    check(blob(hand["profileKeccak"]) == blob(suffix["prefix_pin"]) == rotation_prefix.PROFILE
          and suffix["rotation"] == rotation and blob(manifests[0]["config"]["pin"]) == rotation_prefix.CONFIG
          and rotation["manifest"] == manifests[1] and manifests[0]["config"] == manifests[1]["config"]
          and hand["manifestPin"] == suffix["manifest_pin"] == manifests[0]["manifest_pin"],
          "different handover")
    check(len(rows) == LAST - FIRST + 1 and (suffix["first_slot"], suffix["last_slot"]) == (FIRST, LAST),
          "wrong suffix interval")
    check(manifests[0]["parent"] == hand["last"]["root"] == rows[0]["parent"]
          and manifests[1]["parent"] == rows[SWITCH - FIRST - 1]["root"], "different trial branch")
    auth = hand["authorization"]
    first = rotation_prefix.setup(manifests[0], rotation["rosters"][0], auth["nextRosterProof"], auth["stateProof"])
    check(first[2] == incoming and incoming[2][3] == blob(rotation["removed"])
          and incoming[0][3] == blob(rotation["increased"]), "different old roster")

    history, batch, data = _continuation(frames, rows, manifests)
    check(all(state[16] == start[4][state[1] - 1] for state, *_ in batch), "different activated schedule")
    check(native(287, history.frontier(287)) == blob(suffix["prior_history_frontier"], None),
          "different prior frontier")
    auth = rotation["authorization"]
    index = CHECKPOINTS[0] - FIRST
    check(auth["slot"] == auth["height"] == CHECKPOINTS[0] and rows[index]["root"] == auth["root"]
          and auth["nextRosterProof"] == rows[index]["proofs"]["next_roster"]["state_proof"],
          "different fixing block")
    second = _enrollment(rows[index], batch[index][0], manifests[1], rotation["rosters"][1],
                         auth["nextRosterProof"], auth["stateProof"], incoming)
    return rows, history, batch, data, second


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    _, _, batch, suffix, second = build(args.source, args.prefix.read_bytes())
    print("frames", len(batch), "votes", sum(bool(f[6]) for f in batch))
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in (("suffix-03.abi", suffix), ("day2-03.abi", second)):
        save(args.output / name, data)
        print(name, len(data), sha256(data).hexdigest())


if __name__ == "__main__":
    main()
