"""Run against retained native CLI and day files. No compiler, RPC or key required."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import blob, parse

from . import daily_wallet
from . import wallet_observer as observer
from .daily_cost import APP, hx
from .sepolia import ROOT
from .validator_window import parse_record

FIX = ROOT / "fixtures/r19/local-record"
PROOFS = "(bytes,bytes,(bytes32,uint64,uint64,uint8),uint32,bytes32[])"
TYPES = ["bytes32", "address", PROOFS]
ABI = {"abi": [{"name": "walletTdh", "type": "function", "inputs": [{"type": t} for t in TYPES]}]}
PIN = keccak(b"local test only")


def selector(name):
    return hx(keccak(name.encode())[:4])


class WalletObserverTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.day = parse((FIX / "opening.json").read_bytes())
        self.wallet = blob(self.day["wallet"], 20)
        leaf = {k: self.day.pop(k) for k in ("wallet", "index", "siblings", "standing", "rank")}
        self.day["openings"] = [leaf]
        self.source = self.folder / "20746.json"
        self.source.write_bytes(json.dumps(self.day).encode())
        self.snapshot = parse((FIX / "h24.json").read_bytes())
        rows = self.snapshot["proofs"]
        self.snapshot["proofs"] = rows[3:] + rows[:3]  # Finality, metadata, day, wallet auth.
        self.record = (FIX / "h24.bin").read_bytes()
        b = parse_record(self.record, blob(parse((FIX / "public.json").read_bytes())["network_id"]))
        self.root = b.root
        self.accepted = (b.network, b.root, keccak(self.record[-576:]), b.epoch, b.slot, b.height, b.native_ms,
                         b.rule, b.words[17], b.words[12], keccak(b"continuation"), 1)
        standing, index, path = daily_wallet.opening(leaf)
        args = (b.root, self.wallet, (blob(rows[0]["stateProof"], None), blob(rows[1]["stateProof"], None),
                                     standing, index, path))
        self.data = selector("walletTdh(" + ",".join(TYPES) + ")") + encode(TYPES, args).hex()
        self.answer = hx(encode(observer.RESULT, (20746, blob(self.day["tdhRuleId"]), standing)))
        self.changed = False
        self.reader = observer.WalletObserver(self.rpc, ABI, PIN, {"gas": 123, "codeSha256": sha256(b"code").hexdigest()})

    def rpc(self, method, *args):
        if method == "eth_chainId":
            return hex(31337)
        if method == "web3_clientVersion":
            return "anvil"
        if method == "eth_getBlockByNumber":
            self.assertIn(args, [("latest", False), ("0x7", False)])
            changed = self.changed and args[0] == "0x7"
            return {"number": "0x7", "hash": hx(bytes([1 + changed]) * 32)}
        item, height = args
        self.assertEqual(height, "0x7")
        if method == "eth_getCode":
            self.assertEqual(item, hx(observer.THIRD))
            return hx(b"code")
        if method == "eth_call" and item["to"] == hx(APP):
            if item["data"] == selector("bootstrap()"):
                return hx(PIN)
            self.assertEqual(item["data"], selector("latest()"))
            return hx(encode([observer.LATEST], [self.accepted]))
        self.assertEqual(item, {"to": hx(observer.THIRD), "from": hx(self.wallet), "data": self.data})
        self.assertIn(method, ("eth_call", "eth_estimateGas"))
        return self.answer if method == "eth_call" else hex(100_000)

    def read(self):
        return self.reader.view(self.snapshot, self.folder, self.wallet, self.root)

    def test_read_matches_native_wallet_even_when_voting_weight_lags(self):
        value = self.read()
        self.assertEqual((value["height"], value["day"], value["walletTDH"], value["identityTDH"]),
                         (24, 20746, 25663, 25663))
        self.assertEqual((value["destinationBlock"], value["gasEstimate"]), (7, 100_000))
        self.assertEqual(value["recordSha256"], sha256(self.record).hexdigest())
        self.assertEqual(value["daySha256"], sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(value["calldataSha256"], sha256(blob(self.data, None)).hexdigest())
        self.snapshot = dict(reversed(list(self.snapshot.items())))
        self.assertEqual(self.read(), json.loads(json.dumps(value)))

    def test_reject_wrong_source_record_root_or_subject(self):
        for i in range(10):
            fields = list(self.accepted)
            fields[i] = bytes(32) if isinstance(fields[i], bytes) else fields[i] + 1
            with self.subTest(index=i), self.assertRaises(ValueError):
                observer._inputs(self.snapshot, self.folder, self.wallet, tuple(fields))
        for wallet, root in ((bytes([1]) * 20, self.root), (self.wallet, bytes([2]) * 32)):
            with self.assertRaises(ValueError):
                self.reader.view(self.snapshot, self.folder, wallet, root)

    def test_reject_missing_or_changed_native_proofs(self):
        for i in range(4):
            for edit in ("omit", "absent", "truncate"):
                data = deepcopy(self.snapshot)
                row = data["proofs"][i]
                if edit == "omit":
                    data["proofs"].pop(i)
                elif edit == "absent":
                    row["member"] = False
                else:
                    row["stateProof"] = row["stateProof"][:-2]
                with self.subTest(row=i, edit=edit), self.assertRaises(ValueError):
                    observer._inputs(data, self.folder, self.wallet, self.accepted)

    def test_reject_missing_ambiguous_or_unrelated_openings(self):
        leaf, = self.day["openings"]
        for wrong in ({"openings": []}, {"openings": [leaf, leaf]}, {"network": hx(self.accepted[0])},
                      {"dayValue": self.day["dayValue"][:-2]}, {"root": hx(bytes(32))},
                      {"openings": [dict(leaf, siblings=[])]}, {"day": 20747}):
            self.source.write_bytes(json.dumps({**self.day, **wrong}).encode())
            with self.assertRaises(ValueError):
                self.read()

    def test_reject_changed_destination_or_contract_result(self):
        self.changed = True
        with self.assertRaises(ValueError):
            self.read()
        self.changed = False
        self.answer = hx(bytes(192))
        with self.assertRaises(ValueError):
            self.read()

    def test_local_deployment_only(self):
        for chain in (1, 11155111):
            with self.assertRaises(ValueError):
                observer.deploy(lambda method, chain_id=chain: hex(chain_id), APP, PIN, self.folder)
        for address, bootstrap in ((bytes(20), PIN), (APP, bytes(32))):
            with self.assertRaises(ValueError):
                observer.deploy(self.rpc, address, bootstrap, self.folder)
