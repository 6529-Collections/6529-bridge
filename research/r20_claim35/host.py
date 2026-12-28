"""Exact local receipts and point-in-time reads against the V35 deployment."""

from hashlib import sha256
from time import perf_counter

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.local import advance_time
from research.r20.model import commitment
from research.r20_large_meter.evidence import read
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import code, mine
from research.r20_wallet31.__main__ import TWO_HOURS, ZERO, error, replace
from research.r20_wallet31.lab import send
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import STATE, hx, raw

from .native import BOOTSTRAP, CONTROLLER_CODE, TARGET, N, observed

STANDING = "(bytes32,uint64,uint64,uint8)"
RUNTIME = {
    "ExportView": "0x7b473db97c85037c5c2b7e09d74565268b312fbd826a64915fbd1203f168d88b",
    "StateFacts": "0x066a03b2a1acbc0e88151cb2e5c46c120d6a62c4b3c5dde8724f2aa7d99a6bd7",
}


def stamp(start):
    return round((perf_counter() - start) * 1000, 3)


class Exercise:
    def __init__(self, rpc, artifacts, states, exports):
        table = exports[6064]
        self.rpc, self.artifacts, self.table = rpc, artifacts, table
        self.exports, self.states = exports, states
        self.o, self.s = observed(states, 6064)
        self.prior = observed(states, 6024)
        self.query = (table.wallets[0], *table.header[:2], TWO_HOURS)
        self.accounts = rpc("eth_accounts")
        self.deployments, self.receipts, self.refusals = {}, [], {}
        check(rpc("eth_chainId") == hex(31337), "loopback only")

    def storage(self):
        return self.rpc("eth_getProof", CONTROLLER, [], "latest")["storageHash"]

    def get(self, signature, suffix=b""):
        data = hx(keccak(signature.encode())[:4] + suffix)
        return self.rpc("eth_call", {"to": CONTROLLER, "data": data}, "latest")

    def remembered(self, o):
        return self.get("observation(bytes32)", o[0][1])

    def assert_selected(self):
        check(
            self.get("latest()") == hx(encode([STATE], [self.o[0]]))
            and self.remembered(self.o) == TARGET,
            "actual V35 publication",
        )

    def replay(self, folder, run, *, separate):
        start = perf_counter()
        rows = run["receipts"]
        check(
            rows[-2]["accepted"] and not rows[-1]["accepted"], "publication and repeat"
        )
        for i, row in enumerate(rows):
            if i == len(rows) - 2:
                check(self.remembered(self.o) == hx(ZERO), "premature publication")
                if separate:
                    self.pristine = self.storage()
                    self.start = self.rpc("evm_snapshot")
                    packet = payload(folder, row)
                    check(
                        packet[:4] == keccak(b"catchUp(bytes,bytes)")[:4],
                        "publication ABI",
                    )
                    self.jump = read(["bytes", "bytes"], packet[4:])
            receipt = mine(self.rpc, row, payload(folder, row))
            check(
                receipt["transactionHash"] == row["tx"], f"transaction {row['number']}"
            )
            if i < 14:
                name = row["action"].split(".")[0]
                check(
                    code(self.rpc, row["contract"], "latest") == run["runtime"][name],
                    f"{name} runtime",
                )
            if i == len(rows) - 2:
                self.assert_selected()
                self.accepted = self.storage()
                block = self.rpc("eth_getBlockByHash", receipt["blockHash"], False)
                published = {
                    "number": row["number"],
                    "block": receipt["blockHash"],
                    "tx": receipt["transactionHash"],
                    "storage": self.accepted,
                    "gas": row["gas"],
                    "bytes": row["size"],
                    "sourceReceiptSeconds": row["timestamp"],
                    "replaySeconds": int(block["timestamp"], 16),
                    "receiptAgeMs": row["timestamp"] * 1000 - self.s[3],
                }
        check(
            self.get("bootstrap()") == BOOTSTRAP and self.storage() == self.accepted,
            "controller bootstrap or duplicate mutation",
        )
        self.assert_selected()
        return {"receipts": len(rows), "publish": published, "wallMs": stamp(start)}

    def deploy(self, *, generic=False):
        origin = (
            CONTROLLER,
            raw(CONTROLLER_CODE),
            raw(BOOTSTRAP),
            self.s[0],
            self.s[16],
            35,
        )
        constructors = {"ExportView": (origin,)}
        if generic:
            constructors["StateFacts"] = (CONTROLLER, raw(BOOTSTRAP))
        for name, args in constructors.items():
            data = calldata(self.artifacts[name], "constructor", *args)
            rc = send(self.rpc, None, data)
            dst = rc["contractAddress"]
            details = {
                "address": dst,
                "runtime": code(self.rpc, dst, "latest"),
                "gas": int(rc["gasUsed"], 16),
                "initBytes": len(raw(data)),
                "initSha256": sha256(raw(data)).hexdigest(),
            }
            check(details["runtime"] == RUNTIME[name], "reader runtime")
            check(
                self.deployments.setdefault(name, details) == details,
                "disposable branch reader mismatch",
            )

    def call(
        self, label, name, args, expected=None, *, refusal=None, measure=False, seat=4
    ):
        reader = (
            "StateFacts" if name in ("values", "value", "identity") else "ExportView"
        )
        dst = self.deployments[reader]["address"]
        data = calldata(self.artifacts[reader], name, *args)
        tx = {
            "from": self.accounts[seat],
            "to": dst,
            "data": data,
            "gas": hex(16_000_000),
        }
        err = error(refusal) if refusal else None
        before = self.storage() if measure else None
        result = self.rpc("eth_call", tx, "latest", expected_error=err)
        check(result == (True if refusal else expected), f"read {label}")
        if refusal:
            self.refusals[label] = refusal
        if not measure:
            return raw(data)
        rc = send(self.rpc, dst, data, seat=seat, ok=not refusal)
        after = self.storage()
        if refusal or name != "catchUpAndRead":
            check(not rc["logs"] and before == after, "refused or read-only mutation")
        row = {
            "case": label,
            "bytes": len(raw(data)),
            "gas": int(rc["gasUsed"], 16),
            "calldataSha256": sha256(raw(data)).hexdigest(),
            "sender": rc["from"],
            "block": rc["blockHash"],
            "number": int(rc["blockNumber"], 16),
            "tx": rc["transactionHash"],
            "storage": after,
            "error": refusal,
            "errorData": err,
            "returnKeccak": None if refusal else hx(keccak(raw(result))),
        }
        self.receipts.append(row)
        return rc

    def wallet(self, index):
        t = self.table
        return self.o, self.s, t.wallets[index], t.header, t.opening(index)

    def latest(self, q=None):
        return q or self.query, self.o, self.s, self.table.header, self.table.opening(0)

    def expected(self, index=0):
        return hx(encode([STANDING], [self.table.standings[index]]))

    def sweep(self):
        start = perf_counter()
        digest = sha256()
        for i in range(N):
            expected = self.expected(i)
            packet = self.call(
                f"wallet-{i}", "walletAtExport", self.wallet(i), expected
            )
            check(len(packet) == 1956 and packet[:4].hex() == "47f2d8d8", "wallet ABI")
            digest.update(packet + raw(expected))
            if i == 0:
                self.example = {
                    "to": self.deployments["ExportView"]["address"],
                    "data": hx(packet),
                    "result": expected,
                    "at": self.rpc("eth_getBlockByNumber", "latest", False)["hash"],
                }
        duration = stamp(start)
        check(self.storage() == self.accepted, "sweep storage")
        check(
            digest.hexdigest()
            == "2b436caebcc56c69ea88d063fb85cc930d50e0b9527a111cdb66caf6b34ed618",
            "all 1,024 wallet calldata and result pairs",
        )
        for i in (0, N - 1):
            self.call(
                f"wallet-{i}",
                "walletAtExport",
                self.wallet(i),
                self.expected(i),
                measure=True,
            )
        self.call("latest", "readLatest", self.latest(), self.expected(), measure=True)
        return {
            "count": N,
            "packetResultSha256": digest.hexdigest(),
            "wallMs": duration,
            "samples": [
                {
                    "index": i,
                    "wallet": hx(self.table.wallets[i]),
                    "tdh": self.table.standings[i][2],
                }
                for i in (0, 511, 512, N - 1)
            ],
        }

    def records(self, facts):
        root = self.o[0][1]
        keys = [raw(k) for k in facts]
        proofs = [raw(x["proof"]) for x in facts.values()]
        values = [raw(x["value"]) if x["value"] else b"" for x in facts.values()]
        result = encode(["bytes[]"], [values])
        check(values.count(b"") == 11, "absence count")
        check(
            hx(keccak(result))
            == "0x4f65652c104a7674625aa392c5ae815715c9fc9d77dce01b19b4ed5e68ce525d",
            "raw ABI result pin",
        )
        self.call("raw-38", "values", (root, keys, proofs), hx(result), measure=True)
        for day in (20767, 20768):
            key = bytes.fromhex("0c29") + day.to_bytes(4, "big")
            i = keys.index(key)
            check(bool(values[i]) == (day == 20767), "plan presence")
            self.call(
                f"plan-{day}",
                "value",
                (root, key, proofs[i]),
                hx(encode(["bool", "bytes"], [bool(values[i]), values[i]])),
                measure=True,
            )
        self.call("key", "value", (root, keys[1], proofs[0]), refusal="WrongKey")
        self.call(
            "root",
            "value",
            (self.prior[0][0][1], keys[0], proofs[0]),
            refusal="WrongSnapshot",
        )
        self.call(
            "rule",
            "identity",
            (root, self.query[0], (b"", b"")),
            refusal="UnsupportedRule",
        )
        self.call("missing", "value", (root, keys[0], b""), refusal="InvalidProof")
        return {"present": 27, "absent": 11, "valuesKeccak": hx(keccak(result))}

    def earlier(self, slot):
        """Read a different day's export, or show why an authenticated Rule 1 root is out of scope."""
        old = self.exports[slot]
        o, s = observed(self.states, slot)
        check(
            self.remembered(o) == hx(commitment(o))
            and old.cycle_root == s[8]
            and s[8] != self.s[8]
            and old.wallets == self.table.wallets,
            "earlier day or publication",
        )
        args = o, s, old.wallets[0], old.header, old.opening(0)
        summary = {
            "root": hx(o[0][1]),
            "slot": slot,
            "rule": s[1],
            "cycle": old.header[0],
        }
        if slot == 264:
            check(s[1] == 1, "expected early rule")
            self.call(
                "before-rule20",
                "walletAtExport",
                args,
                refusal="WrongCheckpoint",
                measure=True,
            )
            return {**summary, "accepted": False}
        digest = sha256()
        check(slot == 5736 and s[1] == 20, "release checkpoint")
        for i in range(N):
            before, after = old.standings[i], self.table.standings[i]
            check(
                before[0] == after[0] and before[2] + 32 == after[2], "daily TDH change"
            )
            expected = encode([STANDING], [before])
            request = o, s, old.wallets[i], old.header, old.opening(i)
            packet = self.call("previous-day", "walletAtExport", request, hx(expected))
            digest.update(packet + expected)
        self.call(
            "previous-day",
            "walletAtExport",
            args,
            hx(encode([STANDING], [old.standings[0]])),
            measure=True,
        )
        self.call(
            "cross-day",
            "walletAtExport",
            (self.o, self.s, *args[2:]),
            refusal="WrongExport",
            measure=True,
        )
        self.call(
            "cross-day-inverse",
            "walletAtExport",
            (o, s, *self.wallet(0)[2:]),
            refusal="WrongExport",
        )
        return {
            **summary,
            "accepted": True,
            "count": N,
            "firstTDH": old.standings[0][2],
            "perWalletChange": 32,
            "packetResultSha256": digest.hexdigest(),
        }

    def controls(self, published_prior):
        o, s, address, header, opening = self.wallet(0)
        prior_o, prior_s = self.prior
        expected = self.expected()
        old = prior_o, prior_s, address, header, opening
        if published_prior:
            check(self.remembered(prior_o) == hx(commitment(prior_o)), "historical pin")
            self.call("historical-6024", "walletAtExport", old, expected, measure=True)
            q = replace(self.query, 3, 86_400_000)
            self.call(
                "superseded",
                "readLatest",
                (q, prior_o, prior_s, header, opening),
                refusal="Stale",
                measure=True,
            )
            self.call(
                "remembered-6064",
                "walletAtExport",
                self.wallet(0),
                expected,
                measure=True,
            )
            return
        check(self.remembered(prior_o) == hx(ZERO), "earlier publication")
        self.call(
            "unpublished-6024",
            "walletAtExport",
            old,
            refusal="Unavailable",
            measure=True,
        )
        for label, i, new, why in (
            ("support", 0, replace(o, 2, o[2] + 1), "Unavailable"),
            ("state", 1, prior_s, "WrongState"),
            ("wallet", 2, self.table.wallets[1], "WrongExport"),
            ("position", 4, replace(opening, 1, 1), "WrongExport"),
            (
                "amount",
                4,
                replace(opening, 0, replace(opening[0], 2, 0)),
                "WrongExport",
            ),
            ("branch", 4, replace(opening, 2, opening[2][:-1]), "depth"),
        ):
            self.call(
                label, "walletAtExport", replace(self.wallet(0), i, new), refusal=why
            )
        for i, v in enumerate(header):
            other = v + 1 if isinstance(v, int) else keccak(v)
            if i == 5:
                other = v - 1
            args = o, s, address, replace(header, i, other), opening
            self.call(f"header-{i}", "walletAtExport", args, refusal="WrongExport")
        for i, v in ((1, header[0] - 1), (2, ZERO), (3, 0)):
            self.call(
                f"requested-{i}",
                "readLatest",
                self.latest(replace(self.query, i, v)),
                refusal="Stale",
            )
        boundary = (s[3] + TWO_HOURS) // 1000
        advance_time(self.rpc, boundary)
        self.call("inclusive", "readLatest", self.latest(), expected)
        self.call(
            "millisecond",
            "readLatest",
            self.latest(replace(self.query, 3, TWO_HOURS - 1)),
            refusal="Stale",
        )
        advance_time(self.rpc, boundary + 1)
        self.call("too-old", "readLatest", self.latest(), refusal="Stale", measure=True)
        self.call(
            "historical", "walletAtExport", self.wallet(0), expected, measure=True
        )

    def atomic(self):
        check(
            self.rpc("evm_revert", self.start) and self.storage() == self.pristine,
            "restore",
        )
        self.deploy()
        self.call(
            "unpublished",
            "walletAtExport",
            self.wallet(0),
            refusal="Unavailable",
            measure=True,
        )
        for label, q, why in (
            (
                "rollback-wallet",
                replace(self.query, 0, self.table.wallets[1]),
                "WrongExport",
            ),
            ("rollback-age", replace(self.query, 3, 1), "Stale"),
        ):
            self.call(
                label,
                "catchUpAndRead",
                (*self.jump, *self.latest(q)),
                refusal=why,
                measure=True,
            )
            check(
                self.storage() == self.pristine and self.remembered(self.o) == hx(ZERO),
                "rollback",
            )
        args = (*self.jump, *self.latest())
        rc = self.call(
            "atomic", "catchUpAndRead", args, self.expected(), measure=True, seat=6
        )
        self.assert_selected()
        check(self.storage() == self.accepted, "atomic controller state")
        event = rc["logs"][-1]
        check(
            event["address"] == self.deployments["ExportView"]["address"]
            and event["topics"]
            == [
                hx(keccak(b"ExportRead(bytes32,address,uint32,uint64)")),
                hx(self.o[0][1]),
                hx(encode(["address"], [self.query[0]])),
                hx(encode(["uint32"], [self.query[1]])),
            ]
            and event["data"] == hx(encode(["uint64"], [self.table.standings[0][2]])),
            "export read event",
        )
        self.call("repeat", "catchUpAndRead", args, refusal="BadSequence", measure=True)
        self.call(
            "other-reader",
            "walletAtExport",
            self.wallet(N - 1),
            self.expected(N - 1),
            measure=True,
            seat=7,
        )
