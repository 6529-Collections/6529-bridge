"""Offline round trips for the Validator export and its stable prefix."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from eth_abi import decode, encode
from eth_hash.auto import keccak

from . import native_audit as audit
from . import native_feed as feed
from . import native_fixture as fixture
from . import native_relay as wire
from .daily_cost import hx
from .sepolia import ROOT

DAY = 20746
ZERO = bytes(32)


def state_bytes(fields):
    return encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), fields])


def export_profile(start):
    files, activation, root, release, schedule, header, fields = start
    rows = [
        dict(version=i + 1, day=DAY + i, activationSlot=i * 288, activationEpoch=i * 36,
             slotMs=300000, epochMs=2400000, slotsPerEpoch=8, slotsPerDay=288,
             committeeCap=200, maxCommitteesPerSlot=16, voteInclusionEpochs=2,
             finalityNum=2, finalityDen=3, floorNum=1, floorDen=2,
             proposerWindowEpochs=0 if i < 2 else 4, fixSlotOffsetInDay=264, activatedRoot=hx(digest))
        for i, digest in enumerate(schedule)
    ]
    return dict(genesisFilesRoot=hx(files), activationId=hx(activation), anchorRoot=hx(root),
                releaseSha256=hx(release), anchorHeader=hx(header), anchorState=hx(state_bytes(fields)),
                network=hx(fields[0]), schedule=rows)


def stock_profile():
    """Reconstruct the public clock metadata omitted from the contract's Start ABI."""
    start, = decode([wire.START], (ROOT / "fixtures/r19/native/clock.abi").read_bytes())
    profile = export_profile(start)
    for i, row in enumerate(profile["schedule"]):
        row.update(activationSlot=i*2880, activationEpoch=i*360, slotMs=30000, epochMs=240000,
                   slotsPerDay=2880, epochsPerDay=360, fixSlotOffsetInDay=2640,
                   fixEpochOffsetInDay=330, rosterFixMs=79200000, startMs=(DAY+i)*86400000,
                   blockSendMs=7500, voteDeadlineMs=17000, backupDelayAtEpochStartMs=0,
                   backupDelayMs=0 if i < 3 else 10500)
    return profile


def export_frame(frame):
    block, fields, randao, proposal, votes, txs = frame
    return dict(raw=hx(block), state=hx(state_bytes(fields)), randaoUncompressed=hx(randao),
                proposalUncompressed=hx(proposal), votes=[dict(uncompressed=hx(v)) for v in votes],
                txs=[dict(id=hx(i), signatures=hx(s)) for i, s in txs])


def export_roster(day, entries):
    return dict(day=day, entries=[
        dict(account=hx(a), active=active, first=first, keyId=hx(k), pubkey=hx(pk),
             uncompressed=hx(full), weight=w)
        for a, active, first, k, pk, full, w in entries
    ])


def wallet_record(frames, epoch, reading):
    # Rebuild Record::encode from the signed header, state words and wallet opening.
    meta = reading[1][0]
    height = int.from_bytes(meta[74:82], "big")
    raw, fields, *_ = frames[height - 1]
    header = raw[4:]
    header = header[:418 + 25 * int.from_bytes(header[318:322], "big")]
    words = state_bytes(fields)
    root = keccak(keccak(b"6529.BlockRoot.v1") + (1).to_bytes(32, "big") + keccak(words) + meta[6:38])
    record = epoch.to_bytes(8, "big") + fields[3].to_bytes(8, "big") + root + header + words
    # This ABI omits observation metadata. Group the four readings at synthetic
    # later heights for packing only. This is not a native finality calculation.
    seen = next(f[1][2] for f in frames if f[1][4] >= epoch + 2)
    row = dict(epoch=epoch, root=hx(root), height=height, recordSha256=sha256(record).hexdigest(), seenAtHeight=seen)
    claim = dict(metric="tdh", record=hx(record), opening=hx(encode([fixture.WALLET_READ], [reading])))
    return row, claim


