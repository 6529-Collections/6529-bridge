"""Offline checks for the preselected outbound-lab24c trial only."""

import argparse
import json
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import h, hx, root, top
from finality.eth_input import params
from finality.transactions import (
    APPROVE,
    ENTRY,
    EXECUTE,
    HEADER,
    approval_entries,
    approval_hash,
    index_hash,
    struct_hash,
    typed_digest,
)
from identity.verify import recover
from reader.codec import blob, check, num, parse, u, uint
from research.r20_native.action import load
from research.r20_native.replay import describe
from tools.r19.native_relay import START, state

from .component import ACTION, APPROVAL

PROFILE = "3045bb81f9bb9db110156b6f875d477fa5f8a97af3d8a91282ffc892f5f79f1a"
BOOTSTRAP = "425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a"
CLOSED = "5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0"
BLOCKS = "24dd3dbda5d0dc22902da38fee619fe19a775346f3ef721807f4b1ae2b82d966"
TRANSACTIONS = "5411a7c4888d7f488e3600f5b149a904074b2e77cbf44c43e6328b3cf5de4187"
EVENT = "79e5bb0a10422ec1f229fd8116a0c5d210cb17a18ef18ec2d79091f40b2285f5"
PACKET = "4bf55197d6105ef7a121af00aea07e15fba1d6561f6b42f12648368be6b6cd0c"
SLOT_MS = 300000
SLOTS = (5768, 5769, 5770, 5771)
CHECKPOINTS = (5776, 5800)
CREATE = (
    "ProposalCreate2OutboundBody(bytes32 account,uint64 expiresAt,uint16 opType,uint16 opVersion,"
    "OutboundAuthorizeBody action,uint32[] creatorIndices)"
)


