"""Compare complete and weight-selected daily side data on fresh local test contracts."""

import argparse
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import daily_lane as lane, daily_lane_check as proof
from .certified_standing import FEED
from .daily_cost import ALL, artifact, chain, hx, send, smallest_quorum, subset
from .proof_size import amsterdam_floor
from .sepolia import ROOT, calldata, raw
from .sync_signer import reference


def measure(xmss, fixture, expected, initial, *, quorum):
    data = fixture.read_bytes()
    proof.verify(xmss, data, expected, initial)
    net, prior, ids, first, second, days, masks, batches, _ = decode(proof.TYPES, data)
    check(all(mask == ALL for mask in masks), "need all individual source votes")
    cursor = lane.start(net, ids, proof.FIRST, prior, initial)
    new = lane.enrollment(net, proof.FIRST + lane.TERM, ids, second)
    hashes = [keccak(encode([lane.DAY], [day])) for day in days]
    code = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    contract = artifact("DailyLane")
    updates = []
    with chain() as rpc:
        init = calldata(contract, "constructor", expected, net, prior, ids, initial, hashes, code)
        deployment = send(rpc, "create", init, FEED)
        for i, (day, votes) in enumerate(zip(days, batches, strict=True)):
            keys = first if i < lane.TERM else second
            next_root = new if i + 1 == lane.TERM else lane.ZERO
            mask = smallest_quorum(day[10]) if quorum else ALL
            selected = subset(votes, mask)
            cursor, receipt, _ = lane.accept(xmss, cursor, (net, ids, day), keys, next_root, mask, selected)
            body = calldata(contract, "submit", day, keys, next_root, mask, selected)
            bill = send(rpc, "accept", body, seat=int(i == lane.TERM))
            call = calldata(contract, "recordHash", day[0])
            value = rpc("eth_call", {"to": hx(FEED), "data": call}, "latest")
            check(raw(value) == keccak(receipt.encode()), "destination record mismatch")
            updates.append(dict(day=day[0], mask=mask, signatures=mask.bit_count(), weight=receipt.signed,
                                total=receipt.eligible, floor=amsterdam_floor(bill["size"]), **bill))
        last = rpc("eth_call", {"to": hx(FEED), "data": calldata(contract, "term")}, "latest")
        check(raw(last) == lane.ZERO, "term still active")
    return dict(quorum=quorum, updates=updates, setup=deployment,
                **{name: sum(row[name] for row in updates) for name in ("gas", "size", "signatures", "floor")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("pin", type=raw)
    parser.add_argument("enrollment", type=raw)
    parser.add_argument("--reference", type=Path, required=True)
    args = parser.parse_args()
    for mode in (False, True):
        print(json.dumps(measure(reference(args.reference), args.fixture, args.pin, args.enrollment, quorum=mode)))
