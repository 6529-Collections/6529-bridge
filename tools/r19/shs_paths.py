"""NativeHistory v1 openings for the contiguous, idle BLS and SHS trial.

The caller authenticates the prefix, signatures, roster and destination state.
A history path alone proves neither finality nor execution of any transaction.
"""

from dataclasses import dataclass
from struct import unpack

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import blob, check, num, uint
from . import native_relay as wire
from . import shs_frames
from .shs_frontier import EMPTY, append, idle_context, native


@dataclass(frozen=True)
class _Paths:
    contexts: tuple
    peaks: tuple
    histories: tuple

    def frontier(self, e):
        """Return a fresh, largest-subtree-first list of the occupied peaks."""
        check(uint(e) < len(self.peaks), "unknown frontier height")
        return list(self.peaks[e])

    def path(self, a, e):
        """Open height a+1 in E, or return the exact non-advancing identity."""
        check(uint(a) <= uint(e) < len(self.peaks), "invalid history interval")
        if a == e:
            return b"\x01\x00"
        # Genesis has no leaf. The successor of A has zero-based index a.
        nodes = [h("TxHistoryLeaf.v2", i, num(c[8:16]), keccak(c), EMPTY, 0)
                 for i, c in enumerate(self.contexts[:e], 1)]
        at, siblings = a, []
        while len(nodes) > 1:
            if (at ^ 1) < len(nodes):
                siblings.append(nodes[at ^ 1])
            pairs = [h("MerkleNode.v1", nodes[i], nodes[i + 1]) for i in range(0, len(nodes) - 1, 2)]
            if len(nodes) & 1:  # Promote the unpaired tail without a sibling.
                pairs.append(nodes[-1])
            nodes, at = pairs, at // 2
        check(h("TxHistory.v2", e, nodes[0]) == self.histories[e], "different path root")
        return b"\x01\x01" + self.contexts[a] + EMPTY + bytes(4) + bytes([len(siblings)]) + b"".join(siblings)


def _header(header, state, context, size, commitment):
    height = state[2]
    check(header[:4] == bytes.fromhex("41010001") and header[4:36] == state[0]
          and num(header[36:40]) == state[1] and num(header[40:48]) == num(header[48:56]) == height
          and header[56:120] == context[32:96] and header[216:248] == commitment
          and num(header[312:316]) == size and len(header) == 418 + 25 * num(header[318:322]),
          "different header or state")
    return h("BlockHeaderFields.v1", state[0], state[1], height, height, header[56:88], header[88:120],
             keccak(header[120:216]), header[248:280], header[280:312], size, num(header[316:318]),
             keccak(header[318:-96]))


def build(frames, rows):
    """Check every history commitment from height one through the last SHS row."""
    check(frames, "missing prefix")
    network = frames[0][1][0]
    parent = frames[0][0][60:92]
    contexts, peaks, snapshots, histories = [], [], [()], [None]

    def record(state, context):
        height = len(contexts) + 1
        slot, time, epoch, _, rule = unpack(">QQQII", context[:32])
        check(slot == height and state[:5] == (network, rule, height, time, epoch), "different state clock")
        check(context[32:64] == parent, "different parent")
        history = append(peaks, height, context)
        check(history == state[15], "different transaction history")
        contexts.append(context)
        snapshots.append(tuple(peaks))
        histories.append(history)
        return keccak(encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state]))

    for block, state, _, _, _, txs in frames:
        check(not txs and block[:4] == bytes.fromhex("41030001"), "expected idle prefix block")
        end = 422 + 25 * num(block[322:326])
        context = idle_context(block[end:])
        digest = record(state, context)
        fields = _header(block[4:end], state, context, len(block) - end, digest)
        parent = h("BlockRoot.v1", 1, digest, fields)

    for row in rows:
        proofs = row["proofs"]
        state = shs_frames.unpack(blob(proofs["state_fields"], 420))
        context = blob(row["context"], 128)
        check(blob(row["parent"]) == parent, "different SHS parent")
        clock = tuple(uint(row[k]) for k in ("slot", "time_ms", "epoch", "day", "rule"))
        check(clock == unpack(">QQQII", context[:32]) and uint(row["height"]) == state[2]
              and blob(row["proposer_id"]) == context[64:96] and blob(row["mix"]) == context[96:],
              "different SHS context")
        digest = record(state, context)
        check(digest == blob(proofs["state_commitment"]) and state[15] == blob(row["history"])
              and native(state[2], peaks) == blob(row["history_frontier"], None), "different SHS history")
        fields = blob(row["header_fields_hash"])
        # A compact projection can omit both raw envelopes. The committed
        # idle leaf still binds the full context, empty TXS root and count.
        if "body" in row or "header" in row:
            check("body" in row and "header" in row, "incomplete SHS envelope")
            body = blob(row["body"], None)
            check(idle_context(body) == context, "different SHS body context")
            check(_header(blob(row["header"], None), state, context, len(body), digest) == fields,
                  "different SHS header")
        parent = h("BlockRoot.v1", 1, digest, fields)
        check(parent == blob(row["root"]), "different SHS root")
    return _Paths(tuple(contexts), tuple(snapshots), tuple(histories))
