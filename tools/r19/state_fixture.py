"""Pack and check a public synthetic, single-checkpoint state example.

The ABI and JSON describe openings at a selected block. Authenticate the
checkpoint separately. The comparison with a retained digest is for test
reproduction only. No live data, relay keys, signatures or network calls.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from identity.verify import h, member, n, w
from reader.codec import ZERO, array, blob, check, fields, parse

from . import daily_wallet
from .block_readings import nic_at, wallet_at
from .local_record import day_keys, nic_keys
from .sepolia import ROOT
from .validator_window import FINALITY, parse_record, past

BASE = ROOT / "fixtures/r19/state"
TYPES = ("bytes", "address", "bytes32", "bytes32", "bytes[]", daily_wallet.OPENING)
NETWORK = bytes.fromhex("1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b")
DAILY_NETWORK = bytes.fromhex("25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070")
WALLET = bytes.fromhex("b910b5df37cee0756d1bda90c3d4bc5b04f1103a")
ART = h("6529.RepCategory.v1", keccak(b"art"))
EXAMPLES = {
    "proofnic": (NETWORK, WALLET),
    "prooflive": (bytes.fromhex("bba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26"),
                  bytes.fromhex("940a0704c52a8f434ac3bf7fa23e2135d8747c59")),
}


def synthetic_person(index):
    """The fixture imports a singleton with legacy identifier 6529000 + index."""
    legacy = (6529000 + index).to_bytes(16, "big") + bytes(16)
    return h("6529.DerivedId.v1", legacy, w(0), w(0x0101))


def individual_key(rater, principal, category=None):
    """The rater's own NIC or category REP is distinct from the recipient's total."""
    matter = b"\x02" if category is None else b"\x01"
    return b"\x07\x01" + rater + matter + b"\x01" + principal + (ZERO if category is None else category)


def keys(wallet, principal, category, rater, day):
    """Canonical ordered request for this example. Use the exact matter and target kind."""
    check(len(category) == len(rater) == 32 and category not in (ZERO, b"\xff" * 32), "invalid category")
    finality, meta, daily, auth = day_keys(day, wallet)
    _, binding, person, nic = nic_keys(wallet, principal)
    rep = b"\x07\x04\x01" + principal + b"\x01"
    personal = individual_key(rater, principal)
    return (meta, daily, auth, binding, person, b"\x01\x0a" + principal + b"\0", nic,
            rep + b"\xff" * 32, rep + category, b"\x07\x05" + category, personal, finality)


def cycle_root(day, value):
    """The daily export commits the first 172 payload bytes under the daily domain."""
    check(len(value) == 280 and n(value[:8]) == day * 86400, "wrong TDH day")
    return h("6529.TdhCycleRoot.v1", DAILY_NETWORK, w(day), w(n(value[:8])), value[8:40],
             w(n(value[40:48])), value[48:80], w(n(value[80:88])), value[88:120],
             w(n(value[120:124])), w(n(value[124:128])), w(n(value[128:136])),
             value[136:168], w(n(value[168:172])))


def verify_absent(block, key, proof):
    """Check a v1 empty or other-leaf terminal against the exact native block and key."""
    compact = b"".join(x[-{2: 4, 3: 8, 4: 8, 5: 8, 14: 8}.get(i, 32):]
                       for i, x in enumerate(block.words) if i)
    prefix = bytes.fromhex("411400010001") + block.fields + compact
    check(2 <= len(key) <= 128 and proof.startswith(prefix), "proof header")
    tree = proof[len(prefix):]
    registration = key[0] == 0x0c
    tag = "6529.RegistrationRoot.v1" if registration else "6529.AppStateRoot.v1"
    check(len(tree) >= 86 + len(key) and tree[0] == 1 + registration and
          h(tag, w(n(tree[1:9])), tree[9:41]) == block.words[6 + registration], "proof root")
    check(tree[41:].startswith(len(key).to_bytes(4, "big") + key + b"\0"), "absence key")
    tail = tree[46 + len(key):]
    depth = n(tail[:2])
    check(depth <= 256 and tail[2:4] in (b"\x02\x00", b"\x03\x01"), "absence terminal")
    path = h("6529.StatePath.v1", key)
    current = ZERO
    if tail[2] == 3:
        check(len(tail) >= 104, "missing other leaf")
        other, digest = tail[4:36], tail[36:68]
        check(other != path and (n(path) ^ n(other)) >> (256 - depth) == 0, "other leaf path")
        current = h("6529.StateLeaf.v1", other, digest)
        tail = tail[64:]
    bitmap, count = n(tail[4:36]), n(tail[36:40])
    check(bitmap % (1 << (256 - depth)) == 0 and bitmap.bit_count() == count and
          len(tail) == 40 + count * 32, "absence encoding")
    cursor = 40
    for bit in range(256 - depth, 256):
        sibling = ZERO
        if bitmap >> bit & 1:
            sibling = tail[cursor:cursor + 32]
            check(sibling != ZERO, "empty sibling")
            cursor += 32
        pair = (sibling, current) if n(path) >> bit & 1 else (current, sibling)
        current = h("6529.StateNode.v1", *pair)
    check(current == tree[9:41], "absence proof")


def art_totals(aggregate, specific, category, height):
    """This example has one Art rating and no other categories. Use two distinct proofs."""
    check(len(aggregate) == len(specific) == 24 and aggregate == specific, "unexpected totals")
    total = int.from_bytes(specific[:16], "big", signed=True)
    check((total, n(specific[16:])) == (17, 1), "unexpected Art rating")
    check(len(category) == 15 and n(category[:4]) == 3 and category[4:7].lower() == b"art",
          "different category")
    created = n(category[7:])
    check(0 < created <= height, "wrong category creation height")
    return {"rep": total, "artRep": total, "categoryCreatedHeight": created, "provedAbsent": 0}


def direct_rating_height(rating, expected, height):
    """Last RATING_SET height. A later protocol reduction may retain this field."""
    updated = n(rating[8:16])
    # In these synthetic transactions the viaGrant option is absent.
    check(len(rating) == 21 and rating[16] == 0 and
          int.from_bytes(rating[:8], "big", signed=True) == expected and
          0 < updated <= height, "wrong individual rating")
    return updated


def verify(data, *, name="proofnic"):
    """Verify the reproducible example against its selected finalized record."""
    network, expected_wallet = EXAMPLES[name]
    args = decode(TYPES, data)
    record, addr, principal, category, proofs, leaf = args
    check(encode(TYPES, args) == data and len(proofs) == 12 and
          all(546 <= len(p) <= 24000 for p in proofs), "noncanonical fixture")
    pin = parse((BASE / f"{name}.pin.json").read_bytes())
    block = parse_record(record, network)
    check(pin["name"] == name and sha256(record).hexdigest() == pin["recordSha256"] and
          block.root == blob(pin["finalizedRoot"]) and
          (block.height, block.epoch, block.rule) == (pin["finalizedHeight"], pin["finalizedEpoch"], 7),
          "different synthetic record")
    wallet = blob(addr, 20)
    check((wallet, principal, category) == (expected_wallet, synthetic_person(1), ART), "wrong subject")
    day, amount, consolidated, basis, weight = wallet_at(block, (addr, proofs[:3], leaf))
    subject, nic, raters = nic_at(block, (addr, [proofs[3], proofs[4], proofs[6]]))
    check(subject == principal, "different rating target")
    requested = keys(wallet, principal, category, synthetic_person(0), day)
    check([blob(k, None, limit=128) for k in pin["stateKeys"]] == list(requested), "different request")
    check(cycle_root(day, block.value(requested[1], proofs[1])) == block.words[9], "different daily export")
    binding = block.value(requested[3], proofs[3])
    person = block.value(requested[4], proofs[4])
    index = 34 + n(person[30:34]) + 12
    check(binding[32:] == b"\x07" + bytes(37) and person[:2] == b"\x01\x01" and person[10:30] == wallet and
          person[34:index - 12] == b"testnic1" and person[index:] == b"\x01" + bytes(9) and
          block.value(requested[5], proofs[5]) == wallet, "wrong singleton import")
    if name == "proofnic":
        for i in (7, 8, 9):
            verify_absent(block, requested[i], proofs[i])
        totals = {"rep": None, "artRep": None, "provedAbsent": 3}
    else:
        a, b, c = (block.value(requested[i], proofs[i]) for i in (7, 8, 9))
        totals = art_totals(a, b, c, block.height)
    updated = direct_rating_height(block.value(requested[10], proofs[10]), nic, block.height)
    check((nic, raters) == (36, 1), "wrong rating")
    if name == "proofnic":
        check(updated == 1893, "different update height")
    previous, _ = past(block, proofs[11])
    check(previous < block.epoch, "wrong embedded finality")
    return {
        "height": block.height, "epoch": block.epoch, "day": day,
        "walletTDH": amount, "identityTDH": consolidated, "weightBasis": basis, "weight": weight,
        "nic": nic, "raters": raters, "previous": previous, "nicUpdatedHeight": updated, **totals,
    }


def pack(bundle, opening, *, name="proofnic"):
    """The opening is the daily header plus the wallet's Merkle path."""
    fields(bundle, "record proofs")
    record = blob(bundle["record"], None, limit=1242)
    _, wallet, leaf = daily_wallet.verify(opening)
    check(blob(opening["network"]) == DAILY_NETWORK and
          blob(opening["root"]) == parse_record(record, EXAMPLES[name][0]).words[9], "wrong daily opening")
    principal = synthetic_person(1)
    expected = keys(wallet, principal, ART, synthetic_person(0), opening["day"])
    proofs = []
    for i, (key, row) in enumerate(zip(expected, array(bundle["proofs"], 12, 12), strict=True)):
        fields(row, "key member stateProof")
        absent = name == "proofnic" and i in (7, 8, 9)
        check(blob(row["key"], len(key)) == key and row["member"] is (not absent), "different proof")
        proofs.append(blob(row["stateProof"], None, limit=24000))
    data = encode(TYPES, (record, wallet, principal, ART, proofs, leaf))
    verify(data, name=name)
    return data


