"""Offline, synthetic leanVM voting exercise. Run prepare, prove and check separately.

Save the roster pin and duty printed before signing. The checker needs those
trusted inputs, the ordered public roster and the packet. It does not read
signatures, authorize a roster, establish finality or run an EVM verifier.
"""

import argparse
from contextlib import ExitStack, closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
from struct import Struct
from tempfile import TemporaryDirectory

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.proof_size import floor
from tools.r19.sync_signer import LeanReference, TrialSigner
from .lean_roster import BATCH, clock, elapsed, prove, verify_proof

SEAT = Struct(">32s40sQ")  # ID, public key, weight
ROSTER = b"6529.lab.weighted.roster.v1"
DUTY = b"6529.lab.weighted.vote.v1"
LIMIT = 13796
SIZE = 2264


def root(data):
    return keccak(ROSTER + data)


def message(pin, duty):
    check(len(pin) == 32 and len(duty) == 8, "invalid lab duty")
    return duty + keccak(DUTY + pin + duty)


def decode(data, pin):
    check(0 < len(data) <= LIMIT * SEAT.size and len(data) % SEAT.size == 0, "wrong roster length")
    check(root(data) == pin, "untrusted roster")
    rows = list(SEAT.iter_unpack(data))
    previous, keys = bytes(32), set()
    for seat, key, weight in rows:
        check(seat > previous and any(key) and key not in keys and weight > 0, "invalid roster entry")
        previous = seat
        keys.add(key)
    return rows


@dataclass(frozen=True)
class Votes:
    keys: tuple[bytes, ...]
    signed: int
    total: int

    def require_quorum(self):
        check(3 * self.signed > 2 * self.total, "insufficient eligible weight")


