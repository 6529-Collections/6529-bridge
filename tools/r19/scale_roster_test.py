"""Small deterministic metadata, odd-tail and duty tests. No EVM or archive."""

from unittest import TestCase

from eth_hash.auto import keccak

from finality.codec import h, hx, raw, word
from .scale_roster import PAGE, Profile, duty, indices, tree


def sample(n):
    entries = [
        dict(keyId=hx(word(i+1)), account=hx(word(i+20000)), active=True, first=False, weight=1)
        for i in range(n)
    ]
    root, packed, levels = tree(entries)
    return Profile(word(9), root, {"entries": entries}, packed, levels)


class UnitRosterTest(TestCase):
    def test_independent_vectors(self):
        p = sample(1601)
        self.assertEqual(hx(p.root), "0xf7149711ba02cc01bd172ce2b0d9cf78947ce63ad2cf9b9c0921538d20772608")
        self.assertEqual(hx(keccak(indices(p,71,word(86)))),
                         "0x59715867d0cf5dd26256e397a88615e80c0cc180c875159af8495e1797ebef0c")
        positions = duty(p,71,word(86))
        self.assertEqual(len(positions),201)
        self.assertEqual(positions, duty(p,71,word(86),covered=1)+duty(p,71,word(86),covered=2))
        with self.assertRaises(ValueError):
            duty(p,71,word(86),covered=4)
        ids = b"".join(raw(p.entries[i]["keyId"]) for i in positions)
        self.assertEqual(hx(keccak(ids[:6400])),
                         "0x88b4348c4869730d6cbee8429997d7df66dbefd237833bacfcf31039f1cc2a35")
        self.assertEqual(hx(keccak(ids[6400:])),
                         "0x31e396976d1d09fba39348dc2bacc5eeba6be66a8c29121638d83d4727d6b51b")

    def test_sibling_sums_and_short_tail(self):
        for n in (1,511,512,513,1025,1601):
            profile = sample(n)
            for offset, packed, proof in profile.pages():
                count = min(PAGE,n-offset)
                self.assertEqual(len(packed),73*count)
                _, expected, nodes = tree(profile.entries[offset:offset+count])
                self.assertEqual(packed,expected)
                node = nodes[-1][0][0]
                cursor, span = 0, PAGE
                while span < n:
                    sibling = ((offset//span)^1)*span
                    if sibling < n:
                        size = min(span,n-sibling)
                        peer = (proof[cursor:cursor+32],size)
                        parts = [peer,(node,count)] if sibling < offset else [(node,count),peer]
                        node = h("MerkleSumNode.v1",*parts[0],*parts[1])
                        cursor += 32
                        count += size
                    span *= 2
                self.assertEqual(cursor,len(proof))
                self.assertEqual((node,count),profile.levels[-1][0])

    def test_unit_and_order_constraints(self):
        p = sample(3)
        for field, value in (("first",True),("active",False),("weight",2),("keyId",hx(word(1)))):
            with self.assertRaises(ValueError):
                tree([p.entries[0],{**p.entries[1],field:value}])
        with self.assertRaises(ValueError):
            tree([])
        with self.assertRaises(ValueError):
            tree([p.entries[0]]*13797)

    def test_native_flattened_duties(self):
        p = sample(13796)
        concatenated = []
        for slot in range(64,72):
            members = duty(p,slot,word(86))
            self.assertIn(len(members), (1724,1725))
            self.assertEqual(len(indices(p,slot,word(86))), 2*len(members))
            concatenated.extend(members)
        self.assertEqual(sorted(concatenated), list(range(p.size)))
        self.assertEqual(duty(p,0,word(86)),[])
        self.assertNotEqual(indices(p,64,word(86)),indices(p,64,word(87)))
        self.assertNotEqual(indices(p,64,word(86)),indices(p,72,word(86)))
        with self.assertRaises(ValueError):
            duty(p,2880,word(86))