def historical_value(proof, key, root, height):
    """A compact CE state proof carries its own block fields and state words."""
    check(546 <= len(proof) <= 24000 and proof[:6] == bytes.fromhex("411400010001"), "proof layout")
    fields_hash = proof[6:38]
    words = [keccak(b"6529.State.v2")]
    at = 38
    for i in range(1, 18):
        size = {2: 4, 3: 8, 4: 8, 5: 8, 14: 8}.get(i, 32)
        words.append(proof[at:at + size].rjust(32, b"\0"))
        at += size
    check(at == 458 and words[1] == NETWORK and n(words[3]) == height and
          h("6529.BlockRoot.v1", w(1), keccak(b"".join(words)), fields_hash) == root, "wrong prior block")
    return member("0x" + proof.hex(), fields_hash, words, key)


def prior_nic(proof, current, *, link=None):
    """Open NIC one or two Finality links back, never by subtracting a height."""
    verify(current)
    record, _, principal, _, proofs, _ = decode(TYPES, current)
    checkpoint = parse_record(record, NETWORK)
    epoch, root = past(checkpoint, proofs[11])
    head = checkpoint.root
    key = nic_keys(WALLET, principal)[3]
    pin = parse((BASE / "prior-nic.pin.json").read_bytes())
    expected = 27
    if link is not None:
        check(epoch == pin["finalizedEpoch"] and root == blob(pin["finalizedRoot"]) and
              head == blob(pin["head"]), "different intermediate block")
        f = historical_value(link, FINALITY, root, pin["finalizedHeight"])
        check(len(f) == 145 and n(f[81:89]) < epoch, "wrong intermediate finality")
        head, epoch, root = root, n(f[81:89]), f[89:121]
        pin = parse((BASE / "prior-older-nic.pin.json").read_bytes())
        expected = 31
    check(epoch == pin["finalizedEpoch"] and root == blob(pin["finalizedRoot"]) and
          head == blob(pin["head"]), "different carried finality point")
    value = historical_value(proof, key, root, pin["finalizedHeight"])
    check(value == expected.to_bytes(16, "big") + (1).to_bytes(8, "big"), "wrong prior total")
    return {"height": pin["finalizedHeight"], "epoch": epoch, "nic": expected, "raters": 1}


