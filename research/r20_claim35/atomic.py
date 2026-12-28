"""Local direct publication, wallet use and rollback. No signer or external endpoint."""

import json
from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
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
from research.r20_wallet31.lab import START, send
from tools.r19.daily_cost import chain
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import STATE, hx, raw

from .atomic_build import PROFILES, compile_readers
from .atomic_source import reference
from .host import Exercise, stamp
from .native import pinned

LIMITS = {"short": 98_100_000, "long": 100_800_000}
READER = "reader"
NONE = (b"", b"")
FIRST = 0


def budgets(source_ms, boundary_ms, observed_ms):
    """Signed margins in synthetic time. A nonnegative value alone cannot approve a read."""
    check(0 < boundary_ms <= source_ms <= observed_ms, "clock order")
    return {
        name: {
            "blockMarginMs": source_ms + TWO_HOURS - observed_ms,
            "exportMarginMs": boundary_ms + limit - observed_ms,
            "smallerMarginMs": min(source_ms + TWO_HOURS, boundary_ms + limit)
            - observed_ms,
        }
        for name, limit in LIMITS.items()
    }


def archive(root, policy):
    build = json.loads(pinned(root / f"c{policy.seats}/build.json", policy.build))
    summary = json.loads(
        pinned(root / f"direct{policy.seats}/summary.json", policy.summary)
    )
    case = summary["cases"]["reuse"]
    folder = root / f"direct{policy.seats}/reuse"
    run = json.loads(pinned(folder / "run.json", policy.case))
    rows = run["receipts"]
    check(
        run["version"] == policy.version == build["version"]
        and build == summary["build"]
        and build["seats"] == policy.seats
        and build["modules"] == policy.modules
        and "0x" + build["bootstrap"] == policy.bootstrap
        and case["receipts"] == policy.case
        and run["profile"] == "reuse"
        and run["stops"] == summary["stops"] == [8]
        and rows[13]["contract"] == CONTROLLER
        and run["runtime"]["R20Medium"] == policy.controller
        and run["publications"] == case["publications"]
        and len(run["publications"]) == 1
        and run["publications"][0]["commitment"] == policy.target
        and rows[-2]["accepted"]
        and not rows[-1]["accepted"]
        and rows[-2]["action"] == "R20Medium.catchUp",
        "direct delivery pins",
    )
    return [(row, payload(folder, row)) for row in rows], build["sizes"]


