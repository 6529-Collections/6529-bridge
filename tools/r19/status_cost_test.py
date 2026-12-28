"""Offline conformance for the finite synthetic status rehearsal.

No simulated node, signed payment, compiled artifacts or destination finality.
The in-memory tries below exercise proof and receipt codecs only.
"""

from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from eth_abi import decode, encode
from eth_hash.auto import keccak
import rlp
from trie import HexaryTrie
from trie.exceptions import BadTrieProof

from identity.verify import member
from . import compact, native_relay, proof_size, state_fixture, status_cost as cost
from .daily_cost import hx
from .sepolia import raw

ZERO = bytes(32)
APP, FEED = "0x" + "12" * 20, "0x" + "34" * 20
HELPER = bytes.fromhex("4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf")
EVIDENCE = "(bytes[2],bytes,bytes,bytes,(bytes,bytes,(bytes32,uint64,uint64,uint8),uint32,bytes32[]))"
OBSERVATION = "(bytes32,int128,int128,int128,uint32,uint64,uint64)"


def state_words(fields):
    return encode(["bytes32", native_relay.STATE], [keccak(b"6529.State.v2"), fields])


def block_root(point):
    fields_hash, fields = point
    return compact.tag("BlockRoot", compact.word(1), keccak(state_words(fields)), fields_hash)


def suffix_finality(frame, proof):
    """Reconstruct the native header and bind its Finality path to this frame."""
    header, fields = frame[0][4:], frame[1]
    header = header[:418 + 25 * int.from_bytes(header[318:322], "big")]
    root = block_root((proof[6:38], fields))
    prefix = fields[4].to_bytes(8, "big") + fields[3].to_bytes(8, "big") + root
    block = cost.parse_record(prefix + header + state_words(fields), fields[0])
    return block.root, block.value(b"\x0c\x1a", proof)