def schedule(profile, genesis):
    """Compare each activated prefix and the complete native release bytes."""
    entries, leaves = [], []
    for i, rule in enumerate(profile["schedule"]):
        slot = i * 288
        start = profile["activationMs"] + slot * SLOT_MS
        check(
            (
                rule["version"],
                rule["activationSlot"],
                rule["activationEpoch"],
                rule["startMs"],
                rule["slotMs"],
                rule["slotsPerEpoch"],
                rule["slotsPerDay"],
                rule["fixSlotOffsetInDay"],
            )
            == (i + 1, slot, slot // 8, start, SLOT_MS, 8, 288, 264),
            "different rule calendar",
        )
        data = blob(rule["params"], None)
        digest = h("RuleParams.v1", keccak(data))
        programs = blob(rule["programIdsRoot"])
        check(
            data[:4] == bytes.fromhex("41100001")
            and digest == blob(rule["paramsHash"]),
            "rule parameters",
        )
        entries.append(
            pack(">I", i + 1) + data[4:] + pack(">QQ", slot, start) + programs
        )
        leaves.append(h("RuleSchedule.v2", i + 1, digest, slot, start, programs))
        check(
            root("RuleScheduleRoot.v2", leaves) == blob(rule["activatedRoot"]),
            "different activated prefix",
        )
    check(
        len(entries) == 20
        and profile["schedule"][-1]["activatedRoot"] == profile["scheduleRoot"],
        "different release scope",
    )
    for count, name in [(1, "schedule"), (20, "release-schedule")]:
        data = pack(">II", 0x41110001, count) + b"".join(entries[:count])
        check((genesis / name).read_bytes() == data, "release encoding")
    check(sha256(data).hexdigest() == profile["releaseSha256"], "release digest")


def bootstrap(profile):
    """Match the initial commitment without relying on the relay or a submitter."""
    network = blob(profile["network"])
    header = blob(profile["anchorHeader"], None)
    words = blob(profile["anchorState"], 576)
    fields = state(profile["anchorState"])
    first = profile["firstRoster"]
    prefixes = [blob(r["activatedRoot"]) for r in profile["schedule"]]
    check(
        fields[:5] == (network, 1, 0, profile["day"] * 86400000, 0)
        and first["day"] == profile["day"]
        and fields[11] == blob(first["root"])
        and fields[16] == prefixes[0]
        and fields[3] == profile["activationMs"],
        "initial state",
    )
    check(
        header[:40] == bytes.fromhex("41010001") + network + pack(">I", 1)
        and len(header) == 418 + 25 * num(header[318:322])
        and not any(header[40:216] + header[-96:])
        and header[216:248] == keccak(words) == blob(profile["anchorCommitment"]),
        "initial header",
    )
    meta = h(
        "BlockHeaderFields.v1",
        network,
        1,
        0,
        0,
        bytes(32),
        bytes(32),
        keccak(bytes(96)),
        header[248:280],
        header[280:312],
        num(header[312:316]),
        num(header[316:318]),
        keccak(header[318:-96]),
    )
    anchor = h("BlockRoot.v1", 1, keccak(words), meta)
    activation = h("ChainActivation.v1", network, anchor)
    files = blob(profile["genesisFilesRoot"])
    check(
        anchor == blob(profile["anchorRoot"])
        and activation == blob(profile["activationId"])
        and h("ChainRandaoAnchor.v1", network, files) == blob(profile["anchorMix"]),
        "activation",
    )
    initial = (
        files,
        activation,
        anchor,
        bytes.fromhex(profile["releaseSha256"]),
        prefixes,
        header,
        fields,
    )
    encoded = encode([START.replace("[18]", "[20]")], [initial])
    check(
        len(encoded) == 1888 and keccak(encoded).hex() == BOOTSTRAP,
        "different bootstrap",
    )
    return sha256(encoded).hexdigest()


def plan(profile):
    """Derive the NETWORK policy and typed nested action before any proposal exists."""
    action = profile["actionPlan"]
    rules = params({"rules": profile})
    policy = b"".join(
        rules[k] for k in (0x0503, 0x0504, 0x0505, 0x0506, 0x0643, 0x0644, 0x0645)
    )
    words = (*action["threshold"], *action["floor"], *action["slow"], action["delayMs"])
    check(
        words == (2, 3, 1, 2, 1, 2, 604800000)
        and pack(">6HQ", *words) == policy
        and h("ProtocolRule.v1", keccak(b"NETWORK"), keccak(policy))
        == blob(action["policyHash"]),
        "different NETWORK policy",
    )
    check(
        action["authority"] == "NETWORK"
        and action["source"] == profile["network"]
        and h("SystemAccount.v1", keccak(b"NETWORK")) == blob(action["account"])
        and (action["rule"], action["opClass"]) == (20, "0x0d20"),
        "different issuer or action",
    )
    check(
        tuple(action[k] for k in ("propose", "approve", "execute", "repeat")) == SLOTS
        and tuple(action["at"]) == CHECKPOINTS
        and profile["lastSlot"] == 5840,
        "different action slots",
    )
    issue, start, end = (action[k] for k in ("issueMs", "validFromMs", "validUntilMs"))
    check(
        issue == profile["activationMs"] + SLOTS[2] * SLOT_MS
        and issue < start < end <= action["expiresAt"],
        "different action clock",
    )
    chain = action["destinationChainId"]
    receiver = blob(action["receiver"], 20)
    kind, payload = keccak(b"6529.SetRecord.v1"), keccak(blob(action["payload"]))
    check(
        chain == 31337
        and receiver.hex() == "700b6a60ce7eaaea56f065753d8dcb9653dbad35"
        and kind == blob(action["actionType"])
        and payload == blob(action["payloadHash"]),
        "different effect",
    )
    body = pack(">Q20s32s32sQQ", chain, receiver, kind, payload, start, end)
    digest = struct_hash(
        ACTION, chain, receiver.rjust(32, b"\0"), kind, payload, start, end
    )
    check(
        body == blob(action["actionCE"], 108) and digest == blob(action["actionHash"]),
        "different action bytes",
    )
    return {
        "actionHash": hx(digest),
        "firstValidSecond": (start + 999) // 1000,
        "lastValidSecond": (end - 1) // 1000,
        "checkpointTimesMs": [
            profile["activationMs"] + s * SLOT_MS for s in CHECKPOINTS
        ],
    }


def preflight(directory):
    data = (directory / "profile.json").read_bytes()
    check(sha256(data).hexdigest() == PROFILE, "different outbound trial profile")
    profile = parse(data)
    check(
        profile["fixture"] is True
        and profile["name"] == "outbound-lab24c"
        and (profile["activation20"], profile["fixSlot"], profile["activationSlot"])
        == (5472, 5736, 5760),
        "different rule or roster switch",
    )
    genesis = directory / "genesis"
    check(
        (genesis / "network-id").read_bytes() == (profile["network"] + "\n").encode(),
        "different network",
    )
    schedule(profile, genesis)
    return profile, {
        "scope": "Planned action only. No transaction, observation or finality evidence.",
        "profileSha256": PROFILE,
        "bootstrap": "0x" + BOOTSTRAP,
        "bootstrapSha256": bootstrap(profile),
        "scheduleRoot": profile["scheduleRoot"],
        **plan(profile),
    }


def _electorate(day, seats):
    """Check this fixture's six active seats against the roster in the proposal header."""
    check(
        len(seats) == 6
        and all(
            active and not first and weight > 0
            for _, active, first, _, _, _, weight in seats
        ),
        "different electorate",
    )
    leaves = [
        (h("ChainRosterLeaf.v1", key, account, weight, first, active), weight)
        for account, active, first, key, _, _, weight in seats
    ]
    digest, total = top(
        leaves, lambda a, b: (h("MerkleSumNode.v1", *a, *b), a[1] + b[1])
    )
    return h("ChainRosterRoot.v1", day, len(seats), digest, total, total, 0), total


def _header(item, row, native_ms):
    check(
        item[:4] == bytes.fromhex("40010001")
        and num(item[36:40]) == 20
        and item[72] == 1
        and item[105] == item[134] == item[136] == 0,
        "unexpected direct transaction header",
    )
    lane, nonce, start, end = unpack(">IQQQ", item[106:134])
    check(
        nonce == uint(row["nonce"]) and start <= native_ms < end,
        "different nonce or envelope time",
    )
    return struct_hash(
        HEADER,
        20,
        item[40:72],
        1,
        item[73:105],
        0,
        lane,
        nonce,
        start,
        end,
        0,
        0,
        item[135],
        0,
        num(item[137:153]),
        num(item[153:161]),
        num(item[161:177]),
    )


def _body(operation, body, action, seats, proposal, approval):
    if operation == 0x0108:
        issuer, expiry, op, version, nested, count, index = unpack(
            ">32sQHH108sII", body
        )
        check(
            (issuer, expiry, op, version, nested, count)
            == (
                blob(action["account"]),
                action["expiresAt"],
                0x0D20,
                1,
                blob(action["actionCE"], 108),
                1,
            )
            and index < len(seats)
            and seats[index][0] == blob(action["submittedBy"]),
            "different proposal",
        )
        digest = struct_hash(
            CREATE + ACTION,
            issuer,
            expiry,
            op,
            version,
            blob(action["actionHash"]),
            index_hash(index),
        )
        return "ProposalCreate2Outbound", ACTION + CREATE, digest
    check(body[:32] == proposal, "wrong proposal")
    if operation == 0x0109:
        used = 0
        for position, (account, index, signature) in enumerate(approval_entries(body)):
            check(
                index == position
                and index < len(seats)
                and seats[index][0] == account
                and recover(approval, signature).rjust(32, b"\0") == account,
                "different direct vote",
            )
            used += 1
        check(used == len(seats), "different trial approval coverage")
        return "ProposalApprove2", ENTRY + APPROVE, approval_hash(body)
    check(operation == 0x010C and len(body) == 32, "unsupported action")
    return "ProposalExecute2", EXECUTE, struct_hash(EXECUTE, proposal)


def _result(row, tx_id, header, item):
    check(
        row["index"] == 0 and row["txSiblings"] == row["resultSiblings"] == [],
        "expected one transaction",
    )
    code, detail, fee, work = (
        uint(row["code"], 16),
        uint(row["detail"], 32),
        int(row["feePaid"]),
        uint(row["ruUsed"]),
    )
    check(
        str(fee) == row["feePaid"]
        and 0 < fee <= num(item[137:153])
        and 0 < work <= num(item[153:161]),
        "different work or charge",
    )
    wire = tx_id + u(code, 2) + u(detail, 4) + u(fee, 16) + u(work)
    leaf = h("TxResult.v1", tx_id, code, detail, fee, work)
    check(
        wire == blob(row["resultCE"], 62)
        and leaf == blob(row["resultLeaf"])
        and root("TxResults.v1", [leaf]) == header[280:312] == blob(row["resultsRoot"]),
        "different result",
    )
    return code


def check_rows(profile, lists, frames):
    """Compare typed IDs with frames from the separately pinned native archive importer.

    This checks transaction and result commitments. The native relay checks
    finality and roster authorization separately before a consumer may act.
    """
    plan(profile)
    action = profile["actionPlan"]
    network = blob(profile["network"])
    day = profile["day"] + SLOTS[0] // profile["slotsPerDay"]
    seats = lists[day]
    electorate, weight = _electorate(day, seats)
    rows = frames.transactions
    check(len(rows) == 4, "expected four transactions")
    proposal = approval = event = None
    packet, codes = [], []
    for slot, operation, row in zip(SLOTS, (0x0108, 0x0109, 0x010C, 0x010C), rows):
        height = uint(row["height"])
        check(0 < height <= len(frames) and row["slot"] == slot, "wrong position")
        frame = frames[height - 1]
        data, fields = frame[:2]
        header = data[4 : 422 + 25 * num(data[322:326])]
        check(
            describe(frame)[:2] == (slot, blob(row["root"]))
            and fields[11] == electorate
            and fields[:4]
            == (network, 20, height, profile["activationMs"] + slot * SLOT_MS)
            and header[248:280] == blob(row["bodyRoot"]),
            "different action header",
        )
        item, sigs = blob(row["signedCE"], None), blob(row["sigCE"], 79)
        check(
            item[4:36] == network
            and item[40:72] == bytes(32)
            and item[177:181] == pack(">HH", operation, 2)
            and (row["operation"], row["version"]) == (operation, 2)
            and item.endswith(sigs)
            and sigs[:10] == bytes.fromhex("00000001000100000041")
            and sigs[-4:] == bytes(4)
            and data.endswith(u(len(item), 4) + item),
            "different signed transaction",
        )
        head = _header(item, row, fields[3])
        name, dependencies, body = _body(
            operation, item[181:-79], action, seats, proposal, approval
        )
        schema = f"{name}(TxHeader header,{name}Body body)" + dependencies + HEADER
        tx_id = typed_digest(network, struct_hash(schema, head, body))
        check(
            tx_id == blob(row["txId"])
            and frame[-1] == ((tx_id, sigs),)
            and recover(tx_id, sigs[10:75]).rjust(32, b"\0")
            == item[73:105]
            == blob(action["submittedBy"]),
            "different typed ID or wallet",
        )
        if operation == 0x0108:
            proposal = h("ObjectId.v1", tx_id, 0, 0x010B)
            message = struct_hash(
                APPROVAL + ACTION,
                proposal,
                blob(action["account"]),
                0x0D20,
                1,
                blob(action["actionHash"]),
                action["expiresAt"],
            )
            approval = typed_digest(network, message)
            event = keccak(
                b"6529.Outbound.v1" + network + blob(action["account"]) + proposal
            )
        check(
            proposal == blob(row["proposalId"])
            and event == blob(row["eventId"]) == bytes.fromhex(EVENT)
            and row["approvalDigest"]
            == (hx(approval) if operation == 0x0109 else None),
            "different approval or event",
        )
        leaf = h("TxLeaf.v1", tx_id, keccak(sigs))
        check(
            keccak(sigs) == blob(row["signaturesHash"])
            and leaf == blob(row["txLeaf"])
            and root("BodySection.v1", [leaf]) == blob(row["txSectionRoot"]),
            "different membership",
        )
        packet.append((item, network, tx_id, sigs, leaf))
        codes.append(_result(row, tx_id, header, item))
    check(
        len({row[2] for row in packet}) == 4
        and codes == [0, 0, 0, 0x2208]
        and [r["detail"] for r in rows] == [0, 0, 0, 65536],
        "different transaction disposition",
    )
    encoded = encode(["(bytes,bytes32,bytes32,bytes,bytes32)[]"], [packet])
    check(sha256(encoded).hexdigest() == PACKET, "different signed items")
    return encoded, {
        "packetSha256": sha256(encoded).hexdigest(),
        "txLeaves": [hx(r[-1]) for r in packet],
        "proposalId": hx(proposal),
        "approvalDigest": hx(approval),
        "eventId": hx(event),
        "day": day,
        "rosterRoot": hx(electorate),
        "approvedWeight": weight,
        "codes": codes,
        "recordedCharges": [row["feePaid"] for row in rows],
        "totalCharged": str(sum(int(row["feePaid"]) for row in rows)),
    }


def signed_rows(directory, output):
    profile, _ = preflight(directory)
    _, _, _, lists, frames, _ = load(directory, PROFILE, CLOSED, BLOCKS, BOOTSTRAP)
    check(
        sha256((directory / "history/transactions.json").read_bytes()).hexdigest()
        == TRANSACTIONS,
        "different transaction export",
    )
    packet, report = check_rows(profile, lists, frames)
    here = Path(__file__).resolve().parent
    output = output.resolve()
    output.mkdir()
    for name in ("src", "test", "fixtures"):
        (output / name).mkdir()
    shutil.copyfile(here.parents[1] / "foundry.toml", output / "foundry.toml")
    shutil.copyfile(here / "R20Tx.sol", output / "src/R20Tx.sol")
    shutil.copyfile(here / "Component.t.sol.inc", output / "test/Component.t.sol")
    (output / "fixtures/items.abi").write_bytes(packet)
    subprocess.run(
        ["forge", "test", "--offline", "-j", "2", "--root", str(output), "-vv"],
        cwd=output,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return {
        "scope": "Transaction and result commitments only. Finality requires the separate native relay.",
        "profileSha256": PROFILE,
        "closedSha256": CLOSED,
        "blocksSha256": BLOCKS,
        "transactionsSha256": TRANSACTIONS,
        "bootstrap": "0x" + BOOTSTRAP,
        **report,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--signed", type=Path, metavar="FRESH_OUTPUT_DIRECTORY")
    args = parser.parse_args()
    result = (
        signed_rows(args.directory, args.signed)
        if args.signed
        else preflight(args.directory)[1]
    )
    print(json.dumps(result, indent=2))
