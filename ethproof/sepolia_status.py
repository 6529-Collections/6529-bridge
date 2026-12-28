"""Offline historical Sepolia proof of one synthetic 6529chain status.

Start from the existing period 1446 trust root. The extra gzip witness is
RLP([Gloas update JSON, descending execution headers, unique nodes, paths]).
Paths index nodes in first-use order. For each call they open the signed
transaction, receipt and previous receipt. The remaining paths open the
source account and slots 22..30, then the observer and slot 0.

Assume valid Ethereum execution. The synthetic starting point, helper and
contract code hashes are pinned independently of the witness. Matching a
signed example and its stored result does not authorize a live source or
establish freshness, wallet control, asset rights or observation time.
"""

from dataclasses import dataclass
import gzip
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx, root, verify
from identity.verify import member
from reader.codec import num, u, word
from reader.votes import Seat, native_roster_root
from tools.r19 import compact, native_relay, state_fixture, status_cost as status
from tools.r19.validator_window import parse_record
from . import _unique, sepolia, sepolia_receipts as receipts, sepolia_rotation as rotation
from .beacon import require
from .receipts import Log, _proof_value, _rlp
from .sepolia_storage import inclusion

AS_OF_SLOT = 11_859_681
FINAL_SLOT = 11_859_616
FINAL_ROOT = bytes.fromhex("a2b5a328c317fe9ffcc7feb305610aac8f88aef285f082961b8d3ace80d5c91b")
LAST = 12_397_772
HEAD = bytes.fromhex("d957334ebfca8cb732e7b5b147cbd4db1b4071efbf69430aa1876bd67f425593")
FILE = Path(__file__).with_name("sepolia-status") / "12397742-12397772.rlp.gz"
CALLS = (
    (12_397_742, 86, "7756c838c84f6a48f29eab08101ba23fae812d3a04fcfabbf692e4e4fd626ecf"),
    (12_397_749, 58, "0d16da8df28991cc02e08f737eb6de6658bf4bd2102490c56d272eac7c82a6f1"),
    (12_397_750, 81, "e481210e4bd4d02485d5e35fa2487fdd232a6464e08234588d861803e2f6b4ef"),
    (12_397_751, 79, "3f2ad4195f8659e25cdeb4c081bc0f4d6cfe2015d8d76741d0ebd86e43700120"),
)
HELPER = bytes.fromhex("904e956d5d29037a6e51e88f1fd0a9d756e26c49")
SOURCE = bytes.fromhex("ece6be5f0968ef4f3d585875b60f3118612406b9")
APP = bytes.fromhex("d8655465081a8644aeee43ab32f896334be688b5")
HELPER_CODE = bytes.fromhex("4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf")
SOURCE_CODE = bytes.fromhex("92842d166409a9a6c2ca0a89490328c00327488490abe0d4b12fb80d7996db0c")
APP_CODE = bytes.fromhex("694c796b860543d5e4c3b2214797286b9130a2a3dbb9ab7b20100d22a387ece1")
SOURCE_INIT = bytes.fromhex("96688817229eca01cf46866784f846ea8dfec5785f2d1f4ba843c55d898a9394")
APP_INIT = bytes.fromhex("d0b181c38a9b1b8b94e11a9b9104e69253aee83db7fe15319367a8831d8ba4c4")
EVIDENCE = "(bytes[2],bytes,bytes,bytes,(bytes,bytes,(bytes32,uint64,uint64,uint8),uint32,bytes32[]))"


@dataclass(frozen=True)
class Confirmed:
    head: sepolia.FinalizedBlock
    participants: int
    calls: tuple[receipts.Receipt, ...]
    source_words: tuple[bytes, ...]
    digest: bytes
    values: tuple


def _paths(nodes, paths):
    require(type(nodes) is list and 1 <= len(nodes) <= 256
            and all(type(n) is bytes and 0 < len(n) <= 65536 for n in nodes)
            and len(set(nodes)) == len(nodes), "node table")
    require(type(paths) is list and len(paths) == 24
            and all(type(p) is bytes and 1 <= len(p) <= 65 for p in paths), "path count or length")
    require(list(dict.fromkeys(b"".join(paths))) == list(range(len(nodes))), "node references")
    return [[nodes[i] for i in p] for p in paths]


def _load():
    with gzip.open(FILE) as stream:
        data = stream.read(180_001)
    require(len(data) <= 180_000, "oversized status witness")
    proof = _rlp(data)
    require(type(proof) is list and len(proof) == 4 and type(proof[0]) is bytes
            and len(proof[0]) <= 8192, "status witness shape")
    update, headers, nodes, paths = proof
    return json.loads(update.decode("utf8"), object_pairs_hook=_unique), headers, _paths(nodes, paths)


