"""Independent checks against the unmodified Rust export. Only public dummy witnesses."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from .codec import ZERO, SIGNATURE, blob, parse, word
from .execution import Rehearsal, TOKEN_HASH, _interpret
from .reader import verify

FIXTURE = Path(__file__).resolve().parents[1] / "replay" / "replay.json"


def flip(text, offset=-1):
    raw = bytearray.fromhex(text[2:])
    raw[offset] ^= 1
    return "0x" + raw.hex()


def subset(entry, indices):
    size = 2 + SIGNATURE
    wire = blob(entry['certificate'], None, limit=94494)
    entries = b''.join(wire[198 + size * i:198 + size * (i + 1)] for i in indices)
    event = wire[:196] + len(indices).to_bytes(2, 'big') + entries
    entry['certificate'] = "0x" + event.hex()
    entry['signedWeight'] = sum(entry['roster'][i]['weight'] for i in indices)


def encode(obj):
    return json.dumps(obj).encode()


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = FIXTURE.read_bytes()
        cls.doc = parse(cls.data)
        cls.proven = verify(cls.data)

    def reject(self, *keys, edit=flip, reason=None):
        with self.subTest(at=keys):
            obj = deepcopy(self.doc)
            record = obj
            for key in keys[:-1]:
                record = record[key]
            record[keys[-1]] = edit(record[keys[-1]])
            with self.assertRaisesRegex(ValueError, reason or ".+"):
                verify(encode(obj))

    def test_complete_history(self):
        self.assertEqual(self.proven.tip.hex(),
                         "c79604d522d35cf6f1ffcc12111455613be1530a6417f9d37628d79ba2b5e0ed")
        self.assertEqual(self.proven.state.hex(),
                         "057fdd9c69341a11d9227aa00ee1650b66edca2392aa569ce87ee76e4bd5fb9b")
        self.assertEqual(self.proven.weights, ((749, 749, 12),) * 7 + ((1200, 1200, 12),))
        self.assertEqual(len(self.proven.messages), 2)

    def test_schema_and_pin(self):
        for key in ['domain', 'adapter', 'network', 'tip', 'issuer', 'controlKey', 'registry',
                    'scheduleRoot', 'mix', 'native', 'head', 'policyHash']:
            self.reject('genesis', key)
        self.reject('epochs', edit=lambda arr: arr[:-1])
        self.reject('epochs', edit=lambda arr: arr[1:] + arr[:1])
        self.reject('epochs', 0, 'epoch', edit=lambda _: True)
        for malformed in (b'{"genesis":{},"genesis":{}}', b'[]', b'x' * 5_000_001):
            with self.assertRaises(ValueError):
                verify(malformed)

    def test_binding_and_possession(self):
        for position in [0, 9, 74, 106, 114, 118, 150, 182, 182 + SIGNATURE]:
            self.reject("genesis", "grants", 0, edit=lambda data: flip(data, position))
        self.reject("epochs", 0, "changes", 0)
        self.reject("epochs", 3, "auth", 0, "authorization", reason="SLH")
        self.reject("epochs", 3, "auth", edit=lambda _: [])
        self.reject("epochs", 1, "changes", edit=lambda _: self.doc["epochs"][0]["changes"],
                    reason="late registry change")

    def test_retired_key_and_wrong_day(self):
        self.reject("epochs", 3, "roster", 0, "publicKey",
                    edit=lambda _: self.doc["genesis"]["roster"][0]["publicKey"],
                    reason="roster grant")
        self.reject("epochs", 1, "tomorrowRoster", edit=lambda _: [])
        self.reject("epochs", 5, "tomorrowRoster", 0, "weight", edit=lambda x: x + 1)
        self.reject("epochs", 7, "roster", 0, "weight", edit=lambda x: x + 1)
        self.reject("epochs", 2, "day", edit=lambda x: x + 1)
        self.reject("epochs", 3, "roster", edit=lambda x: list(reversed(x)))
        self.reject("epochs", 3, "roster", 0, "active", edit=lambda x: not x)

    def test_all_transition_words(self):
        for i in range(18):
            self.reject("epochs", 7, "stateWords", i)
        for name in ("registry", "tomorrow", "proposer", "native", "mix", "outbox"):
            self.reject("epochs", 2, "transition", name)
        for at in (4, 40, 55, 56, 88, 120, 216, 248, 312, 318, -1):
            self.reject("epochs", 3, "header", edit=lambda data: flip(data, at))
        for item in ["tip", "opening", "target", "proposerDigest", "proposerSignature"]:
            self.reject("epochs", 4, item)

    def test_all_signatures_and_framing(self):
        # Even the final extra signature, after quorum, must verify.
        self.reject("epochs", 7, "certificate", reason="SLH")
        for i in [0, 4, 196, 198]:
            self.reject("epochs", 7, "certificate", edit=lambda data: flip(data, i))
        self.reject("epochs", 7, "certificate", edit=lambda data: data + "00")
        self.reject("epochs", 7, "certificate", edit=lambda data: data[:-2])
        for indices in [[1, 1] + list(range(2, 12)), list(reversed(range(12)))]:
            doc = deepcopy(self.doc)
            subset(doc["epochs"][-1], indices)
            with self.assertRaisesRegex(ValueError, "signer order"):
                verify(encode(doc))

    def test_quorum_ignores_reported_weight_and_activity(self):
        # Every final seat is inactive. Eight seats of 100/1200 equal
        # exactly two thirds. Adding the 50-weight seat yields a valid quorum.
        doc = deepcopy(self.doc)
        subset(doc['epochs'][-1], list(range(1, 9)))
        with self.assertRaisesRegex(ValueError, "insufficient weight"):
            verify(encode(doc))
        doc = deepcopy(self.doc)
        subset(doc['epochs'][-1], list(range(1, 10)))
        self.assertEqual(verify(encode(doc)).weights[-1], (850, 1200, 9))
        self.reject("epochs", 0, "totalWeight", edit=lambda _: 1, reason="weight report")

    def test_decisions_and_paths(self):
        for key in ['authorization', 'controlHead', 'controlDigest', 'payload', 'leaf', 'id',
                    'domain', 'adapter', 'operation']:
            self.reject("epochs", 0, "decisions", 1, key)
        for key in ['controlNonce', 'nonce', 'controlDay', 'deadline']:
            self.reject("epochs", 0, "decisions", 0, key, edit=lambda n: n + 1)
        self.reject("epochs", 0, "decisions", edit=lambda a: a[:1] * 2)
        self.reject("epochs", 2, "paths", 0, 0)
        self.reject("epochs", 7, "paths", 1, edit=lambda p: p * 2)
        self.reject("epochs", 7, "paths", 1, edit=lambda _: [])
        self.reject("epochs", 7, "count", edit=lambda _: 1)

    def test_atomic_delivery(self):
        sink = Rehearsal(self.data)
        now = self.proven.timestamp
        for kwargs in [dict(chain=1), dict(adapter=b'\x00' * 20)]:
            with self.assertRaisesRegex(ValueError, "wrong destination"):
                sink.deliver(1, now, ZERO, b'', **kwargs)
        with self.assertRaisesRegex(ValueError, "out of order"):
            sink.deliver(2, now, TOKEN_HASH, word(1))
        eth = sink.deliver(1, now, ZERO, b'')
        self.assertEqual(eth.wei, 10**17)
        for code, result in [(ZERO, word(1)), (TOKEN_HASH, ZERO)]:
            with self.assertRaises(ValueError):
                sink.deliver(2, now, code, result)
        self.assertEqual(sink.remaining, (0, 73))
        token = sink.deliver(2, now, TOKEN_HASH, word(1))
        self.assertEqual(token.token_units, 73)
        with self.assertRaisesRegex(ValueError, "already spent"):
            sink.deliver(2, now, TOKEN_HASH, word(1))
        self.assertEqual(sink.remaining, (0, 0))

    def test_expiry_is_terminal(self):
        sink = Rehearsal(self.data)
        end = self.proven.messages[0].deadline
        with self.assertRaisesRegex(ValueError, "still live"):
            sink.expire(1, end)
        self.assertEqual(sink.expire(1, end + 1), self.proven.messages[0].leaf)
        with self.assertRaisesRegex(ValueError, "already spent"):
            sink.deliver(1, end, ZERO, b'')
        with self.assertRaisesRegex(ValueError, "already spent"):
            sink.expire(1, end + 2)
        sink.expire(2, end + 2)
        self.assertEqual(sink.remaining, (10**17, 73))

    def test_deadline_and_payload(self):
        sink = Rehearsal(self.data)
        end = self.proven.messages[0].deadline
        with self.assertRaisesRegex(ValueError, "time"):
            sink.deliver(1, end + 1, ZERO, b'')
        sink.deliver(1, end, ZERO, b'')
        payload = self.proven.messages[1].payload
        for at in [31, 32, 95, 127, 159, 191, 224, 259, -1]:
            with self.subTest(at=at), self.assertRaises(ValueError):
                _interpret(blob(flip("0x" + payload.hex(), at), None), TOKEN_HASH)
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            _interpret(payload + ZERO, TOKEN_HASH)


if __name__ == "__main__":
    unittest.main()
