"""Seven one-signer votes from the checked-in six-key fixture for the offline smoke test."""

from hashlib import sha256

from eth_abi import decode

from finality.codec import check, h, hx, number
from tools.r19 import native_fixture, scale_roster
from tools.r19.sepolia import ROOT

SOURCE = ROOT / "fixtures/r19/native-votes.abi"
SHA = "b8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2"


def _mix(frame):
    block = frame[0]
    body = 422 + 25 * number(block[322:326])
    return block[body+114:body+146]


def load():
    data = SOURCE.read_bytes()
    check(sha256(data).hexdigest() == SHA, "different six-key sample")
    initial, entries, _, frames, _ = decode(native_fixture.TYPES, data)
    rows = [dict(account=hx(a), active=active, first=first, keyId=hx(k),
                 pubkey=hx(pk), uncompressed=hx(full), weight=weight)
            for a, active, first, k, pk, full, weight in entries]
    root, packed, levels = scale_roster.tree(rows)
    network = initial[-1][0]
    check(root == initial[-1][11] and len(rows) == 6, "different sample roster")
    profile = scale_roster.Profile(network, root, dict(day=scale_roster.DAY, entries=rows), packed, levels)
    # These block positions include one skipped slot before duty 63.
    mixes = {7: _mix(frames[46]), 8: _mix(frames[54])}
    by_slot = {number(f[0][44:52]): f for f in frames}
    ballots = {}
    for slot in (63, 65, 66, 67, 69, 70, 71):
        frame = by_slot[slot+1]
        item = frame[0][-256:]
        indices = scale_roster.duty(profile, slot, mixes[slot//8])
        check(len(indices) == number(item[158:160]) == len(frame[4]) == 1, "different sample duty")
        head, source, target = item[8:40], item[48:80], item[88:120]
        source_epoch = number(item[40:48])
        digest = h("ChainVote.v1", network, slot, head, source_epoch, source, slot//8, target, root)
        vote = dict(slot=slot, day=scale_roster.DAY, head=hx(head), sourceEpoch=source_epoch,
                    sourceRoot=hx(source), targetEpoch=number(item[80:88]), targetRoot=hx(target),
                    rosterRoot=hx(item[120:152]), digest=hx(digest), committees=number(item[152:154]),
                    counts=[1], committeeIndices=indices, keyIndices=indices, keyIds=[rows[indices[0]]["keyId"]],
                    signature=hx(item[-96:]), uncompressed=hx(frame[4][0]), encoded=hx(item))
        ballots[slot] = dict(slot=slot+1, day=scale_roster.DAY, rule=1, network=hx(network), votes=[vote])
    return profile, mixes, ballots
