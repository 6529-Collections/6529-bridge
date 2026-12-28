import hashlib
import unittest

from .check_manifest import (
    HERE, check_admission, check_balances, check_head_item, check_manifest,
    check_network_changes, check_proof_fields, check_schedule_file, check_transactions,
    read_json, schedule, state_fields,
)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = read_json(HERE / "manifest.json")

    def test_pinned_fixture(self):
        check_manifest(self.manifest)

    def test_release_and_synthetic_profiles_cannot_mix(self):
        for section, key, value in (
            ("release", "ethLines", [1]),
            ("release", "outboxOpenRegister", 2),
            ("local", "destinationChainId", 1),
            ("local", "networkId", self.manifest["release"]["networkId"]),
            ("local", "independentCheckpoint", "publisher"),
            ("local", "admission", "live"),
            ("operations", "jointBridgeActionsV1", ["0d07"]),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_manifest({**self.manifest, section: {**self.manifest[section], key: value}})

    def test_registers_have_distinct_roles(self):
        self.manifest["profiles"]["network"]["lines"] = {"1": ["closedRegister", 6]}
        with self.assertRaisesRegex(ValueError, "NETWORK register"):
            check_manifest(self.manifest)

    def test_notice_starts_at_seven_days(self):
        self.manifest["profiles"]["network"]["noticeSec"] -= 1
        with self.assertRaisesRegex(ValueError, "notice"):
            check_manifest(self.manifest)

    def test_finality_exceptions_are_explicit(self):
        self.manifest["profiles"]["finality"]["scheduleFaults"] = []
        with self.assertRaisesRegex(ValueError, "missing test schedule faults"):
            check_manifest(self.manifest)

    def test_admission_prefix_rejects_other_network_and_height(self):
        local = self.manifest["local"]
        profile = self.manifest["profiles"]["gateway"]
        header = bytes.fromhex("411400010001") + bytes(32)
        network = bytes.fromhex(local["networkId"][2:])
        height = profile["admissionHeight"]
        time_ms = profile["admissionTimeMs"]
        raw = (header + network + (19).to_bytes(4, "big")
               + height.to_bytes(8, "big") + time_ms.to_bytes(8, "big"))
        check_admission(raw.hex(), profile, local)
        for pos in (0, 38, 70, 74, 82):
            changed = bytearray(raw)
            changed[pos] ^= 1
            with self.subTest(offset=pos), self.assertRaises(ValueError):
                check_admission(changed.hex(), profile, local)

    def test_checked_history_cannot_inherit_mapped_assumptions(self):
        profiles = self.manifest["profiles"]
        checked = profiles["checkedSchedule"]
        for key, value in (
            ("scheduleRoot", profiles["finality"]["scheduleRoot"]),
            ("scheduleFaults", profiles["finality"]["scheduleFaults"]),
            ("outboxValueRegister", 1),
            ("ethLines", [1, 2, 3, 4]),
        ):
            saved = checked[key]
            checked[key] = value
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, "checked"):
                check_manifest(self.manifest)
            checked[key] = saved

    def test_open_listing_is_the_only_line_change(self):
        local = self.manifest["local"]
        network = self.manifest["profiles"]["checkedNetwork"]
        code = network["registerCodeHash"]
        listing = bytes.fromhex("02" * 20 + code[2:] + "060101" + "00" * 8)
        actual = {(13, 0x120E): (31337).to_bytes(8, "big"), (18, 0x0F46): bytes.fromhex("0002"),
                  (18, 0x1222): listing, (18, 0x1221): bytes(63)}
        base = {key: bytes(len(value)) for key, value in actual.items()}
        check_network_changes(base, actual, code, local)
        for key, value in (((18, 0x1221), listing), ((18, 0x1222), bytes(63)), ((19, 0x1222), listing)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "schedule changes"):
                check_network_changes(base, actual | {key: value}, code, local)

    def test_system_head_scope(self):
        head = self.manifest["profiles"]["checkedNetwork"]["head"]
        wire = bytearray.fromhex("0004")
        wire += head["number"].to_bytes(8, "big") + bytes(96)
        wire += head["timestamp"].to_bytes(8, "big") + bytes(32)
        wire += head["round"].to_bytes(4, "big") + bytes.fromhex("01000000013f") + bytes(96)
        check_head_item(wire.hex(), head)
        for pos in (1, 9, 113, 149, 150, 155):
            changed = wire.copy()
            changed[pos] ^= 1
            with self.subTest(offset=pos), self.assertRaisesRegex(ValueError, "ETH_HEAD"):
                check_head_item(changed.hex(), head)

    def test_only_the_asset_profile_repeats_rule_19(self):
        raw = bytearray.fromhex("41110001 00000014")
        for i in range(1, 21):
            raw.extend(min(i, 19).to_bytes(4, "big"))
            raw.extend(bytes.fromhex("00000001 0f61 00000001") + bytes([i]) + bytes(48))
        with self.assertRaisesRegex(ValueError, "entry count"):
            schedule(raw)
        _, params, changes = schedule(raw, repeat_rule19=True)
        self.assertEqual(params[0x0F61], bytes([20]))
        self.assertEqual(changes[19, 0x0F61], bytes([19]))
        self.assertEqual(changes[20, 0x0F61], bytes([20]))
        raw[-60] = 20
        with self.assertRaisesRegex(ValueError, "rule version"):
            schedule(raw, repeat_rule19=True)

    def test_burn_waits_for_consumption(self):
        blocks = {}
        for slot, (recipient, held, burned) in (
            (466, (0, 0, 0)), (467, (40, 0, 0)), (468, (25, 15, 0)),
            (472, (25, 15, 0)), (482, (25, 0, 15)),
        ):
            blocks[slot] = {"escrow": {"depositor": 100 if slot == 466 else 60, "issued": 100,
                                       "recipient": recipient, "held": held, "burned": burned}}
        check_balances(blocks)
        blocks[472] = blocks[482]
        with self.assertRaisesRegex(ValueError, "escrow balances"):
            check_balances(blocks)

    def test_asset_schedule_needs_two_distinct_pins(self):
        assets = self.manifest["profiles"]["checkedAssets"]
        assets["prefixRoot"] = assets["scheduleRoot"]
        with self.assertRaisesRegex(ValueError, "asset schedule"):
            check_manifest(self.manifest)

    def test_checked_schedule_compares_time_and_bytes(self):
        profile = self.manifest["profiles"]["checkedSchedule"]
        raw = bytearray.fromhex("41110001 00000013")
        for day in range(19):
            raw.extend((day + 1).to_bytes(4, "big") + bytes(4))
            raw.extend((24 * day).to_bytes(8, "big"))
            raw.extend((profile["startMs"] + day * 86400000).to_bytes(8, "big") + bytes(32))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            check_schedule_file(raw, profile)
        raw[-41] ^= 1
        with self.assertRaisesRegex(ValueError, "activation"):
            check_schedule_file(raw, dict(profile, scheduleSha256=hashlib.sha256(raw).hexdigest()))

    def test_signed_history_requires_expected_successful_operation(self):
        local = self.manifest["local"]
        wire = bytearray(182)
        wire[:4] = bytes.fromhex("40010001")
        wire[4:36] = bytes.fromhex(local["networkId"][2:])
        wire[36:40] = local["ruleVersion"].to_bytes(4, "big")
        wire[72] = 1
        wire[177:181] = bytes.fromhex("07010001")
        row = {"txCount": 1, "txs": [{"encoded": wire.hex(), "code": 0}]}
        check_transactions(row, ["0701"], local)
        with self.assertRaisesRegex(ValueError, "operation"):
            check_transactions(row, ["0101"], local)
        row["txs"][0]["code"] = 1
        with self.assertRaisesRegex(ValueError, "operation"):
            check_transactions(row, ["0701"], local)

    def test_witness_cannot_move_between_schedules_at_same_height(self):
        profile = self.manifest["profiles"]["finality"]
        local = self.manifest["local"]
        state = [bytes(32)] * 18
        state[1] = bytes.fromhex(local["networkId"][2:])
        for i, n in enumerate((19, 2, profile["startMs"] + 2 * profile["slotMs"], 1), start=2):
            state[i] = n.to_bytes(32, "big")
        state[15] = bytes.fromhex(profile["assetRoot"][2:])
        state[17] = bytes.fromhex(profile["scheduleRoot"][2:])
        row = {"slot": 2, "height": 2, "state": "0x" + b"".join(state).hex()}
        fields = state_fields(row, profile, local, profile["assetRoot"])
        prefix = "41140001" + "00" * 34
        check_proof_fields(prefix + fields.hex(), fields)
        with self.assertRaisesRegex(ValueError, "StateProof history"):
            check_proof_fields(prefix + fields[:-32].hex() + "00" * 32, fields)
        with self.assertRaisesRegex(ValueError, "state schedule"):
            state_fields(row, dict(profile, scheduleRoot="0x" + "00" * 32), local, profile["assetRoot"])

    def test_schedule_fold_and_framing(self):
        data = bytearray.fromhex("41110001 00000013")
        for version in range(1, 20):
            data.extend(version.to_bytes(4, "big"))
            data.extend(bytes.fromhex("00000001 0f45 00000002"))
            data.extend(version.to_bytes(2, "big"))
            data.extend(bytes(48))
        rows = [{
            "version": v, "slot": 0, "startMs": 0, "programIdsRoot": "0x" + "00" * 32,
            "params": f"0x41100001000000010f4500000002{v:04x}",
        } for v in range(1, 20)]
        self.assertEqual(schedule(data, rows)[1], {0x0F45: bytes.fromhex("0013")})
        rows[10]["params"] = rows[9]["params"]
        with self.assertRaisesRegex(ValueError, "declared schedule bytes"):
            schedule(data, rows)
        for malformed in (data[1:], data[:-1], data + b"x"):
            with self.assertRaises(ValueError):
                schedule(malformed)
