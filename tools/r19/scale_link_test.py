"""Offline tests for the pinned unit-weight capsule and closed-history checks.

Only the nine signed suffix blocks are in the public capsule. Tests of the
72-frame file format below use a synthetic prefix and an explicitly local pin.
No client archive, Anvil instance or remote endpoint is needed.
"""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import ZERO, h, hx, number, raw, verify, word
from identity.verify import member
from . import compact, native_relay as wire, scale_link as link, scale_roster as roster
from .sepolia import ROOT
from .shs_frames import prior


CAPSULE_SHA = "9a098425c4f83d5b54d444d76b3f76a740582c9bbe3589daed07d284a02f7750"
ORIGIN = bytes.fromhex("9e3320e83908ce4f858812d9a7d3f3950bbe16c9013f28bd549f76becbe059c2")
PIN = bytes.fromhex("c8c496aaef46982221e39f5766ccfda42e4288f6043a8cae0fc2fdafc5fcfaad")
END = bytes.fromhex("27f1dd1d8f31853640ce899a10b2a2ac741dfcf69f81bf59b3c1c54f16a2a168")
TARGET = bytes.fromhex("1b91484963ab0c761fb5df75b992b5d5913d10ada1fa88e7239f499bd65e3d9d")
EARLIER = bytes.fromhex("12bbfec152b20f82ae2c3ceff576241629dba3583cf8a71351028b139369a0d9")
FINALITY = bytes.fromhex("0c1a")
SIZE = 1000


def state(fields):
    return encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), fields])


def block(point):
    return h("BlockRoot.v1", 1, keccak(state(point[1])), point[0])


def open_value(point, key, proof):
    packed = state(point[1])
    words = tuple(packed[i:i+32] for i in range(0, len(packed), 32))
    return member(hx(proof), point[0], words, key)


def unpack(call, name, *types):
    values = decode(types, call[4:])
    selector = keccak(f"{name}({','.join(types)})".encode())[:4]
    if selector + encode(types, values) != call:
        raise ValueError("different preparation call")
    return values


def credits(height, counts, indices, ids, previous, current):
    target = "Previous" if height in (64, 72) else "Current"
    vote = dict(slot=height-1, counts=counts, keyIndices=indices, keyIds=ids)
    return dict(height=height, slot=height, votes=[vote], prevTargetWeight=previous, currTargetWeight=current,
                first=[dict(index=i, keyId=k, slot=height-1, weight=1, w=1)
                       for i, k in zip(indices, ids, strict=True)],
                counts=[dict(keyId=k, weight=1, target=target) for k in ids])


