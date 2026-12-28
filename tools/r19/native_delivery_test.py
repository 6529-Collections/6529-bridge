"""Native record and receipt checks, with a scripted offline relay handover."""

from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from eth_abi import decode, encode
from eth_hash.auto import keccak

from . import native_delivery as delivery
from . import native_fixture as fixture
from . import native_relay as wire
from . import state_fixture as state
from .daily_cost import hx
from .native_relay_test import DAY, ZERO, export_frame, export_profile, export_roster, stock_profile
from .sepolia import ROOT, calldata, raw


class NativePublication(TestCase):
    def test_replaced_marker_can_be_read_after_rename(self):
        for error in (PermissionError, FileNotFoundError):
            with self.subTest(error=error), patch.object(delivery, "sleep") as wait:
                with patch.object(Path, "read_bytes", side_effect=[error(), b'{"height": 33}']):
                    self.assertEqual(delivery.load(Path("stable.json")), {"height": 33})
                wait.assert_called_once_with(0.01)

    def test_persistent_denial_and_malformed_json_remain_errors(self):
        with patch.object(delivery, "sleep") as wait:
            with patch.object(Path, "read_bytes", side_effect=PermissionError) as read:
                with self.assertRaises(PermissionError):
                    delivery.load(Path("stable.json"))
                self.assertEqual((wait.call_count, read.call_count), (5, 6))
            with patch.object(Path, "read_bytes", return_value=b"{") as read:
                with self.assertRaises(json.JSONDecodeError):
                    delivery.load(Path("stable.json"))
                read.assert_called_once_with()


