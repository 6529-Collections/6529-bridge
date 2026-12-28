"""Replay a second Sepolia committee rotation and compare a historical observation.

The offline witness is gzip-compressed RLP of the JSON Gloas finality
update, JSON Amsterdam execution header and twelve ordered trie paths.
The two storage snapshots establish no intervening history or freshness.
"""

from dataclasses import dataclass
import gzip
import json

from . import _unique, sepolia_rotation as rotation, sepolia_status as pilot
from .beacon import require, uint
from .receipts import _rlp
from .sepolia import FinalizedBlock

AS_OF_SLOT = 11_862_101  # Local capture clock, independent of the update.
FILE = rotation.FIXTURES / "period-1448.rlp.gz"


@dataclass(frozen=True)
class Observation:
    head: FinalizedBlock
    attested: int
    signature: int
    participants: int
    source_words: tuple[bytes, ...]
    digest: bytes


def _load():
    with gzip.open(FILE) as source:
        raw = source.read(65_537)
    require(len(raw) <= 65_536, "oversized second rotation proof")
    data = _rlp(raw)
    require(type(data) is list and len(data) == 3 and all(type(x) is bytes for x in data[:2]),
            "second rotation proof shape")
    update, header = (json.loads(x.decode("utf8"), object_pairs_hook=_unique) for x in data[:2])
    return update, header, data[2]


def _compare(head, paths, prior):
    require(head.block_number > prior.head.block_number and head.slot > prior.head.slot
            and head.timestamp > prior.head.timestamp, "not a later snapshot")
    require(type(paths) is list and len(paths) == 12, "account and storage path count")
    words = pilot._storage(head.state_root, pilot.SOURCE, pilot.SOURCE_CODE, range(22, 31), paths[:10])
    digest, = pilot._storage(head.state_root, pilot.APP, pilot.APP_CODE, [0], paths[10:])
    require(words == prior.source_words and digest == prior.digest, "different stored observation")
    return words, digest


def _verify(update, header, paths):
    # The period 1447 update already authenticated the 1448 signing keys.
    # Neither the witness nor an RPC response supplies our trust anchor.
    store, head = rotation.verify_period_1448(update, header, current_slot=AS_OF_SLOT)
    require(store.next_keys is None, "expected finality only")
    words, digest = _compare(head, paths, pilot.verified())
    data = update["data"]
    bits = data["sync_aggregate"]["sync_committee_bits"]
    return Observation(head, uint(data["attested_header"]["beacon"]["slot"]),
                       uint(data["signature_slot"]), int(bits, 16).bit_count(), words, digest)


def verified():
    """Verify the saved period 1448 observation from the period 1446 bootstrap."""
    return _verify(*_load())


if __name__ == "__main__":
    result = verified()
    head = result.head
    print("Sepolia periods 1446 to 1448, finalized beacon slot", head.slot, "root", "0x" + head.root.hex())
    print("Attested", result.attested, "signature", result.signature, "participants", result.participants)
    print("Execution slot", head.execution_slot, "block", head.block_number, "hash", "0x" + head.block_hash.hex())
    print("State root", "0x" + head.state_root.hex(), "timestamp", head.timestamp)
    print("Matched nine verifier words and the historical observer digest", "0x" + result.digest.hex())
