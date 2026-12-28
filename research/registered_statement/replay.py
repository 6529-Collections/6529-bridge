"""Reproduce the private 02b public calculations and the separate Rust read.

Run this module from the checkout root. All generated files go to a fresh
external directory. Only the repository's disposable chain 31337 is used.
"""

import argparse
import json
import os
import subprocess
import time
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import chain, hx
from tools.r19.shs_fixture import OPENINGS

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "research/registered_statement/RegisteredStatement.sol"
SOURCE_PIN = "7b9d87e8e6963a311ebc2b61d5c607f3cec3aec60b7074e7dfcebc002585b38f"
CHECKER_PIN = "9746eef64b09094e729c97cb5fffa90d9d26f09091a265eada267f9413fd8978"
RESULT_PIN = "62d38c2786a826ac9caa37e782ceac4feffaf1fefd39560ae7c63a22eb523794"
FIXTURES = {
    "expected.bin": "e599f22b8a1b3d8f8b5ee6618f6dd338a6e0a8017ffff6e0aefc9ef37efe4c66",
    "endpoint.abi": "508cefd450b2954ad0bccd7b2517f84b98de842ff7d05d1a4083f395c1f36348",
    "proof.bin": "776666ae0f0c12a833baed32011605a0ce7c00864799095de72e1da3d44f9a1b",
    "grants.abi": "8120deec8cde5a301b6c8a79ebd1bd46efdf03c6dd445cde50d6fc26c6dc982c",
    "enrollment.ce": "69c66634d5c4773440390d0354ec28291ff414e0010b9c31d4dff289269be9da",
    "prior.json": "4e458b023303e9d4624b3955664b34e449b08b8970b5a2912c412397e243431d",
    "profile.json": "826d4203cbbbb4f9dabb867fd707c255f35e3a8d80994d54eba9333c16caf28c",
    "witness.bin": "1b57faa61771e5cbb84d4d99b36463decceaef30b3bcd7a5c2d845784bfaa6db",
}
IV = bytes.fromhex("fdd150dbf3e54a6775d91159af138ed34cf4feb23a700607a1301ed6a2a78abf")
PI = bytes.fromhex("d7521e2875e1173ecff22ddf8eb6e1cbd2fc7004824878d662961905f883c654")
SIG = keccak(b"prepare(bytes32[47],bytes32[18])")[:4]
FFG_TESTS = (
    "testFirstDayWeightAndStrictThreshold",
    "testFourMasksUseOldCheckpointsInNativeOrder",
    "testSourceAndEpochMustBothMatch",
    "testBoundaryUsesEachTargetDayAndCurrentTakesPrecedence",
    "testFuzzMinimumWinningWeight",
)


def pinned(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "unexpected digest for " + path.name)
    return data


def fresh(out):
    target = out.resolve()
    check(not target.is_relative_to(ROOT), "use a fresh directory outside the checkout")
    target.mkdir(parents=True, exist_ok=False)
    return target


def build(out):
    def forge(label, *args):
        run = subprocess.run(
            ["forge", *args],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=300,
            check=False,
        )
        (out / (label + ".log")).write_bytes(run.stdout)
        check(run.returncode == 0, f"forge failed, see {label}.log")
        return run.stdout.decode("utf-8", errors="replace")

    source = (ROOT / SOURCE).read_bytes().replace(b"\r\n", b"\n")
    check(
        sha256(source).hexdigest() == SOURCE_PIN, "different public calculation source"
    )
    forge("fmt", "fmt", "--check", SOURCE)
    forge(
        "build",
        "build",
        "--offline",
        "-j",
        "2",
        "--out",
        out / "build",
        "--cache-path",
        out / "cache",
        "test/r19/shs/NativeEnrollment.sol",
        SOURCE,
    )
    tested = forge(
        "ffg",
        "test",
        "--offline",
        "-j",
        "2",
        "--out",
        out / "ffg-build",
        "--cache-path",
        out / "ffg-cache",
        "--match-path",
        "test/r19/native/NativeFfg.t.sol",
        "--match-test",
        "^(" + "|".join(FFG_TESTS) + r")\(",
        "--fuzz-seed",
        "0x6529",
        "--fuzz-runs",
        "256",
    )
    check(
        all("[PASS] " + name + "(" in tested for name in FFG_TESTS)
        and "runs: 256" in tested,
        "missing native test, see ffg.log",
    )