class Atomic(Exercise):
    def __init__(self, rpc, policy, ctrs, states, exports):
        super().__init__(rpc, ctrs, states, exports)
        self.policy = policy
        self.o = replace(self.o, 0, replace(self.o[0], 11, policy.version))
        self.final = hx(encode([STATE], [self.o[0]]))
        self.root = hx(self.o[0][1])
        self.boundary = self.table.header[0] * 86_400
        self.source = self.s[3] // 1000
        self.start_second = self.source + 6700
        check(
            hx(commitment(self.o)) == policy.target
            and self.source - self.boundary == 91_200
            and self.table.standings[FIRST][2] == self.policy.minimum
            and self.table.standings[-1][2] < self.policy.minimum
            and self.table.standings[self.policy.high][2] > self.policy.minimum,
            "trial selection",
        )

    def baseline(self, rows, sizes):
        timer = perf_counter()
        bindings = []
        for i, (row, data) in enumerate(rows):
            if i == len(rows) - 2:
                check(
                    self.remembered(self.o) == hx(ZERO)
                    and self.get("bootstrap()") == self.policy.bootstrap,
                    "initial publication",
                )
                self.pristine = self.storage()
                snap = self.rpc("evm_snapshot")
                check(
                    data[:4] == keccak(b"catchUp(bytes,bytes)")[:4], "publication ABI"
                )
                self.jump = read(["bytes", "bytes"], data[4:])
                self.packet = hx(data)
            rc = mine(self.rpc, row, data)
            check(row["tx"] == rc["transactionHash"], "receipt")
            if i < 14:
                key = row["action"].split(".")[0]
                actual = code(self.rpc, row["contract"], "latest")
                check(actual == "0x" + sizes[key]["runtime"], "deployed module")
                bindings.append(raw(actual))
            if i == len(rows) - 2:
                self.accepted = self.storage()
                self.published()
        check(
            keccak(b"".join(bindings[:-1])).hex() == self.policy.modules,
            "dependency binding",
        )
        self.published()
        check(
            self.rpc("evm_revert", snap) and self.storage() == self.pristine,
            "restore before catchUp",
        )
        row = rows[-2][0]
        return {
            "replayed": len(rows),
            "number": row["number"],
            "tx": row["tx"],
            "gas": row["gas"],
            "bytes": row["size"],
            "ageMs": row["timestamp"] * 1000 - self.s[3],
            "margins": budgets(
                self.s[3], self.boundary * 1000, row["timestamp"] * 1000
            ),
            "storage": self.accepted,
            "evidenceBytes": len(self.jump[0]),
            "pathBytes": len(self.jump[1]),
            "wallMs": stamp(timer),
        }

    def published(self):
        check(
            self.storage() == self.accepted
            and self.get("latest()") == self.final
            and self.remembered(self.o) == self.policy.target,
            "publication differs from direct replay",
        )

    def install(self):
        p = self.policy
        origin = (
            CONTROLLER,
            raw(p.controller),
            raw(p.bootstrap),
            self.s[0],
            self.s[16],
            p.version,
        )
        self.addresses = {"bridge": CONTROLLER}
        for label in (READER, *LIMITS):
            if label == READER:
                ctr, args = self.artifacts["ExportView"], (origin,)
            else:
                ctr = self.artifacts["ExportEligibility"]
                settings = (
                    *self.table.header[:2],
                    self.policy.minimum,
                    TWO_HOURS,
                    LIMITS[label],
                )
                args = (self.addresses[READER], raw(p.reader_runtime), settings)
            data = calldata(ctr, "constructor", *args)
            rc = send(self.rpc, None, data)
            dst = self.addresses[label] = rc["contractAddress"]
            runtime = code(self.rpc, dst, "latest")
            expected = {
                READER: p.reader_runtime,
                "short": p.short_app,
                "long": p.long_app,
            }
            check(runtime == expected[label], f"{label} runtime")
            self.deployments[label] = {
                "address": dst,
                "runtime": runtime,
                "gas": int(rc["gasUsed"], 16),
                "initSha256": sha256(raw(data)).hexdigest(),
            }
        check(self.storage() == self.pristine, "deployment mutation")
        advance_time(self.rpc, self.start_second)
        self.ready = self.rpc("evm_snapshot")

    def reset(self):
        check(
            self.rpc("evm_revert", self.ready)
            and self.storage() == self.pristine
            and self.remembered(self.o) == hx(ZERO),
            "restore unpublished branch",
        )
        self.ready = self.rpc("evm_snapshot")

    def fingerprint(self):
        return tuple(
            self.rpc("eth_getProof", a, [], "latest")["storageHash"]
            for a in self.addresses.values()
        )

    def step(
        self,
        label,
        dest,
        method,
        args,
        expected=None,
        *,
        reason=None,
        seat=4,
        mined=True,
    ):
        dst = self.addresses[dest]
        if dest == "bridge":
            check(method == "catchUp" and args == self.jump, "direct publication")
            data = self.packet
        else:
            artifact = self.artifacts[
                "ExportView" if dest == READER else "ExportEligibility"
            ]
            data = calldata(artifact, method, *args)
        call = {
            "from": self.accounts[seat],
            "to": dst,
            "data": data,
            "gas": hex(16_000_000),
        }
        preview = self.rpc(
            "eth_call", call, "latest", expected_error=error(reason) if reason else None
        )
        check(preview == (True if reason else expected), f"preflight {label}")
        if reason:
            self.refusals[label] = reason
        point = {
            "case": label,
            "target": dest,
            "method": method,
            "reason": reason,
            "bytes": len(raw(data)),
            "calldataSha256": sha256(raw(data)).hexdigest(),
            "caller": call["from"],
        }
        rc = None
        if mined:
            before = self.fingerprint()
            rc = send(self.rpc, dst, data, seat=seat, ok=not reason)
            after = self.fingerprint()
            if reason or method in ("readLatest", "walletAtExport", "preview"):
                check(before == after and not rc["logs"], f"rollback {label}")
            point.update(
                gas=int(rc["gasUsed"], 16),
                tx=rc["transactionHash"],
                controllerStorage=after[0],
                logCount=len(rc["logs"]),
            )
        block = self.rpc("eth_getBlockByNumber", "latest", False)
        now = int(block["timestamp"], 16)
        point.update(
            number=int(block["number"], 16),
            block=block["hash"],
            blockAgeMs=now * 1000 - self.s[3],
            exportAgeMs=(now - self.boundary) * 1000,
        )
        if dest in LIMITS:
            point["margins"] = budgets(self.s[3], self.boundary * 1000, now * 1000)[
                dest
            ]
        self.receipts.append(point)
        return rc

    def application_sweep(self):
        start = perf_counter()
        ref = self.rpc("eth_blockNumber")
        threshold = self.policy.minimum
        digest = sha256()
        counts = {"below": 0, "equal": 0, "above": 0}
        for i, standing in enumerate(self.table.standings):
            result = self.score(i)
            relation = (
                "below"
                if standing[2] < threshold
                else "equal"
                if standing[2] == threshold
                else "above"
            )
            counts[relation] += 1
            data = calldata(
                self.artifacts["ExportEligibility"], "preview", *self.app_args(i)
            )
            denied = error("BelowMinimum") if relation == "below" else None
            decision = self.rpc(
                "eth_call",
                {"to": self.addresses["short"], "data": data},
                ref,
                expected_error=denied,
            )
            check(decision == (True if denied else result), "verified wallet threshold")
            digest.update(raw(data) + raw(denied or result))
        check(
            sum(counts.values()) == self.policy.seats
            and all(counts.values())
            and self.rpc("eth_blockNumber") == ref,
            "complete qualification sweep",
        )
        self.published()
        return {
            **counts,
            "packetDecisionSha256": digest.hexdigest(),
            "wallMs": stamp(start),
        }

    def app_args(self, i=FIRST):
        o, s, address, h, p = self.wallet(i)
        return address, o, s, h, p

    def score(self, i):
        return hx(encode(["uint64"], [self.table.standings[i][2]]))

    def recorded(self, dest, i):
        data = calldata(
            self.artifacts["ExportEligibility"], "qualifiedAt", self.table.wallets[i]
        )
        return self.rpc(
            "eth_call", {"to": self.addresses[dest], "data": data}, "latest"
        )

    def use(self, label, packet, i, seat):
        check(self.recorded("short", i) == hx(ZERO), "unused policy")
        rc = self.step(
            label,
            "short",
            "record",
            (*packet, *self.app_args(i)),
            self.score(i),
            seat=seat,
        )
        self.published()
        log = rc["logs"][-1]
        check(
            self.recorded("short", i) == self.root
            and raw(rc["from"]) != self.table.wallets[i]
            and log["address"] == self.addresses["short"]
            and log["topics"]
            == [
                hx(keccak(b"Qualified(bytes32,address,uint32,uint64)")),
                self.root,
                hx(encode(["address"], [self.table.wallets[i]])),
                hx(encode(["uint32"], [self.table.header[0]])),
            ]
            and log["data"] == self.score(i),
            "wallet qualification",
        )

    def concurrent_publication(self):
        self.step(
            "unknown",
            "short",
            "preview",
            self.app_args(),
            reason="Unavailable",
            mined=False,
        )
        self.step(
            "orphan-path",
            "short",
            "record",
            (b"", self.jump[1], *self.app_args()),
            reason="UnexpectedPath",
            mined=False,
        )
        self.step(
            "independent-publication",
            "bridge",
            "catchUp",
            self.jump,
            self.final,
            seat=5,
        )
        self.published()
        self.step("checked-read", READER, "readLatest", self.latest(), self.expected())
        different_version = replace(
            self.o, 0, replace(self.o[0], 11, self.policy.version - 1)
        )
        self.step(
            "different-version",
            "short",
            "preview",
            replace(self.app_args(), 1, different_version),
            reason="Unavailable",
            mined=False,
        )
        prior, prior_state = self.prior
        prior = replace(prior, 0, replace(prior[0], 11, self.policy.version))
        check(
            prior_state[8] == self.s[8] and self.remembered(prior) == hx(ZERO),
            "unpublished prior carrying the same daily export",
        )
        self.step(
            "unpublished-prior",
            "short",
            "preview",
            (
                self.table.wallets[FIRST],
                prior,
                prior_state,
                self.table.header,
                self.table.opening(FIRST),
            ),
            reason="Unavailable",
            mined=False,
        )
        self.step(
            "another-relay-finished",
            "short",
            "record",
            (*self.jump, *self.app_args()),
            reason="BadSequence",
        )
        self.use("reuse-publication", NONE, FIRST, 4)
        self.step(
            "decline-low",
            "short",
            "preview",
            self.app_args(self.policy.seats - 1),
            reason="BelowMinimum",
            mined=False,
        )
        self.step(
            "above-minimum",
            "short",
            "preview",
            self.app_args(self.policy.high),
            self.score(self.policy.high),
            mined=False,
        )
        self.boundaries()

    def boundaries(self):
        # The same block can be current under the longer campaign and too old under the shorter one.
        end = self.boundary + LIMITS["short"] // 1000
        advance_time(self.rpc, end)
        self.step(
            "export-equal",
            "short",
            "preview",
            self.app_args(),
            self.score(FIRST),
            mined=False,
        )
        advance_time(self.rpc, end + 1)
        self.step(
            "export-expired",
            "short",
            "preview",
            self.app_args(),
            reason="ExpiredExport",
            mined=False,
        )
        self.step(
            "source-still-fresh",
            "long",
            "preview",
            self.app_args(),
            self.score(FIRST),
            mined=False,
        )
        end = self.source + TWO_HOURS // 1000
        advance_time(self.rpc, end)
        self.step(
            "block-equal",
            "long",
            "preview",
            self.app_args(),
            self.score(FIRST),
            mined=False,
        )
        advance_time(self.rpc, end + 1)
        self.step(
            "block-expired",
            "long",
            "preview",
            self.app_args(),
            reason="Stale",
            mined=False,
        )
        self.step(
            "historical",
            READER,
            "walletAtExport",
            self.wallet(FIRST),
            self.expected(),
            mined=False,
        )
        self.published()

    def read_atomic(self):
        self.reset()
        args = (*self.jump, *self.latest())
        for label, q, why in (
            (
                "reader-wallet",
                replace(self.query, 0, self.table.wallets[1]),
                "WrongExport",
            ),
            ("reader-age", replace(self.query, 3, 1), "Stale"),
            ("reader-cycle", replace(self.query, 1, self.table.header[0] - 1), "Stale"),
            ("reader-rule", replace(self.query, 2, ZERO), "Stale"),
        ):
            self.step(
                label,
                READER,
                "catchUpAndRead",
                (*self.jump, *self.latest(q)),
                reason=why,
                mined=label in ("reader-wallet", "reader-age"),
            )
        check(
            self.storage() == self.pristine and self.remembered(self.o) == hx(ZERO),
            "reader rollback",
        )
        rc = self.step(
            "atomic-read", READER, "catchUpAndRead", args, self.expected(), seat=6
        )
        self.published()
        log = rc["logs"][-1]
        check(
            log["address"] == self.addresses[READER]
            and log["topics"]
            == [
                hx(keccak(b"ExportRead(bytes32,address,uint32,uint64)")),
                self.root,
                hx(encode(["address"], [self.query[0]])),
                hx(encode(["uint32"], [self.query[1]])),
            ]
            and log["data"] == self.score(FIRST),
            "read event",
        )
        self.step(
            "reader-repeat",
            READER,
            "catchUpAndRead",
            args,
            reason="BadSequence",
            seat=7,
        )

    def admit_atomic(self):
        for dest, deadline, reason in (
            ("short", self.boundary + LIMITS["short"] // 1000, "ExpiredExport"),
            ("long", self.source + TWO_HOURS // 1000, "DeclaredAgeOutsideLimit"),
        ):
            self.reset()
            advance_time(self.rpc, deadline + 1)
            self.step(
                "late-" + dest,
                dest,
                "record",
                (*self.jump, *self.app_args()),
                reason=reason,
            )
            check(
                self.storage() == self.pristine and self.remembered(self.o) == hx(ZERO),
                "expired publication",
            )
        fresh = replace(self.app_args(), 2, replace(self.s, 3, self.s[3] + 10_000))
        self.step(
            "changed-time", "long", "record", (*self.jump, *fresh), reason="WrongState"
        )
        self.reset()
        low = self.app_args(self.policy.seats - 1)
        self.step(
            "atomic-below",
            "short",
            "record",
            (*self.jump, *low),
            reason="DeclaredTDHBelowMinimum",
        )
        changed = replace(low[-1], 0, replace(low[-1][0], 2, self.policy.minimum))
        self.step(
            "changed-value",
            "short",
            "record",
            (*self.jump, *low[:-1], changed),
            reason="WrongExport",
        )
        check(
            self.storage() == self.pristine
            and self.remembered(self.o) == hx(ZERO)
            and self.recorded("short", self.policy.seats - 1) == hx(ZERO),
            "failed qualification",
        )
        self.use("atomic-qualified", self.jump, FIRST, 6)
        self.step(
            "record-repeat",
            "short",
            "record",
            (*self.jump, *self.app_args()),
            reason="AlreadyRecorded",
            seat=7,
        )
        self.use("another-wallet", NONE, self.policy.high, 7)
        self.step(
            "record-low",
            "short",
            "record",
            (*NONE, *low),
            reason="BelowMinimum",
            seat=7,
        )
        check(
            self.recorded("short", self.policy.seats - 1) == hx(ZERO)
            and self.recorded("long", FIRST) == hx(ZERO),
            "independent application state",
        )


def qualify(source, unit, version, seats):
    started = perf_counter()
    profile = PROFILES[(version, seats)]
    rows, sizes = archive(unit, profile)
    states, exports, details = reference(source, seats)
    artifacts = compile_readers(profile)
    out = {
        "scope": f"Synthetic lab chain 31337, direct V{version} publication, no assets or ownership",
        "pins": asdict(profile),
        "source": details["closed"],
        "root": details["root"],
        "bootstrap": profile.bootstrap,
        "nativeBlocks": details["blocks"],
        "walletRoot": details["walletRoot"],
        "sourceMs": details["nativeMs"],
        "boundaryMs": details["boundarySeconds"] * 1000,
        "examples": [
            {
                "index": i,
                "wallet": hx(exports[6064].wallets[i]),
                "walletTDH": exports[6064].standings[i][2],
            }
            for i in (FIRST, profile.high, seats - 1)
        ],
        "publications": "Independent branches from one unpublished snapshot",
        "policy": {
            "cycle": details["cycle"],
            "rule": details["ruleId"],
            "maxBlockAgeMs": TWO_HOURS,
            "maxExportAgeMs": LIMITS,
            "minimumWalletTDH": profile.minimum,
        },
        "inputsAndBuildMs": stamp(started),
    }
    with chain(timestamp=START) as rpc:
        trial = Atomic(rpc, profile, artifacts, states, exports)
        out["baseline"] = trial.baseline(rows, sizes)
        trial.install()
        print("installed", trial.deployments, flush=True)
        trial.concurrent_publication()
        trial.read_atomic()
        trial.admit_atomic()
        out["sweep"] = trial.application_sweep()
        out.update(
            deployments=trial.deployments,
            receipts=trial.receipts,
            refused=trial.refusals,
        )
    out["wallMs"] = stamp(started)
    return out


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("unit", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--version", type=int, required=True)
    parser.add_argument("--seats", type=int, default=1024)
    args = parser.parse_args()
    if (args.version, args.seats) not in PROFILES:
        parser.error("choose a pinned version and seat count")
    if args.output.exists():
        parser.error("choose a new output file")
    report = qualify(args.source, args.unit, args.version, args.seats)
    with args.output.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    print("completed in ms", report["wallMs"])


if __name__ == "__main__":
    main()
