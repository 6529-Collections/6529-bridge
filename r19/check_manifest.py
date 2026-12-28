"""Check the offline fixture profiles and the published Rule Set 19 schedule."""

import argparse
import hashlib
import io
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
VALIDATOR = "bd0c6069bf03b4440a83034741d14a91654fd318"


def require(ok, field):
    if not ok:
        raise ValueError(f"unexpected {field}")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def schedule(raw, declared=None, *, repeat_rule19=False):
    """Read ScheduleFile v1 and fold later parameter updates over earlier ones."""
    stream = io.BytesIO(raw)

    def take(n):
        data = stream.read(n)
        require(len(data) == n, "end of schedule")
        return data

    def uint(n):
        return int.from_bytes(take(n), "big")

    row_count = 20 if repeat_rule19 else 19
    require(uint(4) == 0x41110001 and uint(4) == row_count, "schedule schema or entry count")
    if declared is not None:
        require(len(declared) == row_count, "declared schedule length")
    params, changes = {}, {}
    rows = []
    for index in range(1, row_count + 1):
        version = min(index, 19)
        require(uint(4) == version, "rule version")
        start = stream.tell()
        count = uint(4)
        require(count <= 256, "parameter count")
        last = -1
        for _ in range(count):
            key, size = uint(2), uint(4)
            require(key > last and size <= 64, "parameter order or length")
            params[key] = changes[index, key] = take(size)
            last = key
        end = stream.tell()
        slot, ms = uint(8), uint(8)
        rows.append((slot, ms))
        programs = take(32)
        require(programs == bytes(32), "program IDs root")
        if declared is not None:
            entry = declared[index - 1]
            require((entry["version"], entry["slot"], entry["startMs"]) == (version, slot, ms),
                    "declared schedule row")
            require(entry["params"] == "0x41100001" + raw[start:end].hex()
                    and entry["programIdsRoot"] == "0x" + programs.hex(), "declared schedule bytes")
    require(not stream.read(1), "trailing schedule data")
    return rows, params, changes


def check_release(repo, release):
    head = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True)
    require(head.strip() == VALIDATOR, "validator revision")
    folder = repo / "crates/chain-node/release"
    raw = (folder / "schedule.bin").read_bytes()
    metadata = read_json(folder / "schedule.json")
    require(hashlib.sha256(raw).hexdigest() == release["scheduleSha256"], "schedule SHA-256")
    require(metadata["networkId"] == release["networkId"], "release network")
    rows, params, _ = schedule(raw)
    require([slot for slot, _ in rows] == release["activationSlotsByVersion"], "activation slots")
    require(len(metadata["entries"]) == len(rows), "release entry count")
    for version, (slot, ms) in enumerate(rows, start=1):
        require(ms == release["genesisMs"] + slot * release["slotMs"], "activation time")
        row = metadata["entries"][version - 1]
        day = datetime.fromtimestamp(ms / 1000, timezone.utc).date().isoformat()
        require((row["ruleVersion"], row["day"]) == (version, day), "release day")
    for key, field in {
        0x0101: "slotMs", 0x0102: "slotsPerEpoch", 0x0406: "maxRosterKeys",
        0x0645: "networkDelayMs", 0x1203: "ethKnownUntil", 0x120E: "ethChainId",
        0x120F: "ethGridBlocks", 0x1210: "ethAttestWindow", 0x0F4A: "deliveryOpen",
        0x0F20: "bridgeWindowSec", 0x0F21: "maxBridgeLines", 0x0F22: "maxLineContracts",
        0x0F40: "outboxWindowMinSec", 0x0F41: "outboxWindowMaxSec",
        0x0F42: "outboxNoticeMaxSec", 0x0F45: "outboxValueRegister",
        0x0F46: "outboxOpenRegister", 0x0F48: "outboxEndTries",
    }.items():
        require(int.from_bytes(params[key], "big") == release[field], field)
    check_listings(params, release)


def check_listings(params, profile):
    for base, count, field in ((0x1220, 32, "ethLines"), (0x0F60, 8, "bridgeLines"),
                               (0x0F70, 8, "bridgeContracts")):
        used = [i for i in range(1, count + 1) if any(params[base + i])]
        require(used == profile[field], field)


