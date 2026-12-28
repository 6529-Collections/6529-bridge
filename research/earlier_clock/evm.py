"""Run the original EarlierFacts reader against one local delayed verifier."""

from dataclasses import dataclass, replace

from eth_abi import encode
from eth_hash.auto import keccak

from research.delay_windows.archive import check, read, unhex
from tools.r19.annual_cost_local import THIRD, bill
from tools.r19.compact import hx
from tools.r19.compact_cost import local_call, tx_receipt, tx_record
from tools.r19.delayed_cost import APP, PIN, Local
from tools.r19.native_relay import state
from tools.r19.sepolia import calldata

from .inputs import DAY, FINALITY, META

CLOCK_PIN = "0x7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014"
IDENTITY = bytes.fromhex("0100")
FACT = "(uint64,uint64,uint64,uint32,bool,bytes)"


@dataclass(frozen=True)
class Request:
    end: bytes
    fields: tuple
    earlier: bytes
    key: bytes
    observer: bytes
    history: bytes
    finality: bytes
    proof: bytes

    def encode(self, reader):
        evidence = (self.observer, self.history, self.finality, self.proof)
        return calldata(reader, "value", self.end, self.fields, self.earlier, self.key, evidence)


def history_proof(builder, observer, end):
    if observer == end:
        return IDENTITY
    check(observer < end, "observer beyond accepted checkpoint")
    return builder.history(observer, end)


def policy(fact, epoch, at_ms, max_age_ms):
    """Illustrative consumer checks. EarlierFacts itself reports historical facts."""
    return fact[0] == epoch and fact[4] and 0 <= at_ms - fact[2] <= max_age_ms


