"""Pack the frozen native SHS trial, including the authenticated BLS cutover.

The relay receives proposal and included duty bytes. It reconstructs the vote,
proposal, history and epoch transition, and compares the realized finality
opening. The NIC proof is separate application input, never a consensus vote.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import blob, check, num, parse
from . import native_relay as wire
from .shs_frontier import PREFIX, compare_suffix, frontier
from .shs_prefix import LAYOUT, save

PRIOR = f"({wire.STATE},bytes32)"
FRAME = f"({wire.STATE},uint32,bytes32,bytes,bytes,uint32,bytes,bytes)"
BUNDLE = [PRIOR + "[4]", "bytes32[]", FRAME + "[]", "bytes"]
PRINCIPAL = h("DerivedId.v1", b"6529-shs-nic-v01" + bytes(16), 0, 0x0101)
NIC = bytes.fromhex("070401") + PRINCIPAL + b"\x02" + bytes(32)


def unpack(packed):
    pos, words = 0, []
    for width in [32, 4, 8, 8, 8] + [32] * 8 + [8] + [32] * 3:
        words.append(packed[pos:pos + width].rjust(32, b"\x00"))
        pos += width
    check(pos == len(packed), "bad state fields")
    return decode([wire.STATE], b"".join(words))[0]


def prior(frames, slot, expected):
    body, state = frames[slot - 1][:2]
    end = 422 + 25 * num(body[322:326])
    hdr = body[4:end]
    check(hdr[:4] == bytes.fromhex("41010001") and num(hdr[40:48]) == num(hdr[48:56]) == slot == state[2],
          "different parent clock")
    fields = h("BlockHeaderFields.v1", hdr[4:36], num(hdr[36:40]), slot, slot, hdr[56:88], hdr[88:120],
               keccak(hdr[120:216]), hdr[248:280], hdr[280:312], num(hdr[312:316]), num(hdr[316:318]),
               keccak(hdr[318:-96]))
    check(h("BlockRoot.v1", 1, hdr[216:248], fields) == blob(expected), "different BLS target")
    return state, fields


def frame(row):
    proofs = row["proofs"]
    state = unpack(blob(proofs["state_fields"], 420))
    digest = keccak(encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state]))
    check(digest == blob(proofs["state_commitment"]), "wrong state commitment")
    check(h("BlockRoot.v1", 1, digest, blob(row["header_fields_hash"])) == blob(row["root"]), "wrong SHS block")
    check(proofs["finality"]["key"] == "0x0c1a" and proofs["finality"]["member"] is True, "missing finality")
    check(proofs["nic"]["member"] and blob(proofs["nic"]["key"], len(NIC)) == NIC, "different NIC subject")
    index, vote = 0, b""
    if row["votes"]:
        item, = row["votes"]
        index, vote = item["index"], blob(item["duty"]["signature"], 2264)
        check(item["slot"] + 1 == row["slot"] and item["slot"] >= 288, "unsupported voting window")
    return (state, row["proposer_index"], blob(row["opening"]), blob(row["proposal"]["signature"], 2264),
            blob(row["randao"]["signature"], 2264), index, vote, blob(proofs["finality"]["state_proof"], None))


def package(accepted, data, prefix, *, registered=False):
    start = frontier(accepted, prefix, registered=registered)
    compare_suffix(start, data, registered=registered)
    suffix = parse(data)
    frames = decode(LAYOUT, prefix)[-1]
    previous = [prior(frames, e * 8, accepted["targets"][str(e)]) for e in (33, 34, 35)]
    previous.append(prior(frames, 287, accepted["parent"]["root"]))
    rows = suffix["blocks"]
    batch = [frame(b) for b in rows]
    check(sum(1 for row in batch if row[6]) == 29, "unexpected participation")
    check(rows[8]["root"] == suffix["E"]["root"] == rows[24]["after"]["finalized"]["root"], "different E")
    check(rows[24]["root"] == suffix["T"]["root"] == rows[40]["after"]["finalized"]["root"], "different T")
    claim = blob(rows[8]["proofs"]["nic"]["state_proof"], None)
    return encode(BUNDLE, [previous, start[-1], batch, claim])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("accepted", type=Path)
    parser.add_argument("suffix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bundle = package(parse(args.accepted.read_bytes()), args.suffix.read_bytes(), PREFIX.read_bytes())
    save(args.output, bundle)
    print("SHS 01", len(bundle), "bytes, SHA256", sha256(bundle).hexdigest())