def prior_claims(bundle, *, older):
    fields(bundle, "record proofs")
    stem = "prior-older-nic" if older else "prior-nic"
    pin = parse((BASE / f"{stem}.pin.json").read_bytes())
    record = blob(bundle["record"], None, limit=1242)
    checkpoint = parse_record(record, NETWORK)
    check(sha256(record).hexdigest() == pin["recordSha256"] and
          checkpoint.root == blob(pin["finalizedRoot"]) and checkpoint.epoch == pin["finalizedEpoch"],
          "different prior record")
    request = {stem: nic_keys(WALLET, synthetic_person(1))[3]}
    if not older:
        request["prior-finality"] = FINALITY
    check(["0x" + k.hex() for k in request.values()] == pin["stateKeys"], "wrong prior request")
    rows = array(bundle["proofs"], len(request), len(request))
    files = {}
    for (name, key), row in zip(request.items(), rows, strict=True):
        fields(row, "key member stateProof")
        check(blob(row["key"], len(key)) == key and row["member"] is True, "wrong prior key")
        proof = blob(row["stateProof"], None, limit=24000)
        check(len(proof) >= 546, "truncated proof")
        checkpoint.value(key, proof)
        files[BASE / f"{name}.bin"] = proof
    prior_nic(files[BASE / f"{stem}.bin"], (BASE / "proofnic.abi").read_bytes(),
              link=(BASE / "prior-finality.bin").read_bytes() if older else None)
    return files