class NativeClaims(TestCase):
    @classmethod
    def setUpClass(cls):
        pin = delivery.load(state.BASE / "prooflive.pin.json")
        data = (state.BASE / "prooflive.abi").read_bytes()
        record, wallet, cls.person, _, paths, leaf = decode(state.TYPES, data)
        cls.network = state.EXAMPLES["prooflive"][0]
        cls.row = dict(epoch=pin["finalizedEpoch"], root=pin["finalizedRoot"], height=pin["finalizedHeight"],
                       seenAtHeight=pin["height"], recordSha256=pin["recordSha256"])
        cls.items = [dict(metric=metric, record=hx(record),
                          opening=hx(encode([delivery.APP_TYPES[metric][0]], [reading])))
                     for metric, reading in (("tdh", (wallet, paths[:3], leaf)),
                                             ("nic", (wallet, (paths[3], paths[4], paths[6]))))]
        cls.art_total = hx(encode([delivery.NIC_READ], [(wallet, (paths[3], paths[4], paths[8]))]))

    def test_both_readings_become_available_at_observation(self):
        self.assertEqual(delivery.openings(None, [self.row], self.network), {})
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "claims.json"
            path.write_text(json.dumps(self.items))
            grouped = delivery.openings(path, [self.row], self.network)
        self.assertEqual(list(grouped), [1871])
        wallet, nic = grouped[1871]
        self.assertEqual((wallet[0], nic[0]), ("walletAtLatest", "nicAtLatest"))
        self.assertEqual(wallet[2], nic[2])
        self.assertEqual(decode(delivery.LATEST, nic[2]), (raw(self.row["root"]), 232, 1856, 1855, 7, 1793011200000))
        self.assertEqual(decode(delivery.APP_TYPES["tdh"][2], wallet[3]), (20752, 24540, 24540, 20752, 24540, 2))
        self.assertEqual(decode(delivery.APP_TYPES["nic"][2], nic[3]), (self.person, 36, 1, True, True))
        self.assertEqual((wallet[4]["weight"], nic[4]["principal"]), (24540, hx(self.person)))

    def test_record_source_root_and_bytes_must_all_match(self):
        with self.assertRaisesRegex(ValueError, "wrong source"):
            delivery.prepare_claims(self.items, [self.row], state.NETWORK)
        for change in (dict(root=hx(ZERO)), dict(recordSha256=ZERO.hex())):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "outside the native branch"):
                delivery.prepare_claims(self.items, [dict(self.row, **change)], self.network)

    def test_claim_must_name_exact_metric_and_use_canonical_encoding(self):
        nic = self.items[1]
        with self.assertRaisesRegex(ValueError, "member key"):
            delivery.prepare_claims([dict(nic, opening=self.art_total)], [self.row], self.network)
        with self.assertRaisesRegex(ValueError, "different opening encoding"):
            delivery.prepare_claims([dict(nic, opening=nic["opening"] + ZERO.hex())], [self.row], self.network)

    def test_terminal_record_count_and_root(self):
        summary = dict(observedRecords=1, finalizedRoot=self.row["root"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.jsonl"
            path.write_text(json.dumps(self.row) + "\n")
            self.assertEqual(delivery.facts(summary, path, "test"), [self.row])
            for change in (dict(observedRecords=2), dict(finalizedRoot=hx(ZERO))):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "different terminal evidence"):
                    delivery.facts(dict(summary, **change), path, "test")

    def test_rule_specific_stale_read_reasons(self):
        for rule in range(1, 19):
            with self.subTest(rule=rule):
                nic_error = "WrongBlock()" if rule in (6, 7) else "UnsupportedRule()"
                self.assertEqual(delivery.stale_error("nicAtLatest", rule), nic_error)
                self.assertEqual(delivery.stale_error("walletAtLatest", rule), "WrongBlock()")
        for method, rule in (("walletAtLatest", 0), ("nicAtLatest", 19), ("unknown", 7)):
            with self.assertRaisesRegex(ValueError, "unsupported native reader"):
                delivery.stale_error(method, rule)

    def test_batches_stop_on_requested_read_and_before_new_roster(self):
        rows = [dict(height=i, day=DAY + int(i >= 4)) for i in range(1, 6)]
        with patch.object(delivery, "load", lambda path: rows[int(path.stem) - 1]):
            self.assertEqual(delivery.batch(ROOT, 1, 16, 5, {2}), rows[:2])
            self.assertEqual(delivery.batch(ROOT, 2, 16, 5, set()), rows[1:3])
            self.assertEqual(delivery.batch(ROOT, 4, 16, 5, set()), rows[3:])
            for start, slots in ((0, 1), (1, 0), (1, 17), (6, 1)):
                with self.assertRaisesRegex(ValueError, "bad replay range"):
                    delivery.batch(ROOT, start, slots, 5, set())
            rows[2]["height"] = 2
            with self.assertRaisesRegex(ValueError, "wrong source position"):
                delivery.batch(ROOT, 2, 2, 5, set())


def selector(signature):
    return hx(keccak(signature.encode())[:4])


class RelayHandover(TestCase):
    """Exercise follow's control flow, not EVM execution or native consensus.

    The three relay frames and their calldata encoding are real. The checkpoint
    sequence, view results and receipts below are a deterministic transcript.
    """

    @classmethod
    def setUpClass(cls):
        initial, entries, _, frames, _ = decode(fixture.TYPES, (ROOT / "fixtures/r19/native-votes.abi").read_bytes())
        cls.roots = [initial[2], *(keccak(bytes([i])) for i in range(1, 4))]
        cls.list_root = frames[0][1][11]
        roster = dict(export_roster(DAY, entries), root=hx(cls.list_root), w=6, x=6, f=0)
        cls.files = {"profile.json": export_profile(initial), "rosters.json": [roster],
                     "NativeRelay.json": {}, "NativeStanding.json": {}}
        for h in range(1, 4):
            root = hx(cls.roots[h])
            cls.files[f"{h}.json"] = dict(
                export_frame(frames[h - 1]), height=h, slot=h, day=DAY, root=root, randaoMix=root, bits=3,
                prevJustifiedEpoch=0, prevJustifiedRoot=hx(ZERO), justifiedEpoch=h, justifiedRoot=root,
                finalizedEpoch=h, finalizedRoot=root, prevTargetWeight=1, currTargetWeight=2)

    def setUp(self):
        self.height = 0
        self.opened = False
        self.origin = hx(self.roots[0])
        self.accounts = [hx(bytes([n]) * 20) for n in (1, 2)]
        self.methods = {}
        self.submitted, self.proposed, self.errors = [], [], []
        self.windows, self.progress = [], []
        records = []
        for h, names in ((1, ("nicAtLatest", "walletAtLatest")), (3, ("walletAtLatest",))):
            root = hx(self.roots[h])
            records.append(dict(epoch=h, root=root, height=h))
            details = dict(rule=6 if h == 1 else 8, root=root)
            calls = [(name, (h,), self.latest(h), b"ok", details) for name in names]
            self.windows.append((dict(height=h, head=root), records.copy(), {h: calls}))

    def latest(self, h):
        return encode(delivery.LATEST, (self.roots[h], h, h, h, 6 if h == 1 else 8, h))

    def calldata(self, _, method, *args):
        if method in ("relay", "openRoster"):
            inputs = [wire.FRAME + "[]"] if method == "relay" else ["uint32", wire.ENTRY + "[]"]
            abi = [dict(type="function", name=method, inputs=[dict(type=t) for t in inputs])]
            return calldata({"abi": abi}, method, *args)
        # Opaque call ids for scripted deployments and getters.
        data = hx(keccak(repr((method, args)).encode()))
        self.methods[data] = method
        return data

    def send(self, rpc, label, payload, destination=None, *, seat):
        events = []
        if label == "feed":
            events.append(([delivery.TRANSFER, hex(DAY), hx(self.list_root)], self.origin))
        if label == "roster":
            self.opened = True
            totals = encode(["uint64"] * 3, [6, 6, 0])
            events.append(([delivery.OPENED, hex(DAY), hx(self.list_root)], hx(totals)))
        if label == "relay":
            self.assertTrue(self.opened)
            self.submitted.append((seat, payload))
            first, self.height = self.height + 1, {0: 1, 1: 3}[self.height]
            for h in range(first, self.height + 1):
                events.append(([delivery.RELAYED, hex(h), hex(h), hx(self.roots[h])], "0x"))
            events.append(([delivery.FINAL, hex(self.height), hx(self.roots[self.height])], hex(self.height)))
        tx = dict(transactionHash=f"{label}-{self.height}", blockHash=f"block-{label}-{self.height}")
        logs = [dict(**tx, address=hx(delivery.FEED), logIndex=hex(i), topics=topics, data=data)
                for i, (topics, data) in enumerate(events)]
        self.receipt = {**tx, "gasUsed": "0x1", "from": self.accounts[seat], "logs": logs,
                        "blockNumber": hex(self.height + 1)}
        return dict(action=label, size=len(raw(payload)), gas=1)

    def rpc(self, method, *args, expected_error=None):
        if method == "eth_accounts":
            return self.accounts
        if method == "eth_getBlockByNumber":
            return dict(transactions=[self.receipt["transactionHash"]], hash=self.receipt["blockHash"])
        if method == "eth_getTransactionReceipt":
            self.assertEqual(args, (self.receipt["transactionHash"],))
            return self.receipt
        self.assertEqual(method, "eth_call")
        call, _ = args
        data = call["data"]
        if expected_error:
            self.errors.append((call["to"], data, expected_error))
            return "0x"
        if "from" in call:
            self.proposed.append((call["from"], data))
            return "0x"
        h = self.height
        root = self.roots[h]
        finality = (3, (0, ZERO), (h, root), (h, root), 1, 2, 0)
        roster = encode(["bytes32", "uint256", "uint64", "uint64", "uint64"], [self.list_root, 6, 6, 6, 0])
        result = dict(bootstrap=fixture.FIRST, head=root, mix=root, slot=h.to_bytes(32, "big"),
                      height=h.to_bytes(32, "big"), roster=roster if self.opened else ZERO, authorized=self.list_root,
                      latest=self.latest(h), finality=encode([wire.FFG], [finality]),
                      skipped=ZERO, backups=ZERO, nicAtLatest=b"ok", walletAtLatest=b"ok")
        return hx(result[self.methods[data]])

    def run_windows(self):
        def progress(summary, receipts, views):
            self.progress.append((summary["height"], len(receipts), len(views)))

        with (patch.object(delivery, "load", lambda path: self.files[path.name]),
              patch.object(delivery, "chain", return_value=nullcontext(self.rpc)),
              patch.object(delivery, "send", self.send), patch.object(delivery, "calldata", self.calldata),
              patch.object(delivery, "time_ns", return_value=0),
              patch.object(delivery, "perf_counter", return_value=0)):
            return delivery.follow(ROOT, fixture.FIRST, self.windows, handover=1, limit=2, progress=progress)

    def test_new_sender_rebuilds_same_bytes_and_checks_replay(self):
        result = self.run_windows()
        self.assertEqual(result["slotMs"], 300000)
        self.assertEqual(self.progress, [(1, 4, 2), (3, 5, 3)])
        self.assertEqual(result["receipts"][2]["events"], [("opened", DAY, hx(self.list_root), 6, 6, 0)])
        self.assertEqual(result["authorizations"], [(DAY, hx(self.list_root), self.origin)])
        self.assertEqual([error for addr, _, error in self.errors if addr == hx(delivery.FEED)],
                         [selector("NoFinality()"), selector("WrongRoster()")] + [selector("WrongBranch()")] * 4)
        self.assertEqual([seat for seat, _ in self.submitted], [0, 1])
        data = self.submitted[-1][1]
        self.assertEqual(self.proposed, [(self.accounts[0], data)])
        frames, = decode([wire.FRAME + "[]"], raw(data)[4:])
        self.assertEqual([hx(f[0]) for f in frames], [self.files[f"{h}.json"]["raw"] for h in [2, 3]])
        self.assertEqual(result["takeover"], dict(first=2, primary=self.accounts[0], alternate=self.accounts[1],
                                                 dataHash=hx(keccak(raw(data))), accepted="relay-3",
                                                 redeliveryRejected=True))
        self.assertIn((hx(delivery.FEED), data, selector("WrongBranch()")), self.errors)
        self.assertEqual([error for addr, _, error in self.errors if addr == hx(delivery.APP)],
                         [selector("UnsupportedRule()"), selector("WrongBlock()")])
        self.assertEqual([r["reason"] for r in result["rejectedReadings"]], ["UnsupportedRule()", "WrongBlock()"])

    def test_stock_relay_selected_only_after_matching_clock_and_bootstrap(self):
        profile = stock_profile()
        pin = wire.pin(wire.start(profile, slot_ms=30000))
        loaded = []

        def load(path):
            loaded.append(path.name)
            return profile if path.name == "profile.json" else {}

        with (patch.object(delivery, "load", load),
              patch.object(delivery, "chain", side_effect=RuntimeError("offline boundary")) as chain):
            with self.assertRaisesRegex(ValueError, "unsupported rule"):
                delivery.follow(ROOT, pin, [], 1)
            with self.assertRaisesRegex(ValueError, "different bootstrap"):
                delivery.follow(ROOT, fixture.FIRST, [], 1, slot_ms=30000)
            chain.assert_not_called()
            self.assertEqual(loaded, ["profile.json", "profile.json"])
            with self.assertRaisesRegex(RuntimeError, "offline boundary"):
                delivery.follow(ROOT, pin, [], 1, slot_ms=30000)
            self.assertEqual(loaded[-2:], ["ClockRelay.json", "NativeStanding.json"])

    def test_secondary_account_must_differ(self):
        self.accounts[1] = self.accounts[0]
        with self.assertRaisesRegex(ValueError, "relay switch failed"):
            self.run_windows()

    def test_initial_roster_authorization_must_name_the_anchor(self):
        self.origin = hx(self.roots[1])
        with self.assertRaisesRegex(ValueError, "unexpected roster commitments"):
            self.run_windows()

    def test_receipt_logs_must_belong_to_the_exact_feed_transaction_in_order(self):
        self.run_windows()
        first, *rest = self.receipt["logs"]
        for change in (dict(address=hx(delivery.APP)), dict(transactionHash="other"), dict(blockHash="other"),
                       dict(logIndex="0x1"), dict(removed=True)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "different local event"):
                delivery.receipt_events(dict(self.receipt, logs=[dict(first, **change), *rest]))
        with self.assertRaisesRegex(ValueError, "unknown relay event"):
            delivery.receipt_events(dict(self.receipt, logs=[dict(first, topics=[hx(ZERO)])]))

    def test_rebuild_must_match_prior_read_only_attempt_before_send(self):
        batch = delivery.batch

        def changed(*args):
            rows = batch(*args)
            if self.proposed:
                rows[0] = dict(rows[0], raw=rows[0]["raw"] + "00")
            return rows

        with patch.object(delivery, "batch", changed), self.assertRaisesRegex(ValueError, "different recovery payload"):
            self.run_windows()
        self.assertEqual([seat for seat, _ in self.submitted], [0])

    def test_windows_cannot_skip_an_expected_finalization(self):
        self.windows[1][1].pop(0)
        with self.assertRaisesRegex(ValueError, "different finalized sequence"):
            self.run_windows()

    def test_non_advancing_window_is_refused(self):
        self.windows[1] = self.windows[0]
        with self.assertRaisesRegex(ValueError, "non-advancing delivery"):
            self.run_windows()
