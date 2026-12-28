"""Exercise the staged role arrays against signed synthetic predecessors."""

import json
from pathlib import Path
import sys

from eth_hash.auto import keccak

from reader.codec import ZERO, check, u
from research.thousand_prefix import install as prefix
from tools.r19.shs_cost import Lab, chain, hx
from tools.r19.sepolia import calldata
from .install import NAME, inputs, install


def flip(buf, pos):
    return buf[:pos] + bytes([buf[pos] ^ 1]) + buf[pos + 1:]


class Audit(Lab):
    def reject(self, label, expected, method, *args):
        data = calldata(self.artifacts[NAME], method, *args)
        tx = {"from": self.users[2], "to": self.addresses[NAME], "data": data, "gas": hex(16_000_000)}
        self.rpc("eth_call", tx, "latest", expected_error=hx(keccak(expected.encode())[:4]))
        self.cases[label] = expected

    def push(self, name, method, *args, **kwargs):
        if name == NAME and method == "register":
            ids, proof = args
            self.reject("no fragments", "WrongChunk()", method, [], proof)
            self.reject("missing fragment", "WrongChunk()", method, [ZERO, *ids[1:]], proof)
            self.reject("misplaced tail", "WrongChunk()", method, ids[::-1], proof)
            self.reject("swapped", "WrongRecord()", method, [ids[1], ids[0], *ids[2:]], proof)
            self.reject("duplicate", "WrongRecord()", method, [ids[1], *ids[1:]], proof)
            self.reject("no proof", "InvalidProof()", method, ids, b"")
            self.reject("wrong block", "WrongBlock()", method, ids, flip(proof, 6))
            self.reject("wrong day", "WrongKey()", method, ids, flip(proof, 508))
            self.reject("bad sibling", "InvalidProof()", method, ids, flip(proof, len(proof) - 1))
            self.reject("unregistered", "WrongPage()", "openPage", 0, self.table.pages[0])
        if name == NAME and method == "openPage" and args[0] == 0:
            data = args[1]
            tail = self.table.pages[-1]
            self.reject("duplicate page", "WrongPage()", method, len(self.table.pages) - 1, tail)
            self.reject("partial manifest", "InvalidDuty()", "revealed", 288, len(self.table.hashes) - 1,
                        u(1, 32), ZERO, bytes(2264))
            for label, err, changed in (
                ("wrong id", "WrongPage()", flip(data, 0)),
                ("cross-page key", "WrongRoleKey()", data[:32] + tail[32:72] + data[72:]),
                ("same role key", "WrongRoleKey()", data[:72] + data[32:72] + data[112:]),
                ("empty key", "WrongRoleKey()", data[:32] + bytes(40) + data[72:]),
                ("wrong role", "WrongPage()", data[:32] + data[72:112] + data[32:72] + data[112:]),
                ("missing seat", "WrongPage()", data[:-184]),
                ("last opening", "WrongPage()", flip(data, len(data) - 1)),
            ):
                self.reject(label, err, method, 0, changed)
        answer = super().push(name, method, *args, **kwargs)
        if name == NAME and method == "publish":
            self.reject("duplicate upload", "WrongChunk()", method, *args)
            self.reject("truncated", "WrongChunk()", method, args[0][:-1])
        if name == NAME and method == "register":
            self.reject("second registration", "BadSetup()", method, *args)
            self.reject("late upload", "BadSetup()", "publish", bytes(64))
        return answer


def run(archive, old, new, output, size=1000):
    table, _, root = inputs(archive, size)
    with chain() as rpc:
        lab = Audit(rpc, old)
        lab.cases = {}
        lab.table = table
        if size == 1000:
            prior = prefix(lab, archive)
        else:
            from research.many_prefix import install as many
            prior = many(lab, archive, size)
        first = len(lab.receipts)
        lab.out = new
        manifest = install(lab, archive, size)
        rows = lab.receipts[first:]
        check(len(rows) == 2 + (size + 299) // 300 + (size + 99) // 100, "registration length")
        report = dict(manifest=hx(manifest), refused=lab.cases, receipts=rows, count=size, authority=hx(root),
                      head=hx(prior["head"]), prefixTransactions=first, weight=sum(prior["weights"]))
        with output.open("x", encoding="utf8") as f:
            json.dump(report, f, indent=2)
        print(report["manifest"], len(rows), len(lab.cases), sum(r["gas"] for r in rows))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:5]), size=int(sys.argv[5]) if len(sys.argv) > 5 else 1000)