def check_manifest(m):
    require(m["revision"] == "r19-local-v1" and m["evidence"] == "fixture", "evidence")
    require(m["sources"]["validator"] == VALIDATOR, "validator pin")
    for name, pin in m["sources"].items():
        require(re.fullmatch("[0-9a-f]{40}", pin), name)
    r = m["release"]
    require(r["ethChainId"] == 1 and r["outboxOpenRegister"] == r["outboxValueRegister"] == 0,
            "release registers")
    require(r["ethLines"] == r["bridgeLines"] == r["bridgeContracts"] == [], "release listing")
    local = m["local"]
    require(local["ruleVersion"] == 19 and local["networkId"] == "0x" + "07" * 32
            and local["destinationChainId"] == 31337, "local domain")
    require(local["independentCheckpoint"] is None and local["admission"] == "synthetic",
            "authority")
    addresses = local["addresses"]
    require(len(set(addresses.values())) == len(addresses), "duplicate test address")
    for role, address in addresses.items():
        require(re.fullmatch("0x[0-9a-f]{40}", address) and int(address, 16), role)
    profiles = m["profiles"]
    require(profiles["finality"]["scheduleFaults"], "missing test schedule faults")
    checked = profiles["checkedSchedule"]
    require("continuationSlot" not in checked and checked["scheduleFaults"] == []
            and checked["scheduleRoot"] != profiles["finality"]["scheduleRoot"],
            "checked schedule")
    require(checked["ethLines"] == checked["bridgeLines"] == checked["bridgeContracts"] == []
            and checked["outboxOpenRegister"] == checked["outboxValueRegister"] == 0, "checked listings")
    network = profiles["checkedNetwork"]
    require("continuationSlot" not in network and network["extends"] == "checkedSchedule"
            and network["scheduleRoot"] != checked["scheduleRoot"]
            and network["ethChainId"] == local["destinationChainId"] and network["ethLines"] == [2]
            and network["outboxOpenRegister"] == 2, "checked NETWORK profile")
    assets = profiles["checkedAssets"]
    require(assets["extends"] == "checkedSchedule" and assets["continuationSlot"] == 456
            and len({checked["scheduleRoot"], network["scheduleRoot"], assets["scheduleRoot"],
                     assets["prefixRoot"]}) == 4, "checked asset schedule")
    require(assets["ethChainId"] == local["destinationChainId"] and assets["ethLines"] == [1, 3, 4]
            and assets["outboxValueRegister"] == 1
            and assets["bridgeLines"] == assets["bridgeContracts"] == [1, 2], "checked asset listings")
    require(profiles["mirror"]["networkId"] == "0x" + "01" * 32, "mirror network")
    require(profiles["returnEvents"]["ethKnownUntil"] > r["ethKnownUntil"]
            and profiles["returnEvents"]["ethAttestWindow"] == 1, "return input profile")
    require(profiles["outbox"]["lines"] == {"1": ["closedRegister", 6], "2": ["openRegister", 6],
                                             "3": ["gateway", 5], "4": ["ethEscrow", 4]},
            "outbox roles")
    net = profiles["network"]
    require(net["lines"] == {"2": ["openRegister", 6]}, "NETWORK register")
    require(604800 == local["limits"]["networkNoticeMinSec"] <= net["noticeSec"]
            <= r["outboxNoticeMaxSec"], "NETWORK notice")
    require(r["outboxWindowMinSec"] <= net["windowSec"] <= r["outboxWindowMaxSec"], "window")
    limits = local["limits"]
    require(limits["closedIntervalBlocks"] == 2 and limits["openIntervalBlocks"] == 4
            and limits["depositDeadlineMinBlocks"] == 50400, "W5, W14 or W19")
    require(limits["depositIntervalBlocks"] == limits["burnIntervalBlocks"] == 4
            and limits["refundIntervalBlocks"] == 8, "asset pace")
    require(set(m["operations"]["jointBridgeActionsV1"]) == {"0d03", "0d04", "0d05", "1305", "1306"},
            "joint proposal actions")


def check_identity(data, profile, local):
    require(data["validator"] == VALIDATOR and data["evidence"] == "fixed-root", "identity source")
    for name, height in zip(("initial", "changed", "removed", "rebound", "limits"),
                            profile["heights"], strict=True):
        row = data[name]
        require(row["networkId"] == local["networkId"] and row["ruleVersion"] == local["ruleVersion"],
                "identity domain")
        require(row["ruleScheduleRoot"] == profile["ruleScheduleRoot"], "identity schedule")
        require(row["height"] == height and row["nativeTime"] == profile["startMs"] + height * 3600000,
                "identity clock")