def flip(blob, pos):
    return blob[:pos] + bytes((blob[pos] ^ 1,)) + blob[pos + 1 :]


def replace(w, index, cell):
    check(len(cell) == 32, "expected a word")
    return w[: index * 32] + cell + w[(index + 1) * 32 :]


def word(w, n):
    return w[n * 32 : (n + 1) * 32]


def execute(rpc, target, name, data, seat=0):
    sender = rpc("eth_accounts")[seat]
    tx = {"data": hx(data), "gas": hex(16_000_000), "from": sender}
    if target:
        tx["to"] = target
    check(rpc("eth_chainId") == hex(31337), "wrong chain")
    txid = rpc("eth_sendTransaction", tx)
    for _ in range(100):
        rec = rpc("eth_getTransactionReceipt", txid)
        if rec:
            break
        time.sleep(0.02)
    check(
        rec
        and rec["status"] == "0x1"
        and rec["transactionHash"] == txid
        and rec["from"] == sender
        and rec["to"] == target
        and not rec["logs"],
        "local tx failed",
    )
    block = rpc("eth_getBlockByNumber", rec["blockNumber"], False)
    check(
        block["hash"] == rec["blockHash"]
        and block["transactions"] == [txid]
        and int(block["gasLimit"], 16) == 30_000_000,
        "wrong block",
    )
    gas = int(rec["gasUsed"], 16)
    nonzero = len(data) - data.count(0)
    floor = 21_000 + 10 * (len(data) + 3 * nonzero)
    check(floor <= gas <= 16_000_000, "out of bounds")
    return rec["contractAddress"], {
        "action": name,
        "gas": gas,
        "calldataBytes": len(data),
        "seat": seat,
        "nonzero": nonzero,
        "floor": floor,
        "inputSha256": sha256(data).hexdigest(),
        "txid": txid,
    }


def deploy(rpc, name, out):
    artifact = json.loads(
        (out / "build" / (name + ".sol") / (name + ".json")).read_bytes()
    )
    meta = artifact["metadata"]
    settings = meta["settings"]
    check(
        meta["compiler"]["version"].startswith("0.8.37+")
        and settings["evmVersion"] == "prague"
        and settings["viaIR"]
        and settings["optimizer"] == {"enabled": True, "runs": 200},
        "unexpected compilation settings",
    )
    for file, entry in meta["sources"].items():
        check(
            hx(keccak((ROOT / file).read_bytes())) == entry["keccak256"],
            "stale artifact " + file,
        )
    init = bytes.fromhex(artifact["bytecode"]["object"][2:])
    code = bytes.fromhex(artifact["deployedBytecode"]["object"][2:])
    check(len(code) <= 24576 and len(init) <= 49152, "code size exceeded")
    target, receipt = execute(rpc, None, name, init)
    check(target and rpc("eth_getCode", target, "latest") == hx(code), "wrong runtime")
    receipt.update(runtimeBytes=len(code), runtimeKeccak=hx(keccak(code)))
    return target, receipt


def call(rpc, target, data, error=None):
    tx = {"to": target, "data": hx(data), "gas": hex(16_000_000)}
    if error is not None:
        expected = hx(keccak(error.encode())[:4]) if error else "0x"
        return rpc("eth_call", tx, "latest", expected_error=expected)
    return bytes.fromhex(rpc("eth_call", tx, "latest")[2:])


def enroll(rpc, w, fixtures, out):
    target, setup = deploy(rpc, "NativeEnrollment", out)
    proof = fixtures["enrollment.ce"]
    config, day, heads = decode(OPENINGS, fixtures["grants.abi"])
    anchor = (word(w, 6), 264, word(w, 40), word(w, 4))
    types = ["(bytes32,uint64,bytes32,bytes32)", *OPENINGS, "bytes"]
    selector = keccak(("verify(" + ",".join(types) + ")").encode())[:4]

    def data(a=anchor, h=heads, p=proof):
        return selector + encode(types, [a, config, day, h, p])

    raw = data()
    check(
        call(rpc, target, raw) == word(w, 3) + word(w, 22) + word(w, 44),
        "manifest not opened under A",
    )
    _, receipt = execute(rpc, target, "NativeEnrollment.verify", raw)
    check(
        call(rpc, target, data(a=(word(w, 8), *anchor[1:])), "WrongBlock()"),
        "P accepted instead of A",
    )
    check(
        call(rpc, target, data(h=(flip(heads[0], 0), *heads[1:])), "WrongRecord()"),
        "changed opening",
    )
    check(
        call(rpc, target, data(p=flip(proof, len(proof) - 1)), "InvalidProof()"),
        "changed enrollment path",
    )
    return [setup, receipt]


