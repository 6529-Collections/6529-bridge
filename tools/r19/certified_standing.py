"""Build the private EVM's reproducible public-key fixture. No network or wallet."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile

from eth_abi import encode
from eth_hash.auto import keccak
import rlp

from reader.codec import check
from tools.dummy import key, sign
from .hash_checkpoint import bound_message, registry, verify
from .recovery import agreement
from .sepolia import ROOT, calldata, daily_opening, frame, raw, roster
from .stream import follow

DOMAIN = keccak(b"6529.R19.Local.CertifiedStanding.SLH-DSA-SHA2-128s.v1")
HISTORY = raw("ead9a6f87db7ea61653dbf80125ead292f87377f6b6b911e44e6ced1b255ba2b")
DEPLOYER = raw("f39fd6e51aad88f6f4ce6ab8827279cfffb92266")
FEED, APP = [keccak(rlp.encode([DEPLOYER, nonce]))[-20:] for nonce in (0, 1)]
ARTIFACTS = ROOT / "work/standing-out/CertifiedStanding.sol"
FIXTURE = ROOT / "fixtures/r19/certified-standing.abi"
# Seconds from slot 432. Roster and batch delivery follow the recovery receipts.
# Each certificate and observation adds a separate simulated inclusion.
BATCHES = {437: 72, 443: 96, 444: 132, 450: 228, 455: 240,
           461: 360, 467: 396, 468: 408, 474: 444, 478: 456}


def certificate(records, rows, slot, vectors):
    tip = rows[slot]
    row = rows[slot - 8]
    day = rows[row["slot"] // 24 * 24]["roster"]
    entries = day["entries"]
    data = (records / (str(row["height"]) + ".bin")).read_bytes()
    digest = bound_message(data, row, tip, day, DOMAIN, 31337, FEED, APP)
    # Reproducible public test seeds. These test signatures bind a different
    # chain, feed, verifier and use from the historical Sepolia simulation.
    pairs = [key("r19-shadow-" + raw(e["keyId"]).hex()) for e in entries]
    keys = [k for k, _ in pairs]
    ids = registry(entries, keys)
    # Omit a different seat at each checkpoint to demonstrate substitutes.
    seats = [i for i in range(6) if i != {444: 5, 468: 0, 478: 3}[slot]]
    with ThreadPoolExecutor(max_workers=5) as workers:
        shares = list(zip(seats, workers.map(lambda i: sign(pairs[i][1], digest), seats), strict=True))
    mask, sigs = verify(entries, keys, digest, shares)
    for i, sig in shares:
        vectors.append(dict(key=keys[i].hex(), message=digest.hex(), signature=sig.hex()))
    words = [data[i:i + 32] for i in range(len(data) - 576, len(data), 32)]
    return raw(row["root"]), words, (ids, keys, mask, sigs)


def fixture(source, records, verifier):
    feed, app = [json.loads((ARTIFACTS / (name + ".json")).read_bytes())
                 for name in ("RecoveryReplay", "CertifiedStanding")]
    header = json.loads((source / "header.json").read_bytes())
    rows = {i: follow(source, i, 1) for i in range(432, 479)}
    roots = [raw(row["root"]) for row in rows.values()]
    check(keccak(b"".join(roots)) == HISTORY, "different branch")
    calls, batch, vectors = [], [], []
    for slot, row in rows.items():
        agreement(source, row, 1)
        if "roster" in row:
            day = row["roster"]
            payload = calldata(feed, "openRoster", day["day"], roster(day))
            calls.append(({432: 60, 456: 288}[slot], FEED, raw(payload)))
        batch.append(frame(row))
        if slot not in BATCHES:
            continue
        when = BATCHES[slot]
        calls.append((when, FEED, raw(calldata(feed, "relayBatch", batch))))
        batch = []
        if slot in (444, 468, 478):
            root, words, shares = certificate(records, rows, slot, vectors)
            calls.append((when + 12, APP, raw(calldata(app, "certify", root, words, shares))))
            p = rows[slot - 8]["proofs"]
            nic = tuple(raw(p[k]) for k in ("binding", "principal", "nic"))
            payload = calldata(app, "observe", root, nic, raw(p["rep"]), daily_opening(header, p))
            calls.append((when + 24, APP, raw(payload)))
    check(not batch and len(calls) == 18 and len(vectors) == 15, "incomplete replay")
    with tempfile.TemporaryDirectory(dir=ROOT / "work") as d:
        path = Path(d) / "vectors.json"
        path.write_text(json.dumps(vectors), encoding="ascii")
        subprocess.run([verifier.resolve(strict=True), path], check=True, stdin=subprocess.DEVNULL, timeout=60)
    return encode(["bytes32[47]", "(uint64,address,bytes)[]"], [roots, calls])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("source", "records", "verifier"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--write", action="store_true", help="Create a new fixture file instead of checking it")
    args = parser.parse_args()
    value = fixture(args.source, args.records, args.verifier)
    if args.write:
        with FIXTURE.open("xb") as f:
            f.write(value)
    check(FIXTURE.read_bytes() == value, "fixture mismatch")
    print(f"Verified {len(value)} bytes and 18 calls for feed 0x{FEED.hex()} and reader 0x{APP.hex()}.")