def check_network(data, profile, local):
    require(data["network"] == local["networkId"] and data["destination"] == local["destinationChainId"],
            "NETWORK domain")
    require(data["rule"] == local["ruleVersion"], "NETWORK rule")
    require(data["counterCodeHash"] == profile["counterCodeHash"], "counter runtime")
    entries = data["entries"]
    require(entries[0]["createdMs"] == profile["baseTimeSec"] * 1000, "NETWORK clock")
    require([row["kind"] for row in entries] == [1, 1, 2, 1], "NETWORK sequence")
    for row in entries:
        require(row["register"] == local["addresses"]["openRegister"]
                and row["line"] == local["addresses"]["networkAccount"], "NETWORK line")
        require(row["issuerKind"] == 3 and row["issuer"] == profile["issuer"]
                and row["policyHash"] == profile["policyHash"], "NETWORK issuer")
        if row["kind"] == 1:
            require(row["noticeSec"] == profile["noticeSec"], "CALL notice")
            start = max(row["executedMs"] // 1000, row["notBefore"])
            expiry = max(start + row["noticeSec"] + profile["windowSec"], row["prevExpiresAt"])
            require(row["expiresAt"] == expiry, "CALL expiry")


def check_outbox(data, profile, local):
    for key in ("networkId", "destinationChainId", "ruleVersion"):
        require(data[key] == local[key], key)
    require(data["testOnlyLineAdmission"] is True and data["assumedNetworkApproval"] is True,
            "outbox admission")
    require(data["timeMs"] == profile["baseTimeSec"] * 1000 and data["height"] == profile["height"],
            "outbox clock")
    require([row["kind"] for row in data["entries"]] == profile["kinds"], "outbox order")
    for row in data["entries"]:
        line = 1 if row["kind"] in (3, 4) else 2
        role = profile["lines"][str(line)][0]
        require(row["registerLine"] == line and row["register"] == local["addresses"][role],
                "outbox register")
        sender = {3: "gateway", 4: "ethEscrow"}.get(row["kind"], "networkAccount")
        require(row["line"] == local["addresses"][sender], "outbox line")
    events = data["events"]
    for name in ("Deposited", "SkippedDeposit"):
        raw = bytes.fromhex(events[name]["data"].removeprefix("0x"))
        deadline = int.from_bytes(raw[96:128], "big")
        require(len(raw) == 160 and deadline == events[name]["blockNumber"]
                + local["limits"]["depositDeadlineMinBlocks"], "deposit deadline")
    require(events["SkippedDeposit"]["blockNumber"] - events["Deposited"]["blockNumber"]
            >= local["limits"]["depositIntervalBlocks"], "deposit pace")
    gap = events["ConsumedWithdraw"]["blockNumber"] - events["Consumed"]["blockNumber"]
    require(gap >= local["limits"]["closedIntervalBlocks"], "closed register pace")


def state_fields(row, profile, local, outbox_root):
    """Match State.v2 ABI words to the expected history and return their CE encoding."""
    state = bytes.fromhex(row["state"].removeprefix("0x"))
    require(len(state) == 18 * 32, "state word count")
    words = [state[i:i + 32] for i in range(0, len(state), 32)]
    require("0x" + words[1].hex() == local["networkId"], "state network")
    require("0x" + words[17].hex() == profile["scheduleRoot"], "state schedule")
    require("0x" + words[15].hex() == outbox_root, "state outbox")
    time = profile["startMs"] + row["slot"] * profile["slotMs"]
    expected = (local["ruleVersion"], row["height"], time, row["slot"] // profile["slotsPerEpoch"])
    require(tuple(int.from_bytes(w, "big") for w in words[2:6]) == expected, "state coordinates")
    # chain-state/src/commitment.rs encodes these 17 fields without the tag.
    widths = (32, 4, 8, 8, 8, 32, 32, 32, 32, 32, 32, 32, 32, 8, 32, 32, 32)
    return b"".join(w[-n:] for w, n in zip(words[1:], widths, strict=True))


def check_proof_fields(proof, fields):
    raw = bytes.fromhex(proof.removeprefix("0x"))
    require(raw[:4] == bytes.fromhex("41140001") and raw[38:38 + len(fields)] == fields,
            "StateProof history")


def check_finality(data, profile, local, assets):
    require(data["anchorRoot"] == profile["anchorRoot"], "test anchor")
    rules = data["rules"]
    require(rules["network"] == local["networkId"] and rules["testClockOnly"] is True,
            "finality domain")
    for key in ("slotMs", "slotsPerEpoch", "startMs", "scheduleRoot", "scheduleFaults"):
        require(rules[key] == profile[key], key)
    require(data["rosters"][0]["root"] == profile["firstRosterRoot"], "mapped roster")
    require(assets["networkId"] == local["networkId"]
            and assets["destinationChainId"] == local["destinationChainId"], "asset domain")
    require(assets["assumedNetworkApproval"] is True and assets["testOnlyLineAdmission"] is True,
            "mapped assumptions")
    entries = assets["entries"]
    require([e["entryId"] for e in entries] == assets["outboxIds"] == data["outboxIds"],
            "mapped outbox IDs")
    require([e["kind"] for e in entries] == [3, 4, 1, 2], "mapped entries")
    require(all(e["root"] == profile["assetRoot"] and e["count"] == 4 and e["index"] == i
                for i, e in enumerate(entries)), "mapped outbox root")
    require(data["blockCount"] == len(data["blocks"]) == 34, "finality history length")
    require([row["version"] for row in rules["schedule"]] == [1, 19], "mapped schedule")
    for height, row in enumerate(data["blocks"], start=1):
        require(row["slot"] == row["height"] == height, "mapped height")
        root = profile["assetRoot"] if height >= 2 else "0x" + "00" * 32
        fields = state_fields(row, profile, local, root)
        for proof in row["identity"].values():
            check_proof_fields(proof, fields)
        if height in (2, 4):
            snapshot = assets[f"h{height}"]
            require(snapshot["height"] == height and snapshot["root"] == row["root"], "asset snapshot")
            require(len(snapshot["entryProofs"]) == len(entries), "asset proof count")
            for proof in snapshot["entryProofs"]:
                check_proof_fields(proof, fields)


def check_schedule_file(raw, profile, declared=None):
    """Decode the separate synthetic schedule from its ScheduleFile bytes."""
    rows, params, changes = schedule(raw, declared, repeat_rule19="continuationSlot" in profile)
    expected = [(day * 24, profile["startMs"] + day * 86400000) for day in range(len(rows))]
    require(rows == expected, "checked activation times")
    require(hashlib.sha256(raw).hexdigest() == profile["scheduleSha256"], "checked schedule SHA-256")
    for key, field in {
        0x0101: "slotMs", 0x0102: "slotsPerEpoch", 0x0104: "voteDeadlineMs",
        0x0406: "maxRosterKeys", 0x0407: "rosterFixMs", 0x120E: "ethChainId",
        0x0507: "activeWindowMs", 0x0508: "leaseMs",
        0x0F45: "outboxValueRegister", 0x0F46: "outboxOpenRegister",
    }.items():
        require(int.from_bytes(params[key], "big") == profile[field], field)
    check_listings(params, profile)
    return changes


def check_transactions(row, ops, local, version=1):
    require(row["txCount"] == len(row["txs"]) == len(ops), "checked transaction count")
    for tx, op in zip(row["txs"], ops, strict=True):
        # This fixture uses wallet SignedTx v1 with no auth, ETH or sponsor reference.
        # Their absent tags fix the operation offset after the 141-byte TxHeader.
        wire = bytes.fromhex(tx["encoded"].removeprefix("0x"))
        require(len(wire) > 181 and wire[:4] == bytes.fromhex("40010001")
                and "0x" + wire[4:36].hex() == local["networkId"]
                and int.from_bytes(wire[36:40], "big") == local["ruleVersion"]
                and wire[72] == 1 and wire[105] == wire[134] == wire[136] == 0, "checked transaction")
        require(wire[177:181] == bytes.fromhex(op) + version.to_bytes(2, "big") and tx["code"] == 0, "checked operation")


def check_finalization(data, source, expected):
    observed = next((row["slot"] for row in data["blocks"] if row["finalizedRoot"] == source["root"]), None)
    require(observed == expected, "checked finalization slot")


def check_signed_history(data, profile, local):
    for key in ("genesisFilesRoot", "genesisRoot", "anchorRoot", "anchorMix", "firstSlot", "firstHeight"):
        require(data[key] == profile[key], key)
    rules = data["rules"]
    require(rules["testClockOnly"] is True and rules["network"] == local["networkId"], "checked domain")
    for key in ("slotMs", "slotsPerEpoch", "startMs", "rosterFixMs", "scheduleRoot", "scheduleFaults"):
        require(rules[key] == profile[key], key)
    raw = bytes.fromhex(data["scheduleFile"].removeprefix("0x"))
    changes = check_schedule_file(raw, profile, rules["schedule"])
    require([row["slot"] for row in data["prelude"]] == profile["preludeSlots"]
            and data["prelude"][-1]["root"] == profile["anchorRoot"], "checked prelude")
    call = profile.get("call")
    entries = [profile[k] for k in ("call", "mint", "withdraw") if k in profile]
    require(data["outboxIds"] == [e["entryId"] for e in entries], "checked outbox")
    rosters = data["rosters"]
    require([r["day"] for r in rosters] == [20787, 20788, 20789]
            and rosters[0]["root"] == profile["firstRosterRoot"], "checked roster")
    require(all(r["entries"] == rosters[0]["entries"] and r["x"] == r["w"] == 540000
                and r["f"] == 0 for r in rosters), "checked electorate")

    blocks = data["blocks"]
    require(len(blocks) == data["blockCount"] == profile["lastSlot"] - profile["firstSlot"] + 1,
            "checked block count")
    require(blocks[0]["justifiedRoot"] == profile["priorJustifiedRoot"]
            and blocks[0]["justifiedEpoch"] == profile["priorJustifiedEpoch"], "checked justification")
    root = "0x" + "00" * 32
    roots = {e["slot"]: e["root"] for e in entries}
    for i, row in enumerate(blocks):
        slot = profile["firstSlot"] + i
        require(row["slot"] == slot and row["height"] == profile["firstHeight"] + i, "checked coordinates")
        root = roots.get(slot, root)
        active = profile
        if slot < profile.get("continuationSlot", 0):
            active = profile | {"scheduleRoot": profile["prefixRoot"]}
        fields = state_fields(row, active, local, root)
        if call and slot == call["slot"]:
            for key in ("openRegister", "proposal", "networkVotes", "outboxEntry"):
                check_proof_fields(data[key], fields)
        v2 = profile.get("operationsV2BySlot", {}).get(str(slot))
        check_transactions(row, v2 or profile["operationsV1BySlot"].get(str(slot), []), local, 2 if v2 else 1)
        if slot == 437 and profile["ethLines"]:
            for line, tx in zip(profile["ethLines"], row["txs"], strict=True):
                wire = bytes.fromhex(tx["encoded"][2:])
                account = bytes([line]) * 20
                require(wire[181:210] == bytes([1]) + (32).to_bytes(8, "big") + account
                        and tx["feePaid"] > 0, "paid account proof")
        for name, proof in row["proofs"].items():
            if name in ("gateway", "escrow"):
                for key in ("contractProof", "lineProof", "ethLineProof", "registerProof"):
                    check_proof_fields(proof[key], fields)
            else:
                check_proof_fields(proof, fields)
    for source, finalizing in profile["proofSlotToFinalizingSlot"].items():
        block = blocks[int(source) - profile["firstSlot"]]
        require({"binding", "principal", "nic", "rep", "finality"} <= block["proofs"].keys(), "checked proofs")
        check_finalization(data, block, finalizing)
    return changes


def line_listing(address, code_hash, role, share):
    # Rank 1 and no end block. The validator requires a 63-byte EthLineParam.
    return bytes.fromhex(address[2:] + code_hash[2:]) + bytes([role, 1, share]) + bytes(8)


def check_network_changes(base, actual, code_hash, local):
    # The two ScheduleFiles must differ in exactly these versioned parameters.
    listing = line_listing(local["addresses"]["openRegister"], code_hash, 6, 1)
    expected = {(13, 0x120E): local["destinationChainId"].to_bytes(8, "big"),
                (18, 0x1222): listing, (18, 0x0F46): bytes.fromhex("0002")}
    changes = {key: value for key, value in actual.items() if base.get(key) != value}
    require(base.keys() == actual.keys() and changes == expected, "NETWORK schedule changes")


def check_head_item(item, head):
    # EthHeadAttest CE, six signers in one byte. Rust checks the aggregate.
    wire = bytes.fromhex(item.removeprefix("0x"))
    require(len(wire) == 252 and wire[:2] == bytes.fromhex("0004")
            and int.from_bytes(wire[2:10], "big") == head["number"]
            and int.from_bytes(wire[106:114], "big") == head["timestamp"]
            and int.from_bytes(wire[146:150], "big") == head["round"]
            and wire[150:156] == bytes.fromhex("01000000013f"), "checked ETH_HEAD")


def checked_variant(profiles, name):
    base = profiles["checkedSchedule"]
    profile = base | profiles[name]
    profile["operationsV1BySlot"] = base["operationsV1BySlot"] | profile["extraOperationsV1BySlot"]
    return profile


def check_voted_call(data, profiles, local, base_changes):
    profile = checked_variant(profiles, "checkedNetwork")
    changes = check_signed_history(data, profile, local)
    check_network_changes(base_changes, changes, profile["registerCodeHash"], local)

    blocks = {row["slot"]: row for row in data["blocks"]}
    head = profile["head"]
    items = [(slot, item) for slot, row in blocks.items() for item in row["system"]]
    require(len(items) == 1 and items[0][0] == head["slot"], "ETH_HEAD slot")
    check_head_item(items[0][1], head)
    for slot in (437, 440, 441, 442):
        require(blocks[slot]["txs"][0]["feePaid"] > 0, "checked NETWORK fee")
    call = profile["call"]
    for slot in (441, 442):
        tx = bytes.fromhex(blocks[slot]["txs"][0]["encoded"][2:])
        require("0x" + tx[181:213].hex() == call["proposalId"], "NETWORK proposal")
    require(len(data["entries"]) == 1, "voted CALL count")
    entry = data["entries"][0]
    for key in ("root", "entryId"):
        require(entry[key] == call[key], f"voted CALL {key}")
    require(entry["index"] == 0 and entry["count"] == 1 and entry["kind"] == 1
            and entry["issuerKind"] == 3 and entry["issuer"] == profiles["network"]["issuer"]
            and entry["origin"] == call["proposalId"] and entry["line"] == local["addresses"]["networkAccount"]
            and entry["register"] == local["addresses"]["openRegister"], "voted CALL scope")
    policy = profiles["network"]
    require(entry["policyHash"] == policy["policyHash"], "voted CALL policy")
    start = (profile["startMs"] + call["slot"] * profile["slotMs"]) // 1000
    require(entry["seq"] == entry["prevExpiresAt"] == entry["notBefore"] == 0
            and entry["noticeSec"] == policy["noticeSec"]
            and entry["expiresAt"] == start + policy["noticeSec"] + policy["windowSec"], "voted CALL timing")
    check_finalization(data, blocks[call["slot"]], call["finalizingSlot"])


def check_asset_changes(base, actual, profile, local):
    addresses = local["addresses"]
    # The second Rule 19 entry appends exactly four parameter updates.
    expected = {(13, 0x120E): local["destinationChainId"].to_bytes(8, "big"),
                (18, 0x0F45): bytes.fromhex("0001")}
    for line, key, role in ((1, "closedRegister", 6), (3, "gateway", 5), (4, "ethEscrow", 4)):
        expected[18, 0x1220 + line] = line_listing(addresses[key], profile["codeHashes"][key], role, 4)
    token = bytes.fromhex(addresses["wrappedToken"][2:])
    limits = (1000).to_bytes(16, "big") + (1).to_bytes(12, "big")
    expected[20, 0x0F61] = bytes([1, 1, 18]) + token + bytes(12) + limits
    expected[20, 0x0F62] = bytes([2, 1, 18]) + bytes(20) + bytes([4]) + b"wETH" + bytes(7) + limits
    for line, key in ((1, "gateway"), (2, "ethEscrow")):
        expected[20, 0x0F70 + line] = bytes.fromhex(addresses[key][2:]) + bytes(40)
    require(actual == base | expected, "asset schedule changes")


def check_asset_inputs(blocks, profile):
    heads = {h["slot"]: h for h in profile["heads"]}
    batches = {466: (96, 5), 468: (128, 2), 482: (160, 1)}
    for slot, row in blocks.items():
        items = row.get("system", [])
        require(len(items) == int(slot in heads or slot in batches), "asset SYSTEM count")
        if slot in heads:
            check_head_item(items[0], heads[slot])
        if slot in batches:
            number, count = batches[slot]
            header = bytes.fromhex("0005") + number.to_bytes(8, "big") + bytes(4) + count.to_bytes(4, "big")
            logs = b"".join(bytes.fromhex(e["encoded"][2:]) for e in row["events"])
            item = bytes.fromhex(items[0][2:])
            require(len(row["events"]) == count and item[:-32] == header + logs, "asset ETH_EVENTS")
    check_balances(blocks)


def check_balances(blocks):
    for slot, expected in ((466, (100, 0, 0, 0)), (467, (60, 40, 0, 0)),
                           (468, (60, 25, 15, 0)), (472, (60, 25, 15, 0)), (482, (60, 25, 0, 15))):
        record = blocks[slot]["escrow"]
        require(record["issued"] == sum(expected)
                and tuple(record[k] for k in ("depositor", "recipient", "held", "burned")) == expected,
                "checked escrow balances")


def check_signed_assets(data, profiles, local, base_changes):
    profile = checked_variant(profiles, "checkedAssets")
    changes = check_signed_history(data, profile, local)
    check_asset_changes(base_changes, changes, profile, local)
    blocks = {row["slot"]: row for row in data["blocks"]}
    check_asset_inputs(blocks, profile)
    require(len(data["entries"]) == 2, "checked asset count")
    mint, withdraw = data["entries"]
    first = data["mint"]
    require(first["root"] == profile["mint"]["root"] and first["count"] == 1 and first["siblings"] == []
            and mint == first | {"root": withdraw["root"], "count": 2, "siblings": [withdraw["entryId"]]}
            and withdraw["count"] == 2 and withdraw["root"] == profile["withdraw"]["root"]
            and withdraw["siblings"] == [mint["entryId"]], "cumulative asset outbox")
    assets = (("mint", "gateway", "gateway"), ("withdraw", "ethEscrow", "escrow"))
    for i, (key, role, proof_name) in enumerate(assets):
        pin = profile[key]
        entry = data["entries"][i]
        tx = blocks[pin["slot"]]["txs"][0]
        require(entry["entryId"] == pin["entryId"] and entry["origin"] == tx["id"]
                and entry["index"] == i and entry["kind"] == i + 3 and entry["registerLine"] == 1
                and entry["line"] == local["addresses"][role]
                and entry["register"] == local["addresses"]["closedRegister"], "asset entry")
        payload = bytes.fromhex(entry["payload"][2:])
        require(len(payload) == 160 and payload[32:64] == bytes.fromhex(entry["issuer"][2:])
                and int.from_bytes(payload[64:96], "big") == i + 1
                and int.from_bytes(payload[-32:], "big") == pin["amount"], "asset payload")
        for slot in (profile["continuationSlot"], pin["proofSlot"]):
            admission = blocks[slot]["proofs"][proof_name]
            require(admission["lineNumber"] == i + 3 and admission["lineId"] == entry["issuer"],
                    "asset admission")
        source = blocks[pin["proofSlot"]]
        require({"outboxEntry", "lockProof"} <= source["proofs"].keys(), "asset proofs")
        check_finalization(data, source, pin["finalizingSlot"])
    require({"holdProof", "burnerBalance"} <= blocks[472]["proofs"].keys(), "asset return proofs")
    settlement = profile["settlement"]
    receipt = blocks[settlement["proofSlot"]]
    required = {"gateway", "escrow", "holdProof", "lockProof", "burnerBalance",
                "escrowDepositor", "escrowRecipient", "escrowAsset"}
    require(required <= receipt["proofs"].keys(), "asset settlement proofs")
    check_finalization(data, receipt, settlement["finalizingSlot"])


def check_admission(encoded, profile, local):
    # StateProof v1 prefix through nativeTime. Consumers verify the whole proof.
    raw = bytes.fromhex(encoded.removeprefix("0x"))
    require(raw[:4] == bytes.fromhex("41140001"), "admission proof schema")
    require("0x" + raw[38:70].hex() == local["networkId"]
            and int.from_bytes(raw[70:74], "big") == local["ruleVersion"], "admission domain")
    require(int.from_bytes(raw[74:82], "big") == profile["admissionHeight"]
            and int.from_bytes(raw[82:90], "big") == profile["admissionTimeMs"], "admission clock")


def check_standing(data, profile, local):
    require(data["network"] == local["networkId"] and data["dailyNetwork"] == profile["dailyNetwork"],
            "standing domains")
    require(data["storedLevel"] is None and data["principalTDHCommitment"] is None, "unavailable fields")
    require([row["height"] for row in data["proofs"]] == profile["heights"], "standing heights")
    require([row["nativeTime"] for row in data["proofs"]] == profile["nativeTimesMs"], "standing clock")


def check_wave(data, profile, local):
    for key in ("networkId", "destinationChainId", "ruleVersion"):
        require(data[key] == local[key], key)
    require(data["acceptsDecisionExport"] is True and data["deliveryOpen"] == 1, "Wave operation")
    require(data["directHandler"] is True and data["testOnlyLineAdmission"] is True, "Wave admission")
    require(data["height"] == profile["height"] and data["timeMs"] == profile["timeMs"], "Wave clock")
    entry = data["entry"]
    require(entry["issuerKind"] == entry["kind"] == 8 and entry["issuer"] == data["waveId"], "Wave issuer")
    require(entry["register"] == local["addresses"]["openRegister"] and entry["line"] == profile["line"]
            and entry["noticeSec"] == profile["noticeSec"], "Wave export")


def check_fixtures(m, folder):
    profiles = m["profiles"]
    local = m["local"]
    data = {name: read_json(folder / p["file"]) for name, p in profiles.items() if "file" in p}
    check_finality(data["finality"], profiles["finality"], local,
                   read_json(folder / profiles["finality"]["assets"]))
    base_changes = check_signed_history(data["checkedSchedule"], profiles["checkedSchedule"], local)
    check_voted_call(data["checkedNetwork"], profiles, local, base_changes)
    check_signed_assets(data["checkedAssets"], profiles, local, base_changes)
    check_identity(data["identity"], profiles["identity"], local)
    check_network(data["network"], profiles["network"], local)
    check_standing(data["standing"], profiles["standing"], local)
    check_wave(data["wave"], profiles["wave"], local)
    outbox = data["outbox"]
    check_outbox(outbox, profiles["outbox"], local)
    gateway, escrow = data["gateway"], data["escrow"]
    check_admission(gateway["admissionProof"], profiles["gateway"], local)
    require(gateway["admission"] == profiles["gateway"]["admissionRoot"], "gateway root")
    require(gateway["network"] == local["networkId"], "gateway network")
    require(gateway["token"] == local["addresses"]["wrappedToken"], "wrapped token")
    mint, withdraw = outbox["entries"][:2]
    require(gateway["mint"]["id"] == mint["entryId"] and gateway["mint"]["outboxRoot"] == mint["root"]
            and gateway["line"] == mint["issuer"], "shared MINT")
    require(gateway["logs"]["consumed"] == outbox["events"]["Consumed"]["data"], "MINT event")
    for name, key in (("admission", "admissionRoot"), ("token", "tokenAdmissionRoot")):
        check_admission(escrow[name]["lineProof"], profiles["escrow"], local)
        require(escrow[name]["blockRoot"] == profiles["escrow"][key], key)
    for name, log in zip(("Consumed", "Burned"), data["returnEvents"][2:], strict=True):
        for key in ("address", "topics", "data", "blockNumber"):
            require(log[key] == outbox["events"][name][key], f"{name} {key}")
    require(escrow["lineId"] == withdraw["issuer"], "WITHDRAW line")
    require([row["line"] for row in data["mirror"]] == profiles["mirror"]["mirrorLines"], "mirror lines")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validator", type=Path, help="public validator checkout at the pinned commit")
    parser.add_argument("--fixtures", action="store_true", help="compare local fixture data")
    args = parser.parse_args()
    m = read_json(HERE / "manifest.json")
    check_manifest(m)
    checks = ["manifest"]
    if args.validator:
        check_release(args.validator, m["release"])
        checks.append("release schedule")
    if args.fixtures:
        check_fixtures(m, HERE.parent / "fixtures/r19")
        checks.append("fixture profiles")
    print(m["revision"], "checked", ", ".join(checks), "(fixture only)")


if __name__ == "__main__":
    main()