class StatusInputs(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start, cls.initial, cls.update, cls.proof, cls.state = cost.inputs()
        cls.data = (state_fixture.BASE / "prooflive.abi").read_bytes()

    def test_approved_package_and_native_endpoints(self):
        self.assertEqual(sha256(self.data).hexdigest(),
                         "8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb")
        package = encode(compact.PACKAGE, [self.start, self.initial, self.update])
        self.assertEqual(sha256(package).hexdigest(),
                         "aca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c")
        self.assertEqual(compact.pin(self.start, self.initial, HELPER), cost.PIN)
        self.assertEqual(block_root(self.initial), cost.BEFORE)
        self.assertEqual(self.initial[1][1:5], (7, 1743, 1792977600000, 218))
        ((link,),) = decode([compact.LINK + "[]"], self.update)
        self.assertEqual(encode([compact.LINK + "[]"], [[link]]), self.update)
        selected = link[0]
        self.assertEqual(block_root(selected), cost.END)
        self.assertEqual(selected[1][1:5], (7, 1855, 1793011200000, 232))
        self.assertEqual(keccak(state_words(selected[1])), self.state)
        self.assertEqual(self.state.hex(), "a0556f4e12bd0636695dbcbb815841638d827fe2c3267e1e2100c9b71bb6d0d8")

    def test_consensus_path_indices_and_realized_checkpoints(self):
        ((link,),) = decode([compact.LINK + "[]"], self.update)
        _, parent, ancestry, current, successor, paths, suffix = link
        self.assertEqual((parent[1][2], len(ancestry), len(current), len(successor)), (1870, 519, 6, 0))
        self.assertEqual([f[1][2] for f in suffix], list(range(1871, 1880)))
        self.assertEqual(len(paths), 14)
        # LinkProofs uses slots 7 and 8 for the first and last suffix blocks.
        # All remaining paths open the parent at height 1870.
        data = state_words(parent[1])
        words = tuple(data[i:i + 32] for i in range(0, len(data), 32))
        for key, path in zip(compact.proofkeys(234), paths[:7] + paths[9:], strict=True):
            self.assertTrue(member(hx(path), parent[0], words, raw(key)))
        first, realized = suffix_finality(suffix[0], paths[7])
        _, terminal = suffix_finality(suffix[-1], paths[8])
        self.assertEqual(realized[81:121], (232).to_bytes(8, "big") + cost.END)
        self.assertEqual(terminal[41:81], (234).to_bytes(8, "big") + first)

    def test_status_projection_matches_native_keys_and_solidity_field_order(self):
        _, wallet, principal, _, p, leaf = decode(state_fixture.TYPES, self.data)
        self.assertEqual((len(p), raw(wallet), principal), (12, cost.SUBJECT, cost.PRINCIPAL))
        self.assertEqual(self.proof, ((p[3], p[4]), p[6], p[7], p[8], (p[0], p[1], *leaf)))
        self.assertNotEqual(p[7], p[8])  # Both REP totals equal 17 but have distinct keys.
        facts = state_fixture.verify(self.data, name="prooflive")
        self.assertEqual(cost.VALUES, (principal, facts["nic"], facts["rep"], facts["artRep"], facts["day"],
                                       facts["walletTDH"], facts["identityTDH"]))
        self.assertEqual(cost.OBS, OBSERVATION)

    def test_fingerprint_and_canonical_abi_are_separate_checks(self):
        with self.assertRaisesRegex(ValueError, "different evidence"):
            cost.fixed("prooflive.abi", cost.START, cost.NATIVE_TYPES)
        padded = self.data + ZERO
        with (patch("pathlib.Path.read_bytes", return_value=padded),
              self.assertRaisesRegex(ValueError, "noncanonical evidence")):
            cost.fixed("prooflive.abi", sha256(padded).hexdigest(), cost.NATIVE_TYPES)

    def test_projection_requires_the_exact_anchor_height_and_wallet(self):
        record, wallet, *rest = decode(state_fixture.TYPES, self.data)
        for height, address in ((1744, wallet), (1743, APP)):
            fields = list(self.initial[1])
            fields[2] = height
            package = (self.start, (self.initial[0], fields), self.update)
            with (self.subTest(height=height, wallet=address),
                  patch.object(cost, "fixed", side_effect=[package, (record, address, *rest)]),
                  self.assertRaisesRegex(ValueError, "different network, wallet or checkpoint")):
                cost.inputs()

    def test_digest_includes_chain_application_and_source(self):
        self.assertEqual(cost.CHAIN, 11155111)
        self.assertEqual(cost.digest(APP, FEED).hex(),
                         "ae5e8ebff864745f6df641a8c7ad0e4167cee62f4f681137a92b843109406233")
        self.assertNotEqual(cost.digest(APP, FEED), cost.digest(FEED, APP))

    def test_atomic_and_split_calldata_accounting(self):
        # Synthetic gasUsed is the Prague data floor here, not execution gas.
        cases = [
            ("record", ["bytes", EVIDENCE], [self.update, self.proof], 46628, 30072, 1389440,
             "ba463ba37a8eac8bc957512502eb9e5e89439651674559d597397777f78c7f7b"),
            ("advance", ["bytes"], [self.update], 39268, 25264, 1171600,
             "45dc3b59b8143abfede7163e651d311c5fffb7511ffc6dbafac53442afce81f9"),
            ("record", ["bytes", EVIDENCE], [b"", self.proof], 7428, 4812, 239640,
             "58b96745294f76ebae15d64377aa96aa1d52d363d6e70e924e5aac9fd11b3311"),
        ]
        bills = []
        for name, types, args, size, nonzero, gas, digest in cases:
            abi = [dict(type="function", name=name, inputs=[dict(type=t) for t in types])]
            data = cost.calldata({"abi": abi}, name, *args)
            receipt = {"transactionHash": hx(ZERO), "blockNumber": "0x1", "blockHash": hx(ZERO),
                       "gasUsed": hex(proof_size.floor(raw(data))), "from": APP, "contractAddress": None}
            bill = cost.tx_record(receipt, name, data)
            self.assertEqual((bill["size"], bill["nonzero"], bill["gas"], bill["calldata"]),
                             (size, nonzero, gas, "0x" + digest))
            bills.append(bill)
        atomic, advance, read = bills
        self.assertEqual(advance["size"] + read["size"] - atomic["size"], 68)
        self.assertEqual(advance["gas"] + read["gas"] - atomic["gas"], 21800)


def singleton_root(value):
    # One transaction at index 0. RLP(0) is 0x80 and the leaf path is even.
    return hx(keccak(rlp.encode([b"\x20\x80", value])))


class OfflineReceipts(TestCase):
    def setUp(self):
        observation = cost.digest(APP, FEED)
        topic = keccak(f"Recorded(bytes32,bytes32,address,{OBSERVATION})".encode())
        topics = [topic, cost.END, observation, cost.SUBJECT.rjust(32, b"\0")]
        self.event = [raw(APP), topics, encode([OBSERVATION], [cost.VALUES])]
        self.tx = {"from": FEED, "to": APP, "data": "0x1234"}
        # RLP shape only. The last three fields are placeholders, with no signature.
        fields = [11155111, 0, 1, 2, 90000, raw(APP), 0, b"\x12\x34", [], 0, 0, 0]
        self.wire = b"\x02" + rlp.encode(fields)
        tid, block = hx(keccak(self.wire)), hx(keccak(b"synthetic local block"))
        log = dict(address=APP, topics=list(map(hx, topics)), data=hx(self.event[2]),
                   transactionHash=tid, blockHash=block, logIndex="0x0")
        self.receipt = dict(self.tx, transactionHash=tid, blockHash=block, blockNumber="0x4",
                            transactionIndex="0x0", status="0x1", type="0x2", logs=[log],
                            cumulativeGasUsed=hex(71500), logsBloom=hx(bytes(256)))
        rec = b"\x02" + rlp.encode([1, 71500, bytes(256), [self.event]])
        self.block = dict(hash=block, number="0x4", transactions=[tid], transactionsRoot=singleton_root(self.wire),
                          receiptsRoot=singleton_root(rec))

    def lookup(self, *key):
        return {("eth_getBlockByHash", self.block["hash"], False): self.block,
                ("eth_getRawTransactionByHash", self.receipt["transactionHash"]): hx(self.wire)}[key]

    def test_event_bytes_and_both_singleton_roots(self):
        self.assertEqual(cost.check_receipt(self.lookup, self.receipt, self.tx), [self.event])
        for field in ("transactionsRoot", "receiptsRoot"):
            with (self.subTest(field=field), patch.dict(self.block, {field: hx(ZERO)}),
                  self.assertRaisesRegex(ValueError, "different local " + field)):
                cost.check_receipt(self.lookup, self.receipt, self.tx)

    def test_destination_payload_status_and_event_position(self):
        for override in (dict(status="0x0"), dict(transactionIndex="0x1"), dict(to=FEED)):
            with self.assertRaisesRegex(ValueError, "different local receipt"):
                cost.check_receipt(self.lookup, dict(self.receipt, **override), self.tx)
        with self.assertRaisesRegex(ValueError, "wrong destination or payload"):
            cost.check_receipt(self.lookup, self.receipt, dict(self.tx, data="0x1235"))
        log, = self.receipt["logs"]
        for override in (dict(removed=True), dict(logIndex="0x1"), dict(transactionHash=hx(ZERO))):
            wrong = dict(self.receipt, logs=[dict(log, **override)])
            with self.assertRaisesRegex(ValueError, "wrong event sequence"):
                cost.check_receipt(self.lookup, wrong, self.tx)
        wrong = dict(self.receipt, logs=[dict(log, data="0x")])
        with self.assertRaisesRegex(ValueError, "different local receiptsRoot"):
            cost.check_receipt(self.lookup, wrong, self.tx)


def proof_nodes(trie, key):
    return [hx(rlp.encode(n)) for n in trie.get_proof(keccak(key))]


class OfflineStorage(TestCase):
    def prepare(self, digest):
        code = b"\x00"
        slot, account = HexaryTrie({}), HexaryTrie({})
        slot[keccak(ZERO)] = rlp.encode(digest.lstrip(b"\0"))
        slot[keccak(compact.word(1))] = rlp.encode(2)
        account[keccak(raw(APP))] = rlp.encode([1, 0, slot.root_hash, keccak(code)])
        account[keccak(raw(FEED))] = rlp.encode([2, 0, slot.root_hash, keccak(code)])
        self.block = dict(number="0x4", hash=hx(keccak(b"local storage block")), stateRoot=hx(account.root_hash))
        self.item = dict(key="0x0", value=hex(int.from_bytes(digest, "big")), proof=proof_nodes(slot, ZERO))
        self.path = dict(accountProof=proof_nodes(account, raw(APP)), storageProof=[self.item],
                         storageHash=hx(slot.root_hash), codeHash=hx(keccak(code)))
        self.answers = {"eth_getBlockByNumber": (("latest", False), self.block),
                        "eth_getProof": ((APP, [hx(ZERO)], "0x4"), self.path),
                        "eth_getCode": ((APP, "0x4"), hx(code)),
                        "eth_getStorageAt": ((APP, hx(ZERO), "0x4"), hx(digest))}

    def lookup(self, name, *args):
        expected, answer = self.answers[name]
        self.assertEqual(args, expected)
        return answer

    def test_account_and_slot_zero_paths_including_short_rlp_integer(self):
        for digest in (cost.digest(APP, FEED), compact.word(7)):
            self.prepare(digest)
            result = cost.storage(self.lookup, APP, digest)
            self.assertEqual((result["slot"], result["value"], result["stateRoot"]),
                             (hx(ZERO), hx(digest), self.block["stateRoot"]))
            self.assertGreaterEqual(result["accountNodes"], 2)
            self.assertGreaterEqual(result["storageNodes"], 2)

    def test_runtime_storage_root_and_returned_slot_must_agree(self):
        digest = cost.digest(APP, FEED)
        self.prepare(digest)
        for field in ("storageHash", "codeHash"):
            with (patch.dict(self.path, {field: hx(ZERO)}),
                  self.assertRaisesRegex(ValueError, "wrong local account")):
                cost.storage(self.lookup, APP, digest)
        for field in ("key", "value"):
            with (patch.dict(self.item, {field: "0x1"}),
                  self.assertRaisesRegex(ValueError, "wrong local observation")):
                cost.storage(self.lookup, APP, digest)
        args, _ = self.answers["eth_getStorageAt"]
        self.answers["eth_getStorageAt"] = (args, hx(ZERO))
        with self.assertRaisesRegex(ValueError, "wrong local observation"):
            cost.storage(self.lookup, APP, digest)

    def test_missing_account_or_storage_leaf_cannot_confirm_the_value(self):
        digest = cost.digest(APP, FEED)
        self.prepare(digest)
        for target, field in ((self.path, "accountProof"), (self.item, "proof")):
            with (self.subTest(field=field), patch.dict(target, {field: target[field][:-1]}),
                  self.assertRaises(BadTrieProof)):
                cost.storage(self.lookup, APP, digest)