def _history(final, headers):
    require((final.slot, final.root, final.execution_hash) == (FINAL_SLOT, FINAL_ROOT, HEAD),
            "different finalized head")
    require(type(headers) is list and len(headers) == LAST - CALLS[0][0] + 1, "header count")
    history = {}
    expected, previous = final.execution_hash, final.slot
    for i, raw in enumerate(headers):
        require(type(raw) is bytes and keccak(raw) == expected, "parent hash")
        f = _rlp(raw)
        require(type(f) is list and len(f) == 23, "Amsterdam header")
        slot = receipts._number(f[22])
        require(receipts._number(f[8]) == LAST - i and slot < previous
                and receipts._number(f[11]) == sepolia.GENESIS_TIME + slot * 12, "header order")
        history[LAST - i] = f
        expected, previous = f[0], slot
    fields = history[LAST]
    head = sepolia.FinalizedBlock(final.slot, final.root, num(fields[22]), LAST, num(fields[11]),
                                 final.execution_hash, fields[3], fields[5])
    return head, history


def _calls(history, paths):
    require(len(paths) == 12, "transaction path count")
    calls, payloads = [], []
    for i, call in enumerate(CALLS):
        header = history[call[0]]
        triple = paths[3*i:3*i+3]
        # This verifies the same index in both tries, successful status
        # and the fee using cumulative gas from the preceding receipt.
        receipt = receipts._receipt(header, call, triple)
        tx = _proof_value(header[4], call[1], receipts._nodes(triple[0]))
        fields = _rlp(tx[1:])
        require(fields[5] == (APP if i == 3 else b"") and fields[6] == b"", "target or value")
        calls.append(receipt)
        payloads.append(fields[7])
    return tuple(calls), payloads


def _storage(root_hash, contract, code, slots, paths):
    require(len(paths) == len(slots) + 1, "storage path count")
    account = inclusion(root_hash, contract, receipts._nodes(paths[0]))
    require(type(account) is list and len(account) == 4 and len(account[2]) == 32 and account[3] == code,
            "account code hash")
    values = []
    for index, path in zip(slots, paths[1:], strict=True):
        value = inclusion(account[2], word(index), receipts._nodes(path))
        require(type(value) is bytes and 0 < len(value) <= 32 and value[0], "storage integer")
        values.append(value.rjust(32, b"\0"))
    return tuple(values)


def _payloads(payloads, start, initial, update, proof):
    helper, source, observer, record = payloads
    # Fixed 26-byte creation stub copies 0x2482 runtime bytes. We have
    # account proofs for source and observer, not for the helper itself.
    require(helper[:26] == bytes.fromhex("60808060405234601557612482908161001a8239f35b5f80fdfe")
            and len(helper[26:]) == 0x2482 and keccak(helper[26:]) == HELPER_CODE
            and compact.pin(start, initial, HELPER_CODE) == status.PIN, "helper or bootstrap")
    args = encode([native_relay.START, compact.POINT, "address"], [start, initial, HELPER])
    require(source.endswith(args) and keccak(source[:-len(args)]) == SOURCE_INIT
            and observer[-32:] == encode(["address"], [SOURCE]) and keccak(observer[:-32]) == APP_INIT,
            "creation code or constructor arguments")
    selector = keccak(f"record(bytes,{EVIDENCE})".encode())[:4]
    require(record == selector + encode(["bytes", EVIDENCE], [update, proof]), "different record call")


def _words(state):
    return encode(["bytes32", native_relay.STATE], [keccak(b"6529.State.v2"), state])


def _block(point):
    fields, state = point
    return h("BlockRoot.v1", 1, keccak(_words(state)), fields)


def _expected_storage(state, state_root):
    """Storage packing of CompactLink.accepted and NativeStatus.digest."""
    continuation = keccak(status.PIN + state[11] + state[12] + word(state[13]) + state[16])
    epoch = state[4]
    clock = u(state[3]) + u(state[2]) + u(epoch * 8) + u(epoch)
    return (state[0], status.END, state_root, clock, word(state[1]), state[16], state[11], continuation, word(1))