def art_rating(proof, current, *, bundle=None):
    """Verify the separate rater's Art proof at the same root as the twelve facts."""
    summary = verify(current, name="prooflive")
    record, _, principal, category, _, _ = decode(TYPES, current)
    block = parse_record(record, EXAMPLES["prooflive"][0])
    key = individual_key(synthetic_person(0), principal, category)
    pin = parse((BASE / "prooflive.pin.json").read_bytes())
    personal = parse((BASE / "prooflive-art-rating.pin.json").read_bytes())
    check(personal == {**pin, "stateKeys": ["0x" + key.hex()]}, "different individual rating pin")
    if bundle is not None:
        fields(bundle, "record proofs")
        row, = array(bundle["proofs"], 1, 1)
        fields(row, "key member stateProof")
        check(blob(bundle["record"], None, limit=1242) == record and row["member"] is True and
              blob(row["key"], len(key)) == key and blob(row["stateProof"], None, limit=24000) == proof,
              "different individual rating response")
    check(546 <= len(proof) <= 24000, "invalid individual rating proof")
    updated = direct_rating_height(block.value(key, proof), summary["artRep"], block.height)
    check(updated >= summary["categoryCreatedHeight"], "rating predates its category")
    return {"height": block.height, "epoch": block.epoch, "rating": summary["artRep"],
            "artUpdatedHeight": updated, "categoryCreatedHeight": summary["categoryCreatedHeight"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claims", type=Path, help="claims.json from checked_schedule.run_native_claims")
    parser.add_argument("--day", type=Path, help="matching synthetic day with wallet openings")
    parser.add_argument("--write", action="store_true", help="create absent fixture files")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--prior", action="store_true", help="check the prior, finalized NIC path")
    selection.add_argument("--prior-older", action="store_true", help="check NIC two Finality links back")
    selection.add_argument("--art-rating", action="store_true", help="check the separate individual REP path")
    selection.add_argument("--example", choices=EXAMPLES, default="proofnic")
    args = parser.parse_args()
    historical = args.prior or args.prior_older
    path = BASE / ("prooflive-art-rating.bin" if args.art_rating else
                   "prior-older-nic.bin" if args.prior_older else
                   "prior-nic.bin" if args.prior else f"{args.example}.abi")
    if args.claims or args.day or args.write:
        if not args.claims or bool(args.day) == (historical or args.art_rating):
            parser.error("provide --claims and use --day only for a complete fixture")
        bundle = parse(args.claims.read_bytes())
        if historical:
            fixtures = prior_claims(bundle, older=args.prior_older)
        elif args.art_rating:
            row, = array(bundle["proofs"], 1, 1)
            proof = blob(row["stateProof"], None, limit=24000)
            art_rating(proof, (BASE / "prooflive.abi").read_bytes(), bundle=bundle)
            fixtures = {path: proof}
        else:
            day = parse(args.day.read_bytes())
            subject = EXAMPLES[args.example][1]
            selected, = [entry for entry in day["openings"] if blob(entry["wallet"], 20) == subject]
            fixtures = {path: pack(bundle, {**day, **selected}, name=args.example)}
        for target, data in fixtures.items():
            if args.write and not target.exists():
                with target.open("xb") as file:
                    file.write(data)
            check(target.read_bytes() == data, "different fixture")
    body = path.read_bytes()
    if historical:
        results = prior_nic(body, (BASE / "proofnic.abi").read_bytes(),
                            link=(BASE / "prior-finality.bin").read_bytes() if args.prior_older else None)
    elif args.art_rating:
        results = art_rating(body, (BASE / "prooflive.abi").read_bytes())
    else:
        results = verify(body, name=args.example)
    print(len(body), sha256(body).hexdigest(), results)
