"""Mutate decoded evidence as well as the outer fixed-file pin."""
import json
import unittest

from identity.verify import EVIDENCE, TIP, TX, _evidence, recover, verify


def change(value):
    return value[:-1] + ("0" if value[-1] != "0" else "1")


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = EVIDENCE.read_bytes()
        cls.result = verify(cls.raw)

    def test_pinned_transcript(self):
        self.assertEqual(self.result["tip"], TIP.hex())
        self.assertTrue(self.result["evidenceOnly"])
        with self.assertRaisesRegex(ValueError, "unrecognized transcript"):
            verify(self.raw + b"\n")

    def test_holder_signature(self):
        tx = json.loads(self.raw)["steps"][0]["transactions"][0]
        sig = bytes.fromhex(tx["wire"][2:])[-69:-4]
        signer = recover(TX, sig)
        self.assertEqual("0x"+signer.hex(), tx["wallet"])
        self.assertNotEqual(recover(bytes(32), sig), signer)
        with self.assertRaises(ValueError):
            recover(TX, sig[:-1]+b"\0")

    def test_transaction_proofs_and_receipt(self):
        tx = ("steps",0,"transactions",0)
        paths = [tx+("proofs",name) for name in ("wallet","nonce","payer","recipient")]
        paths.extend(tx+(name,) for name in ("wire","approval","account","recipient","resultLeaf"))
        paths += [("steps",0,"decisions",0,name) for name in ("payload","authorization","id")]
        paths.append(("inclusion","message","payload"))
        self.reject(paths)

    def test_handover_and_consensus(self):
        self.reject([("genesis","grants",0), ("steps",0,"changes",0),
                     ("steps",1,"nextRosterProof"), ("steps",3,"roster",0,"publicKey"),
                     ("steps",3,"auth",0,"signature"), ("steps",5,"nextRoster",1,"account"),
                     ("steps",7,"rosterProof"), ("steps",7,"certificate"),
                     ("steps",7,"proposalSignature"), ("steps",7,"stateWords",15)])

    def reject(self, paths):
        for path in paths:
            altered = json.loads(self.raw)
            obj = altered
            for field in path[:-1]:
                obj = obj[field]
            obj[path[-1]] = change(obj[path[-1]])
            with self.subTest(path=path), self.assertRaises(ValueError):
                _evidence(altered)


if __name__ == "__main__":
    unittest.main()