class NativeWire(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (ROOT / "fixtures/r19/native-votes.abi").read_bytes()
        cls.start, cls.old, cls.new, cls.frames, cls.readings = decode(fixture.TYPES, cls.data)

    def test_rebuild_exact_fixture_including_wallet_proofs(self):
        self.assertEqual(sha256(self.data).hexdigest(),
                         "b8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2")
        self.assertEqual((len(self.frames), fixture.EPOCHS), (327, (3, 8, 36, 39)))
        pairs = [wallet_record(self.frames, e, r) for e, r in zip(fixture.EPOCHS, self.readings, strict=True)]
        records, claims = zip(*pairs)
        self.assertEqual([r["height"] for r in records], [24, 63, 287, 311])
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
            path = directory / "claims.json"
            path.write_text(json.dumps(claims))
            exports = {
                "profile.json": export_profile(self.start),
                "rosters.json": [export_roster(DAY + 1, self.new), export_roster(DAY, self.old)],
                "summary.json": dict(observedRecords=4, finalizedRoot=records[-1]["root"]),
            }

            def load(file):
                return exports[file.name] if file.name in exports else export_frame(self.frames[int(file.stem) - 1])

            # Only the 327 per-block JSON files and export metadata are virtual.
            # Read the records and verify all wallet paths with the real codecs.
            with patch.object(fixture, "load", load):
                self.assertEqual(fixture.fixture(directory, path), self.data)
                exports["profile.json"]["releaseSha256"] = hx(ZERO)
                with self.assertRaisesRegex(ValueError, "wrong bootstrap"):
                    fixture.fixture(directory, path)

    def test_schedule_and_network_are_exact(self):
        profile = export_profile(self.start)
        self.assertEqual(wire.start(profile), self.start)
        self.assertEqual(wire.pin(self.start), fixture.FIRST)
        for i, field in ((0, "finalityDen"), (1, "proposerWindowEpochs"), (2, "proposerWindowEpochs"),
                         (6, "floorNum"), (17, "activationSlot"), (17, "fixSlotOffsetInDay")):
            altered = export_profile(self.start)
            altered["schedule"][i][field] += 1
            with self.subTest(day=i, field=field), self.assertRaisesRegex(ValueError, "unsupported rule"):
                wire.start(altered)
        with self.assertRaisesRegex(ValueError, "wrong release length"):
            wire.start(dict(profile, schedule=profile["schedule"][:-1]))
        with self.assertRaisesRegex(ValueError, "wrong network or time"):
            wire.start(dict(profile, network=hx(ZERO)))
        with self.assertRaisesRegex(ValueError, "wrong network or time"):
            wire.start(dict(profile, anchorState=hx(state_bytes(self.frames[0][1]))))

    def test_existing_327_native_frames_match_default_slot_time_and_fix(self):
        previous, committed = 0, []
        for block, fields, *_ in self.frames:
            slot = int.from_bytes(block[44:52], "big")
            audit.check_slot(dict(slot=slot, timeMs=fields[3]), previous, fields)
            self.assertEqual(audit.day_at(fields[4]), DAY+fields[1]-1)
            if fields[13]:
                committed.append((slot, fields[13]))
            previous = slot
        self.assertEqual((committed[0], committed[-1]), ((264, 288), (287, 288)))

    def test_clock_requires_explicit_choice_and_the_correct_release(self):
        normal, stock = export_profile(self.start), stock_profile()
        self.assertEqual(wire.pin(wire.start(normal, slot_ms=300000)), fixture.FIRST)
        selected = wire.start(stock, slot_ms=30000)
        encoded = encode([wire.START], [selected])
        self.assertEqual(encoded, (ROOT / "fixtures/r19/native/clock.abi").read_bytes())
        self.assertEqual(sha256(encoded).hexdigest(),
                         "98ed14b03b372d8a3e9e5f01da491873d7b76551f86bee8441a49d435fc5db15")
        self.assertEqual(wire.pin(selected).hex(),
                         "ccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427")
        with self.assertRaisesRegex(ValueError, "unsupported rule"):
            wire.start(stock)
        with self.assertRaisesRegex(ValueError, "unsupported rule"):
            wire.start(normal, slot_ms=30000)
        for profile, other, ms in ((normal, stock, 300000), (stock, normal, 30000)):
            with self.assertRaisesRegex(ValueError, "release does not match"):
                wire.start(dict(profile, releaseSha256=other["releaseSha256"]), slot_ms=ms)
        for ms in (None, False, 0, 2000, 60000, "30000", 30000.0):
            with self.subTest(ms=ms), self.assertRaisesRegex(ValueError, "unsupported native clock"):
                wire.start(stock, slot_ms=ms)
        with self.assertRaisesRegex(ValueError, "different stock bootstrap"):
            wire.start(dict(stock, anchorRoot=normal["anchorRoot"]), slot_ms=30000)
        stock["schedule"][17]["activatedRoot"] = hx(ZERO)
        with self.assertRaisesRegex(ValueError, "different stock bootstrap"):
            wire.start(stock, slot_ms=30000)

    def test_stock_clock_rejects_mixed_rules_across_all_eighteen_days(self):
        for i in range(18):
            for field in ("slotMs", "epochMs", "slotsPerEpoch", "slotsPerDay", "fixSlotOffsetInDay",
                          "activationSlot", "activationEpoch", "proposerWindowEpochs", "epochsPerDay",
                          "fixEpochOffsetInDay", "rosterFixMs", "startMs", "blockSendMs",
                          "voteDeadlineMs", "backupDelayAtEpochStartMs", "backupDelayMs"):
                profile = stock_profile()
                profile["schedule"][i][field] += 1
                with self.subTest(day=i, field=field), self.assertRaisesRegex(ValueError, "unsupported rule"):
                    wire.start(profile, slot_ms=30000)

    def test_audit_does_not_select_a_clock_from_the_report(self):
        stock = stock_profile()
        pin = wire.pin(wire.start(stock, slot_ms=30000))
        with patch.object(audit, "load", return_value=stock):
            with self.assertRaisesRegex(ValueError, "unsupported rule"):
                audit.compare(ROOT, dict(bootstrap=hx(pin), slotMs=30000), pin)
            for report in (dict(bootstrap=hx(pin)), dict(bootstrap=hx(pin), slotMs=300000)):
                with self.assertRaisesRegex(ValueError, "different delivery clock"):
                    audit.compare(ROOT, report, pin, slot_ms=30000)
        with patch.object(audit, "load", return_value=export_profile(self.start)):
            with self.assertRaisesRegex(ValueError, "different delivery clock"):
                audit.compare(ROOT, dict(bootstrap=hx(fixture.FIRST), slotMs=30000), fixture.FIRST)

    def test_state_tag_and_exact_encoding(self):
        data = state_bytes(self.start[-1])
        self.assertEqual(wire.state(hx(data)), self.start[-1])
        for bad in (ZERO + data[32:], data + ZERO):
            with self.assertRaisesRegex(ValueError, "wrong state commitment"):
                wire.state(hx(bad))

    def test_frame_preserves_transactions_and_vote_order(self):
        block = next(frame for frame in self.frames if frame[4])
        txs = ((keccak(b"one"), b"first"), (keccak(b"two"), b"second"))
        sample = (*block[:4], (*block[4], b"another"), txs)
        self.assertEqual(wire.frame(export_frame(sample)), (*sample[:4], list(sample[4]), list(txs)))

    def test_finalized_and_justified_checkpoints_are_distinct(self):
        older, current, final = (keccak(bytes([i])) for i in range(3))
        state = (15, (8, older), (9, current), (7, final), 11, 13, 6)
        encoded = encode([wire.FFG], [state])
        row = dict(bits=15, prevJustifiedEpoch=8, prevJustifiedRoot=hx(older),
                   justifiedEpoch=9, justifiedRoot=hx(current), finalizedEpoch=7,
                   finalizedRoot=hx(final), prevTargetWeight=11, currTargetWeight=13, height=80)
        self.assertEqual(wire.matches(encoded, row), state)
        for change in (dict(bits=7), dict(prevJustifiedRoot=hx(current)), dict(justifiedEpoch=8),
                       dict(finalizedRoot=hx(current)), dict(prevTargetWeight=10), dict(currTargetWeight=14)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "finality mismatch at height 80"):
                wire.matches(encoded, dict(row, **change))


class NativeFeed(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.network, self.genesis, self.days = (keccak(bytes([i])) for i in range(3))
        self.source = (self.directory, self.network, self.genesis, self.days)
        self.rows = [dict(height=h, network=hx(self.network), root=hx(keccak(bytes([h]))),
                          raw=hx(bytes([h]) * h)) for h in range(1, 6)]
        self.records = [dict(epoch=i + 1, height=h, seenAtHeight=h + 1, root=self.rows[h - 1]["root"],
                             recordSha256=sha256(bytes([h])).hexdigest()) for i, h in enumerate((1, 3, 5))]
        for row in self.rows:
            (self.directory / f"{row['height']}.json").write_text(json.dumps(row))

    def publish(self, records, **change):
        tip = records[-1]
        data = "".join(json.dumps(r) + "\n" for r in records).encode()
        blocks = (bytes.fromhex(row["raw"][2:]) for row in self.rows[:tip["height"]])
        history = b"".join(len(block).to_bytes(8, "big") + block for block in blocks)
        info = dict(network=hx(self.network), genesis=hx(self.genesis), daysSha256=hx(self.days),
                    height=tip["height"], head=tip["root"], finalizedRoot=tip["root"],
                    finalizedHeight=tip["height"], finalizedEpoch=tip["epoch"], recordSha256=tip["recordSha256"],
                    observedRecords=len(records), recordsSha256=sha256(data).hexdigest(),
                    historySha256=sha256(history).hexdigest())
        info.update(change)
        (self.directory / "records.jsonl").write_bytes(data)
        (self.directory / "stable.json").write_text(json.dumps(info))
        return info

    def test_marker_missing_or_records_ahead_of_marker(self):
        self.assertIsNone(feed.snapshot(*self.source))
        self.publish(self.records, recordsSha256=hx(ZERO))
        self.assertIsNone(feed.snapshot(*self.source))
        info = self.publish(self.records)
        self.assertEqual(feed.snapshot(*self.source), (info, self.records))

    def test_wrong_source_tip_and_record_order(self):
        for field in ("network", "genesis", "daysSha256", "recordSha256", "finalizedRoot"):
            self.publish(self.records, **{field: hx(ZERO)})
            with self.subTest(field=field), self.assertRaises(ValueError):
                feed.snapshot(*self.source)
        for change in (dict(epoch=1), dict(height=6), dict(seenAtHeight=7)):
            self.publish([self.records[0], dict(self.records[1], **change), self.records[2]])
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "out of order"):
                feed.snapshot(*self.source)

    def test_only_newly_confirmed_records_request_openings(self):
        asked = []
        stream = feed.windows(*self.source, lambda r: asked.append(r["epoch"]) or [], terminal=3)
        self.publish(self.records[:2])
        self.assertEqual(next(stream)[1:], (self.records[:1], {}))
        self.publish(self.records)
        self.assertEqual(next(stream)[1:], (self.records[:2], {}))
        with self.assertRaises(StopIteration):
            next(stream)
        self.assertEqual(asked, [1, 2])

    def test_changed_prefix_and_bad_block_data(self):
        self.publish(self.records[:2])
        stream = feed.windows(*self.source, lambda _: [], terminal=3)
        next(stream)
        self.publish([dict(self.records[0], recordSha256=hx(ZERO)), *self.records[1:]])
        with self.assertRaisesRegex(ValueError, "changed native history"):
            next(stream)
        self.publish(self.records, historySha256=hx(ZERO))
        with self.assertRaisesRegex(ValueError, "different signed prefix"):
            next(feed.windows(*self.source, lambda _: [], terminal=3))
        self.publish(self.records)
        (self.directory / "3.json").write_text(json.dumps(dict(self.rows[2], network=hx(ZERO))))
        with self.assertRaisesRegex(ValueError, "different native block"):
            next(feed.windows(*self.source, lambda _: [], terminal=3))

    def test_missing_and_unchanged_publication_time_out_without_real_waits(self):
        for published, delay in ((False, .4), (True, .6)):
            if published:
                self.publish(self.records[:1])
            clock = [0, 0, 0, 0, 2] if published else [0, 0, 2]
            with (patch.object(feed, "monotonic", side_effect=clock),
                  patch.object(feed, "sleep") as sleep, self.assertRaises(TimeoutError)):
                list(feed.windows(*self.source, lambda _: [], terminal=3, timeout=1))
            sleep.assert_called_once_with(delay)
