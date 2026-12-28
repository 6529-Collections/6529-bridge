"""Offline Fulu light-client exercise over pinned local payment headers.

Each snapshot has its own synthetic genesis domain. The public dummy committee
can attest anything. The bootstrap, beacon branches and clock are test data,
and this exercise neither runs a consensus chain nor establishes live finality.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from eth_hash.auto import keccak
import rlp

from ethproof import TEST_SLOT, fixtures
from ethproof.beacon import (
    Anchor, ZERO, branch, digest, execution_root, finalize, header, raw, require,
    root, signed_message,
)
from ethproof.receipts import receipt_log
from .payout_check import read_fact


# The normal test bootstrap is at execution height 100, above these fixtures.
# Pin the same committee and state at synthetic height zero instead.
BOOT_ROOT = bytes.fromhex("9eab6fa6058d3c48ec40a1d9f69e6a70f272ecc34302f6d3f759ee2c7662c14e")
FILES = {
    "4a6ba1bc20b84e951f1c1b6d171d59aa8f7d21c2b215a50105e241e7543e77cb": 20,
    "31350de70f6f99dc251992b500e7cc6419b249e60684eb9d31618297ad9117a4": 32,
}
MISS = "7bcaa59b4f987eb8416902cd837a95e1f93fe33a6ae6de7016a0afee647080ec"
CASES = {"scheduled", "accelerated", "late", "timeout"}


def _hex(value):
    return "0x" + value.hex()


def _payload(encoded):
    fields = rlp.decode(encoded, strict=True)
    require(len(fields) == 21 and all(type(x) is bytes for x in fields), "Prague header")

    def number(i):
        require(not fields[i].startswith(b"\0"), "non-canonical number")
        return str(int.from_bytes(fields[i], "big"))

    # The two SSZ list roots cannot be reconstructed from execution MPT roots.
    # They are dummy fields. The complete RLP, including both MPT roots, is
    # bound by block_hash. No transaction or withdrawal list is claimed here.
    return dict(
        parent_hash=_hex(fields[0]), fee_recipient=_hex(fields[2]), state_root=_hex(fields[3]),
        receipts_root=_hex(fields[5]), logs_bloom=_hex(fields[6]), prev_randao=_hex(fields[13]),
        block_number=number(8), gas_limit=number(9), gas_used=number(10), timestamp=number(11),
        extra_data=_hex(fields[12]), base_fee_per_gas=number(15), block_hash=_hex(keccak(encoded)),
        transactions_root=_hex(ZERO), withdrawals_root=_hex(ZERO),
        blob_gas_used=number(17), excess_blob_gas=number(18),
    )


def _bootstrap():
    original = fixtures._bootstrap()
    state = header(original["header"]).state
    return dict(original, header=fixtures._block(fixtures.START, 0, None, state=state))


def _update(bootstrap, row, genesis, count):
    """Create test witnesses with the repository's public fixture scalars."""
    parent = header(bootstrap["header"])
    target = fixtures._block(parent.slot + 32, row["blockHeight"], parent)
    payload = _payload(raw(row["header"], limit=1024))
    target["execution"] = payload
    target["beacon"]["body_root"] = _hex(branch(execution_root(payload), target["execution_branch"], 25))
    final = header(target)
    siblings = fixtures._siblings(169)
    state = branch(final.root, siblings, 169)
    attested = fixtures._block(final.slot + 64, final.block_number + 1, final, state=state)
    message = signed_message(header(attested), genesis)
    signature = message.scalar_mul(sum(fixtures.SCALARS[:count]) % fixtures.ORDER)
    aggregate = dict(sync_committee_bits=_hex(((1 << count) - 1).to_bytes(64, "little")),
                     sync_committee_signature=_hex(signature.compress()))
    return dict(finalized_header=target, attested_header=attested, sync_aggregate=aggregate,
                signature_slot=str(final.slot + 65), finality_branch=siblings)


