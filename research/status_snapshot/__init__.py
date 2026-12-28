"""Reproduce one historical Sepolia acceptance and its offline SDK inputs."""

import json
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from ethproof import sepolia_rotation as rotation
from ethproof import sepolia_status as status
from ethproof.sepolia_cli import hx
from reader.codec import check, num
from tools.r19 import state_fixture, status_cost

from . import validator

# The host must select the historical beacon checkpoint independently.
# Neither the native bundle nor a Validator report supplies this authority.
CHECKPOINT = "0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0"
BRIDGE = "0xece6be5f0968ef4f3d585875b60f3118612406b9"
CODE = "0x92842d166409a9a6c2ca0a89490328c00327488490abe0d4b12fb80d7996db0c"
BOOTSTRAP = "0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1"
HEAD = "0xd957334ebfca8cb732e7b5b147cbd4db1b4071efbf69430aa1876bd67f425593"
NETWORK = "0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26"
ROOT = "0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0"
WALLET = "0x940a0704c52a8f434ac3bf7fa23e2135d8747c59"
LATEST_KECCAK = "0x68321c35d6ee6f60da3cfee60eef3558462eb4406b13c9bf5c8953050e01960b"
SNAPSHOT_SHA256 = "75a18c3751f4010fea752b91d50865a89d8933b04b88595319b5dd7bc118c58d"
BUNDLE_SHA256 = "eefbc47dc6cdb98deb2671af7716b2650bc7d2ea355ccd9489dc0d8d3e00ee58"

# Observer wall times from docs/r19/native-status.md, 23 December 2026 UTC.
# These describe local events. Neither chain certifies when a reader saw them.
RECEIPT_MS = 1_798_048_728_617  # 17:58:48.617
VERIFIED_MS = 1_798_049_801_141  # 18:16:41.141, receipt and state checks complete


def _json(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def _latest(words):
    """Slots 22 through 30 on this runtime only. Slot 25 packs four uint64s."""
    check(
        len(words) == 9 and all(len(w) == 32 for w in words),
        "expected nine storage words",
    )
    network, root, state, clock, rule, schedule, roster, continuation, version = words
    timestamp, height, slot, epoch = (num(clock[i : i + 8]) for i in range(0, 32, 8))
    check(
        hx(network) == NETWORK
        and hx(root) == ROOT
        and (height, slot, epoch) == (1855, 1856, 232),
        "wrong native checkpoint",
    )
    raw = encode(
        ["bytes32"] * 3 + ["uint64"] * 4 + ["uint32"] + ["bytes32"] * 3 + ["uint32"],
        [
            network,
            root,
            state,
            epoch,
            slot,
            height,
            timestamp,
            num(rule),
            schedule,
            roster,
            continuation,
            num(version),
        ],
    )
    check(hx(keccak(raw)) == LATEST_KECCAK, "different latest() reply")
    decoded = {
        "network": hx(network),
        "blockRoot": hx(root),
        "stateRoot": hx(state),
        "epoch": str(epoch),
        "slot": str(slot),
        "height": str(height),
        "nativeTimeMs": str(timestamp),
        "rule": num(rule),
        "scheduleRoot": hx(schedule),
        "rosterRoot": hx(roster),
        "continuation": hx(continuation),
        "verifierVersion": num(version),
    }
    return raw, decoded


def _bundle(state):
    """Mirror sdk/examples/prooflive.mjs including its thirteenth, individual Art opening."""
    current = (state_fixture.BASE / "prooflive.abi").read_bytes()
    extra = (state_fixture.BASE / "prooflive-art-rating.bin").read_bytes()
    state_fixture.art_rating(extra, current)  # Verifies all thirteen positive paths.
    record, wallet, principal, category, proofs, leaf = decode(
        state_fixture.TYPES, current
    )
    check(
        (
            str(num(record[:8])),
            str(num(record[8:16])),
            hx(record[16:48]),
            hx(keccak(record[-576:])),
            wallet,
        )
        == (
            state["epoch"],
            state["nativeTimeMs"],
            state["blockRoot"],
            state["stateRoot"],
            WALLET,
        ),
        "different SDK checkpoint or wallet",
    )
    rater = state_fixture.synthetic_person(0)
    keys = state_fixture.keys(
        bytes.fromhex(wallet[2:]), principal, category, rater, 20752
    )
    keys += (state_fixture.individual_key(rater, principal, category),)
    rows = [
        {"key": hx(key), "stateProof": hx(proof), "member": True}
        for key, proof in zip(keys, (*proofs, extra), strict=True)
    ]
    (cid, identity, amount, count), index, siblings = leaf
    standing = {
        "cid": hx(cid),
        "identityTDH": str(identity),
        "walletTDH": str(amount),
        "walletCount": count,
    }
    opening = {
        "standing": standing,
        "index": index,
        "siblings": list(map(hx, siblings)),
    }
    payload = {
        "version": 1,
        "record": hx(record),
        "proofs": rows,
        "wallet": wallet,
        "principal": hx(principal),
        "category": hx(category),
        "leaf": opening,
    }
    data = json.dumps(payload, indent=2).encode("ascii") + b"\n"
    check(sha256(data).hexdigest() == BUNDLE_SHA256, "different SDK demo bytes")
    return data


def replay(checkpoint, *, validator_report=None, export_validator=False):
    """Always rerun the sealed proof, even if a local Validator report is supplied."""
    check(
        checkpoint == CHECKPOINT == hx(rotation.START_ROOT)
        and rotation.START_SLOT == 11_845_632,
        "different trusted beacon checkpoint",
    )
    check(
        (hx(status.SOURCE), hx(status.SOURCE_CODE), hx(status_cost.PIN))
        == (BRIDGE, CODE, BOOTSTRAP),
        "different verifier deployment",
    )
    result = status.verified()
    head = result.head
    check(
        (
            status.AS_OF_SLOT,
            head.slot,
            head.block_number,
            hx(head.block_hash),
            result.participants,
        )
        == (11_859_681, 11_859_616, 12_397_772, HEAD, 461),
        "different historical finality",
    )
    if validator_report is not None:
        validator.compare(result, validator_report)
    raw, state = _latest(result.source_words)
    dest = {"chainId": "11155111", "bridge": BRIDGE, "ethereumBlock": HEAD}
    snapshot = _json(
        {
            **dest,
            "state": state,
            "ethereumTimeMs": str(head.timestamp * 1000),
            "verifiedAtMs": str(VERIFIED_MS),
        }
    )
    check(
        sha256(snapshot).hexdigest() == SNAPSHOT_SHA256,
        "different authenticated snapshot",
    )
    files = {
        "latest.abi": raw,
        "snapshot.json": snapshot,
        "observation.json": _json(
            {**dest, "receiptAtMs": str(RECEIPT_MS), "observedAtMs": str(VERIFIED_MS)}
        ),
        "policy.json": _json(
            {"maxAgeMs": "1800000", "sameUtcDay": True, "tdhWallet": WALLET}
        ),
        "bundle.json": _bundle(state),
    }
    if export_validator:
        files["validator-proof.json"] = validator.proof(result)
    return files
