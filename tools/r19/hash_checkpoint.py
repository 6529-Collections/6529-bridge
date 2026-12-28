"""Offline certificate rehearsal with deliberately public keys on a fixed R19 history."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, signature
from tools.dummy import key, sign
from .recovery import agreement
from .sepolia import CHAIN, ROOT, calldata, raw
from .stream import SCHEDULE, follow

APP = "0xdabc784acf30035a23aeaa9f52e69ac4c42ed3f0"
FEED = "0xee9007523e856838716b1625321c1d615b003047"
NETWORK = bytes([7]) * 32
DOMAIN = keccak(b"6529.R19.Sepolia.Shadow.SLH-DSA-SHA2-128s.v1")
REGISTRY = raw("4cd0face42d385f5fb0ac7732140cd762219d9e6cf486b775973a16f71eaa98b")
ROSTERS = {
    432: raw("7036b5b55ce77fc0a76f2b9c3813e7786a18b8943a165b8e74c75ad71e541844"),
    456: raw("c018982eb50babc5a4cf757a5d8783444624107048a84ef5c37f89db683ef04f"),
}


def registry(entries, keys):
    ids = [raw(e["keyId"]) for e in entries]
    weights = [e["weight"] for e in entries]
    check(len(entries) == len(set(ids)) == len(keys) == len(set(keys)) == 6, "duplicate or missing seat")
    check(all(e["active"] is True for e in entries) and weights == [90000] * 6, "unexpected active weight")
    pin = keccak(encode(["bytes32[6]", "bytes32[6]", "uint64[6]"], [ids, keys, weights]))
    check(pin == REGISTRY, "unrecognized roster mapping")
    return ids


def message(record, row, tip, roster):
    return bound_message(record, row, tip, roster, DOMAIN, CHAIN, FEED, APP)


def bound_message(record, row, tip, roster, domain, chain, feed, app, *, registry_root=REGISTRY):
    """Match a trusted local replay byte for byte, including its signed header."""
    slot = row["slot"]
    height = row["height"]
    check(height in (12, 36, 46) and slot == height + 424, "unknown checkpoint")
    epoch, native = slot // 2, (20769 * 24 + slot) * 3600000
    root, header, state = map(raw, (row["root"], row["header"], row["state"]))
    check(len(header) == 468 and len(state) == 576 and len(root) == 32, "record dimensions")
    check(tip["slot"] == slot + 8 and tip["finalizedEpoch"] == epoch
          and raw(tip["finalizedRoot"]) == root, "unconfirmed root")
    check(record == epoch.to_bytes(8, "big") + native.to_bytes(8, "big") + root + header + state,
          "wrong validator export")
    fields = [state[i:i + 32] for i in range(0, 576, 32)]
    day_root = ROSTERS[slot // 24 * 24]
    check(fields[1] == NETWORK and fields[12] == day_root == raw(roster["root"])
          and fields[17] == raw(SCHEDULE), "wrong source profile")
    check([int.from_bytes(w, "big") for w in fields[2:6]] == [19, height, native, epoch]
          and header[216:248] == keccak(state), "wrong source state")
    return keccak(encode(
        ["bytes32", "uint256", "address", "address"] + ["bytes32"] * 4
        + ["uint64", "bytes32", "uint64", "uint64", "bytes32"],
        [domain, chain, feed, app, NETWORK, raw(SCHEDULE), day_root, registry_root,
         epoch, root, height, native, keccak(state)]))


def verify(entries, keys, digest, shares):
    registry(entries, keys)
    weight, mask, sigs = 0, 0, []
    for i, sig in shares:
        check(type(i) is int and 0 <= i < 6 and (1 << i) > mask, "unordered or repeated seat")
        signature(keys[i], digest, sig)
        weight += entries[i]["weight"]
        mask |= 1 << i
        sigs.append(sig)
    check(3 * weight > 2 * sum(e["weight"] for e in entries), "insufficient weight")
    return mask, b"".join(sigs)


def reserve(path, digest):
    """Recover an identical test request. Stop on a conflict or incomplete write."""
    try:
        with path.open("xb") as f:
            f.write(digest)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        check(path.read_bytes() == digest, "conflicting or incomplete checkpoint journal")


def read_export(path, failed, timeout=180):
    # On Windows the final name may appear while the publishing process
    # still holds a rename handle. Never retry malformed evidence.
    deadline = monotonic() + timeout
    while True:
        if failed.exists():
            raise RuntimeError("validator run stopped")
        try:
            return json.loads(path.read_bytes())
        except (FileNotFoundError, PermissionError):
            if monotonic() >= deadline:
                raise
            sleep(.05)


def sign_final(source, records, index):
    """One shadow signer alongside one Validator process on this fixed replay."""
    identity = None
    for height in (12, 36, 46):
        path = source / f"final-{index}-{height}.json"
        failed = source.parent / "failed"
        while not source.is_dir() and not failed.exists():
            # Compilation precedes stream creation on a cold checkout.
            sleep(.05)
        export = read_export(path, failed)
        start = monotonic()
        record = raw(export["record"])
        check(record == (records / f"{height}.bin").read_bytes(), "replay mismatch")
        slot = height + 424
        row = follow(source, slot, 60)
        tip = follow(source, slot + 8, 60)
        node = agreement(source, tip, 60)[index]
        roster = follow(source, slot // 24 * 24, 60)["roster"]
        digest = message(record, row, tip, roster)
        if identity is None:
            identity = node["keyId"]
            public, dummy = key("r19-shadow-" + raw(identity).hex())
        check(identity == node["keyId"] == export["keyId"], "different signer")
        check(sum(e["keyId"] == identity and e["active"] for e in roster["entries"]) == 1,
              "missing active signer")
        reserve(source / f"reserved-{identity}-{height}", digest)
        sig = sign(dummy, digest)
        receipt = dict(id=identity, key=public.hex(), signature=sig.hex(), seconds=monotonic() - start)
        (source / f"share-{index}-{height}.json").write_text(json.dumps(receipt), encoding="ascii")


def collect(source, records, artifact, verifier, output):
    creation = json.loads(artifact.read_bytes())
    vectors, summary, calls = [], [], {}
    for height in (12, 36, 46):
        slot = height + 424
        row = follow(source, slot, 1)
        tip = follow(source, slot + 8, 1)
        roster = follow(source, slot // 24 * 24, 1)["roster"]
        entries = roster["entries"]
        nodes = agreement(source, tip, 1)
        check({n["keyId"] for n in nodes} == {e["keyId"] for e in entries}, "wrong duty holders")
        record = (records / f"{height}.bin").read_bytes()
        digest = message(record, row, tip, roster)
        replies = [json.loads((source / f"share-{i}-{height}.json").read_bytes()) for i in range(6)]
        by_id = {r["id"]: r for r in replies}
        check(set(by_id) == {e["keyId"] for e in entries}, "missing or duplicate signer")
        keys = [raw(by_id[e["keyId"]]["key"]) for e in entries]
        ids = registry(entries, keys)
        shares = [(i, raw(by_id[e["keyId"]]["signature"])) for i, e in enumerate(entries)]
        verify(entries, keys, digest, shares)
        for i, sig in shares:
            vectors.append(dict(key=keys[i].hex(), message=digest.hex(), signature=sig.hex()))
        mask, sigs = verify(entries, keys, digest, shares[:5])
        data = raw(calldata(creation, "constructor", ids, keys, mask, sigs))
        check(len(data) <= 49152, "oversize creation call")
        calls[height] = data
        summary.append(dict(height=height, root=row["root"], digest="0x" + digest.hex(),
                            bytes=len(data), slowestSignerSeconds=round(max(r["seconds"] for r in replies), 3)))
    path = output / "vectors.json"
    path.write_text(json.dumps(vectors), encoding="ascii")
    subprocess.run([verifier.resolve(strict=True), path], stdin=subprocess.DEVNULL, check=True, timeout=60)
    fixture = ROOT / "fixtures/r19/hash-checkpoint.abi"
    check(calls[12] == raw(creation["bytecode"]["object"]) + fixture.read_bytes(), "certificate fixture changed")
    for height, data in calls.items():
        (output / f"{height}.call").write_bytes(data)
    (output / "report.json").write_text(json.dumps(summary, indent=2), encoding="ascii")
    print(json.dumps(summary, indent=2))


def rehearse(validator, commit, records, artifact, verifier, output):
    output.mkdir(parents=True, exist_ok=False)
    source = output / "stream"
    with ProcessPoolExecutor(max_workers=6) as workers:
        tasks = [workers.submit(sign_final, source, records, i) for i in range(6)]
        try:
            subprocess.run([sys.executable, "-B", ROOT / "checked_schedule/run_record.py",
                            validator, commit, "--live", source], check=True, stdin=subprocess.DEVNULL)
            for task in tasks:
                task.result()
        except BaseException:
            (output / "failed").touch()
            raise
    collect(source, records, artifact, verifier, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path)
    parser.add_argument("commit")
    for name in ("records", "artifact", "verifier", "output"):
        parser.add_argument(name, type=Path)
    rehearse(**vars(parser.parse_args()))
