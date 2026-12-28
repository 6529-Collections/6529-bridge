"""Independent replay of bounded, synthetic R19 histories. No RPC or fork choice."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
from struct import pack, unpack

from eth_hash.auto import keccak

from .assets import ASSET_SCHEDULE, SYSTEM_SLOTS, check_assets
from .codec import DAY, HOUR, NETWORK, START, ZERO, check, h, hx, number, raw, root, top, verify, word
from .network import NETWORK_SCHEDULE, check_network
from .transactions import transaction_id

FILE = Path(__file__).resolve().parents[1] / "fixtures/r19/finality/history.json"
CHECKED_FILE = FILE.parents[1] / "checked-schedule/history.json"
NETWORK_FILE = FILE.parents[1] / "checked-network/history.json"
ASSET_FILE = FILE.parents[1] / "checked-assets/history.json"
# Independent test pins. Never take these from the candidate transcript.
ANCHOR = bytes.fromhex("2cb0d7af2a3d289c3cdca6bff3e09e51c4abbe85d595b521639049bd900249de")
FIRST = bytes.fromhex("d5a24152383f1b018cd56e052c7a3c0ad9340c370004782769214bd3b7ececd0")
SCHEDULE = bytes.fromhex("5521d317f75f0edbba4b4a79a5f0ad39152a72774bc3ec45d1070c0f55b0a00d")


# The validator rebuilds the earlier blocks. This reader resumes from a
# fixed state after the gap, before the first R19 block.
CHECKED_ANCHOR = bytes.fromhex("d7f2939e04a075e051c17910282477b6536308677ba09c825c9a48bd4388dd6d")
PRIOR_JUSTIFIED = bytes.fromhex("a9e7eeadd5e56de2a3547ef3b0fcd87131d73c0d97fea06b8493ba21ee82833e")
CHECKED_FIRST = bytes.fromhex("7036b5b55ce77fc0a76f2b9c3813e7786a18b8943a165b8e74c75ad71e541844")
CHECKED_MIX = bytes.fromhex("f73ad564fabd08771072b5cadee24ef71fe8f2f47967fcbea6699ced5aa9a438")
CHECKED_SCHEDULE = bytes.fromhex("d80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436")
GENESIS = bytes.fromhex("e285936cd6cd17795b9a9798153363d914ee439ee4f6f2bb4c68d729d45d43e5")
GENESIS_FILES = bytes.fromhex("8707cd85768251a83de8c3585f6225640f089a4db4037b7a27044a23ff50ef4d")
HISTORY_PREFIX = bytes.fromhex("08ebb147bc924b2d62f1f309cdc5b87a87ecd8e5f504d597a6f8617314e7f8b0")


def checked_schedule(data, schedule_root):
    r = data["rules"]
    check(r["testClockOnly"] is True and raw(r["network"]) == NETWORK and r["scheduleFaults"] == [],
          "checked schedule profile")
    check((data["firstSlot"], data["firstHeight"]) == (432, 8), "starting position")
    check(raw(data["genesisRoot"]) == GENESIS and raw(data["genesisFilesRoot"]) == GENESIS_FILES,
          "genesis")
    rows = r["schedule"]
    check(len(rows) == (20 if schedule_root == ASSET_SCHEDULE else 19), "schedule length")
    encoded = bytearray(pack(">HHI", 0x4111, 1, len(rows)))
    leaves = []
    for day, row in enumerate(rows):
        # The asset schedule activates another set of rule 19 parameters on day 19.
        version = min(day + 1, 19)
        slot = day*24
        start = START + slot*HOUR
        check((row["version"], row["slot"], row["startMs"]) == (version, slot, start), "activation")
        params = raw(row["params"], None)
        check(params.startswith(bytes.fromhex("41100001")), "rule parameters")
        programs = raw(row["programIdsRoot"])
        digest = h("RuleParams.v1", keccak(params))
        leaves.append(h("RuleSchedule.v2", version, digest, slot, start, programs))
        encoded += pack(">I", version) + params[4:] + pack(">QQ", slot, start) + programs
    check(encoded == raw(data["scheduleFile"], None), "schedule file")
    check(root("RuleScheduleRoot.v2", leaves) == raw(r["scheduleRoot"]) == schedule_root, "schedule")
    clock(r, 12)
    return root("RuleScheduleRoot.v2", leaves[:19])


def schedule(r):
    # The synthetic clock overlays two entries at the same instant.
    check(r["testClockOnly"] is True and raw(r["network"]) == NETWORK, "test profile")
    check([e["version"] for e in r["schedule"]] == [1, 19], "versions")
    leaves = []
    for e in r["schedule"]:
        params = raw(e["params"], None)
        digest = h("RuleParams.v1", keccak(params))
        leaves.append(h("RuleSchedule.v2", e["version"], digest, 0, START, ZERO))
    check(root("RuleScheduleRoot.v2", leaves) == raw(r["scheduleRoot"]) == SCHEDULE, "schedule")
    clock(r, 10)


def clock(r, fix):
    expected = dict(slotMs=HOUR, slotsPerEpoch=2, rosterFixMs=fix*HOUR, startMs=START,
                    committeeCap=3, maxCommitteesPerSlot=4, proposerWindowEpochs=4,
                    voteInclusionEpochs=2, finalityNum=2, finalityDen=3, floorNum=1, floorDen=2)
    check(all(r[k] == v for k, v in expected.items()), "clock or quorum")


def roster(r, day):
    keys = r["entries"]
    check(r["day"] == day and r["entryCount"] == len(keys) and 0 < len(keys) <= 6, "roster day")
    leaves = []
    active = first = 0
    last = ZERO
    for e in keys:
        kid = h("KeyId.v1", 4, keccak(raw(e["pubkey"], 48)))
        check(last < kid == raw(e["keyId"]), "key order or public key")
        last = kid
        a, f, w = e["active"], e["first"], e["weight"]
        check(type(a) is bool and type(f) is bool and not (a and f) and 0 < w < 2**64, "seat")
        leaves.append((h("ChainRosterLeaf.v1", kid, raw(e["account"]), w, f, a), w))
        active += w * a
        first += w * f
    digest, weight = top(leaves, lambda l, r: (h("MerkleSumNode.v1", *l, *r), l[1]+r[1]))
    check(weight < 2**64 and (weight, active, first) == (r["w"], r["x"], r["f"]), "denominator")
    check(digest == raw(r["top"]), "roster top")
    check(h("ChainRosterRoot.v1", day, len(keys), digest, weight, active, first) == raw(r["root"]),
          "roster root")
    return r


def committee(slot, mix, n):
    # This profile has one committee per slot, two slots per epoch.
    seed = h("ChainCommittees.v1", NETWORK, slot//2, mix)
    order = list(range(n))
    for m, i in enumerate(range(n-1, 0, -1)):
        block = h("ChainShuffle.v1", seed, m//4)
        off = 8 * (m % 4)
        j = number(block[off:off+8]) % (i+1)
        order[i], order[j] = order[j], order[i]
    return order[n//2:] if slot % 2 else order[:n//2]


def proposer(slot, mix, r, participation):
    epoch = slot//2
    keys = r["entries"]
    if slot % 8 == 1:
        keys = sorted(keys, key=lambda e: (e["account"], e["keyId"]))
        x = number(h("ChainRosterSlot.v1", NETWORK)[:8]) + (epoch//4)*0x9E3779B97F4A7C15
        draw = r["w"] * (x % 2**64) >> 64
    else:
        if epoch >= 7:
            seen = set().union(*(participation[v] for v in range(epoch-7, epoch-3)))
            eligible = [e for e in keys if e["keyId"] in seen]
            if sum(e["weight"] for e in eligible)*2 > r["w"]:
                keys = eligible
        draw = number(h("ChainProposer.v1", NETWORK, slot, mix)) % sum(e["weight"] for e in keys)
    for entry in keys:
        draw -= entry["weight"]
        if draw < 0:
            return entry
    raise ValueError("proposer")


def body(row, context):
    sections = [(1, [context]), (2, [raw(s, None) for s in row.get("system", [])]),
                (3, [raw(v["encoded"], None) for v in row["votes"]]),
                (4, [raw(a, None) for a in row["auth"]])]
    leaves = []
    size = 8
    for section, items in sections:
        if items:
            size += 6 + sum(4 + len(item) for item in items)
            items_root = root("BodySection.v1", [h("BodyItem.v1", section, keccak(item)) for item in items])
            leaves.append(h("BodySectionLeaf.v1", section, items_root))
    tx_leaves, results = [], []
    for tx in row.get("txs", []):
        encoded = raw(tx["encoded"], None)
        signatures = raw(tx["signatures"], None)
        tx_id = transaction_id(encoded, signatures, NETWORK)
        check(tx_id == raw(tx["id"]) and tx["code"] == tx["detail"] == 0, "transaction result")
        tx_leaves.append(h("TxLeaf.v1", tx_id, keccak(signatures)))
        results.append(h("TxResult.v1", tx_id, 0, 0, tx["feePaid"], tx["ruUsed"]))
        size += 4 + len(encoded)
    tx_root = root("BodySection.v1", tx_leaves)
    if tx_leaves:
        size += 6
        leaves.append(h("BodySectionLeaf.v1", 6, tx_root))
    return root("BodyRoot.v1", leaves), size, root("TxResults.v1", results), tx_root, len(tx_leaves)


def header(row, slot, prev, mix, maker, history, schedule_root):
    data = raw(row["header"], 468)
    parts = unpack(">HH32sIQQ32s32s96s32s32s32sIH54s96s", data)
    schema, ver, network, rule, s, height, parent, kid, reveal, state, br, results, size, enc, fees, sig = parts
    check((schema, ver, network, rule, s, height, parent, kid) ==
          (0x4101, 1, NETWORK, 19, slot, row["height"], prev, raw(maker["keyId"])), "header or parent")
    check(number(fees[:4]) == 2 and enc == 1, "body fields")
    verify([maker], h("ChainRandao.v1", NETWORK, slot//2), reveal)
    mix = h("ChainRandaoMix.v1", mix, keccak(reveal))
    now = START + HOUR * slot
    context = pack(">QQQII", slot, now, slot//2, now//DAY, rule) + prev + kid + mix
    body_root, length, results_root, tx_root, n = body(row, context)
    check(context == raw(row["context"], 128) and (body_root, length, results_root) == (br, size, results),
          "body or context")
    history.append(h("TxHistoryLeaf.v2", height, now, keccak(context), tx_root, n))
    fields = h("BlockHeaderFields.v1", network, rule, s, height, parent, kid, keccak(reveal),
               br, results, size, enc, keccak(fees))
    block = h("BlockRoot.v1", ver, state, fields)
    check(block == raw(row["root"]), "block root")
    verify([maker], h("ChainProposal.v1", NETWORK, s, block), sig)
    data = raw(row["state"], 18*32)
    words = [data[i:i+32] for i in range(0, len(data), 32)]
    check(keccak(data) == state and words[:6] == [keccak(b"6529.State.v2"), NETWORK, word(rule),
          word(height), word(now), word(slot//2)], "state commitment")
    check(words[16:] == [root("TxHistory.v2", history), schedule_root], "state history")
    return block, mix, words


def quorum(votes, r):
    return votes * 3 * 2 > 2 * max(2*r["x"], r["w"] - r["f"])


@dataclass
class Finality:
    previous: int = 0
    justified: int = 0
    finalized: int = 0
    bits: int = 0

    def close(self, e, weights, rosters):
        if e < 2:
            return
        p, c = self.previous, self.justified
        self.previous = c
        self.bits = (self.bits << 1) & 15
        for target in (e-1, e):
            if weights[target] and quorum(weights[target], rosters[target//12]):
                self.justified = target
                self.bits |= 1 << (e-target)
        for mask, old, gap in ((14, p, 3), (6, p, 2), (7, c, 2), (3, c, 1)):
            if (self.bits & mask) == mask and old + gap == e:
                self.finalized = old


def link(roots, epoch):
    return roots[epoch*2] if epoch else ZERO


def count(row, slot, f, r, roots, mix, participation, weights, present):
    # Only the immediately preceding slot's full committee is ever included.
    check(len(row["votes"]) == row["voteCount"] == int(present), "missing or extra vote")
    expected = []
    if present:
        vote, = row["votes"]
        s = slot-1
        epoch = s//2
        source = f.justified if epoch == slot//2 else f.previous
        head, src, target, rr = roots[s], link(roots, source), roots[2*epoch], raw(r["root"])
        digest = h("ChainVote.v1", NETWORK, s, head, source, src, epoch, target, rr)
        indices = committee(s, mix, len(r["entries"]))
        fields = dict(slot=s, head=hx(head), sourceEpoch=source, sourceRoot=hx(src),
                      targetEpoch=epoch, targetRoot=hx(target), rosterRoot=hx(rr),
                      digest=hx(digest), keyIndices=indices)
        check(all(vote[k] == v for k, v in fields.items()), "vote or committee")
        prefix = (pack(">Q32sQ32sQ32s32sHI", s, head, source, src, epoch, target, rr, 1, len(indices))
                  + b"\x00\x01" * len(indices))
        encoded = raw(vote["encoded"], len(prefix)+96)
        check(encoded[:-96] == prefix, "vote bytes")
        entries = [r["entries"][i] for i in indices]
        verify(entries, digest, encoded[-96:])
        for i, entry in zip(indices, entries):
            check(entry["keyId"] not in participation[epoch], "duplicate vote")
            participation[epoch].add(entry["keyId"])
            # Participation includes dormant and first-day keys. FFG excludes both.
            if entry["active"]:
                weights[epoch] += entry["weight"]
                expected.append(dict(keyIndex=i, sourceEpoch=source, sourceRoot=hx(src),
                                     voteEpoch=epoch, weight=entry["weight"]))
    check(len(expected) == row["countLen"] and row["counts"] == expected, "counted votes")


def replay(data, *, checked=False, checked_network=False, checked_assets=False):
    check(sum([checked, checked_network, checked_assets]) <= 1, "history profile")
    checked = checked or checked_network or checked_assets
    check(("firstSlot" in data) == checked, "history profile")
    system_slots = ()
    if checked:
        if checked_network:
            schedule_root, append_slots, system_slots = NETWORK_SCHEDULE, (442,), (436,)
        elif checked_assets:
            schedule_root, append_slots, system_slots = ASSET_SCHEDULE, (458, 468), SYSTEM_SLOTS
        else:
            schedule_root, append_slots = CHECKED_SCHEDULE, ()
        opening_schedule = checked_schedule(data, schedule_root)
        first, height, fix = 432, 8, 12
        length = 59 if checked_assets else 51
        anchor, initial_mix = CHECKED_ANCHOR, CHECKED_MIX
        initial_roster = CHECKED_FIRST
        history = [raw(digest) for digest in data["historyPrefix"]]
        check(len(history) == 7 and root("TxHistory.v2", history) == HISTORY_PREFIX, "history prefix")
        omitted = range(467, 473)
        roots = {120: anchor, 2: PRIOR_JUSTIFIED}
        f = Finality(previous=1, justified=1)
    else:
        schedule(data["rules"])
        first, height, length, fix = 1, 1, 34, 10
        omitted = range(17, 23)
        anchor = ANCHOR
        initial_mix = h("ChainRandaoAnchor.v1", NETWORK, keccak(b"P61 consensus genesis"))
        initial_roster, schedule_root = FIRST, SCHEDULE
        history = []
        roots = {0: anchor}
        f = Finality()
        append_slots = (2, 2, 2, 2)

    ids = [raw(item) for item in data["outboxIds"]]
    check(len(ids) == len(append_slots), "outbox length")
    outbox = [ZERO] + [root("OutboxRoot.v2", ids[:n]) for n in range(1, len(ids)+1)]
    check(raw(data["anchorRoot"]) == anchor and raw(data["anchorMix"]) == initial_mix, "anchor")
    check(data["rosterCount"] == len(data["rosters"]) == 3, "roster count")
    rosters = {day: roster(r, START//DAY+day) for day, r in enumerate(data["rosters"], first//24)}
    check(raw(rosters[first//24]["root"]) == initial_roster, "first roster")
    check(len(data["blocks"]) == data["blockCount"] == length, "incomplete history")
    states, answers = {}, []
    mixes = {first//2-2: initial_mix, first//2-1: initial_mix}
    participation, weights = defaultdict(set), defaultdict(int)
    mix, prev = initial_mix, anchor
    for slot, row in enumerate(data["blocks"], first):
        epoch, day = slot//2, slot//24
        check(row["slot"] == slot and row["height"] == height + slot-first, "slot")
        check(len(row.get("system", [])) == int(slot in system_slots), "system items")
        if checked:
            check(row["txCount"] == len(row["txs"]) and not row["auth"], "transaction count or auth")
        else:
            check(not row.get("txs"), "unexpected transactions")
        if slot != first and not slot % 2:
            f.close(epoch-1, weights, rosters)
        if slot != first and not slot % 24:
            announcement = slot-24+fix
            check(f.finalized*2 >= announcement and states[announcement][13] == raw(rosters[day]["root"]),
                  "handover")
        maker = proposer(slot, mixes[epoch-2], rosters[day], participation)
        active_schedule = opening_schedule if checked_assets and slot < 456 else schedule_root
        prev, mix, state = header(row, slot, prev, mix, maker, history, active_schedule)
        roots[slot], states[slot], mixes[epoch] = prev, state, mix
        nxt = (raw(rosters[day+1]["root"]), word((day+1)*24)) if slot % 24 >= fix else (ZERO, ZERO)
        expected_outbox = outbox[sum(slot >= s for s in append_slots)]
        check(state[12:16] == [raw(rosters[day]["root"]), *nxt, expected_outbox], "state roots")
        present = slot != first and slot not in omitted
        prior = max(first, slot-1)
        count(row, slot, f, rosters[prior//24], roots, mixes[prior//2-2], participation, weights, present)
        answer = dict(bits=f.bits, justifiedEpoch=f.justified, justifiedRoot=hx(link(roots, f.justified)),
                      finalizedEpoch=f.finalized, finalizedRoot=hx(link(roots, f.finalized)),
                      currTargetWeight=weights[epoch], prevTargetWeight=weights[epoch-1])
        check(all(row[k] == v for k, v in answer.items()), f"FFG mismatch at {slot}")
        final_height = height + 2*f.finalized - first if f.finalized else 0
        answers.append((row["height"], final_height, answer["finalizedRoot"]))
    if checked_network:
        check_network(data, states, rosters[first//24])
    if checked_assets:
        check_assets(data, states, rosters)
    return answers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--checked", action="store_true", help="replay the checked identity schedule")
    group.add_argument("--checked-network", action="store_true", help="replay the checked NETWORK schedule")
    group.add_argument("--checked-assets", action="store_true", help="replay the checked asset schedule")
    args = parser.parse_args()
    paths = {"checked": CHECKED_FILE, "checked_network": NETWORK_FILE, "checked_assets": ASSET_FILE}
    path = next((paths[name] for name, enabled in vars(args).items() if enabled), FILE)
    for head, height, block_root in replay(json.loads(path.read_text()), **vars(args)):
        print(head, height, block_root)