def uint(n):
    return n.to_bytes(32, "big")


def read_records(w, fixtures):
    prior = json.loads(fixtures["prior.json"])
    parent = prior["parent"]
    profile = json.loads(fixtures["profile.json"])
    public = fixtures["witness.bin"]
    check(
        profile["files"]["witness.bin"] == FIXTURES["witness.bin"],
        "wrong witness profile",
    )
    slots = profile["openings"]

    def cp(name):
        return parent[name + "Epoch"].to_bytes(8, "big") + bytes.fromhex(
            parent[name + "Root"][2:]
        )

    check(
        hx(word(w, 8)) == parent["root"]
        and hx(word(w, 6)) == prior["finalized"]["root"],
        "prior roots",
    )
    for i, pin in [
        (1, prior["network"]),
        (4, prior["rosters"][1]["root"]),
        (24, prior["seedMix"]["36"]),
        (25, prior["seedMix"]["37"]),
        (31, prior["targets"]["34"]),
        (32, prior["targets"]["35"]),
        (37, prior["bootstrap"]),
        (38, prior["activation"]),
        (39, prior["scheduleRoot"]),
        (40, prior["schedule"][0]),
        (41, prior["schedule"][1]),
    ]:
        check(hx(word(w, i)) == pin, f"wrong prior word {i}")
    for day, roster in enumerate(prior["rosters"], 20746):
        check(
            roster["day"] == day
            and (roster["w"], roster["x"], roster["f"]) == (106500, 106500, 0)
            and [r["weight"] for r in roster["entries"]] == profile["weights"]
            and all(r["active"] and not r["first"] for r in roster["entries"]),
            "wrong active roster",
        )
    previous = (
        bytes.fromhex("0c1a0001")
        + bytes([parent["bits"]])
        + cp("prevJustified")
        + cp("justified")
        + cp("finalized")
        + b"".join(
            n.to_bytes(8, "big")
            for n in (
                parent["prevTargetWeight"],
                parent["currTargetWeight"],
                prior["oldestEpoch"],
            )
        )
    )
    records = [previous]
    for slot in range(288, 329):
        pos = slots[f"record{slot}"]
        records.append(public[pos : pos + 149])
    check(records_digest(records) == word(w, 36), "records and statement differ")
    weights = profile["weights"]
    draw = bytes.fromhex(profile["assignment"])
    header = keccak(b"6529.Pilot.DrawSchedule.v1") + b"".join(map(uint, weights))
    check(
        keccak(header + draw) == word(w, 30) and len(draw) == 82,
        "wrong assignment digest",
    )
    check(
        sum(v != 0 for v in draw[1::2]) == 29 and draw[47] == 0, "incorrect missed duty"
    )
    steps = []
    for slot in range(288, 329, 8):
        a, b = records[slot - 288 : slot - 286]
        before = int.from_bytes(a[133:141], "big")
        after = int.from_bytes(b[125:133], "big")
        f = int.from_bytes(b[85:93], "big")
        voter = draw[(slot - 288) * 2 - 1] if slot > 288 else 0
        check(
            after == before + (weights[voter - 1] if voter else 0) and before > 71000,
            "wrong late credit",
        )
        check(f == slot // 8 - 2 and b[4] == 15, "unexpected finality transition")
        steps.append({"slot": slot, "pre": before, "post": after, "finalized": f})
    check(
        records[312 - 287][93:125] == word(w, 10)
        and records[-1][93:125] == word(w, 15),
        "wrong F endpoints",
    )
    return records, steps, header, draw


def records_digest(rows):
    return keccak(
        keccak(b"6529.Pilot.FinalityRecords.v1")
        + uint(len(rows))
        + b"".join(map(keccak, rows))
    )


def controls(rpc, target, w, point, results, fixtures):
    rejected = {}
    differential = {}

    def refuse(name, blob, error):
        check(call(rpc, target, blob, error), name)
        rejected[name] = error or "ABI length"
        differential[name] = (blob[4:1508], blob[1508:])

    def changed(name, blob, error):
        refuse(name, SIG + blob + point, error)

    cases = {
        "WrongPrefix()": [0, 1, 2, 4, 6, 8, 24, 25, 31, 32, 37, 40, 41],
        "WrongWindow()": [5, 7, 9, 13, 14, 16, 17, 42, 43, 44, 45],
        "WrongEnrollment()": [3, 22, 23, 38, 39],
        "WrongOpening()": [10],
        "WrongRating()": [11, 12],
        "WrongDraw()": [19, 20, 26, 27, 28, 29, 30],
        "WrongFinality()": [15, 18, 33, 34, 36],
    }
    for error, indices in cases.items():
        for i in indices:
            changed(f"word_{i}", flip(w, i * 32 + 31), error)
    for i in range(18):
        refuse(f"endpoint_{i}", SIG + w + flip(point, i * 32 + 31), "WrongOpening()")
    refuse("short", SIG + w + point[:-1], "")
    refuse("trailing", SIG + w + point + b"\0", "WrongLength()")
    changed("missing signature digest", replace(w, 46, bytes(32)), "WrongEnrollment()")
    changed("wrong rating family", flip(w, 384), "WrongRating()")
    altered = flip(w, 3 * 32)
    manifest = keccak(
        keccak(b"6529.TrialManifest.v1")
        + b"".join(word(altered, i) for i in (2, 3, 22, 8))
        + uint(1)
    )
    changed(
        "swapped grant with recomputed manifest",
        replace(altered, 23, manifest),
        "WrongEnrollment()",
    )
    for i in (1, 2, 3, 4, 5, 12, 13, 14, 17):
        p = flip(point, 32 * i + 31)
        state = keccak(keccak(b"6529.State.v2") + p[32:])
        root = keccak(keccak(b"6529.BlockRoot.v1") + uint(1) + state + p[:32])
        refuse(f"rehash endpoint {i}", SIG + replace(w, 10, root) + p, "WrongOpening()")

    records, steps, header, draw = read_records(w, fixtures)
    results["observedVoting"] = steps
    for n, altered in [
        ("changed proposer", flip(draw, 0)),
        ("missing voter reinserted", draw[:47] + bytes([6]) + draw[48:]),
        ("different voter", flip(draw, 3)),
        ("duplicate voter", draw[:5] + draw[3:4] + draw[6:]),
    ]:
        changed(n, replace(w, 30, keccak(header + altered)), "WrongDraw()")
    for slot, key, offset, size, value in [
        (311, "missed vote credited", 133, 8, 106500),
        (319, "late credit moved into boundary", 133, 8, 106500),
        (320, "omitted late credit", 125, 8, 87500),
        (312, "different finalized epoch", 85, 8, 36),
        (328, "stale retained floor", 141, 8, 39),
    ]:
        edited = records.copy()
        row = edited[slot - 287]
        edited[slot - 287] = (
            row[:offset] + value.to_bytes(size, "big") + row[offset + size :]
        )
        changed(key, replace(w, 36, records_digest(edited)), "WrongFinality()")
    results["publicRefusals"] = rejected
    # These changes remain syntactically plausible without the guest. Even
    # a different T root can be made consistent with all the public records.
    old_t, new_t = word(w, 15), flip(word(w, 15), 31)
    altered_roots = [row.replace(old_t, new_t) for row in records]
    check(records_digest(altered_roots) != word(w, 36), "no T in records")
    pending = {
        "NIC 37": flip(w, 403),
        "rater count": flip(w, 411),
        "typed duties": flip(w, 21 * 32 + 31),
        "wire digest": flip(w, 46 * 32 + 31),
        "slot 328 root": flip(w, 35 * 32 + 31),
        "T and record digest": replace(
            replace(w, 15, new_t), 36, records_digest(altered_roots)
        ),
    }
    for name, modified in pending.items():
        check(
            call(rpc, target, SIG + modified + point) == IV + keccak(modified)
            and keccak(modified) != PI,
            name,
        )
    check(call(rpc, target, SIG + w + point) == IV + PI, "wrong after controls")
    return pending, differential


def check_reader_result(process, expected):
    if expected is True:
        check(process.returncode == 0 and not process.stderr, "Rust proof failed")
        return json.loads(process.stdout)
    check(
        process.returncode == 1 and not process.stdout and process.stderr,
        "expected reader failure",
    )
    # Public calculation refusals may occur before the proof check. In the
    # other six cases and truncation the proof itself must be rejected.
    if expected is False:
        check(process.stderr.startswith(b"proof refused"), "expected proof failure")
    return process.stderr.decode().strip().split("proof refused")[0] or "proof refused"


def verify_offline(checker, out, w, point, proof, pending, differential, results):
    def verify(blob, proof_bytes, expected, endpoint=point):
        a, b, c = (
            out / name for name in ("control.bin", "control.proof", "control.abi")
        )
        for path, data in [(a, blob), (b, proof_bytes), (c, endpoint)]:
            path.write_bytes(data)
        run = subprocess.run(
            [checker, "read-registered", a, b, c],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            cwd=out,
            timeout=45,
            check=False,
        )
        return check_reader_result(run, expected)

    original = verify(w, proof, True)
    check(
        (
            original["statement"],
            original["nic"],
            original["raters"],
            original["block_root"],
        )
        == (hx(PI), "36", 1, hx(word(w, 10))),
        "Rust readout mismatch",
    )
    for blob in pending.values():
        verify(blob, proof, False)
    verify(w, proof[:-1], False)
    results["rustRefusals"] = {
        key: verify(blob, proof, None, endpoint)
        for key, (blob, endpoint) in differential.items()
    }
    check(verify(w, proof, True) == original, "different result on repeat")
    return original


def result_digest(results):
    """Match the sealed report except the local transaction identifiers."""
    canonical = results.copy()
    for name in ("priorChecks", "meter"):
        canonical[name] = [
            {k: v for k, v in row.items() if k != "txid"} for row in results[name]
        ]
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return sha256(encoded).hexdigest()


def replay(fixtures, checker, out):
    checker = checker.resolve(strict=True)
    pinned(checker, CHECKER_PIN)
    files = {name: pinned(fixtures / name, pin) for name, pin in FIXTURES.items()}
    w, point, proof = (files[k] for k in ("expected.bin", "endpoint.abi", "proof.bin"))
    check(
        keccak(w) == PI and (len(w), len(point), len(proof)) == (1504, 576, 182264),
        "wrong fixture",
    )
    out = fresh(out)
    build(out)
    results = {
        "scope": "02b public calculations only on disposable Prague chain 31337, Rust execution separate",
        "programIV": hx(IV),
        "publicInput": hx(PI),
        "proofBytes": len(proof),
    }
    with chain() as rpc:
        results["priorChecks"] = enroll(rpc, w, files, out)
        target, setup = deploy(rpc, "RegisteredStatement", out)
        raw = SIG + w + point
        check(call(rpc, target, raw) == IV + PI, "prepared wrong verifier inputs")
        results["meter"] = [setup] + [
            execute(rpc, target, "prepare", raw, i)[1] for i in (0, 1)
        ]
        pending, differential = controls(rpc, target, w, point, results, files)

    check(len(differential) == 85 and len(pending) == 6, "incorrect control count")
    pinned(checker, CHECKER_PIN)
    results["separateRustRead"] = verify_offline(
        checker,
        out,
        w,
        point,
        proof,
        pending,
        differential,
        results,
    )
    results["publiclyConsistentButProofRefused"] = {
        k: hx(keccak(v)) for k, v in pending.items()
    }
    results["truncatedProofRefused"] = True
    results["priorRefused"] = ["P replacing A", "opening head", "enrollment sibling"]
    check(
        result_digest(results) == RESULT_PIN, "different result from the sealed 02b run"
    )
    (out / "results.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    print("Matched", RESULT_PIN)
    print("Solidity prepared", hx(PI), "with", results["meter"][1]["gas"], "gas")
    print("Separate Rust read verified NIC 36 from one rater at slot 296")
    print(
        "85 shared refusals, 3 enrollment refusals, 6 proof-only refusals and 1 truncated proof"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixtures", type=Path, required=True, help="registered 02b fixture directory"
    )
    parser.add_argument(
        "--checker",
        type=Path,
        required=True,
        help="pinned offline read-registered executable",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="new external output directory"
    )
    args = parser.parse_args()
    os.environ.update(
        RAYON_NUM_THREADS="2", TOKIO_WORKER_THREADS="2", OMP_NUM_THREADS="2"
    )
    replay(args.fixtures, args.checker, args.out)
