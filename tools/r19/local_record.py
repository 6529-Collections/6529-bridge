"""Read synthetic finalized evidence using the opt-in local Validator CLI.

Never open the data directory here. The installed client handles its local
authorization and verifies native membership or absence. This reader checks
the response binding and all positive openings. It cannot prove remote finality.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
import subprocess
from threading import Lock
import time

from reader.codec import array, blob, check, fields, parse, uint
from .validator_window import FINALITY, Record, parse_record, past

META = bytes.fromhex("0001")


@dataclass(frozen=True)
class Snapshot:
    block: Record
    record: bytes
    proofs: tuple[tuple[bytes, bytes, bytes | None], ...]


def requested(keys):
    check(type(keys) is tuple and 1 <= len(keys) <= 4 and
          all(type(k) is bytes and 2 <= len(k) <= 128 for k in keys)
          and len(set(keys)) == len(keys), "expected one to four distinct state keys")


def decode_bundle(data, keys, network):
    requested(keys)
    value = parse(data)
    fields(value, "record proofs")
    raw = blob(value["record"], None, limit=1242)
    block = parse_record(raw, network)
    rows = array(value["proofs"], len(keys), len(keys))
    out = []
    for key, row in zip(keys, rows, strict=True):
        fields(row, "key stateProof member")
        check(blob(row["key"], len(key)) == key and type(row["member"]) is bool, "wrong response")
        proof = blob(row["stateProof"], None, limit=24000)
        # CE v1: 458-byte prefix and 45 bytes of tree binding before the key.
        check(len(proof) >= 544 + len(key) and proof[:6] == bytes.fromhex("411400010001")
              and proof[6:38] == block.fields and proof[38:70] == block.network
              and proof[499:503] == len(key).to_bytes(4, "big") and proof[503:503 + len(key)] == key
              and proof[503 + len(key)] == int(row["member"]), "inconsistent response")
        opened = block.value(key, proof) if row["member"] else None
        out.append((key, proof, opened))
    return Snapshot(block, raw, tuple(out))


def day_keys(day, wallet):
    check(type(wallet) is bytes and len(wallet) == 20 and any(wallet), "wrong wallet")
    if not uint(day, 32):
        return FINALITY, META
    return FINALITY, META, b"\x0d\x03" + day.to_bytes(4, "big"), b"\x0c\x12" + bytes(12) + wallet


def nic_keys(wallet, principal):
    check(type(wallet) is bytes and len(wallet) == 20 and any(wallet)
          and type(principal) is bytes and len(principal) == 32 and any(principal), "wrong identity")
    return (FINALITY, b"\x01\x02" + wallet, b"\x01\x01" + principal,
            b"\x07\x04\x01" + principal + b"\x02" + bytes(32))


def local_call(client, directory):
    path = Path(client).resolve(strict=True)
    check(path.is_file(), "expected the local Validator binary")

    def read(keys, timeout):
        command = [path, "chain", "finalized-record", "--data-dir", directory, "--json"]
        for key in keys:
            command.extend(("--proof-key", "0x" + key.hex()))
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        if result.returncode == 3 and not result.stdout:
            return None
        check(result.returncode == 0, "local read disabled or invalid")
        return result.stdout

    return read


class LocalReader:
    """Share one instance per node. Keep the minimum interval across all callers."""

    def __init__(self, network, read, clock=time.monotonic, sleep=time.sleep):
        check(type(network) is bytes and len(network) == 32 and any(network), "missing network")
        self.network, self._read = network, read
        self._clock, self._sleep, self._lock = clock, sleep, Lock()
        self._ready = 0.0

    def _next(self, keys, deadline):
        requested(keys)
        remaining = deadline - self._clock()
        if remaining <= 0 or not self._lock.acquire(timeout=remaining):
            raise TimeoutError("local read deadline")
        try:
            while self._clock() < self._ready:
                if self._ready >= deadline:
                    raise TimeoutError("local read interval")
                self._sleep(max(0, self._ready - self._clock()))
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise TimeoutError("local read deadline")
            try:
                result = self._read(keys, min(remaining, 10.0))
            finally:
                self._ready = self._clock() + 1.25
        finally:
            self._lock.release()
        if self._clock() >= deadline:
            raise TimeoutError("late local read")
        return decode_bundle(result, keys, self.network) if result is not None else None

    def _deadline(self, timeout, epoch):
        check(1 <= uint(timeout) <= 180, "timeout in seconds")
        if epoch is not None:
            check(uint(epoch) > 0, "expected positive epoch")
        return self._clock() + timeout

    def _capture(self, keys, deadline, epoch):
        while self._clock() < deadline:
            snap = self._next(keys, deadline)
            if snap is None or (epoch and snap.block.epoch < epoch):
                continue
            check(epoch is None or snap.block.epoch == epoch, "missed checkpoint")
            return snap
        raise TimeoutError("no finalized snapshot")

    def capture(self, keys, *, timeout=15, epoch=None):
        return self._capture(keys, self._deadline(timeout, epoch), epoch)

    def day(self, wallet, *, known_day=0, timeout=15, epoch=None):
        deadline = self._deadline(timeout, epoch)
        while self._clock() < deadline:
            snap = self._capture(day_keys(known_day, wallet), deadline, epoch)
            meta = snap.proofs[1][2]
            if meta is None:
                raise LookupError("no applied day")
            check(len(meta) == 4, "unexpected Meta")
            applied = int.from_bytes(meta, "big")
            if not applied:
                raise LookupError("no applied day")
            if applied != known_day:
                known_day = applied
                continue
            if any(v is None for _, _, v in snap.proofs):
                raise LookupError("required record absent")
            return snap
        raise TimeoutError("no matching day")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("network", help="pinned devnet network ID with 0x prefix")
    parser.add_argument("wallet", help="synthetic validator account with 0x prefix")
    parser.add_argument("--epoch", type=int)
    parser.add_argument("--day", type=int, default=0, help="last observed day to speed up the first query")
    parser.add_argument("--principal", help="request NIC instead of the applied day")
    args = parser.parse_args()
    client = LocalReader(blob(args.network), local_call(args.client, args.directory))
    wallet = blob(args.wallet, 20)
    if args.principal:
        snap = client.capture(nic_keys(wallet, blob(args.principal)), epoch=args.epoch)
    else:
        snap = client.day(wallet, known_day=args.day, epoch=args.epoch)
    if any(value is None for _, _, value in snap.proofs):
        raise LookupError("incomplete local evidence")
    block = snap.block
    prior, _ = past(block, snap.proofs[0][1])
    print("Local checkpoint", block.epoch, "height", block.height, "rule", block.rule, "root", block.root.hex())
    print("Previous finalized epoch in that block", prior)


if __name__ == "__main__":
    main()
