"""Strict Ethereum receipt inclusion by transaction index and receipt-local log index."""

from dataclasses import dataclass

from eth_hash.auto import keccak
import rlp

from .beacon import raw, require


@dataclass(frozen=True)
class Log:
    emitter: bytes
    topics: tuple[bytes, ...]
    data: bytes


def _rlp(blob):
    try:
        return rlp.decode(blob, strict=True)
    except (rlp.DecodingError, RecursionError, IndexError, OverflowError) as exc:
        raise ValueError("malformed RLP") from exc


def _proof_value(receipts_root, receipt_index, nodes):
    # All complete Ethereum receipts have a 256-byte bloom. A node on a
    # successful inclusion path can never be short enough to be inlined.
    key = rlp.encode(receipt_index).hex()
    expected = receipts_root
    require(type(nodes) is list and 1 <= len(nodes) <= len(key) + 1, "proof length")
    for pos, encoded in enumerate(nodes):
        node = raw(encoded, limit=65536)
        require(len(node) >= 32 and keccak(node) == expected, "MPT node hash")
        parts = _rlp(node)
        require(type(parts) is list and all(type(a) is bytes for a in parts), "MPT node type")
        if len(parts) == 17:
            require(key and parts[16] == b'' and all(len(a) in (0, 32) for a in parts[:16])
                    and sum(bool(a) for a in parts) >= 2, "MPT branch")
            expected, key = parts[int(key[0], 16)], key[1:]
        else:
            require(len(parts) == 2 and parts[0], "MPT compact path")
            path = parts[0].hex()
            flag = int(path[0], 16)
            require(flag <= 3 and (flag & 1 or path[1] == '0'), "MPT path prefix")
            path = path[1 if flag & 1 else 2:]
            if flag >= 2:
                require(path == key and pos == len(nodes) - 1, "MPT leaf or trailing nodes")
                return parts[1]
            require(path and key.startswith(path), "MPT extension")
            key, expected = key[len(path):], parts[1]
        require(len(expected) == 32, "MPT child reference")
    raise ValueError("absent receipt")


def receipt_log(receipts_root, receipt_index, log_index, nodes):
    require(type(receipt_index) is int and 0 <= receipt_index < 2**32, "receipt index")
    require(type(log_index) is int and 0 <= log_index < 2**32, "log index")
    value = _proof_value(receipts_root, receipt_index, nodes)
    require(value and (value[0] in (1, 2, 3, 4) or value[0] >= 0xc0), "unknown receipt type")
    receipt = _rlp(value if value[0] >= 0xc0 else value[1:])
    require(type(receipt) is list and len(receipt) == 4, "receipt encoding")
    status, gas, bloom, logs = receipt
    require(status == b'\x01', "transaction failed")
    require(type(gas) is bytes and 1 <= len(gas) <= 8 and gas[0] and type(bloom) is bytes
            and len(bloom) == 256 and type(logs) is list and log_index < len(logs), "receipt fields")
    for entry in logs:
        require(type(entry) is list and len(entry) == 3, "log encoding")
        address, topics, data = entry
        require(type(address) is bytes and len(address) == 20 and type(topics) is list
                and len(topics) <= 4 and all(type(t) is bytes and len(t) == 32 for t in topics)
                and type(data) is bytes, "log fields")
    emitter, topics, data = logs[log_index]
    return Log(emitter, tuple(topics), data)