def _duty_order(network, epoch, seed_mix, seats):
    # The six-seat trial has at most one member per slot. NativeRoster
    # consumes the four 64-bit words of each shuffle hash from the left.
    seed = h("ChainCommittees.v1", network, epoch, seed_mix)
    result = list(seats)
    for i in range(5):
        offset = (i % 4) * 8
        j = num(h("ChainShuffle.v1", seed, i // 4)[offset:offset+8]) % (6 - i)
        result[5-i], result[j] = result[j], result[5-i]
    return result


def _signed(frame, expected, previous, slot, seats):
    """Check this idle fixture's signed proposal and exact zero-or-one vote body."""
    block, state, _, _, votes, txs = frame
    end = 422 + 25 * num(block[322:326])
    header, body = block[4:end], block[end:]
    require(not txs and len(votes) <= 1 and block[:4] == bytes.fromhex("41030001")
            and header[56:88] == previous and header[312:318] == u(len(body), 4) + u(1, 2),
            "signed branch")
    payload = u(slot // 8) + u(state[3]) + expected + header + _words(state)
    rec = parse_record(payload, state[0])
    require(rec.slot == slot and rec.height == slot - 1 and rec.rule == 7, "signed clock")
    key = next((s.public for s in seats if s.key == rec.proposer), None)
    require(key is not None, "proposal key")
    signer = [dict(pubkey=hx(key))]
    verify(signer, h("ChainProposal.v1", rec.network, slot, rec.root), rec.signature)
    verify(signer, h("ChainRandao.v1", rec.network, rec.epoch), header[120:216])
    parts = [(1, body[18:146])]
    if votes:
        parts.append((3, body[156:]))
    encoded = bytes.fromhex("41020001") + u(len(parts), 4)
    leaves = []
    for kind, item in parts:
        encoded += u(kind, 2) + u(1, 4) + u(len(item), 4) + item
        section = root("BodySection.v1", [h("BodyItem.v1", kind, keccak(item))])
        leaves.append(h("BodySectionLeaf.v1", kind, section))
    require(body == encoded and header[248:280] == root("BodyRoot.v1", leaves), "signed body")
    return rec, body[156:]


def _support(link):
    """Cross-check this specific signed example, not a general native fork choice."""
    selected, parent, _, rows, _, proofs, frames = link
    network, roster = selected[1][0], selected[1][11]
    seats = [Seat(k, a, pk, w, first, active) for a, active, first, k, pk, _, w in rows]
    require(len(seats) == 6 and all(s.active and not s.first and s.key == h("KeyId.v1", 4, keccak(s.public))
                                    for s in seats) and native_roster_root(seats, 20752) == roster,
            "different native roster")
    packed = _words(parent[1])
    words = tuple(packed[i:i+32] for i in range(0, len(packed), 32))

    def opening(i, family, epoch):
        return member(hx(proofs[i]), parent[0], words, u(family, 2) + u(epoch))

    require(len(frames) == 9 and len(proofs) == 14 and opening(1, 0x0c18, 232) == status.END,
            "different realized target")
    orders = {e: _duty_order(network, e, opening(i, 0x0c11, e - 2), seats) for e, i in ((233, 4), (234, 5))}
    # Each next proposal names its predecessor. The terminal proof supplies
    # the last fields hash, checked against the signed header by parse_record.
    previous = _block(parent)
    tip = _block((proofs[8][6:38], frames[-1][1]))
    roots = [f[0][60:92] for f in frames[1:]] + [tip]
    targets = (status.END, opening(2, 0x0c18, 233), roots[0])
    weight = 0
    total = sum(s.weight for s in seats)
    for slot, (frame, current) in enumerate(zip(frames, roots, strict=True), 1872):
        rec, vote = _signed(frame, current, previous, slot, seats)
        require(rec.network == network and frame[1][11] == roster, "different voting domain")
        if slot == 1872:
            realized = rec.value(b"\x0c\x1a", proofs[7])
            require(len(realized) == 145 and realized[81:121] == u(232) + status.END, "wrong realization")
        if slot == 1880:
            # This last block's late vote enters after the justification event.
            justified = weight
            terminal = rec.value(b"\x0c\x1a", proofs[8])
            require(len(terminal) == 145 and terminal[41:81] == u(234) + roots[0], "wrong justification")
        duty = slot - 1
        epoch, offset = divmod(duty, 8)
        index = 6 * offset // 8
        if index < 6 * (offset + 1) // 8:
            signer = orders[epoch][index]
            source, target = targets[epoch - 233], targets[epoch - 232]
            expected = u(duty) + previous + u(epoch - 1) + source + u(epoch) + target + roster
            require(len(vote) == 256 and vote[:160] == expected + u(1, 2) + u(1, 4) + u(1, 2), "wrong vote")
            message = h("ChainVote.v1", network, duty, previous, epoch - 1, source, epoch, target, roster)
            verify([dict(pubkey=hx(signer.public))], message, vote[160:])
            if epoch == 234:
                weight += signer.weight
        else:
            require(not vote, "unexpected vote")
        previous = current
    require(weight == num(terminal[121:129]) == total and 3 * justified > 2 * total,
            "different participation")
    return _block(parent), roots[0], justified, total


def _outcome(payloads):
    start, initial, update, proof, state_root = status.inputs()
    _payloads(payloads, start, initial, update, proof)
    links, = decode([compact.LINK + "[]"], update)
    require(len(links) == 1 and encode([compact.LINK + "[]"], [links]) == update, "unexpected links")
    selected = links[0][0]
    state = selected[1]
    require(_block(initial) == status.BEFORE and _block(selected) == status.END and keccak(_words(state)) == state_root
            and state[0] == start[6][0] and state[11] == initial[1][11] and state[16] == start[4][6],
            "wrong checkpoint")
    # Verify the synthetic identity, ratings and daily wallet Merkle opening
    # against the exact signed fixture which supplied record() arguments.
    facts = state_fixture.verify((state_fixture.BASE / "prooflive.abi").read_bytes(), name="prooflive")
    values = (state_fixture.synthetic_person(1), facts["nic"], facts["rep"], facts["artRep"],
              facts["day"], facts["walletTDH"], facts["identityTDH"])
    require(values == status.VALUES, "different observation")
    parent, target, weight, total = _support(links[0])
    stored = status.digest(APP, SOURCE)
    authorized = Log(SOURCE, (keccak(b"Authorized(uint32,bytes32,bytes32)"), word(20752), state[11],
                              status.BEFORE), b"")
    events = (
        Log(SOURCE, (keccak(b"Realized(uint64,bytes32,bytes32,bytes32)"), word(232), status.END), parent + target),
        Log(SOURCE, (keccak(b"Justified(uint64,bytes32,uint64,uint64,uint64,uint64)"), word(234), target),
            word(weight) + word(total) * 2 + word(0)),
        Log(SOURCE, (keccak(b"Advanced(bytes32,uint64,bytes32,uint64)"), status.END, word(state[2])),
            state_root + word(state[3])),
        Log(APP, (keccak(f"Recorded(bytes32,bytes32,address,{status.OBS})".encode()), status.END, stored,
                  status.SUBJECT.rjust(32, b"\0")), encode([status.OBS], [values])),
    )
    return ((), (authorized,), (), events), _expected_storage(state, state_root), stored, values


def _verify(store, update, headers, paths):
    require(store.period == 1447 and len(paths) == 24, "wrong period or evidence")
    final = rotation.advance(store, update, current_slot=AS_OF_SLOT).head
    head, history = _history(final, headers)
    bits = update["data"]["sync_aggregate"]["sync_committee_bits"]
    participants = int(bits, 16).bit_count()
    calls, payloads = _calls(history, paths[:12])
    logs, words, digest, values = _outcome(payloads)
    require(tuple(c.logs for c in calls) == logs, "different receipt events")
    source = _storage(head.state_root, SOURCE, SOURCE_CODE, range(22, 31), paths[12:22])
    app = _storage(head.state_root, APP, APP_CODE, [0], paths[22:])
    require(source == words and app == (digest,), "stored result disagrees")
    return Confirmed(head, participants, calls, source, digest, values)


def verified():
    """Replay the pinned period transition and authenticate the four historical calls."""
    store, _ = rotation.replay()
    return _verify(store, *_load())


if __name__ == "__main__":
    result = verified()
    print("Sepolia finalized slot", result.head.slot, hx(result.head.root), result.participants, "participants")
    print("Execution block", result.head.block_number, hx(result.head.block_hash), "state", hx(result.head.state_root))
    for item in result.calls:
        print(item.block_number, item.transaction_index, hx(item.transaction_hash), item.gas_used, "gas",
              item.fee_wei, "wei")
    print(sum(c.gas_used for c in result.calls), "gas", sum(c.fee_wei for c in result.calls), "wei")
    print("Source slots 22..30 at", hx(SOURCE), "checkpoint", hx(result.source_words[1]))
    print("Observer slot 0 at", hx(APP), "digest", hx(result.digest))
    print("Synthetic principal", hx(result.values[0]), "NIC, REP, art REP, cycle, wallet TDH, identity TDH",
          *result.values[1:])