class Trial:
    def __init__(self, rpc, builder, artifacts, paths):
        check(rpc("eth_chainId") == hex(31337) and hx(PIN) == CLOCK_PIN, "wrong local profile")
        self.rpc = rpc
        self.builder = builder
        self.paths = paths
        self.feed = Local(builder, rpc, artifacts)
        self.reader = read(artifacts / "EarlierFacts.sol/EarlierFacts.json")
        data = calldata(self.reader, "constructor", APP, PIN)
        cost = bill(rpc, data, None, created=THIRD)
        deployed = tx_record(tx_receipt(rpc), "earlier", data)
        deployed["runtime"] = hx(keccak(unhex(rpc("eth_getCode", hx(THIRD), "latest"))))
        check(cost["gas"] == deployed["gas"]
              and local_call(rpc, THIRD, calldata(self.reader, "bootstrap")) == PIN
              and local_call(rpc, THIRD, calldata(self.reader, "bridge")) == APP.rjust(32, b"\0"),
              "different deployed reader")
        self.deployments = self.feed.receipts[:2] + [deployed]

    def advance(self, epoch, seat):
        data, item = self.feed.advance(epoch, seat)
        self.end = self.builder.row(item["end"])
        self.support = self.builder.row(item["support"])
        self.latest = self.feed.latest()
        check(self.latest[3] == epoch and self.latest[1] == unhex(self.end["root"])
              and self.rpc("eth_getTransactionByHash", item["tx"])["input"] == data,
              "different accepted endpoint")
        return item

    def request(self, selected, observer, key):
        return Request(
            unhex(self.end["root"]), state(self.end["state"]),
            unhex(self.builder.row(selected)["root"]), unhex(key),
            unhex(self.builder.row(observer)["root"]),
            history_proof(self.builder, observer, self.end["height"]),
            self.paths[observer][FINALITY].encoded, self.paths[selected][key].encoded,
        )

    def measure(self, request, *, expected=None, error=None):
        check((expected is None) != (error is None), "specify one result")
        data = request.encode(self.reader)
        measured = bill(self.rpc, data, THIRD, seat=2, expected=expected, refused=error)
        receipt = tx_receipt(self.rpc)
        details = tx_record(receipt, "refused" if error else "value", data)
        tx = self.rpc("eth_getTransactionByHash", details["tx"])
        check(tx["input"] == data and tx["blockHash"] == details["block"]
              and measured["gas"] == details["gas"] and measured["calldata"] == details["size"]
              and tx["value"] == "0x0", "wrong input or receipt")
        result = expected
        if error:
            result = keccak(error.encode())[:4]
            details.update(error=error, selector=hx(result))
        details.update(callSha256=measured["call_sha256"], resultKeccak=hx(keccak(result)),
                       resultBytes=len(result), proofBytes=len(request.proof))
        return details

    def prove(self, rec):
        selected, observed = rec["height"], rec["seenAtHeight"]
        a, b = self.builder.row(selected), self.builder.row(observed)
        e = rec["epoch"]
        check(a["root"] == b["finalizedRoot"] == rec["root"] and e == b["finalizedEpoch"]
              and a["timeMs"] < b["timeMs"] <= self.end["timeMs"] < self.support["timeMs"],
              "different native realization")
        request = self.request(selected, observed, FINALITY)
        age = self.support["timeMs"] - a["timeMs"]
        calls = {}
        for key, path in self.paths[selected].items():
            query = replace(request, key=unhex(key), proof=path.encoded)
            fact = (e, selected, a["timeMs"], a["rule"], bool(path.record), path.record)
            expected = encode([FACT], [fact])
            call = self.measure(query, expected=expected)
            call.update(present=fact[4], recordKeccak=hx(keccak(fact[5])), recordBytes=len(fact[5]))
            if key == META and path.record:
                call["currentCycle"] = int.from_bytes(path.record[4:], "big")
            calls[key] = call
            if key == FINALITY:
                check(policy(fact, e, self.support["timeMs"], age)
                      and not policy(fact, e, self.support["timeMs"], age - 1)
                      and not policy(fact, e + 1, self.support["timeMs"], age)
                      and not policy(fact, e, a["timeMs"] - 1, age), "consumer policy boundary")
        return {
            "epoch": e, "boundarySlot": e * 8, "slot": a["slot"], "blockEpoch": a["epoch"],
            "height": selected, "root": a["root"], "recordSha256": rec["recordSha256"],
            "rule": a["rule"], "nativeTimeMs": a["timeMs"], "observer": observed,
            "observerSlot": b["slot"], "observerRoot": b["root"], "observerTimeMs": b["timeMs"],
            "finalityDelayMs": b["timeMs"] - a["timeMs"], "end": self.end["height"],
            "endEpoch": self.latest[3], "endAgeMs": self.end["timeMs"] - a["timeMs"],
            "support": self.support["height"], "supportAgeMs": age, "historyBytes": len(request.history),
            "afterObserverMs": self.support["timeMs"] - b["timeMs"],
            "observerProofBytes": len(request.finality), "calls": calls,
        }

    def controls(self):
        good = self.request(701, 730, FINALITY)
        j89 = self.request(708, 722, FINALITY)
        day = self.request(701, 730, DAY)
        other = unhex("0x0d03") + (20747).to_bytes(4, "big")
        cases = {
            "justified89": (j89, "WrongCheckpoint()"),
            "otherDay": (replace(day, key=other), "WrongKey()"),
            "unknownDay": (replace(day, proof=b""), "InvalidProof()"),
            "endRoot": (replace(good, end=good.earlier), "WrongEnd()"),
            "endFields": (replace(good, fields=state(self.builder.row(730)["state"])), "WrongState()"),
            "earlierRoot": (replace(good, earlier=j89.earlier), "WrongCheckpoint()"),
            "otherRegistrationKey": (replace(good, key=unhex("0x0c19") + bytes(8)), "WrongKey()"),
            "earlierPathAtObserver": (replace(good, proof=good.finality), "WrongBlock()"),
            "missingKeyPath": (replace(good, proof=b""), "InvalidProof()"),
            "missingFinality": (replace(good, finality=b""), "InvalidProof()"),
            "missingHistory": (replace(good, history=b""), "BadWitness()"),
            "otherIdentity": (replace(good, history=IDENTITY), "WrongAncestor()"),
        }
        if self.latest[3] == 107:
            cases["laterObserver105"] = (
                replace(good, observer=unhex(self.builder.row(832)["root"]),
                        earlier=unhex(self.builder.row(814)["root"]), history=IDENTITY,
                        finality=self.paths[832][FINALITY].encoded, proof=self.paths[814][FINALITY].encoded),
                "WrongObserver()",
            )
        results = {name: self.measure(query, error=error) for name, (query, error) in cases.items()}
        check(self.feed.latest() == self.latest, "reader changed accepted checkpoint")
        return results
