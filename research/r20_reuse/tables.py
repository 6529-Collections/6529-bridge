"""Read the same signed plan through the optional external weights book."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20.day_one import report, totals
from research.r20.day_one_check import PLAN_KEY, ROSTER_KEY
from research.r20.local import open_plan, origin
from research.r20.model import START, STEP, commitment
from research.r20.projection import FIX_MS, fault, flip
from research.r20_compact import replay
from research.r20_compact.source import make_link
from tools.r19.daily_cost import chain
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from .replay import DAY, NAME, deploy, observed, pairs

PLAN = "SignedPairHandover"
TABLE = "PairWeights"


def encoded_ids(root, entries):
    return encode(
        ["bytes32", "bytes32", "uint32"], [root, pairs(entries), len(entries)]
    )


def columns(entries):
    rows = b"".join(u(e[6]) + bytes([e[2] + 2 * e[1]]) for e in entries)
    meta = (
        len(entries),
        sum(e[6] for e in entries),
        sum(e[6] for e in entries if e[1]),
        sum(e[6] for e in entries if e[2]),
    )
    return (pairs(entries), keccak(rows), *meta), rows


def read_table(lab, root, entries):
    expected, rows = columns(entries)
    check(
        lab.call(TABLE, "totals", DAY)
        == encode(["uint32", "uint64", "uint64", "uint64"], expected[2:])
        and lab.call(TABLE, "identities", DAY) == encoded_ids(root, entries)
        and decode(["bytes"], lab.call(TABLE, "packed", DAY)) == (rows,),
        "different approved table",
    )
    for idx, e in enumerate(entries):
        check(
            decode(["uint64", "bool", "bool"], lab.call(TABLE, "row", DAY, idx))
            == (e[6], bool(e[2]), bool(e[1])),
            "different weight or flag",
        )


def installed(loaded, out, consumers):
    """Cost of the reusable table, separate from integrated advance and claim."""
    clock, pin, initial, lists, frames, paths = loaded
    before, after = lists[DAY - 1], lists[DAY]
    expected, rows = columns(after)
    check(
        pairs(before) == pairs(after) and columns(before)[1] != rows,
        "requires same identities and a true change to weights",
    )
    prior = initial[-1][11]
    current = frames[263][1][12]
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, out)
        deploy(lab, pin, initial)
        proof = make_link(clock, lists, frames, paths, 0, 264)
        obs, support = replay.submit(lab, proof, seat=2, contract=NAME, version=24)
        check(
            lab.call(NAME, "observation", obs[0][1]) == commitment(obs)
            and lab.call(NAME, "identities", DAY - 1) == encoded_ids(prior, before)
            and lab.call(NAME, "authorized", DAY) == current
            and obs[2] == 287,
            "missing old authority",
        )
        old_latest = lab.call(NAME, "latest")
        lab.out = consumers
        src = origin(lab, NAME, pin, obs[0][0], obs[0][8], verifier_version=24)
        args = obs, DAY, paths[264][PLAN_KEY], paths[264][ROSTER_KEY]
        lab.push("PairHandover", "constructor", src, START, STEP, FIX_MS)
        lab.push("PairHandover", "open", *args, seat=2, refused="WrongCheckpoint()")
        lab.push(PLAN, "constructor", src)
        book = lab.addresses[NAME]
        target = lab.addresses[PLAN]
        code = keccak(raw(rpc("eth_getCode", target, "latest")))
        lab.push(TABLE, "constructor", target, pin, code, book, src[1])
        fault(lab, "UnavailableTable()", PLAN, "pairRoots", DAY)
        lab.push(
            PLAN,
            "open",
            obs,
            DAY,
            paths[263][PLAN_KEY],
            args[-1],
            seat=1,
            refused="WrongBlock()",
        )
        open_plan(lab, *args, expected, seat=1, contract=PLAN, getter="pairTable")
        gas = [lab.receipts[-1]]
        check(lab.call(PLAN, "pairRoots", DAY) == prior + current, "unbound list")
        lab.push(PLAN, "open", *args, seat=2, refused="AlreadyOpened()")
        for other in (columns(before)[1], rows[:-1], flip(rows, 7), flip(rows, 8)):
            lab.push(TABLE, "open", DAY, other, seat=1, refused="BadWeightTable()")
            fault(lab, "Unavailable()", TABLE, "totals", DAY)
        lab.push(TABLE, "open", DAY, rows, seat=2, preview=1)
        gas.append(lab.receipts[-1])
        read_table(lab, current, after)
        lab.push(TABLE, "open", DAY, rows, seat=1, refused="AlreadyOpen()")
        read_table(lab, current, after)
        check(lab.call(NAME, "latest") == old_latest, "a consumer changed finality")
        res = report(lab)
        res.update(
            observation=observed(lab, obs),
            publication=totals(gas),
            support=support,
            ids=expected[0].hex(),
            weightDigest=expected[1].hex(),
            totals=expected[2:],
            changed=sum(a[6] != b[6] for a, b in zip(before, after, strict=True)),
        )
    return res
