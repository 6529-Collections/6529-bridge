"""Match each public execution output to the signed projection before local delivery."""

import json
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.shs_quorum.rehearse import LINK, test_case
from research.stone_duty.packing import evidence
from research.stone_duty.wire import HEADER, PARAMS, PROGRAM, Stone
from tools.r19.daily_cost import hx
from tools.r19.shs_cost import OPENINGS, PREFIX, REGISTERED, fixed

MANIFEST = "b8a928f2276149c196ab39d7264d3ba753c6515677a1a7245dcba229945c15b8"
CPU = "c12d641f69195b8040fea03727ce1d94036e5197b0e38abe5abbc07a4dd4f2ce"
CONSUMER = "b0791d7fe8fd1d4f520846f92fb8b7970f1157a593ae9039bf517e5e8467054c"
PINS = "c94cb08ad1b6481bc22db25e2061b5c81086fed36923a6f26e8ce45cee3e2afe"


def selected(manifest):
    packet, link = test_case()
    source = json.loads(fixed(manifest, MANIFEST))
    check(
        source["case"] == [264, 296, 312, 320]
        and source["packetSha256"] == sha256(packet).hexdigest(),
        "wrong link",
    )
    _, day, _ = decode(
        OPENINGS, fixed(PREFIX.with_name("trial-02.abi"), REGISTERED.day_sha)
    )
    rows = {r["id"]: r for r in source["rows"]}
    check(len(rows) == len(source["rows"]) == 24, "unexpected duty count")
    digests, ids = [], []
    for f in link[6]:
        slot = f[0][2]
        parts = list(f)
        for idx, role, name in [(3, 2, "p"), (4, 3, "r"), (6, 1, "v")]:
            sig = f[idx]
            if not sig:
                check(role == 1, "missing proposal or reveal")
                continue
            ident = f"{slot}-{name}"
            row = rows[ident]
            key_idx = f[5] if role == 1 else f[1]
            grant = day[2][key_idx]
            duty = slot - (role == 1)
            leaf = duty - grant[1]
            digest = keccak(sig)
            check(
                (
                    row["role"],
                    row["index"],
                    row["included"],
                    row["duty"],
                    row["first"],
                    row["leaf"],
                )
                == (role, key_idx, slot, duty, 288, leaf)
                and grant[1:3] == (288, 64)
                and len(sig) == 2264
                and int.from_bytes(sig[:4], "big") == leaf
                and grant[3][role - 1].hex() == row["pk"]
                and sha256(sig).hexdigest() == row["signatureSha256"]
                and digest.hex() == row["signatureHash"],
                "different native duty " + ident,
            )
            ids.append(ident)
            parts[idx] = digest
        digests.append(tuple(parts))
    check(ids == list(rows), "unexpected duty order")
    short = encode([LINK], [(*link[:6], digests)])
    check(len(packet) - len(short) == 24 * 2240, "wrong reduction")
    return packet, link, short, rows


def read_one(folder, meta, r):
    """The digest identifies the measured run. The deployed verifier checks the proof."""
    w = json.loads(fixed(folder / (r["id"] + ".json"), meta["wireSha256"]))
    program = bytes.fromhex(w["program"])
    check(
        keccak(program).hex() == PROGRAM
        and len(program) == 2118 * 32
        and (w["paramsHash"], w["headerHash"]) == (PARAMS, HEADER),
        "different program",
    )
    key, msg, digest = (bytes.fromhex(r[k]) for k in ("pk", "msg", "signatureHash"))
    check(
        (w["pk"], w["message"], w["duty"], w["first"], w["signatureHash"])
        == (key.hex(), msg.hex(), r["duty"], 288, digest.hex()),
        "different proof input",
    )
    args = (key, msg, r["leaf"], digest)
    proof = bytes.fromhex(w["proof"])
    ev = w["proofWords"].to_bytes(2, "big") + evidence(w)
    check(
        len(proof) - 24 == meta["proofBytes"]
        and sha256(proof[:-24]).hexdigest() == meta["proofSha"]
        and sha256(ev).hexdigest() == meta["evidenceSha256"],
        "different proof encoding",
    )
    words = [int.from_bytes(v, "big") for v in (key[:20], key[20:], msg[:20], msg[20:])]
    words.extend(
        [
            r["leaf"],
            int.from_bytes(digest[:16], "big"),
            int.from_bytes(digest[16:], "big"),
        ]
    )
    claim = hx(keccak(encode(["uint256[7]"], [words])))
    memory = hx(w["p"][20].to_bytes(32, "big"))
    check(
        claim == meta["claimHash"] and memory == meta["memoryHash"], "different outputs"
    )
    return program, (r["id"], args, ev, claim, memory)


class Series(Stone):
    table = "ProofTable"
    profile_types = ("bytes32", "bytes32")

    def __init__(self, folder, idx, pin, rows):
        self.art = json.loads(fixed(folder / "strict/cpu.json", CPU))
        extra = json.loads(fixed(folder / "strict/verifier.json", CONSUMER))
        check(self.art.keys().isdisjoint(extra), "conflicting artifact")
        self.art.update(extra)
        self.art["DutyVerifier"] = self.art.pop("StrictDutyVerifier")
        data = json.loads(fixed(idx, pin))
        check(
            data["buildPinsSha256"] == PINS
            and data["inputManifestSha256"] == MANIFEST
            and data["complete"] == len(data["rows"]) > 0,
            "wrong manifest",
        )
        keys = [m["id"] for m in data["rows"]]
        check(
            keys == [n for n in rows if n in keys]
            and data["remaining"] == [n for n in rows if n not in keys],
            "different archive order",
        )
        self.ready = []
        self.profile = (bytes.fromhex(PARAMS), bytes.fromhex(HEADER))
        self.runtime = {}
        for meta in data["rows"]:
            program, task = read_one(folder / "batch", meta, rows[meta["id"]])
            if not self.ready:
                self.program = program
            check(self.program == program, "guest changed")
            self.ready.append(task)

    def prepare_transport(self, store):
        # Every call contains a complete compact proof.
        self.parts = (self.setup[1], self.setup[1])
