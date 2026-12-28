"""Use the same authenticated duties in eight disjoint groups of three."""

import json

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.stone_duty.packing import evidence
from tools.r19.daily_cost import hx
from tools.r19.shs_cost import fixed

from .inputs import CPU, Series

PROGRAM = "c80a9b014c7faf725c670996881a253c218ac12692bc33e7477bda1ba8d1c248"
HEADER = "03788a40bfc4ec8d76ce72c5e1ed4787cd35f93e238518be637e403383dc9469"
PARAMS = "34c86ff770abaf79f3fd3f9ef364b8f700bcc7475e2d2651e66cb050887a2001"
CONSUMER = "85ba0626c122040930e0dde636c53e0e37c52be8d61f91af5197bbc9cc688b92"
ZERO_PROOF = "fdf6883ba17ee34917b1185d137d0c8ba3abf001a47903bc9dc4194d49c9c131"


def duty(row):
    return (
        bytes.fromhex(row["pk"]),
        bytes.fromhex(row["msg"]),
        row["duty"],
        row["first"],
        bytes.fromhex(row["signatureHash"]),
    )


def outputs(duties):
    words = []
    for key, message, slot, first, digest in duties:
        words.extend(
            int.from_bytes(b, "big")
            for b in (key[:20], key[20:], message[:20], message[20:])
        )
        words.extend(
            [
                slot - first,
                int.from_bytes(digest[:16], "big"),
                int.from_bytes(digest[16:], "big"),
            ]
        )
    return hx(keccak(encode(["uint256[21]"], [words])))


def tuple_args(d):
    key, msg, slot, first, digest = d
    return key, msg, slot - first, digest


class Triples(Series):
    table = "TripleTable"

    def __init__(self, folder, idx, pin, rows):
        self.art = json.loads(fixed(folder / "strict/cpu.json", CPU))
        extra = json.loads(fixed(folder / "triple/build.json", CONSUMER))
        check(self.art.keys().isdisjoint(extra), "conflicting triple artifact")
        self.art.update(extra)
        self.art["DutyVerifier"] = self.art.pop("TripleDutyVerifier")
        self.runtime = {}
        self.profile = bytes.fromhex(PARAMS), bytes.fromhex(HEADER)
        self.ready = []
        self.empty = pin == ZERO_PROOF
        packed = fixed(idx, pin)
        if self.empty:
            entries = [{"id": "00", "wireSha256": pin}]
        else:
            entries = json.loads(packed)["rows"]
        check(0 < len(entries) <= 8, "expected one to eight groups")
        ids = list(rows)
        for j, entry in enumerate(entries):
            name = f"{j:02d}"
            check(name == entry["id"], "incomplete or unordered groups")
            raw = (
                packed
                if self.empty
                else fixed(folder / "triple" / (name + ".json"), entry["wireSha256"])
            )
            w = json.loads(raw)
            group = w["duties"]
            program = bytes.fromhex(w["program"])
            check(
                keccak(program).hex() == PROGRAM
                and len(program) == 2135 * 32
                and (w["paramsHash"], w["headerHash"]) == (PARAMS, HEADER),
                "wrong triple program",
            )
            if j == 0:
                self.program = program
            names = ids[3 * j : 3 * j + 3]
            tuples = tuple(duty(rows[k]) for k in names)
            check(
                [r["id"] for r in group] == names
                and tuple(duty(r) for r in group) == tuples
                and program == self.program,
                "wrong triple of native duties",
            )
            ev = w["proofWords"].to_bytes(2, "big") + evidence(w)
            memory = hx(w["p"][20].to_bytes(32, "big"))
            self.ready.append((name, (tuples,), ev, outputs(tuples), memory))
