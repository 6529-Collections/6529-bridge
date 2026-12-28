"""Rebuild direct rotation links from the public ABI, checking every ordered opening."""

from copy import deepcopy
from unittest import TestCase

from eth_abi import decode, encode

from finality.codec import hx
from reader.codec import blob, num
from . import rotation_links as links
from . import rotation_prefix as prefix
from . import shs_links, shs_paths
from .rotation_frames import SUFFIX
from .rotation_frames_test import enrollment, frozen, project
from .shs_cost import fixed
from .shs_frames_test import row
from .shs_frontier import PREFIX


def consensus(epoch, proofs):
    """Supply the state openings omitted from the full-frame projection."""
    votes, mixes = {}, {}

    def item(key, data):
        return dict(key=key, member=True, state_proof=hx(data))

    for e, data in zip((epoch, epoch + 1), proofs[1:3], strict=True):
        votes[str(e)] = item(f"0x0c19{e:016x}", data)
    for e, data in zip((epoch - 1, epoch, epoch + 1), proofs[3:6], strict=True):
        mixes[str(e)] = item(f"0x0c11{e:016x}", data)
    if epoch == 74:
        for e, data in zip((70, 71, 72, 73), proofs[6:], strict=True):
            votes[str(e)] = item(f"0x0c19{e:016x}", data)
    return dict(participation=votes, randao_mix_by_producer_epoch=mixes)


class RotationLinksTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = fixed(PREFIX.with_name("links-03.abi"),
                        "f2cba2f4dd75f01dc772b6f16a9094820f539a8f01c43b5e1d8aa785ca4146fc")
        cls.starts, cls.epochs, cls.proofs = decode(links.RUNS, cls.raw)
        start, _, _, frames = decode(prefix.LAYOUT, frozen("prefix"))
        cls.batch, old, new = decode(SUFFIX, frozen("suffix"))
        first, = decode([prefix.SETUP], frozen("day1"))
        cls.second, = decode([prefix.SETUP], frozen("day2"))
        parent = blob(row(cls.batch[575 - 288])["root"])
        manifests = enrollment(start, first, prefix.HEAD), enrollment(start, cls.second, parent)
        rows, ffg = project(frames, cls.batch, manifests, {552: old, 584: new})
        cls.rows, cls.history = rows, shs_paths.build(frames, rows)
        cls.links = []
        for epoch, proof in zip((69, 73, 74), cls.proofs, strict=True):
            if epoch == 73:
                cls.cross, = decode([links.CROSS], proof[1:])
                link = cls.cross[-1]
            else:
                link, = decode([shs_links.LINK], proof[1:])
            cls.links.append(link)
            p = epoch * 8 + 15
            view = ffg[p]
            rows[p - 288]["after"]["justified"] = dict(epoch=num(view[41:49]), root=hx(view[49:81]))
            rows[p - 288]["consensus"] = consensus(epoch, link[4])

    def test_rebuild_exact_runs(self):
        self.assertEqual(self.starts, (264, 552, 584))
        self.assertEqual(self.epochs, (69, 73, 74))
        self.assertEqual([p[0] for p in self.proofs], [1, 2, 3])
        packed = [links.pack(self.rows, self.history, self.batch, self.second, a, e)
                  for a, e in zip(self.starts, self.epochs, strict=True)]
        self.assertEqual(encode(links.RUNS, [self.starts, self.epochs, packed]), self.raw)

    def test_ordered_successor_paths_and_seeds(self):
        intervals = (
            [(264, 552), (287, 552), (552, 567), (560, 567)],
            [(552, 584), (576, 584), (584, 599), (592, 599)],
            [(584, 592), (576, 592), (592, 607), (600, 607)],
        )
        for link, pairs, count in zip(self.links, intervals, (6, 6, 10), strict=True):
            self.assertEqual(link[3], tuple(self.history.path(a, e) for a, e in pairs))
            self.assertEqual(len(link[4]), count)
            p = pairs[-1][1]
            self.assertEqual(list(link[5]), self.history.frontier(p))
            self.assertEqual(link[4][0], self.batch[p - 288][-1])

    def test_cutover_and_signed_windows(self):
        self.assertEqual(self.cross[0], blob(self.rows[575 - 288]["root"]))
        self.assertEqual(self.cross[1], self.second)
        self.assertEqual(self.cross[2], self.batch[576 - 288])
        for link, (first, last) in zip(self.links, ((568, 575), (600, 608), (608, 616)), strict=True):
            self.assertEqual(link[6], self.batch[first - 288:last + 1 - 288])

    def test_rejects_swapped_participation_proofs(self):
        rows = list(self.rows)
        i = 607 - 288
        rows[i] = deepcopy(rows[i])
        votes = rows[i]["consensus"]["participation"]
        votes["70"]["state_proof"] = votes["71"]["state_proof"]
        with self.assertRaisesRegex(ValueError, "member key"):
            links.pack(rows, self.history, self.batch, self.second, 584, 74)

    def test_rejects_wrong_anchor_and_truncated_window(self):
        with self.assertRaisesRegex(ValueError, "interval"):
            links.pack(self.rows, self.history, self.batch, self.second, 264, 73)
        with self.assertRaisesRegex(ValueError, "window"):
            links.pack(self.rows, self.history, self.batch[:-1], self.second, 584, 74)
