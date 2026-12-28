"""Install two authenticated lists, without assigning a privileged relay."""

from eth_abi import decode

from reader.codec import check
from tools.r19.compact import hx
from research.thousand_prefix.window import Window as BaseWindow, ZERO

from .build import bytecodes, verify_build
from .pages import pages, tree


class Window(BaseWindow):
    def __init__(self, lab, anchor, start, size):
        check(not lab.addresses and not lab.artifacts and not lab.receipts and lab.rpc("eth_chainId") == hex(31337)
              and lab.rpc("eth_blockNumber") == "0x0", "expected a fresh local lab")
        verify_build(lab.out, size)
        self.size = size
        self.lab = lab
        events = self.post("constructor", anchor, start, ZERO, seat=0)
        check(events == [("authorized", 20746, hx(start[-1][11]), hx(start[2]))]
              and self.read("bootstrap") == anchor and self.read("grantPin") == ZERO,
              "wrong constructor anchor or unregistered mode")
        creation = bytecodes(lab.out, "SeatBook")[0]
        self.refuse("WrongBootstrap()", "startBook", creation[:-1])
        self.post("startBook", creation, seat=1)
        self.refuse("WrongBootstrap()", "startBook", creation)
        self._bind("SeatBook", "book")

    def supply(self, day, rows):
        root = self.read("authorized", day)
        expected, totals, _, _ = tree(rows, day)
        check(root == expected, "list not authorized")
        for j, (offset, page, proof) in enumerate(pages(rows, day, root)):
            if not j:
                self.refuse("BadProof()", "openRoster", day, offset, page, proof[:-1] + bytes([proof[-1] ^ 1]))
            events = self.post("openRoster", day, offset, page, proof, seat=1 + j % 2)
            if not j:
                self.refuse("BadPage()", "openRoster", day, offset, page, proof)
            current = decode(["bytes32", "uint256", "uint64", "uint64", "uint64"], self.read("roster", day))
            next_pos = min(offset + 128, self.size)
            actual = int.from_bytes(self.lab.call("SeatBook", "progress", day), "big")
            check(actual == next_pos, "incomplete append")
            if next_pos < self.size:
                check(not events and current == (ZERO, 0, 0, 0, 0), "premature roster")
            else:
                check(events == [("opened", day, hx(root), *totals)] and current == (root, self.size, *totals),
                      "wrong enrollment totals")

    def snapshot(self, epoch, rows):
        words, = decode([f"uint256[{(self.size + 255) // 256}]"], self.read("bitmap", epoch))
        bits = sum(word << (256 * i) for i, word in enumerate(words))
        check(bits >> self.size == 0 and len(rows) == self.size, "participation outside list")
        for i in (0, 31, 32, 63, 64, 255, 256, 511, 512, 767, 768, self.size - 1):
            seen, = decode(["bool"], self.read("seen", epoch, rows[i][3]))
            check(seen == bool(bits >> i & 1), "different native key position")
        return bits

    def confirm(self, day, rows):
        ids, = decode(["bytes32[]"], self.read("ids", day))
        check(ids == tuple(r[3] for r in rows), "different ordered roster")
        for i in range(0, self.size, 100):
            batch, = decode(["bytes32[]"], self.read("idsRange", day, i, min(self.size - i, 100)))
            check(batch == ids[i:i + 100], "different page order")
        buf, = decode(["bytes"], self.read("activeWeights", day))
        weights = [int.from_bytes(buf[i:i + 8], "big") for i in range(0, len(buf), 8)]
        check(weights == [r[-1] if r[1] else 0 for r in rows] and len(buf) == 8 * self.size, "different active weights")
        return weights
