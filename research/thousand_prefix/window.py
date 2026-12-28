"""Install two authenticated lists, without assigning a privileged relay."""

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.compact import hx
from tools.r19.native_delivery import receipt_events
from tools.r19.sepolia import calldata

from .build import artifact, bytecodes, verify_build
from .pages import pages, tree

NAME = "BlsWindow"
ZERO = bytes(32)


class Window:
    def __init__(self, lab, anchor, start):
        check(not lab.addresses and not lab.artifacts and not lab.receipts and lab.rpc("eth_chainId") == hex(31337)
              and lab.rpc("eth_blockNumber") == "0x0", "expected a fresh local lab")
        verify_build(lab.out)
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

    def _bind(self, name, getter):
        addr = hx(self.read(getter)[-20:])
        check(len(self.lab.rpc("eth_getCode", addr, "latest")) > 2, "missing internal helper")
        self.lab.addresses[name] = addr
        self.lab.artifacts[name] = artifact(self.lab.out, name)

    def read(self, method, *args):
        return self.lab.call(NAME, method, *args)

    def refuse(self, reason, method, *args):
        data = calldata(self.lab.artifacts[NAME], method, *args)
        tx = dict(to=self.lab.addresses[NAME], data=data, gas=hex(16_000_000), **{"from": self.lab.users[2]})
        self.lab.rpc("eth_call", tx, "latest", expected_error=hx(keccak(reason.encode())[:4]))

    def post(self, method, *args, seat):
        self.lab.push(NAME, method, *args, seat=seat)
        bill = self.lab.receipts[-1]
        check(bill["gas"] <= 16_000_000 and bill["size"] <= 125_000, "outside local transaction limits")
        bill["events"] = receipt_events(self.lab.rpc("eth_getTransactionReceipt", bill["tx"]))
        return bill["events"]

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
            next_pos = min(offset + 128, 1000)
            actual = int.from_bytes(self.lab.call("SeatBook", "progress", day), "big")
            check(actual == next_pos, "incomplete append")
            if next_pos < 1000:
                check(not events and current == (ZERO, 0, 0, 0, 0), "premature roster")
            else:
                check(events == [("opened", day, hx(root), *totals)] and current == (root, 1000, *totals),
                      "wrong enrollment totals")

    def snapshot(self, epoch, rows):
        words, = decode(["uint256[4]"], self.read("bitmap", epoch))
        bits = sum(word << (256 * i) for i, word in enumerate(words))
        check(bits >> 1000 == 0 and len(rows) == 1000, "participation outside list")
        for i in (0, 31, 32, 63, 64, 255, 256, 511, 512, 767, 768, 999):
            seen, = decode(["bool"], self.read("seen", epoch, rows[i][3]))
            check(seen == bool(bits >> i & 1), "different native key position")
        return bits

    def confirm(self, day, rows):
        ids, = decode(["bytes32[]"], self.read("ids", day))
        check(ids == tuple(r[3] for r in rows), "different ordered roster")
        for i in range(0, 1000, 100):
            batch, = decode(["bytes32[]"], self.read("idsRange", day, i, 100))
            check(batch == ids[i:i + 100], "different page order")
        buf, = decode(["bytes"], self.read("activeWeights", day))
        weights = [int.from_bytes(buf[i:i + 8], "big") for i in range(0, len(buf), 8)]
        check(weights == [r[-1] if r[1] else 0 for r in rows] and len(buf) == 8000, "different active weights")
        return weights
