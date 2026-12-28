"""Offline mirror balances and wire inputs for two independent validator tests."""

import json
from pathlib import Path

from eth_hash.auto import keccak

TRACE = Path(__file__).resolve().parents[1] / "fixtures/r19/mirrors/trace.json"
ZERO = bytes(32)
WORK = bytes([55]) * 32
MANIFEST = bytes([2]) * 32
NETWORK = bytes([1]) * 32
TX = bytes([0x7D]) * 32
RECIPIENT = bytes([44]) * 32


def wallet(byte):
    return bytes(12) + bytes([byte]) * 20


def words(*values):
    return b"".join(v.to_bytes(32, "big") if isinstance(v, int) else v for v in values)


def digest(tag, *values):
    return keccak(words(keccak(tag.encode("ascii")), *values))


def derived(parent, index, kind):
    return digest("6529.DerivedId.v1", parent, index, kind)


class Mirror:
    """One hypothetical Ethereum mint. No register, finality or token contract."""

    def __init__(self, serial, quantity):
        if not 0 <= serial < 2**64 or not 0 < quantity < 2**63 or (serial and quantity != 1):
            raise ValueError("invalid serial or quantity")
        self.serial = serial
        self.quantity = quantity
        self.line = 2 if serial else 3
        class_id = derived(WORK, 1, 0x1710)
        self.asset = derived(class_id, serial, 0x1711) if serial else class_id
        self.balances = {6: quantity}
        self.transfers = []
        self.burns = []

    def _spend(self, owner, quantity):
        if not 0 < quantity <= self.balances.get(owner, 0):
            raise ValueError("insufficient mirror balance")
        self.balances[owner] -= quantity

    def transfer(self, owner, target, quantity):
        self._spend(owner, quantity)
        self.balances[target] = self.balances.get(target, 0) + quantity
        self.transfers.append({"from": owner, "to": target, "quantity": quantity})

    def burn(self, owner, quantity):
        self._spend(owner, quantity)
        self.burns.append({
            "topics": [
                keccak(b"NftBurned(uint64,bytes32,uint64,uint8,bytes32,address)").hex(),
                words(len(self.burns) + 1).hex(),
            ],
            "data": words(self.asset, quantity, 1, RECIPIENT, wallet(owner)).hex(),
        })

    def trace(self):
        issuer = derived(ZERO, 1, 0x1760)
        payload = digest(
            "6529.OutboxNftMint.v1", issuer, 1, self.line - 1, self.asset,
            self.quantity, wallet(6), WORK, 1, self.serial, MANIFEST, 0, ZERO,
        )
        policy = digest("6529.ProtocolRule.v1", keccak(b"NFT_BRIDGE"), ZERO)
        entry = digest(
            "6529.OutboxEntry.v1", NETWORK, 31337, 0, 3, issuer, policy, wallet(self.line),
            0, 7, payload, 1200, 0, 87600, TX, wallet(1),
        )
        return {
            "serial": self.serial,
            "quantity": self.quantity,
            "line": self.line,
            "asset": self.asset.hex(),
            "payloadHash": payload.hex(),
            "entryId": entry.hex(),
            "consumed": {
                "topics": [keccak(b"Consumed(address,uint64,bytes32,address)").hex()],
                "data": words(wallet(self.line), 0, entry, wallet(9)).hex(),
            },
            "transfers": list(self.transfers),
            "burns": list(self.burns),
            "remaining": {str(k): v for k, v in self.balances.items()},
        }


def examples():
    unique = Mirror(17, 1)
    unique.transfer(6, 8, 1)
    unique.burn(8, 1)
    pooled = Mirror(0, 4)
    pooled.transfer(6, 8, 3)
    pooled.burn(8, 1)
    pooled.burn(8, 2)
    return [unique.trace(), pooled.trace()]


if __name__ == "__main__":
    print(json.dumps(examples(), indent=2))