def selected(bitmap, i):
    return bitmap[i // 8] & (1 << (i % 8))


def votes(rows, bitmap):
    """Seat zero is the low bit of byte zero. Count every eligible seat."""
    check(len(bitmap) == (len(rows) + 7) // 8 and int.from_bytes(bitmap, "little") >> len(rows) == 0,
          "invalid bitmap length or padding")
    chosen = [(k, w) for i, (_, k, w) in enumerate(rows) if selected(bitmap, i)]
    return Votes(tuple(k for k, _ in chosen), sum(w for _, w in chosen), sum(w for _, _, w in rows))


def masks(count):
    """Alternating weights 2 and 1. All heavy seats tie. Add the last light seat."""
    check(2 <= count <= LIMIT and count % 2 == 0, "expected an even lab roster")
    tie = bytearray((count + 7) // 8)
    for i in range(0, count, 2):
        tie[i // 8] |= 1 << (i % 8)
    passing = tie.copy()
    passing[-1] |= 1 << ((count - 1) % 8)
    return bytes(tie), bytes(passing)


def prepare(directory, count):
    tie, bitmap = masks(count)
    directory.mkdir()
    before = clock()
    reference = LeanReference()
    with TemporaryDirectory(dir=directory) as temp, ExitStack() as stack:
        signers = [stack.enter_context(closing(TrialSigner(reference, 0, 0, Path(temp) / str(i))))
                   for i in range(count)]
        data = b"".join(SEAT.pack((i + 1).to_bytes(32, "big"), s.public_key, 2 - i % 2)
                        for i, s in enumerate(signers))
        pin, duty = root(data), os.urandom(8)
        rows = decode(data, pin)
        equal, quorum = votes(rows, tie), votes(rows, bitmap)
        check(3 * equal.signed == 2 * equal.total and quorum.signed == equal.signed + 1, "wrong boundary")
        quorum.require_quorum()
        (directory / "roster.bin").write_bytes(data)
        print(json.dumps(dict(pin=pin.hex(), duty=duty.hex())), flush=True)
        ready = clock()
        msg = message(pin, duty)
        raw = b"".join(s.sign(0, msg) for i, s in enumerate(signers) if selected(bitmap, i))
        check(reference.accepted == len(quorum.keys), "incomplete voting set")
        (directory / "votes.bin").write_bytes(bitmap + raw)
    return dict(seats=count, roster_bytes=len(data), equality=equal.signed, total=equal.total,
                signed=quorum.signed, claims=len(quorum.keys), bitmap_bytes=len(bitmap),
                signature_bytes=len(raw), setup=elapsed(before, ready), sign_and_retire=elapsed(ready, clock()))


def split(rows, payload):
    end = (len(rows) + 7) // 8
    bitmap = payload[:end]
    quorum = votes(rows, bitmap)
    quorum.require_quorum()
    return quorum, bitmap, payload[end:]


def inputs(directory, pin, duty):
    rows = decode((directory / "roster.bin").read_bytes(), pin)
    quorum, bitmap, raw = split(rows, (directory / "votes.bin").read_bytes())
    msg = message(pin, duty)
    check(len(raw) == len(quorum.keys) * SIZE, "wrong signature count")
    signatures = []
    for i, key in enumerate(quorum.keys):
        sig = raw[i * SIZE:(i + 1) * SIZE]
        check(sig[:4] == bytes(4), "wrong lab leaf")
        signatures.append((key, msg, sig))
    return msg, bitmap, raw, signatures


def direct(directory, pin, duty):
    """Measure a separate checker supplied with the raw public votes instead of a proof."""
    before = clock()
    reference = LeanReference()
    _, _, _, signatures = inputs(directory, pin, duty)
    ready = clock()
    for key, msg, sig in signatures:
        check(reference.verify(key, msg, sig), "different individual vote")
    done = clock()
    return dict(individuals=reference.accepted, load_and_quorum=elapsed(before, ready),
                verify_individuals=elapsed(ready, done))


def build(directory, pin, duty, packet):
    before = clock()
    binding = LeanReference().binding
    binding.setup(2)
    binding.set_low_memory(True)
    msg, bitmap, raw, signatures = inputs(directory, pin, duty)
    ready = clock()
    proof, children = prove(binding, signatures, BATCH)
    proved = clock()
    data = pin + msg + bitmap + proof
    with packet.open("xb") as out:
        out.write(data)
    return dict(binding=binding.__version__, protocol=binding.PROTOCOL_VERSION,
                child_proofs=children, setup=elapsed(before, ready), prove_and_encode=elapsed(ready, proved),
                proof_bytes=len(proof), packet_bytes=len(data), packet_floor=floor(data),
                signature_floor=floor(raw), proof_floor=floor(proof))


def verify(binding, data, pin, duty, packet):
    rows = decode(data, pin)
    msg = message(pin, duty)
    check(packet[:72] == pin + msg, "wrong roster or duty")
    quorum, _, proof = split(rows, packet[72:])
    verify_proof(binding, proof, quorum.keys, msg)
    return quorum


def independent(directory, pin, duty, packet):
    """Run in a fresh process. The first check includes lazy native initialization."""
    before = clock()
    binding = LeanReference().binding
    roster = (directory / "roster.bin").read_bytes()
    data = packet.read_bytes()
    ready = clock()
    quorum = verify(binding, roster, pin, duty, data)
    cold = clock()
    again = verify(binding, roster, pin, duty, data)
    done = clock()
    check(again == quorum, "different verification result")
    return dict(signed=quorum.signed, total=quorum.total, claims=len(quorum.keys),
                load=elapsed(before, ready), first_check=elapsed(ready, cold), repeat_check=elapsed(cold, done))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    create = sub.add_parser("prepare", help="Make a fresh synthetic roster and public votes")
    create.add_argument("directory", type=Path, help="New directory in a private workspace")
    create.add_argument("count", type=int, choices=(6, LIMIT))
    for action in ("direct", "prove", "check"):
        command = sub.add_parser(action)
        command.add_argument("directory", type=Path)
        command.add_argument("pin", type=bytes.fromhex, help="Trusted roster digest in hex")
        command.add_argument("duty", type=bytes.fromhex, help="Expected eight-byte duty in hex")
        if action != "direct":
            command.add_argument("packet", type=Path, help="New packet for prove, existing packet for check")
    args = parser.parse_args()
    if args.mode == "prepare":
        result = prepare(args.directory, args.count)
    elif args.mode == "direct":
        result = direct(args.directory, args.pin, args.duty)
    else:
        run = build if args.mode == "prove" else independent
        result = run(args.directory, args.pin, args.duty, args.packet)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
