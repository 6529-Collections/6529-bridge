"""Authenticate a grouped SHS projection and read the selected NIC on a fresh simulator."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.seats_delivery.__main__ import STAGED, changed, event, replace
from research.shs_quorum.rehearse import READ, mined, transcript
from research.shs_quorum.report import totals
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import ADVANCED, NIC, STATE, Lab, check_snapshot, tagged
from tools.r19.shs_link_cost import ENDORSED

from .profiles import SIZES, Trial, receipt_count
from .resume import cold_relay, recover, same_tail

APP = "QuorumRead"
VERIFIED = hx(keccak(b"Verified(bytes32,uint32,uint32,uint64)"))
REFUSALS = {
    "wrong-history": "WrongHistory()",
    "wrong-weight-opening": "InvalidProof()",
    "no-parent": "BadSequence()",
    "wrong-randomness": "BadReveal()",
    "wrong-proposal": "InvalidSignature()",
    "duplicate-seat": "WrongShape()",
    "wrong-sidecar": "InvalidSignature()",
    "wrong-finality": "InvalidProof()",
    "wrong-start": "BadSequence()",
    "wrong-list": "BadSequence()",
    "wrong-commitment": "BadSequence()",
    "wrong-signature": "BadVote()",
    "advance-too-early": "BadSequence()",
    "duplicate-slice": "BadSequence()",
    "incomplete-frame": "BadSequence()",
    "wrong-nic": "WrongClaim()",
    "wrong-raters": "WrongClaim()",
    "wrong-claim": "InvalidProof()",
    "missing-last": "BadSequence()",
    "wrong-terminal-head": "BadSequence()",
    "duplicate-terminal": "BadSequence()",
}


def reason_for(trial, label):
    if trial.sliced and label in {
        "wrong-list",
        "wrong-commitment",
        "wrong-signature",
        "missing-last",
    }:
        return "WrongSlice()"
    return REFUSALS[label]


def install(lab, args, data, trial):
    old = trial.prefix(lab, args.archive, args.companion)
    prior = len(lab.receipts)
    lab.out = args.roles
    manifest = trial.roles(lab, args.archive)
    enrollment = len(lab.receipts)
    check(
        manifest == data["manifest"] and old["head"] == data["roots"][287],
        "different handover",
    )
    cohort = trial.seats // 8
    check(
        len(old["weights"]) == trial.seats
        and data["voteCounts"] == [cohort - 1] + 8 * [cohort],
        "profile",
    )
    hashes = [
        keccak(raw(lab.rpc("eth_getCode", lab.addresses[n], "latest")))
        for n in ("BlsWindow", trial.duties)
    ]
    pin = tagged(
        f"6529.{trial.bridge}.v1", ["bytes32"] * 4, [old["plan"], manifest, *hashes]
    )
    lab.out = args.link
    lab.push(
        trial.bridge, "constructor", lab.addresses[trial.duties], pin, data["prior"]
    )
    check(
        lab.call(trial.bridge, "bootstrap") == pin
        and lab.call(trial.bridge, "roster") == old["roster"],
        "bootstrap",
    )
    lab.out = args.reader
    lab.push("StateFacts", "constructor", lab.addresses[trial.bridge], pin)
    lab.push(APP, "constructor", lab.addresses["StateFacts"], pin)
    check(lab.call(APP, "SUBJECT") == NIC[3:35], "wrong subject")
    print("setup", prior, enrollment, len(lab.receipts), hx(pin), flush=True)
    return prior, enrollment, pin, old["weights"]


class Delivery:
    def __init__(self, lab, work, d, weights, trial):
        self.trial = trial
        self.bridge = trial.bridge
        self.handoff = None
        self.lab = lab
        self.work = work
        self.d = d
        self.weights = weights
        self.address = lab.addresses[self.bridge]
        self.e, self.t = d["roots"][296], d["roots"][312]
        self.first = self.latest()
        check_snapshot(self.first, d["prior"][0], d["roots"][264], trial.version)
        self.expected = encode(["int128", "uint64"], [36, 1])
        total = sum(weights)
        early = d["weights"]
        check(
            early[37] == total
            and 3 * min(early[38], early[39]) > 2 * total
            and early[38] + d["late"][312] + weights[d["omitted"]] == total
            and early[39] + d["late"][320] == total,
            "wrong initial or end weight",
        )

    def latest(self):
        return decode([STATE], self.lab.call(self.bridge, "latest"))[0]

    def progress(self, slot, verified, complete):
        v = self.lab.call(self.bridge, "progress", self.d["roots"][slot])
        check(
            decode(["uint64", "uint32", "bool"], v) == (slot, verified, complete),
            "unexpected progress",
        )

    def reject(self, label, name, method, *params, seat=1, reason=None):
        lab = self.lab

        def snapshot():
            return (
                self.latest(),
                lab.rpc("eth_getProof", self.address, [], "latest")["storageHash"],
            )

        original = snapshot()
        payload = calldata(lab.artifacts[name], method, *params)
        check(len(raw(payload)) <= 125000, "refusal over transport cap")
        check(reason is None or reason == REFUSALS[label], "inconsistent refusal")
        reason = reason_for(self.trial, label)
        lab.rpc(
            "eth_call",
            {
                "to": lab.addresses[name],
                "data": payload,
                "gas": hex(16_000_000),
                "from": lab.users[seat],
            },
            "latest",
            expected_error=hx(keccak(reason.encode())[:4]),
        )
        r = mined(lab, self.work, name, label, payload, seat, False)
        r["expectedError"] = reason
        check(original == snapshot() and r["gas"] < 16000000, "refusal changed bridge")
        return r

    def on_stage(self, slot, reply, logs):
        target = self.d["roots"][304] if slot == 311 else self.t
        check(reply == self.d["roots"][slot] and len(logs) == 1, "signed header")
        event(
            logs[0],
            self.address,
            [STAGED, hx(reply), hx(self.e), hx(target)],
            encode(["uint64"], [slot]),
        )
        self.progress(slot, 0, slot == 311)

    def on_votes(self, slot, params, reply, logs, terminal):
        head, start, voters, _, signatures = params
        end = start + len(signatures)
        check(
            head == self.d["roots"][slot]
            and tuple(voters) == tuple(self.d["frames"][slot - 312][5]),
            "wrong group",
        )
        expected = sum(self.weights[i] for i in voters[:end])
        self.progress(slot, end, end == len(voters))
        check(len(logs) == (4 if terminal else 1), "vote logs")
        event(
            logs[0],
            self.address,
            [VERIFIED, hx(head)],
            encode(["uint32", "uint32", "uint64"], [start, end, expected]),
        )
        if not terminal:
            check(reply == end.to_bytes(32, "big"), "incorrect voter count")
            return
        check(reply == self.e + self.expected, "application result")
        latest = self.latest()
        check_snapshot(latest, self.d["meta"][0][0], self.e, self.trial.version)
        weights = self.d["weights"]
        event(
            logs[1],
            self.address,
            [ENDORSED, hx(self.e), hx(self.t)],
            encode(["uint64", "uint64"], [weights[38], weights[39]]),
        )
        event(
            logs[2],
            self.address,
            [ADVANCED, hx(self.e), hx((296).to_bytes(32, "big"))],
            encode(["bytes32", "uint64"], [latest[2], latest[6]]),
        )
        event(
            logs[3],
            self.lab.addresses[APP],
            [READ, hx(self.e), hx(NIC[3:35])],
            self.expected,
        )
        check(
            self.lab.call(APP, "read", self.e, self.d["claim"]) == self.expected,
            "wrong subsequent read",
        )

    def vote_body(self, params):
        return encode(self.trial.wire.VOTES, params)

    def first_controls(self, params):
        head = params[0]
        self.reject("wrong-start", self.bridge, "votes", *replace(params, 1, 1))
        if self.trial.sliced:
            pages, payload = params[2:]
            bad_id = bytes([payload[0] ^ 1]) + payload[1:]
            bad_commitment = replace(pages, -1, changed(pages[-1]))
            self.reject("wrong-list", self.bridge, "votes", head, 0, pages, bad_id)
            self.reject(
                "wrong-commitment",
                self.bridge,
                "votes",
                head,
                0,
                bad_commitment,
                payload,
            )
            self.reject(
                "wrong-signature",
                self.bridge,
                "votes",
                head,
                0,
                pages,
                changed(payload),
            )
        else:
            ids, hashes, sigs = params[2:]
            self.reject(
                "wrong-list",
                self.bridge,
                "votes",
                head,
                0,
                replace(ids, 100, ids[99]),
                hashes,
                sigs,
            )
            self.reject(
                "wrong-commitment",
                self.bridge,
                "votes",
                head,
                0,
                ids,
                replace(hashes, 90, changed(hashes[90])),
                sigs,
            )
            self.reject(
                "wrong-signature",
                self.bridge,
                "votes",
                head,
                0,
                ids,
                hashes,
                replace(sigs, -1, changed(sigs[-1])),
            )
        self.reject(
            "advance-too-early",
            APP,
            "deliver",
            self.vote_body(params),
            self.d["claim"],
            36,
            1,
        )

    def checks(self, method, slot, params, terminal):
        d = self.d
        if method == "begin":
            meta = params[0]
            self.reject(
                "wrong-history",
                self.bridge,
                method,
                replace(meta, 3, replace(meta[3], 0, changed(meta[3][0]))),
            )
            self.reject(
                "wrong-weight-opening",
                self.bridge,
                method,
                replace(meta, 4, replace(meta[4], 0, changed(meta[4][0]))),
            )
            self.reject(
                "no-parent", self.bridge, "openFrame", d["roots"][311], d["frames"][0]
            )
        if method == "openFrame" and slot == 312:
            parent, row = params
            for label, bad in [
                ("wrong-randomness", replace(row, 2, changed(row[2]))),
                ("wrong-proposal", replace(row, 3, changed(row[3]))),
                ("duplicate-seat", replace(row, 5, replace(row[5], 98, row[5][97]))),
                (
                    "wrong-sidecar",
                    replace(row, 6, replace(row[6], -1, changed(row[6][-1]))),
                ),
                ("wrong-finality", replace(row, 7, changed(row[7]))),
            ]:
                self.reject(label, self.bridge, method, parent, bad)
        if method == "votes" and slot == 312 and params[1] == 0:
            self.first_controls(params)
        if terminal:
            ev = self.vote_body(params)
            self.reject(
                "wrong-nic",
                APP,
                "deliver",
                ev,
                d["claim"],
                37,
                1,
                reason="WrongClaim()",
            )
            self.reject(
                "wrong-raters",
                APP,
                "deliver",
                ev,
                d["claim"],
                36,
                0,
                reason="WrongClaim()",
            )
            self.reject("wrong-claim", APP, "deliver", ev, changed(d["claim"]), 36, 1)
            self.reject(
                "missing-last",
                APP,
                "deliver",
                self.vote_body(replace(params, -1, params[-1][:-1])),
                d["claim"],
                36,
                1,
            )

    def submit(self, size, controls, swap, archive, next_size):
        lab = self.lab
        total = 0
        call_count = 0
        calls = list(self.trial.calls(self.d, size))
        for i, (method, slot, wire) in enumerate(calls):
            args = self.trial.wire.readback(method, wire)
            normalized = (
                self.trial.expand(args, self.d["frames"][slot - 312])
                if method == "votes"
                else None
            )
            check(
                raw(calldata(lab.artifacts[self.bridge], method, *args)) == wire,
                "encoder disagreement",
            )
            end = (
                method == "votes"
                and slot == 320
                and normalized[1] + len(normalized[-1]) == len(normalized[2])
            )
            if controls:
                self.checks(method, slot, args, end)
            sender = i if archive is None else int(self.handoff is not None)
            seat = 1 + (sender + int(swap)) % 2
            if end:
                params = (wire[4:], self.d["claim"], 36, 1)
                if controls:
                    probe = self.reject(
                        "wrong-terminal-head",
                        APP,
                        "deliver",
                        self.vote_body(replace(args, 0, self.t)),
                        *params[1:],
                    )
                    check(not probe["accepted"], "premature finish")
                value, logs = lab.push(
                    APP, "deliver", *params, seat=seat, preview=3 - seat
                )
            else:
                value, logs = lab.push(
                    self.bridge, method, *args, seat=seat, preview=3 - seat
                )
            r = lab.receipts[-1]
            r.update(slot=slot)
            check(r["size"] <= 125000 and r["gas"] < 16000000, "over local limits")
            if method == "votes":
                total += len(normalized[-1])
                r.update(offset=args[1], checked=len(normalized[-1]))
                self.on_votes(slot, normalized, value, logs, end)
            else:
                self.on_stage(slot, value, logs)
            check(end or self.latest() == self.first, "early publication")
            if controls and method == "votes" and slot == 312 and args[1] == 0:
                self.reject("duplicate-slice", self.bridge, method, *args)
                self.reject(
                    "incomplete-frame",
                    self.bridge,
                    "openFrame",
                    args[0],
                    self.d["frames"][1],
                )
            if (
                archive is not None
                and method == "votes"
                and slot == 316
                and args[1] == 0
            ):
                head = self.d["roots"][slot]
                status = lab.call(self.bridge, "progress", head)
                check(self.handoff is None, "multiple takeovers")
                tail = list(recover(self.trial, self.d, next_size, head, status))
                if self.trial.sliced:
                    check(calls[i + 1 :] == tail, "different compact calls")
                else:
                    same_tail(calls[i + 1 :], tail)
                calls[i + 1 :], self.handoff = cold_relay(
                    archive, self.trial, next_size, head, status, tail
                )
                self.handoff.update(
                    after=i + 1, stopped=seat, replacement=3 - seat, size=next_size
                )
            if end:
                losing = self.reject(
                    "duplicate-terminal",
                    APP,
                    "deliver",
                    *params,
                    seat=3 - seat,
                    reason="BadSequence()",
                )
                check(
                    r["calldata"] == losing["calldata"]
                    and r["seat"] != losing["seat"] == r["preview"],
                    "different replay or same sender",
                )
            print(i + 1, slot, r["gas"], r["size"], flush=True)
            call_count += 1
        votes = self.d["voteCounts"]
        predicted = receipt_count(votes, size, next_size, archive is not None)
        check(
            total == 9 * (self.trial.seats // 8) - 1 and call_count == predicted,
            "wrong coverage",
        )
        check(self.latest()[1] == self.e, "missing terminal")
        check((self.handoff is None) == (archive is None), "missing replacement")


def run(args):
    trial = Trial(args.seats, args.sliced)
    if args.size is None:
        args.size = 42 if trial.seats == 1000 and not trial.sliced else 32
    if trial.sliced:
        check(args.size == 32 and args.next_size in (None, 32), "compact page width")
    check(args.size in SIZES[trial.seats], "unsupported page size")
    check(
        args.next_size is None or args.handoff and args.next_size in SIZES[trial.seats],
        "wrong replacement page size",
    )
    d = trial.package(args.archive)
    args.work.mkdir(parents=True)
    with chain() as rpc:
        lab = Lab(rpc, args.prefix)
        before, roles_end, pin, weights = install(lab, args, d, trial)
        setup = len(lab.receipts)
        delivery = Delivery(lab, args.work, d, weights, trial)
        delivery.submit(
            args.size,
            args.controls,
            args.swap,
            args.archive if args.handoff else None,
            args.next_size or args.size,
        )
        receipts = lab.receipts
        successful = [r for r in receipts[setup:] if r["accepted"]]
        controls = [r for r in receipts[setup:] if not r["accepted"]]
        check(
            [r["action"] for r in controls]
            == (list(REFUSALS) if args.controls else ["duplicate-terminal"]),
            "missing refusal",
        )
        metrics = {
            "prefix": totals(receipts[:before]),
            "enrollment": totals(receipts[before:roles_end]),
            "reader": totals(receipts[roles_end:setup]),
            "update": totals(successful),
            "frames": totals([r for r in successful if "offset" not in r]),
            "voting": totals([r for r in successful if "offset" in r]),
            "refusals": totals(controls),
            "maxGas": max(r["gas"] for r in successful),
            "maxBytes": max(r["size"] for r in successful),
        }
        result = {
            "callsSha256": transcript(lab, args.work),
            "companionSha256": (
                None if args.companion is None else sha256(args.companion.read_bytes()).hexdigest()
            ),
            "linkSha256": sha256(d["evidence"]).hexdigest(),
            "profile": trial.version,
            "sliced": trial.sliced,
            "seats": trial.seats,
            "handoff": delivery.handoff,
            "selected": hx(delivery.e),
            "target": hx(delivery.t),
            "bootstrap": hx(pin),
            "manifest": hx(d["manifest"]),
            "state": hx(delivery.latest()[2]),
            "omitted": d["omitted"],
            "absentWeight": weights[d["omitted"]],
            "weights": d["weights"],
            "late": d["late"],
            "score": 36,
            "raters": 1,
            "size": args.size,
            "addresses": lab.addresses,
            "metrics": metrics,
            "receipts": receipts,
        }
        (args.work / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(metrics), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "prefix", "roles", "link", "reader", "work"):
        p.add_argument(name, type=Path)
    p.add_argument("--seats", type=int, choices=tuple(SIZES), default=1000)
    p.add_argument(
        "--companion",
        type=Path,
        help="With the matching short verifier, open the five native paths at 279",
    )
    p.add_argument("--size", type=int)
    p.add_argument("--sliced", action="store_true")
    p.add_argument("--handoff", action="store_true")
    p.add_argument("--next-size", type=int)
    p.add_argument("--controls", action="store_true")
    p.add_argument("--swap", action="store_true")
    run(p.parse_args())
