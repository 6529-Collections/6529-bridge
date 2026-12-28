"""Reconstruct the Rust trial's native price authorization and later output binding."""
from eth_hash.auto import keccak

from research.indexed.state_machine import word, raw
from .bonded import ACCOUNT_BOUNTY, RESULT_BOUNTY, BOND
from .emissions import windows
from .joined_log import USERS
from .payout_check import job_id


def tagged(label, *fields):
    words = []
    for field in fields:
        if type(field) is int:
            field = word(field)
        if len(field) not in (20, 32):
            raise ValueError("bad ABI field")
        words.append(field.rjust(32, b"\0"))
    return keccak(keccak(label.encode("ascii")) + b"".join(words))


ASSET = tagged("6529.DerivedId.v1", bytes(32), 0, 0x0902)


def base_terms(row, choice):
    network = raw(row["network"])
    gate, endpoint = raw(row["gate"]), raw(row["endpoint"])
    runtime, route = raw(row["runtimeHash"]), raw(row["route"])
    if row["funding"] == "reserve":
        window = choice // 14400
        funding = [1, window, windows(int(row["reserveBefore"]))[window % 6]]
    elif row["funding"] == "deposits":
        funding = [2, len(USERS)]
        for owner, deposit in zip(USERS, row["deposits"], strict=True):
            request = tagged("6529.CheckpointRequestId.v1", network, raw(owner), 0)
            body = (row["height"].to_bytes(8, "big") + ((row["deadline"] + 1) * 1000).to_bytes(8, "big")
                    + int(deposit["amount"]).to_bytes(16, "big"))
            funding.append(tagged("6529.Lab.CheckpointRequest.v1", request, row["chainId"],
                                  gate, endpoint, runtime, route, ASSET, body))
    else:
        raise ValueError("unknown funding")
    empty = tagged("6529.CheckpointSelection.v2", job_id(row), gate, endpoint, runtime, route,
                   row["height"], raw(row["parent"]), bytes(32), bytes(20), 0, 0, choice,
                   row["deadline"], ASSET, *funding)
    return tagged("6529.CheckpointAuction.v1", empty, 60)


def auction_terms(row, choice, bind_at, *, windowed=False):
    base = base_terms(row, choice)
    label = "6529.Lab.CheckpointBondedWindow.v1" if windowed else "6529.Lab.CheckpointBondedAuction.v1"
    return tagged(label, base, bind_at, BOND, ACCOUNT_BOUNTY, RESULT_BOUNTY)


def quote_digest(terms, offer):
    return tagged("6529.Lab.CheckpointQuote.v1", terms, raw(offer.worker),
                   offer.proving, offer.delivery, offer.expiry)


def messages(row, offer, choice, bind_at, output, *, windowed=False):
    terms = auction_terms(row, choice, bind_at, windowed=windowed)
    quote = quote_digest(terms, offer)
    binding = tagged("6529.Lab.CheckpointOutput.v1", quote, output)
    return tuple("0x" + value.hex() for value in (terms, quote, binding))
