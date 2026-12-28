"""Fixed, independent encodings for the private Rule 20 SetRecord trial."""

from dataclasses import dataclass
from struct import Struct, pack

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check

NETWORK = keccak(keccak(b"6529.SystemAccount.v1") + keccak(b"NETWORK"))
RULES = pack(">6HQ", 2, 3, 1, 2, 1, 2, 604800000)
POLICY = keccak(keccak(b"6529.ProtocolRule.v1") + keccak(b"NETWORK") + keccak(RULES))
KIND = keccak(b"6529.SetRecord.v1")
TYPE = keccak(
    b"OutboundAuthorizeBody(uint64 destinationChainId,address receiver,bytes32 actionType,"
    b"bytes32 payloadHash,uint64 validFromMs,uint64 validUntilMs)"
)
LOCAL = 31337
DEST = bytes.fromhex("700b6a60ce7eaaea56f065753d8dcb9653dbad35")
RECORD = Struct(">4s32s32s32s32s32sQ20s32s32sQQQ")
SCHEMA = bytes.fromhex("16080001")


@dataclass(frozen=True)
class Action:
    network: bytes
    proposal: bytes
    payload: bytes
    issued: int
    start: int
    end: int

    @property
    def event_id(self):
        return keccak(b"6529.Outbound.v1" + self.network + NETWORK + self.proposal)

    @property
    def key(self):
        return SCHEMA[:2] + self.event_id

    @property
    def body_hash(self):
        return keccak(
            encode(
                [
                    "bytes32",
                    "uint64",
                    "address",
                    "bytes32",
                    "bytes32",
                    "uint64",
                    "uint64",
                ],
                [TYPE, LOCAL, DEST, KIND, keccak(self.payload), self.start, self.end],
            )
        )

    @property
    def value(self):
        for field in self.network, self.proposal, self.payload:
            check(type(field) is bytes and len(field) == 32 and any(field), "word")
        check(
            0 < self.issued < self.end < 1 << 64 and 0 <= self.start < self.end,
            "interval",
        )
        return RECORD.pack(
            SCHEMA,
            self.network,
            NETWORK,
            self.proposal,
            POLICY,
            self.body_hash,
            LOCAL,
            DEST,
            KIND,
            keccak(self.payload),
            self.issued,
            self.start,
            self.end,
        )

    def read(self, key, value, *, source_ms, destination_seconds):
        check(key == self.key and value == self.value, "authorization")
        now = destination_seconds * 1000
        check(self.issued <= source_ms <= now and self.start <= now < self.end, "time")
        return self.event_id
