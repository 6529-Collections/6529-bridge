"""Signed rehearsal asset inputs, cumulative outbox and event commitments."""

from struct import pack

from eth_hash.auto import keccak

from .codec import HOUR, NETWORK, START, ZERO, check, h, hx, number, raw, root, word
from .eth_input import CHAIN, NO_EVENTS, check_accounts, eth_head, input_root, params, single_tx

ASSET_SCHEDULE = bytes.fromhex("d44a9424449e5e951054c7f1ae16214e7509f29161f06cfc29e80e2d57e4c42b")
SYSTEM_SLOTS = (436, 450, 465, 466, 467, 468, 481, 482)
LIMIT = "LimitSet(uint8,uint128)"
DEPOSIT = "Deposited(uint64,uint128,uint8,bytes32,uint64,address)"
BURNED = "Burned(uint64,uint8,uint128,uint8,bytes32,address)"
CONSUMED = "Consumed(address,uint64,bytes32,address)"


def address(n):
    return bytes([n])*20


def padded(n):
    return address(n).rjust(32, b"\0")


def event(line, block, index, kind, indexed, fields):
    topics = [keccak(kind.encode())] + ([] if indexed is None else [word(indexed)])
    payload = b"".join(word(x) if isinstance(x, int) else x for x in fields)
    size = len(payload)
    topic_bytes = pack(">I", len(topics)) + b"".join(topics)
    encoded = pack(">HQI", line, block, index) + topic_bytes + pack(">II", size, size) + payload
    leaf = h("EthEvent.v1", line, padded(line), block, index, keccak(topic_bytes), size, keccak(payload))
    return dict(line=line, address=hx(address(line)), blockNumber=block, logIndex=index,
                topics=[hx(t) for t in topics], data=hx(payload), encoded=hx(encoded), leaf=hx(leaf))


def event_batches(sender, ids):
    owner = padded(0x22)
    return {
        450: [],
        465: [
            event(3, 78, 1, LIMIT, 3, [1000]),
            event(3, 78, 2, LIMIT, 5, [1]),
            event(4, 79, 1, LIMIT, 1, [1000]),
            event(4, 79, 2, LIMIT, 5, [1]),
            event(4, 80, 0, DEPOSIT, 1, [100, 2, sender, 50480, sender]),
        ],
        467: [
            event(1, 97, 0, CONSUMED, None, [padded(3), 0, ids[0], padded(0x33)]),
            event(3, 100, 1, BURNED, 1, [2, 15, 2, owner, owner]),
        ],
        481: [event(1, 129, 0, CONSUMED, None, [padded(4), 1, ids[1], padded(0x33)])],
    }


def check_events(rows, states, rosters, first, batches):
    delivered = 0
    items = [first]
    for sequence, (slot, events) in enumerate(batches.items(), 2):
        block = sequence*32
        link = NO_EVENTS
        for e in reversed(events):
            link = h("EthEventLink.v1", raw(e["leaf"]), link)
        _, leaf = eth_head(rows[slot]["system"][0], rosters[slot//24], expected_block=block,
                           expected_events=link)
        if events:
            # A head with events is visible one block before its item joins the accumulator.
            check(states[slot][11] == input_root(leaf, sequence, items, delivered), "pending Ethereum head")
            slot += 1
            wire = (pack(">HQII", 5, block, 0, len(events))
                    + b"".join(raw(e["encoded"], None) for e in events) + NO_EVENTS)
            check(rows[slot]["events"] == events and rows[slot]["system"] == [hx(wire)], "Ethereum events")
        delivered += len(events)
        items.append(h("EthItem.v1", sequence, leaf, link, len(events)))
        stop = next((s for s in batches if s > slot), max(states)+1)
        expected = input_root(leaf, sequence, items, delivered)
        check(all(states[s][11] == expected for s in range(slot, stop)), "completed Ethereum head")


def asset_entry(index, origin, recipient, rules):
    slot, operation, amount = [(458, "Mint", 100), (468, "Withdraw", 15)][index]
    issuer = h("DerivedId.v1", ZERO, index+1, 0x1601)
    policy = h("ProtocolRule.v1", keccak(b"BRIDGE_LINE"), ZERO)
    line = rules[0x0f71+index][:20]
    check(line == address(index+3), "bridge contract")
    payload = keccak(f"6529.Outbox{operation}.v1".encode()) + issuer + word(index+1) + recipient + word(amount)
    start = (START + slot*HOUR)//1000
    end = start + 604800
    entry = h("OutboxEntry.v1", NETWORK, CHAIN, index, 3, issuer, policy, line.rjust(32, b"\0"), 0,
              index+3, keccak(payload), start, 0, end, origin, padded(1))
    return dict(index=index, issuerKind=3, issuer=hx(issuer), policyHash=hx(policy), line=hx(line),
                seq=0, kind=index+3, dataHash=hx(keccak(payload)), notBefore=start, noticeSec=0,
                expiresAt=end, origin=hx(origin), register=hx(address(1)), registerLine=1,
                payload=hx(payload), entryId=hx(entry))


def transfer_path(rows, rules):
    lock_id, owner, lock = single_tx(rows, 458, "13010001")
    _, sender, transfer = single_tx(rows, 467, "09010001")
    burn_id, burner, burn = single_tx(rows, 468, "13020001")
    mint = asset_entry(0, lock_id, padded(0x11), rules)
    withdraw = asset_entry(1, burn_id, burner, rules)
    escrow = raw(withdraw["issuer"])
    token = h("DerivedId.v1", escrow, 0, 0x0902)
    check(owner == burner and lock == raw(mint["issuer"]) + (100).to_bytes(16, "big") + padded(0x11),
          "native lock")
    check(transfer == token + (40).to_bytes(16, "big") + b"\x02" + burner + b"\0", "balance transfer")
    check(burn == escrow + (15).to_bytes(16, "big") + burner, "escrow burn")
    return sender, mint, withdraw


def check_assets(data, states, rosters):
    rows = {b["slot"]: b for b in data["blocks"]}
    rules = params(data)
    check(number(rules[0x120e]) == CHAIN and number(rules[0x0f45]) == 1, "asset register")
    first = check_accounts(rows, states, rosters[18], rules, [(1, 6, 4), (3, 5, 4), (4, 4, 4)], 450)
    sender, mint, withdraw = transfer_path(rows, rules)
    ids = [raw(e["entryId"]) for e in (mint, withdraw)]
    check(ids == [raw(i) for i in data["outboxIds"]], "asset outbox IDs")
    early = dict(mint, count=1, root=hx(root("OutboxRoot.v2", ids[:1])), siblings=[])
    final = hx(root("OutboxRoot.v2", ids))
    later = [dict(e, count=2, root=final, siblings=[hx(ids[1-i])]) for i, e in enumerate((mint, withdraw))]
    check(data["mint"] == early and data["entries"] == later, "asset outbox openings")
    check_events(rows, states, rosters, first, event_batches(sender, ids))
