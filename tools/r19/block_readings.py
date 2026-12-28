"""Typed readings at a single block. Authenticate the block separately."""

from eth_abi import decode, encode

from identity.verify import n
from reader.codec import check
from .daily_wallet import OPENING, wallet_root
from .local_record import META, day_keys, nic_keys
from .sepolia import ROOT, raw
from .validator_window import COUNT, FRAME, START, duty, linked, pin

WALLET_READ = f"(address,bytes[3],{OPENING})"
NIC_READ = "(address,bytes[3])"
TYPES = {"tdh": WALLET_READ, "tdh-native": WALLET_READ, "nic": NIC_READ, "nic-native": NIC_READ}


def wallet_at(block, reading):
    wallet, proofs, opening = reading
    subject = raw(wallet)
    meta = block.value(META, proofs[0])
    check(len(meta) == 4 and n(meta), "missing day")
    day = n(meta)
    _, _, day_key, auth_key = day_keys(day, subject)
    d = block.value(day_key, proofs[1])
    check(len(d) == 280 and n(d[:8]) == day * 86400, "wrong boundary")
    check(opening[0][3] == 1 and wallet_root(subject, opening, n(d[120:124])) == d[88:120],
          "wrong wallet opening")
    auth = block.value(auth_key, proofs[2])
    check(len(auth) == 98 and auth[12:32] == subject, "wrong validator")
    return day, opening[0][2], opening[0][1], n(auth[78:82]), n(auth[70:78])


def nic_at(block, reading):
    wallet, proofs = reading
    subject = raw(wallet)
    check(block.rule in (6, 7), "wrong identity profile")
    binding = block.value(b"\x01\x02" + subject, proofs[0])
    check(len(binding) == 70, "wrong binding")
    principal = binding[:32]
    _, _, identity_key, rating_key = nic_keys(subject, principal)
    identity = block.value(identity_key, proofs[1])
    check(len(identity) >= 56 and identity[1] == 1, "inactive principal")
    rating = block.value(rating_key, proofs[2])
    check(len(rating) == 24, "missing NIC")
    return principal, int.from_bytes(rating[:16], "big", signed=True), n(rating[16:])


def inputs(metric, expected):
    """Validate the frame links and all openings. EVM replay checks both signature types."""
    check(metric in TYPES, "unknown history")
    base = ROOT / "fixtures/r19"
    frames_data = (base / f"block-{metric}.abi").read_bytes()
    readings_data = (base / f"block-{metric}-readings.abi").read_bytes()
    frame_types = [START, FRAME + f"[{COUNT}]"]
    reading_types = [TYPES[metric] + f"[{COUNT}]"]
    start, frames = decode(frame_types, frames_data)
    readings, = decode(reading_types, readings_data)
    check(pin(start) == expected and encode(frame_types, [start, frames]) == frames_data
          and encode(reading_types, [readings]) == readings_data, "unexpected history or encoding")
    rows = []
    previous, height = start[1], start[3]
    for i, (frame, reading) in enumerate(zip(frames, readings, strict=True)):
        block, _ = duty(start, previous, i, frame[0])
        linked(previous, block, frame[4])
        check(block.height > height and reading[0] == readings[0][0], "wrong history or subject")
        value = (nic_at if TYPES[metric] == NIC_READ else wallet_at)(block, reading)
        rows.append((block, frame, reading, value))
        previous, height = block.root, block.height
    return start, rows