def verify_case(row, bootstrap, updates, anchor, *, kind="integrated"):
    """Verify before consuming the execution hash in the local facts reader."""
    final = finalize(bootstrap, updates, anchor, TEST_SLOT)
    payload = _payload(raw(row["header"], limit=1024))
    require(final.block_hash == root(payload["block_hash"]) == root(row["blockHash"])
            and final.block_number == row["blockHeight"], "wrong execution header")
    require(payload == updates[-1]["finalized_header"]["execution"], "execution payload mismatch")
    read_fact(row, final.block_hash, kind)
    event = row["event"]
    if event is not None:
        log = receipt_log(final.receipts_root, event["transactionIndex"], event["logIndex"],
                          event["receiptProof"])
        require(log.emitter == raw(event["address"], 20) and log.topics == tuple(map(root, event["topics"]))
                and log.data == root(event["data"]), "wrong delivery log")
    return final


def _controls(row, bootstrap, update, anchor, *, kind="integrated"):
    def refused(reason, candidate=update, case=row, pin=anchor):
        try:
            verify_case(case, bootstrap, [candidate], pin, kind=kind)
        except ValueError as exc:
            require(str(exc) == reason, f"expected {reason}, got {exc}")
            return
        raise AssertionError(f"accepted {reason}")

    # Alter only the requests hash and recompute the claimed execution hash.
    encoded = raw(row["header"], limit=1024)
    altered = encoded[:-1] + bytes([encoded[-1] ^ 1])
    refused("wrong execution header", case=dict(row, header=_hex(altered), blockHash=_hex(keccak(altered))))
    refused("wrong execution header", case=dict(row, blockHeight=row["blockHeight"] + 1))
    refused("insufficient participation", _update(bootstrap, row, anchor.genesis_validators_root, 341))
    refused("finality branch", dict(update, finalized_header=update["attested_header"]))
    refused("untrusted bootstrap", pin=Anchor(ZERO, anchor.genesis_validators_root))
    refused("invalid signature", pin=Anchor(BOOT_ROOT, ZERO))
    broken = deepcopy(update)
    broken["finalized_header"]["execution"]["state_root"] = _hex(ZERO)
    refused("execution payload branch", broken)


def check_file(path):
    data = Path(path).read_bytes()
    checksum = digest(data).hex()
    require(checksum in FILES or checksum == MISS, "unrecognized synthetic input")
    rows = json.loads(data)["cases"]
    if checksum == MISS:
        require(rows.keys() == {"scheduled"}, "scheduled absence")
        rows = {"miss": rows["scheduled"]}
    else:
        require(rows.keys() == CASES, "case inventory")
    return check_rows(rows, FILES.get(checksum, 32))


def check_rows(rows, height, *, kind="integrated"):
    """Use only synthetic local inputs. Build separate branches for conflicting outcomes."""
    bootstrap = _bootstrap()
    cases = {}
    for name, row in sorted(rows.items()):
        require(row["chainId"] == 31337 and row["blockHeight"] == height, "fixture scope")
        genesis = digest(f"6529/paid-relay/31337/{height}/{name}".encode("ascii"))
        anchor = Anchor(BOOT_ROOT, genesis)
        update = _update(bootstrap, row, genesis, 342)
        final = verify_case(row, bootstrap, [update], anchor, kind=kind)
        _controls(row, bootstrap, update, anchor, kind=kind)
        cases[name] = dict(genesis=_hex(genesis), finalizedRoot=_hex(final.root),
                           blockHash=_hex(final.block_hash), blockHeight=final.block_number,
                           stateRoot=row["stateRoot"], receiptsRoot=_hex(final.receipts_root),
                           blockTime=row["blockTime"])
    return cases


def heads(paid, missed):
    regular = check_file(paid)
    require(regular.keys() == CASES and regular["scheduled"]["blockHeight"] == 32, "head grid")
    extra = check_file(missed)
    require(extra.keys() == {"miss"}, "wrong absence file")
    return dict(version=1, synthetic=True, cases={**regular, **extra})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--miss", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = heads(args.path, args.miss) if args.miss else check_file(args.path)
    body = json.dumps(result, sort_keys=True)
    if args.out:
        with args.out.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(body + "\n")
    else:
        print(body)