class UnitCapsule(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (ROOT / "fixtures/r19/compact/scale-1000.abi").read_bytes()
        if sha256(cls.data).hexdigest() != CAPSULE_SHA:
            raise ValueError("different scale-1000 capsule")
        cls.start, cls.listing, cls.preps, cls.proof, cls.fact = decode(link.CAPSULE, cls.data)
        cls.payload, = decode([link.LINK], cls.proof)
        keys = compact.proofkeys(8, slot_ms=30000) + ["0x0c190000000000000006"]
        cls.openings = [open_value(cls.payload[1], raw(k, None), p)
                        for k, p in zip(keys, cls.payload[3], strict=True)]
        cls.pages = [unpack(call, "append", "uint32", "bytes", "bytes") for call in cls.listing[:2]]
        cls.mixes = dict(unpack(call, "prepare", "uint64", "bytes32") for call in cls.listing[2:])
        packed = b"".join(rows for _, rows, _ in cls.pages)
        entries = [dict(keyId=hx(packed[p:p+32]), account=hx(packed[p+32:p+64]),
                        weight=number(packed[p+64:p+72]), first=False, active=packed[p+72] == 2)
                   for p in range(0, len(packed), 73)]
        root, packed, levels = roster.tree(entries)
        cls.profile = roster.Profile(cls.start[-1][0], root, dict(entries=entries), packed, levels)
        cls.ballots, cls.rows = {}, {}
        # Native totals after inclusion, in order. The last duty is too late
        # for the epoch-8 transition despite contributing to previous weight.
        for j, current in enumerate((0, 125, 249, 374, 499, 624, 749, 874, 0)):
            height = 64 + j
            seed, item, offset, points = unpack(cls.preps[2*j], "prepare", "bytes32", "bytes", "uint32", "bytes")
            cls.ballots[height] = seed, item, offset, points
            order = roster.duty(cls.profile, height-1, seed)
            counts = [number(item[i:i+2]) for i in range(158, len(item)-96, 2)]
            signed = [i for i, count in zip(order, counts, strict=True) if count]
            ids = [entries[i]["keyId"] for i in signed]
            cls.rows[height] = credits(height, counts, signed, ids, 999 if height == 72 else SIZE, current)

    def test_exact_envelopes_genesis_and_selected_state(self):
        self.assertEqual(len(self.data), 293216)
        self.assertEqual((len(self.listing), len(self.preps), len(self.proof)), (4, 18, 38176))
        self.assertEqual(encode(link.CAPSULE, decode(link.CAPSULE, self.data)), self.data)
        self.assertEqual(encode([link.LINK], [self.payload]), self.proof)
        self.assertEqual(wire.pin(self.start), ORIGIN)
        self.assertEqual(compact.tag("UnitLink", ORIGIN, link.FACTORY, link.READER), PIN)
        self.assertEqual(list(self.profile.pages()), self.pages)
        self.assertEqual((self.profile.size, self.profile.root), (SIZE, self.start[-1][11]))
        self.assertEqual(set(self.mixes), {7, 8})
        selected, parent = self.payload[:2]
        self.assertEqual((block(selected), selected[1][2], parent[1][2]), (END, 48, 63))
        archive = SimpleNamespace(start=self.start, row=lambda _: dict(state=hx(state(selected[1])), root=hx(END)))
        for height, root, fields in ((0, self.start[2], self.start[-1]), (48, END, selected[1])):
            result, = decode([link.STATE], link.state_at(archive, height, PIN))
            self.assertEqual(result[:8], (self.profile.network, root, keccak(state(fields)), height//8,
                                          height, height, 20746*86400000 + height*30000, 1))
            self.assertEqual(result[8:10], (self.start[4][0], self.profile.root))
            self.assertNotEqual(link.state_at(archive, height, PIN), link.state_at(archive, height, ZERO))

    def test_capsule_rebuilt_from_ordered_receipts(self):
        lab = SimpleNamespace(addresses={"UnitRoster": "roster", "UnitVote": "vote"}, receipts=[])
        transactions = {}
        for name, calls in (("UnitRoster", self.listing), ("UnitVote", self.preps)):
            for data in calls:
                i = len(transactions)
                transactions[i] = dict(input=hx(data), to=lab.addresses[name], blockHash=hx(word(i)))
                lab.receipts.append(dict(tx=i, action=name+".call", accepted=True,
                                         block=hx(word(i)), calldata=hx(keccak(data))))
        lab.receipts.insert(1, dict(action="UnitLink.advance"))

        def receive(method, tx):
            self.assertEqual(method, "eth_getTransactionByHash")
            return transactions[tx]

        def repack():
            return link.capsule(receive, lab, self, self.proof, (END, FINALITY, self.fact))

        self.assertEqual(repack(), self.data)
        for target, key, wrong in ((transactions[3], "input", "0x00"), (transactions[4], "to", "roster"),
                                   (transactions[5], "blockHash", hx(ZERO)), (lab.receipts[-1], "accepted", False)):
            with self.subTest(field=key), patch.dict(target, {key: wrong}), self.assertRaisesRegex(
                    ValueError, "different preparation bytes"):
                repack()

    def test_signed_duties_match_the_native_draw_and_first_credit(self):
        _, parent, _, _, boundaries, frames, proposers, previous = self.payload
        self.assertEqual(previous, roster.indices(self.profile, 63, self.mixes[7]))
        head = block(parent)
        seen = set()
        # prior() addresses frames by height minus one.
        frame_index = dict(enumerate(frames, 63))
        seeds = self.openings[4:7]
        for height, (frame, proposer) in enumerate(zip(frames, proposers, strict=True), 64):
            seed, item, offset, points = self.ballots[height]
            duty = height - 1
            order = roster.duty(self.profile, duty, seed)
            self.assertEqual((seed, offset, len(points)), (self.mixes[duty//8], 0, 144*125))
            self.assertEqual((number(item[:8]), item[8:40], item[120:152]), (duty, head, self.profile.root))
            self.assertEqual((number(item[152:154]), number(item[154:158])), (1, 125))
            checked = unpack(self.preps[2*(height-64)+1], "verify", "bytes32", "bytes", "bytes")
            self.assertEqual((checked[:2], len(checked[2])), ((seed, item), 192))
            self.assertEqual((frame[0][60:92], frame[0][-len(item):], frame[4]), (head, item, (b"",)))
            root = (frames[height-63][0][60:92] if height < 72 else block((boundaries[1][6:38], frame[1])))
            prior(frame_index, height, hx(root))
            # The final block has an epoch-9 proposer and an epoch-8 vote.
            mix = seeds[height//8 - 7]
            draw = number(h("ChainProposer.v1", self.profile.network, height, mix)) % SIZE
            self.assertEqual(h("KeyId.v1", 4, keccak(proposer[:48])), raw(self.profile.entries[draw]["keyId"]))
            self.assertEqual(frame[0][92:124], raw(self.profile.entries[draw]["keyId"]))
            self.assertEqual(frame[0][220:252], keccak(state(frame[1])))
            end = 422 + 25*number(frame[0][322:326])
            signer = [dict(pubkey=hx(proposer[:48]))]
            verify(signer, h("ChainProposal.v1", self.profile.network, height, root), frame[0][end-96:end])
            verify(signer, h("ChainRandao.v1", self.profile.network, height//8), frame[0][124:220])
            row = self.rows[height]
            link.check_credit(row, SIZE)
            vote, = row["votes"]
            keys = []
            for j, idx in enumerate(order):
                key = points[j*144:j*144+48]
                self.assertEqual(h("KeyId.v1", 4, keccak(key)), raw(self.profile.entries[idx]["keyId"]))
                if vote["counts"][j]:
                    keys.append(dict(pubkey=hx(key)))
            digest = h("ChainVote.v1", self.profile.network, duty, head, number(item[40:48]),
                       item[48:80], number(item[80:88]), item[88:120], self.profile.root)
            verify(keys, digest, item[-96:])
            if duty >= 64:
                self.assertTrue(seen.isdisjoint(vote["keyIndices"]))
                seen.update(vote["keyIndices"])
                self.assertEqual(item[88:120], TARGET)
            if duty == 65:
                self.assertEqual((order[0], vote["counts"]), (727, [0] + [1]*124))
            head = root
        self.assertEqual(set(range(SIZE)) - seen, {727})

    def test_first_inclusion_and_boundary_rejections(self):
        row = self.rows[66]
        vote, = row["votes"]
        for fields in (dict(height=63), dict(votes=[]), dict(votes=[vote, vote]), dict(first=row["first"][1:]),
                       dict(first=row["first"][::-1]), dict(counts=row["counts"][::-1]),
                       dict(counts=[dict(v, target="Previous") for v in row["counts"]]),
                       dict(currTargetWeight=250), dict(prevTargetWeight=999)):
            with self.subTest(fields=list(fields)), self.assertRaises(ValueError):
                link.check_credit(dict(row, **fields), SIZE)
        for fields in (dict(slot=66), dict(counts=[1]*125), dict(counts=[1, 0] + [1]*123),
                       dict(counts=[0, 2] + [1]*123), dict(keyIds=vote["keyIds"][1:])):
            with self.subTest(fields=list(fields)), self.assertRaises(ValueError):
                link.check_credit(dict(row, votes=[dict(vote, **fields)]), SIZE)
        with self.assertRaisesRegex(ValueError, "boundary weight"):
            link.check_credit(dict(self.rows[71], currTargetWeight=999), SIZE)
        with self.assertRaisesRegex(ValueError, "boundary weight"):
            link.check_credit(dict(self.rows[72], prevTargetWeight=874), SIZE)

    def test_justification_equality_is_distinct_from_credit_arithmetic(self):
        # A synthetic 12-key day reaches exactly 8 at height 70 after one omission.
        day = dict(w=12, x=12, f=0)
        row = credits(70, [1, 1], [7, 8], [hx(word(7)), hx(word(8))], 12, 8)
        link.check_credit(row, 12)
        self.assertFalse(compact.justified(row["currTargetWeight"], day))
        self.assertTrue(compact.justified(9, day))
        with self.assertRaisesRegex(ValueError, "boundary weight"):
            link.check_credit(dict(row, currTargetWeight=9), 12)

    def test_native_parent_participation_and_distinct_finality_points(self):
        selected, _, _, _, boundaries, frames, _, _ = self.payload
        parent_ffg, six, seven, participation, mix7, mix8, _, _ = self.openings
        self.assertEqual((six, mix7, mix8), (END, self.mixes[7], self.mixes[8]))
        seen = participation[4:]
        self.assertEqual((len(seen), number(seen).bit_count(), number(parent_ffg[129:137])), (125, 875, 875))
        for index in roster.duty(self.profile, 63, mix7):
            self.assertFalse(seen[index//8] & (1 << (index % 8)))
        first, last = (open_value((proof[6:38], frame[1]), FINALITY, proof)
                       for proof, frame in zip(boundaries, (frames[0], frames[-1]), strict=True))
        self.assertEqual(block((boundaries[0][6:38], frames[0][1])), TARGET)
        self.assertEqual(first[81:121], (6).to_bytes(8, "big") + END)
        self.assertEqual(last[41:81], (8).to_bytes(8, "big") + TARGET)
        self.assertEqual(last[81:121], (7).to_bytes(8, "big") + seven)
        self.assertEqual(number(last[121:129]), 999)
        fact = open_value(selected, FINALITY, self.fact)
        self.assertEqual(fact[81:121], (4).to_bytes(8, "big") + EARLIER)
        for key, path in ((b"\x0c\x19", self.fact), (FINALITY, boundaries[0]),
                          (FINALITY, self.fact[:-1] + bytes([self.fact[-1] ^ 1]))):
            with self.assertRaises(ValueError):
                open_value(selected, key, path)

    def test_genesis_profile_clock_and_exact_archive_origin(self):
        files, activation, root, release, schedule, header, fields = self.start
        rules = [dict(version=i+1, activationSlot=i*2880, slotMs=30000, committeeCap=200,
                      maxCommitteesPerSlot=16, slotsPerEpoch=8, activatedRoot=hx(v))
                 for i, v in enumerate(schedule)]
        profile = dict(network=hx(fields[0]), anchorState=hx(state(fields)), schedule=rules,
                       genesisFilesRoot=hx(files), activationId=hx(activation), anchorRoot=hx(root),
                       releaseSha256=hx(release), anchorHeader=hx(header))
        self.assertEqual(link.profile_start(profile), self.start)
        for changes in (dict(network=hx(ZERO)), dict(anchorState=hx(state((*fields[:3], 0, *fields[4:]))))):
            with self.assertRaisesRegex(ValueError, "network or clock"):
                link.profile_start(dict(profile, **changes))
        for key, value in (("version", 7), ("activationSlot", 288), ("slotMs", 300000),
                           ("committeeCap", 199), ("maxCommitteesPerSlot", 8), ("slotsPerEpoch", 7)):
            with self.subTest(key=key), patch.dict(rules[1], {key: value}), self.assertRaisesRegex(
                    ValueError, "scale clock"):
                link.profile_start(profile)
        # Only the exact two file hashes can select an archive. An equivalent
        # reconstruction of the start tuple alone does not meet that condition.
        with TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "rows").mkdir()
            (path / "rows/profile.json").write_text(json.dumps(profile), encoding="utf8")
            (path / "BOOTSTRAP.json").write_text(json.dumps(dict(keys=SIZE)), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "different origin"):
                link.Archive(path)

    def test_delivery_distinguishes_timely_weight_and_rechecks_after_duplicate(self):
        # Exercise the Python receipt checks. The Solidity test runs the actual relay.
        selected = self.payload[0]
        packed = state(selected[1])
        rows = {**self.rows, 48: dict(state=hx(packed), root=hx(END), stateCommitment=hx(keccak(packed)),
                                      timeMs=selected[1][3], finalizedRoot=hx(EARLIER)),
                64: dict(root=hx(TARGET))}
        archive = SimpleNamespace(start=self.start, row=rows.__getitem__, proof=lambda _: {"0x0c1a": hx(self.fact)})
        accepted = link.state_at(archive, 48, PIN)
        supported = hx(keccak(b"Supported(bytes32,uint64,uint64)"))
        advanced = hx(keccak(b"Advanced(bytes32,uint64,bytes32,uint64)"))
        events = [dict(topics=[supported, hx(TARGET)], data=hx(word(874) + word(999))),
                  dict(topics=[advanced, hx(END), hx(word(48))], data=hx(keccak(packed) + word(selected[1][3])))]
        value = bytes.fromhex("0c1a0001") + open_value(selected, FINALITY, self.fact)
        claim = (END, FINALITY, self.fact)
        lab = Mock(receipts=[dict(gas=1)], addresses={"UnitLink": "local"})
        lab.call.return_value = accepted
        lab.push.side_effect = [(accepted, events), (b"", []), (b"", []), (encode(["bool", "bytes"], [True, value]), [])]
        with patch("builtins.print"):
            self.assertEqual(link.deliver(lab, archive, self.proof, PIN), (claim, value))
        self.assertEqual(lab.push.call_args_list, [
            call("UnitLink", "advance", self.proof, seat=2, preview=1),
            call("UnitLink", "advance", self.proof, seat=1, refused="BadProof()"),
            call("StateFacts", "constructor", "local", PIN),
            call("StateFacts", "value", *claim, seat=1),
        ])
        self.assertEqual(lab.call.call_args_list, [call("UnitLink", "latest")]*2)
        events[0]["data"] = hx(word(999) + word(999))
        lab.push.side_effect = [(accepted, events)]
        with patch("builtins.print"), self.assertRaisesRegex(ValueError, "timely total"):
            link.deliver(lab, archive, self.proof, PIN)

    def test_archive_link_rebuilds_the_original_proof(self):
        selected, parent, paths, proofs, boundaries, frames, proposers, _ = self.payload
        keys = compact.proofkeys(8, slot_ms=30000) + ["0x0c190000000000000006"]
        openings = {"p8": dict(zip(keys, map(hx, proofs), strict=True)),
                    8: {"0x0c1a": hx(boundaries[0])}, 9: {"0x0c1a": hx(boundaries[1])}}
        ancestry = {(0, 48): paths[0], (48, 63): paths[1]}
        rows = {n: dict(fieldsHash=hx(field_hash), state=hx(state(fields)))
                for n, (field_hash, fields) in ((48, selected), (63, parent))}
        by_id = {}
        for i, frame in enumerate(frames):
            height = 64 + i
            proposer = hx(frame[0][92:124])
            by_id[proposer] = proposers[i]
            point = unpack(self.preps[2*i+1], "verify", "bytes32", "bytes", "bytes")[2]
            rows[height] = dict(height=height, slot=height, proposer=proposer, raw=hx(frame[0]),
                                state=hx(state(frame[1])), randaoUncompressed=hx(frame[2]),
                                proposalUncompressed=hx(frame[3]), txs=[], votes=[dict(uncompressed=hx(point))])
        archive = SimpleNamespace(row=rows.__getitem__, proof=openings.__getitem__, by_id=by_id,
                                  profile=self.profile, mixes=self.mixes, history=lambda a, b: ancestry[a, b])
        self.assertEqual(encode([link.LINK], [link.Archive.link(archive)]), self.proof)
        for changes in (dict(slot=67), dict(votes=[])):
            with patch.dict(rows[66], changes), self.assertRaisesRegex(ValueError, "dense frame"):
                link.Archive.link(archive)

    def closed_copy(self):
        # The prefix here exercises length framing only. Its hash is never used
        # as a substitute for one of the three archive hashes in production.
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name)
        rows = {i: dict(height=i, slot=i, raw=hx(word(i)), root=hx(word(i))) for i in range(1, 73)}
        for height, frame in enumerate(self.payload[5], 64):
            rows[height].update(self.rows[height], raw=hx(frame[0]))
        data = bytearray()
        for row in rows.values():
            body = raw(row["raw"], None)
            data.extend(len(body).to_bytes(8, "big") + body)
        (path / "blocks.bin").write_bytes(data)
        return path, rows, bytes(data), sha256(data).hexdigest()

    def test_signed_prefix_rejects_altered_length_body_gap_and_tail(self):
        path, rows, data, digest = self.closed_copy()
        link.signed_prefix(path, rows.__getitem__, digest)
        for field in ("slot", "height", "raw"):
            changes = {field: 64 if field != "raw" else "0x"}
            with self.subTest(field=field), patch.dict(rows[65], changes), self.assertRaisesRegex(
                    ValueError, "gap|different signed block"):
                link.signed_prefix(path, rows.__getitem__, digest)
        with self.assertRaisesRegex(ValueError, "history hash"):
            link.signed_prefix(path, rows.__getitem__, link.HISTORIES[SIZE])
        for modified in (data[7::-1] + data[8:], data[:-1], data[:-1] + bytes([data[-1] ^ 1]), data + b"\0"):
            (path / "blocks.bin").write_bytes(modified)
            with self.assertRaisesRegex(ValueError, "signed block"):
                link.signed_prefix(path, rows.__getitem__, digest)

    def test_replay_seals_and_all_six_record_observations(self):
        path, rows, _, digest = self.closed_copy()
        archive = SimpleNamespace(data=path, row=rows.__getitem__, profile=self.profile, start=self.start)
        final_record = b"synthetic replay record"
        (path / "record.bin").write_bytes(final_record)
        tip = dict(bootstrapSha256=link.PINS[SIZE][0], profileSha256=link.PINS[SIZE][1], keys=SIZE,
                   historySha256="0x" + digest, network=hx(self.profile.network), genesisRoot=hx(self.start[2]),
                   height=72, slot=72, head=rows[72]["root"], omittedVoteSlot=65, omittedCommitteeOffset=0,
                   finalizedEpoch=7, finalizedHeight=56, finalizedRoot=rows[56]["root"],
                   recordSha256=sha256(final_record).hexdigest())
        summary = dict(tip, readPortMatched=True, reopenedMemoryStoreMatched=True,
                       genesis=tip["genesisRoot"], observedRecords=6)
        records = []
        for epoch in range(2, 8):
            n = epoch*8
            rows[n+16].update(finalizedEpoch=epoch, finalizedRoot=rows[n]["root"])
            records.append(dict(height=n, slot=n, epoch=epoch, root=rows[n]["root"],
                                seenAtHeight=n+16, seenAtSlot=n+16))
        records[-1]["recordSha256"] = tip["recordSha256"]

        def check():
            (path / "summary.json").write_text(json.dumps(summary), encoding="utf8")
            (path / "records.jsonl").write_text("\n".join(map(json.dumps, records)), encoding="utf8")
            with patch.dict(link.HISTORIES, {SIZE: digest}):
                link.replay_checks(path, archive, tip)

        check()
        for target, changes, why in (
            (tip, dict(omittedCommitteeOffset=1), "sealed tip"),
            (tip, dict(bootstrapSha256="other"), "sealed tip"),
            (summary, dict(reopenedMemoryStoreMatched=False), "sealed replay"),
            (summary, dict(readPortMatched=False), "sealed replay"),
            (records[1], dict(seenAtHeight=41), "native finalization"),
            (rows[48], dict(finalizedRoot=hx(ZERO)), "native finalization"),
        ):
            with self.subTest(field=list(changes)), patch.dict(target, changes), self.assertRaisesRegex(ValueError, why):
                check()
        (path / "record.bin").write_bytes(final_record + b"\0")
        with self.assertRaisesRegex(ValueError, "sealed replay"):
            check()
