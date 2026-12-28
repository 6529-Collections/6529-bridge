"""Bind the previous sealed native authorization to V39's two exact observations."""

from dataclasses import dataclass
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.action import DEST, SCHEMA
from research.r20.model import OBS, commitment
from research.r20_compact.replay import describe
from research.r20_reuse import outbound as src
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import hx, raw

VERSION = 39
RECEIVER = "ba911fa159288f9c7921aca3d7f151ee84cb7065256bd65733452a0c567effae"
VALUE = "b19999fdf97f47065b78ff01335bbdec3246ce81678fb8e60368788ca36aa3f0"
ROOTS = {
    5776: "0x51d97ac3d3d2a28a966b4925c9c0d9f5a01ee5579c70ad5f185d80778265b17a",
    5800: "0xd1a1ed60af2339bb8eae902ebd8f08abded0d8703b8b37acdabc45a2adadce31",
}
# These pins identify the full T..T+7 support trial. A shorter proof changes the observation.
PUBLISHED = {
    5776: "0x53c5024c78fc8f46a823bc1dca0141327ea7fea3630bbebfcbad86e813f7d46c",
    5800: "0xc507279d9d9677649351ced59da9370082c33faefa41eec025444b3929bcd7ab",
}
PROOFS = {
    5776: "10d14cc072a37350c7cd83a56f51097e8aa6926b6c69a171f7e2a3333db84004",
    5800: "c963c07739f4b17b12867fbb9f2e9b7d2291014c76d2818bc6178e4bfe093c8d",
}


@dataclass(frozen=True)
class Opening:
    observation: tuple
    proof: bytes
    terminal: bytes

    @property
    def slot(self):
        return self.observation[0][4]

    @property
    def abi(self):
        return encode([OBS], [self.observation])

    def arguments(self):
        return self.observation, src.PROPOSAL, bytes([1]) * 32, self.proof

    def summary(self):
        return {
            "slot": self.slot,
            "source": hx(self.observation[0][1]),
            "stored": hx(commitment(self.observation)),
            "abi": hx(self.abi),
            "terminal": hx(self.terminal),
            "proof": hx(self.proof),
        }


def openings(directory):
    loaded, action = src.load(directory)
    _, _, _, _, frames, paths = loaded
    check(
        action.event_id == src.EVENT
        and action.value.startswith(SCHEMA)
        and len(action.value) == 280
        and keccak(action.value).hex() == VALUE,
        "different action-c record",
    )
    results = []
    for slot in src.SLOTS:
        point = frames[slot - 1]
        s = point[1]
        at, root, state_root, _ = describe(point)
        target = describe(frames[slot + 15])[1]
        terminal = describe(frames[slot + 22])[1]
        check(
            at == slot == s[2] == s[4] * 8
            and s[1] == 20
            and s[0] == src.NETWORK_ID
            and s[16] == src.SCHEDULE
            and hx(root) == ROOTS[slot]
            and {"epoch": s[4], "at": slot + 16, "root": hx(root)}
            in frames.finalizations,
            "source finalization",
        )
        final = (
            s[0],
            root,
            state_root,
            s[4],
            slot,
            s[2],
            s[3],
            s[1],
            s[16],
            s[11],
            target,
            VERSION,
        )
        o = final, slot + 16, slot + 23, s[11]
        leaf = paths[slot][hx(action.key)]
        item = Opening(o, leaf, terminal)
        check(
            len(item.abi) == 480
            and hx(commitment(o)) == PUBLISHED[slot]
            and sha256(leaf).hexdigest() == PROOFS[slot],
            "different observation or path",
        )
        results.append(item)
    return tuple(results)


def receiver(path, controller, runtime):
    """The caller supplies the pinned archive. The source signed the receiver CREATE address."""
    data = path.read_bytes()
    check(sha256(data).hexdigest() == RECEIVER, "receiver artifact")
    artifact = parse(data)
    (record,) = artifact["storageLayout"]["storage"]
    check(
        record["label"] == "records"
        and record["slot"] == "0"
        and record["offset"] == 0
        and record["type"] == "t_mapping(t_bytes32,t_bytes32)",
        "receiver mapping",
    )
    origin = controller, raw(runtime), src.PIN, src.NETWORK_ID, src.SCHEDULE, VERSION
    init = calldata(artifact, "constructor", origin)
    layout = artifact["deployedBytecode"]
    template = bytearray(raw(layout["object"]))
    refs = layout["immutableReferences"]
    words = encode(
        ["address", "bytes32", "bytes32", "bytes32", "bytes32", "uint32"], origin
    )
    for start, key in zip(range(0, len(words), 32), sorted(refs, key=int), strict=True):
        for entry in refs[key]:
            pos = entry["start"]
            check(
                entry["length"] == 32 and template[pos : pos + 32] == bytes(32),
                "immutable layout",
            )
            template[pos : pos + 32] = words[start : start + 32]
    check(len(init) <= 2 + 2 * 49152 and 0 < len(template) <= 24576, "reader size")
    return artifact, init, bytes(template)


def trusted_projection():
    return {
        "chainId": 31337,
        "version": VERSION,
        "closed": src.CLOSED,
        "profile": src.PROFILE,
        "blocks": src.BLOCKS,
        "transactions": src.TXS,
        "bootstrap": hx(src.PIN),
        "network": hx(src.NETWORK_ID),
        "schedule": hx(src.SCHEDULE),
        "proposal": hx(src.PROPOSAL),
        "event": hx(src.EVENT),
        "receiver": hx(DEST),
        "payload": hx(bytes([1]) * 32),
        "valueKeccak": hx(bytes.fromhex(VALUE)),
        "issuedMs": src.ISSUE,
        "validFromMs": src.VALID_FROM,
        "validUntilMs": src.UNTIL,
    }
