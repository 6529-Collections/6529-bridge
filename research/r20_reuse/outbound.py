"""Frozen public inputs and the two application proofs in the signed lab history."""

from hashlib import sha256
from types import SimpleNamespace

from eth_abi import encode
from eth_hash.auto import keccak

from identity.verify import member
from reader.codec import check, parse, u
from research.r20.action import DEST, KIND, LOCAL, NETWORK, POLICY, SCHEMA, Action
from research.r20.model import START, STEP
from research.r20_compact.source import point
from research.r20_native import action as signed
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import NATIVE_STATE
from tools.r19.state_fixture import verify_absent

PROFILE = "3045bb81f9bb9db110156b6f875d477fa5f8a97af3d8a91282ffc892f5f79f1a"
PIN = bytes.fromhex("425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a")
ROOT = bytes.fromhex("b9810910bb6bbd9acbda0bdc807a322844e325e576a733aef06407b9546e5283")
NETWORK_ID = bytes.fromhex(
    "363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031"
)
RELEASE = bytes.fromhex(
    "edf1001a06f234f2a3f04888e4e5202a6019ddbeccaab3d521d458224dc7a529"
)
CLOSED = "5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0"
BLOCKS = "24dd3dbda5d0dc22902da38fee619fe19a775346f3ef721807f4b1ae2b82d966"
SCHEDULE = bytes.fromhex(
    "9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d"
)
TXS = "5411a7c4888d7f488e3600f5b149a904074b2e77cbf44c43e6328b3cf5de4187"
PROPOSAL = bytes.fromhex(
    "fc25ce2bd821c5998b47bffe8edf5d5d69666a1d8a01c3570514db20fb817a5f"
)
EVENT = bytes.fromhex(
    "79e5bb0a10422ec1f229fd8116a0c5d210cb17a18ef18ec2d79091f40b2285f5"
)
ISSUE = 1794185400000
VALID_FROM = 1794185460123
UNTIL = 1794444600107
SLOTS = (5776, 5800)
OP = (5768, 5769, 5770, 5771)
DAY = 20766
FIX = 5736


def planned(profile):
    p = profile["actionPlan"]
    a = Action(NETWORK_ID, PROPOSAL, b"\x01" * 32, ISSUE, VALID_FROM, UNTIL)
    check(
        p["source"] == hx(a.network)
        and p["authority"] == "NETWORK"
        and p["account"] == hx(NETWORK)
        and p["destinationChainId"] == LOCAL
        and p["receiver"] == hx(DEST)
        and p["policyHash"] == hx(POLICY)
        and p["actionHash"] == hx(a.body_hash)
        and p["actionType"] == hx(KIND)
        and p["payload"] == hx(a.payload)
        and p["payloadHash"] == hx(keccak(a.payload))
        and p["opClass"] == "0x0d20"
        and p["rule"] == 20,
        "different source or application",
    )
    nested = u(LOCAL) + DEST + KIND + keccak(a.payload) + u(a.start) + u(a.end)
    check(
        raw(p["actionCE"]) == nested
        and tuple(p["at"]) == SLOTS
        and p["issueMs"] == ISSUE == START + 5770 * STEP
        and p["validFromMs"] == VALID_FROM
        and p["validUntilMs"] == UNTIL
        and a.event_id == EVENT,
        "different action bytes or interval",
    )
    check(
        tuple(p[x] for x in ("propose", "approve", "execute", "repeat")) == OP
        and p["threshold"] == [2, 3]
        and p["floor"] == [1, 2]
        and p["slow"] == [1, 2]
        and p["delayMs"] == 604800000,
        "proposal parameters",
    )
    return a


def state_of(frame):
    fields, state = point(frame)
    message = encode(["bytes32", NATIVE_STATE], [keccak(b"6529.State.v2"), state])
    return SimpleNamespace(
        fields=fields, words=[message[i : i + 32] for i in range(0, len(message), 32)]
    )


def load(directory):
    pre = (directory / "profile.json").read_bytes()
    check(
        sha256(pre).hexdigest() == PROFILE
        and sha256((directory / "history/transactions.json").read_bytes()).hexdigest()
        == TXS,
        "changed inputs",
    )
    a = planned(parse(pre))
    clock, pin, initial, lists, frames, paths = loaded = signed.load(
        directory, PROFILE, CLOSED, BLOCKS, PIN
    )
    check(
        initial[2] == ROOT
        and initial[3] == RELEASE
        and initial[4][-1] == SCHEDULE
        and initial[-1][0] == NETWORK_ID
        and pin == PIN
        and clock.changes[-1] == (20, 5472)
        and clock.days == 21
        and clock.slots == 288
        and len(frames) == 5840,
        "clock or source",
    )
    check(
        len(frames.transactions) == 4
        and tuple(int(r["slot"]) for r in frames.transactions) == OP
        and all(
            r["proposalId"] == hx(a.proposal) and r["eventId"] == hx(a.event_id)
            for r in frames.transactions
        )
        and [int(r["code"]) for r in frames.transactions] == [0, 0, 0, 8712],
        "unexpected event history",
    )
    # Check every exported occurrence against the signed branch, including
    # the negative opening before execution and the charged repeat.
    for slot in range(5768, 5841):
        leaf = paths[slot][hx(a.key)]
        block = state_of(frames[slot - 1])
        if slot < 5770:
            verify_absent(block, a.key, leaf)
        else:
            value = SCHEMA + member(hx(leaf), block.fields, block.words, a.key)
            check(a.value == value, "unmatched outbound record")
    check(
        len(lists[DAY]) == len(lists[DAY - 1]) == 6
        and all(
            x[4] == y[4] and x[0] == y[0] and x[6] != y[6]
            for x, y in zip(lists[DAY - 1], lists[DAY], strict=True)
        ),
        "changed pair fixture",
    )
    return loaded, a
