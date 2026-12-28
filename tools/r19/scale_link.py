"""Replay precommitted synthetic unit-weight histories on a fresh local Prague EVM."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check

from . import compact, scale_roster, scale_vote
from . import native_relay as wire
from .annual_cost_local import artifact
from .compact import hx, read
from .daily_cost import chain
from .sepolia import raw
from .shs_cost import STATE, Lab

LINK = f"({compact.POINT},{compact.POINT},bytes[2],bytes[8],bytes[2],{wire.FRAME}[9],bytes[9],bytes)"
PINS = {
    1000: (
        "b16931edea953ac88c7bb81b93538f8bc1e036a24369b73cdf6c3d38ff39bcd3",
        "a901e70476d7f52332641fd7e1aa7d114937c3501e9e07bb1473c9bd6e455ac1",
    ),
    11781: (
        "b69504fee25c4e0c8a9551cb01d1c342278cccda952046b5e3cbd6b9bed7bb28",
        "89452fdd0929753a540a4aa6d62dfe642eac8134410790c1a8e4086d5dafd839",
    ),
    13796: (
        "2d9ede3a1bfec024dc8b5fd12144db1de00788f369a86fa350b2d72b35141e93",
        "fa5732164e015171f1b800c15b838c877ce6d08d5e1784f4bcc1a1f8e2da7ec1",
    ),
}
FACTORY = bytes.fromhex(
    "f8f4a3f2cb380309c3c1312e7eae10a39ebc146c7b1c2fc5a774b8e50873eb60"
)
READER = bytes.fromhex(
    "65324e756e31306b92521ed211079ee1896b08ca0d321f469fe9681af49f1fe4"
)
HISTORIES = {
    13796: "3a9f0dfc71c32a64bbcb1319bb1d4d2be5c7967e68c3b8ec7640295357ac3482",
    11781: "c3af3efe16cf3860d56d22677e531ee84b8261e88fcde8201ae53d2236457667",
    1000: "ed526a57a0ecdde018f2c09e00c7c01b7af35450206b0fb82bd784d57b983419",
}


def signed_prefix(root, read_row, expected):
    """Match the export and all 72 signed frames against the closed, length-prefixed copy."""
    digest = sha256()
    with (root / "blocks.bin").open("rb") as f:
        for i in range(1, 73):
            item = read_row(i)
            check(item["height"] == item["slot"] == i, "gap in scale history")
            data = raw(item["raw"])
            record = len(data).to_bytes(8, "big") + data
            check(data and f.read(len(record)) == record, "different signed block")
            digest.update(record)
        check(f.read(1) == b"", "trailing signed block")
    check(digest.hexdigest() == expected, "different history hash")


def check_credit(row, size):
    """The only omitted member of the final two epochs is duty 65, offset zero."""
    h = row["height"]
    check(64 <= h <= 72 and len(row["votes"]) == 1, "missing scale duty")
    vote = row["votes"][0]
    count = size * h // 8 - size * (h - 1) // 8
    required = [1] * count
    if h == 66:
        required[0] = 0
    check(vote["slot"] == h - 1 and vote["counts"] == required, "wrong missing voter")
    check(
        row["first"]
        == [
            {"index": i, "keyId": k, "slot": h - 1, "w": 1, "weight": 1}
            for i, k in zip(vote["keyIndices"], vote["keyIds"], strict=True)
        ]
        and len(row["first"]) == sum(required)
        and row["counts"]
        == [
            {"keyId": k, "target": "Current" if h % 8 else "Previous", "weight": 1}
            for k in vote["keyIds"]
        ],
        "different first credit",
    )
    check(
        row["prevTargetWeight"] == size - int(h == 72)
        and row["currTargetWeight"] == size * (h % 8) // 8 - int(66 <= h < 72),
        "different boundary weight",
    )


def replay_checks(root, archive, tip):
    rows, read_row = archive.data, archive.row
    n = archive.profile.size
    summary = read(rows / "summary.json")
    check(
        tip["bootstrapSha256"] == PINS[n][0]
        and tip["profileSha256"] == PINS[n][1]
        and tip["keys"] == n
        and tip["historySha256"] == "0x" + HISTORIES[n]
        and tip["network"] == hx(archive.start[-1][0])
        and tip["genesisRoot"] == hx(archive.start[2])
        and tip["height"] == tip["slot"] == 72
        and tip["head"] == read_row(72)["root"]
        and tip["omittedVoteSlot"] == 65
        and tip["omittedCommitteeOffset"] == 0,
        "different sealed tip",
    )
    signed_prefix(root, read_row, HISTORIES[n])
    for h in range(64, 73):
        check_credit(read_row(h), n)
    records = [
        json.loads(line) for line in (rows / "records.jsonl").read_bytes().splitlines()
    ]
    check(
        summary["readPortMatched"] is True
        and summary["reopenedMemoryStoreMatched"] is True
        and summary["genesis"] == tip["genesisRoot"]
        and all(
            summary[k] == tip[k]
            for k in (
                "height",
                "slot",
                "network",
                "head",
                "recordSha256",
                "finalizedEpoch",
                "finalizedHeight",
                "finalizedRoot",
            )
        )
        and summary["observedRecords"] == len(records) == 6
        and tip["finalizedEpoch"] == 7
        and tip["finalizedHeight"] == 56
        and tip["finalizedRoot"] == read_row(56)["root"]
        and tip["recordSha256"]
        == records[-1]["recordSha256"]
        == sha256((rows / "record.bin").read_bytes()).hexdigest(),
        "different sealed replay",
    )
    for epoch, r in enumerate(records, 2):
        h = epoch * 8
        seen = read_row(h + 16)
        check(
            r["epoch"] == epoch == seen["finalizedEpoch"]
            and r["height"] == r["slot"] == h
            and r["root"] == read_row(h)["root"] == seen["finalizedRoot"]
            and r["seenAtHeight"] == r["seenAtSlot"] == h + 16,
            "different native finalization",
        )


def profile_start(p):
    state = wire.state(p["anchorState"])
    check(
        state[0] == raw(p["network"]) and state[3] == 20746 * 86400000,
        "wrong network or clock",
    )
    for i, r in enumerate(p["schedule"]):
        check(
            r["version"] == i + 1
            and r["activationSlot"] == 2880 * i
            and r["slotMs"] == 30000
            and r["committeeCap"] == 200
            and r["maxCommitteesPerSlot"] == 16
            and r["slotsPerEpoch"] == 8,
            "wrong scale clock",
        )
    return (
        raw(p["genesisFilesRoot"]),
        raw(p["activationId"]),
        raw(p["anchorRoot"]),
        raw(p["releaseSha256"]),
        tuple(raw(r["activatedRoot"]) for r in p["schedule"]),
        raw(p["anchorHeader"]),
        state,
    )


class Archive(compact.Builder):
    """Only the exact three independently pinned starts, each with its own devnet release."""

    def __init__(self, root):
        self.data = root / "rows"
        self.material = root / "openings"
        boot = read(root / "BOOTSTRAP.json")
        n = boot["keys"]
        check(
            n in PINS
            and (
                sha256((root / "BOOTSTRAP.json").read_bytes()).hexdigest(),
                sha256((self.data / "profile.json").read_bytes()).hexdigest(),
            )
            == PINS[n],
            "different origin",
        )
        self.start = profile_start(read(self.data / "profile.json"))
        check(
            hx(self.start[2]) == boot["genesisRoot"] and boot["omittedVoteSlot"] == 65,
            "different pin",
        )
        self.profile = scale_roster.load(self.data)
        check(
            self.profile.size == n and self.profile.root == self.start[-1][11],
            "different roster",
        )
        self.mixes, _ = scale_roster.validate(self.profile, self.data)
        self.count, self.levels, self.cache = 0, [], {}
        replay_checks(root, self, read(root / "tip.json"))
        self.by_id = {
            p["keyId"]: raw(p["pubkey"]) + raw(p["uncompressed"])
            for p in self.profile.entries
        }

    def proof(self, e):
        data = read(self.material / f"{e}.json")
        check(data["root"] == self.row(data["height"])["root"], "wrong opening")
        return data["proofs"]

    def link(self):
        base = self.proof("p8")
        keys = compact.proofkeys(8, slot_ms=30000) + ["0x0c190000000000000006"]
        parent = [raw(base[k]) for k in keys]
        ends = [raw(self.proof(e)["0x0c1a"]) for e in (8, 9)]
        frames = []
        proposers = []
        for i in range(64, 73):
            row = self.row(i)
            frame = list(wire.frame(row))
            check(
                len(frame[4]) == 1 and row["height"] == row["slot"] == i,
                "wrong dense frame",
            )
            frame[4] = [b""]
            frames.append(frame)
            proposers.append(self.by_id[row["proposer"]])
        return (
            compact.point(self.row(48)),
            compact.point(self.row(63)),
            [self.history(0, 48), self.history(48, 63)],
            parent,
            ends,
            frames,
            proposers,
            scale_roster.indices(self.profile, 63, self.mixes[7]),
        )


def state_at(b, h, pin):
    f = b.start[-1] if h == 0 else wire.state(b.row(h)["state"])
    root = b.start[2] if h == 0 else raw(b.row(h)["root"])
    digest = keccak(encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), f]))
    cont = keccak(
        encode(
            ["bytes32", "bytes32", "bytes32", "uint64", "bytes32"],
            [pin, f[11], f[12], f[13], f[16]],
        )
    )
    return encode(
        [STATE], [(f[0], root, digest, f[4], h, h, f[3], f[1], f[16], f[11], cont, 1)]
    )


def setup(lab, b):
    for name, runtime in (("UnitFactory", FACTORY), ("UnitOpenings", READER)):
        code, _ = lab.push(name, "constructor")
        check(keccak(code) == runtime, "different helper")
    lab.push(
        "UnitLink",
        "constructor",
        b.start,
        lab.addresses["UnitFactory"],
        lab.addresses["UnitOpenings"],
    )
    pin = compact.tag("UnitLink", wire.pin(b.start), FACTORY, READER)
    check(
        lab.call("UnitLink", "bootstrap") == pin
        and lab.call("UnitLink", "latest") == state_at(b, 0, pin),
        "wrong trusted state",
    )
    for name, get in (("UnitRoster", "roster"), ("UnitVote", "votes")):
        lab.artifacts[name] = artifact(lab.out, name, name)
        lab.addresses[name] = hx(lab.call("UnitLink", get)[-20:])
    check(
        lab.call("UnitVote", "roster") == lab.call("UnitLink", "roster"),
        "different vote roster",
    )
    return pin


CAPSULE = [wire.START, "bytes[]", "bytes[]", "bytes", "bytes"]


def capsule(rpc, lab, b, data, claim):
    """Re-extract all preparation calls from the mined transactions in submission order."""
    groups = {"UnitRoster": [], "UnitVote": []}
    for receipt in lab.receipts:
        name = receipt["action"].split(".")[0]
        if name not in groups:
            continue
        tx = rpc("eth_getTransactionByHash", receipt["tx"])
        contents = raw(tx["input"])
        check(
            receipt["accepted"]
            and receipt["calldata"] == hx(keccak(contents))
            and tx["to"] == lab.addresses[name]
            and tx["blockHash"] == receipt["block"],
            "different preparation bytes",
        )
        groups[name].append(contents)
    return encode(CAPSULE, [b.start, *groups.values(), data, claim[-1]])


def deliver(lab, b, data, pin):
    """Check the signed boundary, publication, duplicate and application claim."""
    result, logs = lab.push("UnitLink", "advance", data, seat=2, preview=1)
    check(
        result == lab.call("UnitLink", "latest") == state_at(b, 48, pin),
        "bad checkpoint",
    )
    print("accepted", lab.receipts[-1]["gas"], flush=True)
    check(
        len(logs) == 2
        and logs[0]["topics"]
        == [hx(keccak(b"Supported(bytes32,uint64,uint64)")), b.row(64)["root"]]
        and decode(["uint64", "uint64"], raw(logs[0]["data"]))
        == (b.row(71)["currTargetWeight"], b.row(72)["prevTargetWeight"]),
        "wrong timely total",
    )
    check(
        logs[1]["topics"]
        == [
            hx(keccak(b"Advanced(bytes32,uint64,bytes32,uint64)")),
            b.row(48)["root"],
            hx(compact.word(48)),
        ]
        and raw(logs[1]["data"])
        == raw(b.row(48)["stateCommitment"]) + compact.word(b.row(48)["timeMs"]),
        "wrong publication",
    )
    lab.push("UnitLink", "advance", data, seat=1, refused="BadProof()")
    check(lab.call("UnitLink", "latest") == result, "changed on repeat")
    lab.push("StateFacts", "constructor", lab.addresses["UnitLink"], pin)
    claim = (
        raw(b.row(48)["root"]),
        bytes.fromhex("0c1a"),
        raw(b.proof(6)["0x0c1a"]),
    )
    answer, _ = lab.push("StateFacts", "value", *claim, seat=1)
    present, value = decode(["bool", "bytes"], answer)
    check(
        present
        and len(value) == 149
        and value[:4] == bytes.fromhex("0c1a0001")
        and value[93:125] == raw(b.row(48)["finalizedRoot"]),
        "earlier finalized state differs",
    )
    return claim, value


def run(root, out, proof=None):
    b = Archive(root)
    begin = perf_counter()
    data = encode([LINK], [b.link()])
    build = round((perf_counter() - begin) * 1000, 3)
    print("built", len(data), build, flush=True)
    with chain() as rpc:
        lab = Lab(rpc, out)
        pin = setup(lab, b)
        print("setup", hx(pin), flush=True)
        scale_roster.populate(lab, b.profile)
        for e in (7, 8):
            scale_roster.prepare(lab, b.profile, e, b.mixes[e])
        counts = scale_vote.verify(lab, b.profile, b.data)
        check(
            lab.call("UnitLink", "latest") == state_at(b, 0, pin),
            "preparation changed state",
        )
        print("prepared", counts, flush=True)
        claim, value = deliver(lab, b, data, pin)
        witness = capsule(rpc, lab, b, data, claim)
        if proof:
            with proof.open("xb") as f:
                f.write(witness)
        return {
            "capsuleSha256": sha256(witness).hexdigest(),
            "pin": hx(pin),
            "root": b.row(48)["root"],
            "size": b.profile.size,
            "timely": b.row(71)["currTargetWeight"],
            "counts": counts,
            "receipts": lab.receipts,
            "claim": hx(value),
            "buildMs": build,
        }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "artifacts", "output"):
        p.add_argument(name, type=Path)
    p.add_argument(
        "--proof",
        type=Path,
        help="write a new ABI replay of the mined preparation calls and final proof",
    )
    a = p.parse_args()
    check(not a.output.exists(), "occupied")
    check(
        not a.proof
        or (not a.proof.exists() and a.proof.resolve() != a.output.resolve()),
        "occupied capsule",
    )
    value = run(a.root, a.artifacts, a.proof)
    with a.output.open("x", encoding="utf8") as f:
        json.dump(value, f, indent=2, sort_keys=True)
    print(value["size"], value["root"])


if __name__ == "__main__":
    main()
