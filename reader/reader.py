"""Eight adjacent native certificates and two authorized execution messages."""

from dataclasses import dataclass

from eth_hash.auto import keccak

from .authority import Registry
from .codec import (
    ZERO, SIGNATURE, array, blob, check, digest, fields, list_root, node, num, parse, signature,
    tagged, u, uint, word,
)
from .votes import native_roster_root, proposer, roster, roster_root, verify_certificate


NETWORK = bytes([7]) * 32
DAY = 20769
ADAPTER = bytes([9]) * 20
DOMAIN = tagged("6529.EthereumExecution.v2", NETWORK, word(31337), ADAPTER.rjust(32, b'\0'))
# Fixed public test anchor. There is no override in the reader API.
ANCHOR = bytes.fromhex("69ed0da0e057a0ede889e8272e99bf98e30bf440298eedd3ba9bea78992870c7")
MILLIS = 86_400_000
# Twelve synthetic base-chain validators from chain-block/src/testing.rs.
TEST_KEYS = {tagged("6529.KeyId.v1", word(4), keccak(bytes([i]) * 48)): i for i in range(16, 28)}


@dataclass(frozen=True)
class Message:
    id: bytes
    nonce: int
    deadline: int
    payload: bytes
    leaf: bytes


@dataclass(frozen=True)
class Result:
    tip: bytes
    state: bytes
    messages: tuple[Message, ...]
    weights: tuple[tuple[int, int, int], ...]
    timestamp: int
    registries: tuple[bytes, ...]


def _state(words, schedule, epoch):
    w = tuple(blob(b) for b in array(words, 18, 18))
    now = DAY * MILLIS + epoch * MILLIS // 4
    check(w[:6] == (keccak(b"6529.State.v2"), NETWORK, word(1), word(epoch),
                    word(now), word(epoch)) and w[17] == schedule, "state clock or schedule")
    return w


def _header(value, words, epoch, previous):
    h = blob(value, None, limit=618)
    check(len(h) >= 418 and h[:4] == bytes.fromhex("41010001"), "header framing")
    size = num(h[318:322])
    check(size <= 8 and len(h) == 418 + 25 * size, "header resources")
    check(h[4:88] == NETWORK + u(1, 4) + u(2 * epoch) + u(epoch) + previous, "block link")
    native_state = keccak(b''.join(words[:15] + (ZERO,) + words[16:]))
    check(h[216:248] == native_state, "native state commitment")
    header = tagged("6529.BlockHeaderFields.v1", NETWORK, word(1), word(2 * epoch), word(epoch),
                    previous, h[88:120], keccak(h[120:216]), h[248:280], h[280:312],
                    word(num(h[312:316])), word(num(h[316:318])), keccak(h[318:-96]))
    block = tagged("6529.BlockRoot.v1", word(1), native_state, header)
    # The base test chain uses a deterministic stand-in. Never count it as a vote.
    if epoch:
        proposal = tagged("6529.ChainProposal.v1", NETWORK, word(2 * epoch), block)
        check(h[88:120] in TEST_KEYS, "base test key")
        stub = keccak(bytes([TEST_KEYS[h[88:120]]]) * 48)[:16] + bytes(48)
        check(h[-96:] == proposal + stub and
              h[120:216] == tagged("6529.ChainRandao.v1", NETWORK, word(epoch)) + stub,
              "base test header")
    else:
        check(not any(h[-96:]), "genesis signature")
    return block


def _message(d, registry, issuer, policy, outbox, now):
    fields(d, "id domain adapter nonce deadline payload leaf authorization controlDigest "
              "controlHead controlDay controlNonce operation")
    check(blob(d['domain']) == DOMAIN and blob(d['adapter'], 20) == ADAPTER, "message domain")
    nonce, deadline, uid = uint(d['nonce']), uint(d['deadline']), blob(d['id'])
    check(nonce == len(outbox) + 1 and deadline > now and uid != ZERO
          and all(m.id != uid for m in outbox), "message order, uniqueness or expiry")
    payload = blob(d['payload'], None)
    leaf = tagged("6529.bridge.message.v1", DOMAIN, ADAPTER.rjust(32, b'\0'),
                  word(nonce), word(deadline), keccak(payload))
    op = tagged("6529.PQDecision.v1", policy, uid, leaf)
    check(leaf == blob(d['leaf']) and op == blob(d['operation']), "message commitment")
    registry.authorize(issuer, d, op)
    return Message(uid, nonce, deadline, payload, leaf)


def _outbox(epoch, outbox, state_root):
    size = len(outbox)
    check(uint(epoch['count']) == size <= 64, "message count")
    root = list_root("6529.OutboxRoot.v2", [m.leaf for m in outbox]) if outbox else ZERO
    check(root == state_root, "cumulative outbox")
    for i, path in enumerate(array(epoch['paths'], size, size)):
        path = list(map(blob, array(path, 0, 6)))
        item, n = outbox[i].leaf, size
        while n > 1:
            if (i ^ 1) < n:
                check(path, "short path")
                sibling = path.pop(0)
                item = node(sibling, item) if i % 2 else node(item, sibling)
            n, i = (n + 1) // 2, i // 2
        check(not path and tagged("6529.OutboxRoot.v2", word(size), item) == root, "outbox proof")
    return tagged("6529.PQOutbox.v1", root, list_root("6529.PQDecisions.v1", [m.id for m in outbox]))


def _profile_auth(epoch, number, registry, tip, native, issuer):
    # This test schedule contains exactly one native wallet AUTH at the first rollover.
    expected = int(number == 4)
    for index, item in enumerate(array(epoch['auth'], expected, expected)):
        fields(item, "account authorization")
        account = blob(item['account'])
        check(account == issuer, "unexpected wallet account")
        operation = tagged("6529.PQNativeAuth.SLH-DSA-SHA2-128s.v1", NETWORK, tip,
                           native, account, word(index))
        signature(registry.next(account).root, operation, blob(item['authorization'], SIGNATURE))


def _profile_fix(current, tomorrow, number, issuer):
    # Independent input assumptions from the fixture, not from the submitted
    # successor list. The first fix precedes the one AUTH and TDH change.
    check(len(current) == len(tomorrow) == 12, "test seat count")
    for old, future in zip(current, tomorrow):
        check((old.key, old.account) == (future.key, future.account), "fixture membership")
        if number == 2:
            expected = old.weight
        else:
            # Each of six test holders has 200 TDH at this fix. The issuer
            # uses shares 3 and 1 in ascending base pubkey order. Others use 1 and 1.
            share = (3 if TEST_KEYS[future.key] % 2 == 0 else 1) if future.account == issuer else 2
            expected = 200 * share // 4
        check(future.weight == expected and not future.first and future.active == (number == 2),
              "fixture shares or activity")


def verify(data: bytes) -> Result:
    proof = parse(data)
    fields(proof, "format genesis epochs")
    check(proof['format'] == '6529.native.replay.v1', "wrong format")
    g = proof['genesis']
    fields(g, "tip network issuer controlKey adapter domain head mix native header stateWords "
              "roster rosterRoot registry day nativeTime anchors grants scheduleRoot policyHash")
    check(blob(g['network']) == NETWORK and blob(g['adapter'], 20) == ADAPTER
          and blob(g['domain']) == DOMAIN and uint(g['day']) == DAY
          and uint(g['nativeTime']) == DAY * MILLIS, "wrong genesis environment")
    check(blob(g['tip']) == ANCHOR, "untrusted genesis")
    schedule, issuer = blob(g['scheduleRoot']), blob(g['issuer'])
    policy = tagged("6529.PQOutboxPolicy.v1", DOMAIN, ADAPTER.rjust(32, b'\0'), issuer)
    check(blob(g['policyHash']) == policy, "policy")
    rules = tagged("6529.PQAdjacent.SLH-DSA-SHA2-128s.v1", schedule, policy)
    registry = Registry(NETWORK, DAY, g['anchors'], g['grants'])
    check(issuer in registry.active and registry.active[issuer].control == blob(g['controlKey'])
          and registry.commitment() == blob(g['registry']), "initial authority")
    current = roster(g['roster'], registry)
    check({seat.key for seat in current} == TEST_KEYS.keys(), "fixture keys")
    words = _state(g['stateWords'], schedule, 0)
    native = _header(g['header'], words, 0, ZERO)
    check(native == blob(g['native']) and roster_root(current) == blob(g['rosterRoot'])
          and words[12:16] == (native_roster_root(current, DAY), ZERO, ZERO, ZERO),
          "initial native state")
    head = blob(g['head'])
    mix = tagged("6529.PQSeed.v1", NETWORK, list_root("6529.PQHeads.v1", [head]))
    tip = tagged("6529.PQAnchor.v1", rules, native, registry.commitment(), roster_root(current), mix)
    check(mix == blob(g['mix']) and head != ZERO and tip == ANCHOR, "anchor mismatch")

    weights, messages, tomorrow, registries = [], [], None, []
    for number, epoch in enumerate(array(proof['epochs'], 8, 8), start=1):
        fields(epoch, "epoch day slot header opening changes auth target certificate tip stateWords "
                      "transition roster tomorrowRoster proposerDigest proposerSignature decisions "
                      "count paths totalWeight signedWeight")
        t = epoch['transition']
        fields(t, "native registry tomorrow mix outbox proposer")
        slot, day = 2 * number, DAY + number // 4
        check((uint(epoch['epoch']), uint(epoch['slot']), uint(epoch['day'])) == (number, slot, day),
              "non-adjacent epoch")
        words = _state(epoch['stateWords'], schedule, number)
        native = _header(epoch['header'], words, number, native)
        check(native == blob(t['native']), "native root")
        opening = blob(epoch['opening'])
        check(opening != ZERO and tagged("6529.PQLink.v1", opening) == head, "beacon link")
        if day != registry.day:
            check(tomorrow is not None and day == registry.day + 1, "missing rollover")
            current, tomorrow = tomorrow, None
            registry.advance()
        check(roster(epoch['roster'], registry) == current and
              native_roster_root(current, day) == words[12], "unapproved current roster")
        _profile_auth(epoch, number, registry, tip, native, issuer)
        for change in array(epoch['changes'], 0, 64):
            check(number % 4 < 2 and tomorrow is None, "late registry change")
            registry.apply(change)
        if number % 4 == 2:
            tomorrow = roster(epoch['tomorrowRoster'], registry, tomorrow=True)
            _profile_fix(current, tomorrow, number, issuer)
        else:
            array(epoch['tomorrowRoster'], 0, 0)
        future = roster_root(tomorrow) if tomorrow else ZERO
        fix = (native_roster_root(tomorrow, day + 1), word(8 * (day + 1 - DAY))) if tomorrow else (ZERO, ZERO)
        check(future == blob(t['tomorrow']) and words[13:15] == fix, "future roster")
        for decision in array(epoch['decisions'], 0, 16):
            messages.append(_message(decision, registry, issuer, policy, messages, num(words[4]) // 1000))
        outbound = _outbox(epoch, messages, words[15])
        maker = proposer(NETWORK, slot, mix, current)
        head = opening
        mix = tagged("6529.PQMix.v1", mix, word(number), list_root("6529.PQHeads.v1", [head]))
        authority = registry.commitment()
        check((blob(t['registry']), blob(t['mix']), blob(t['outbox']), blob(t['proposer'])) ==
              (authority, mix, outbound, maker.key), "invalid transition")
        state = keccak(b''.join(words))
        transition = tagged("6529.PQTransition.v1", native, state, authority, future, mix, outbound, maker.key)
        target = (b"6529.PQVote.v1\0\x01" + NETWORK + rules + u(number) + roster_root(current)
                  + u(number - 1) + tip + transition)
        tip = digest(target)
        proposal = tagged("6529.PQProposal.v1", tip)
        check(target == blob(epoch['target'], 192) and tip == blob(epoch['tip'])
              and proposal == blob(epoch['proposerDigest']), "proposal commitment")
        signature(maker.public, proposal, blob(epoch['proposerSignature'], SIGNATURE))
        signed, total, n = verify_certificate(epoch['certificate'], target, current)
        check((signed, total) == (uint(epoch['signedWeight']), uint(epoch['totalWeight'])), "weight report")
        weights.append((signed, total, n))
        registries.append(registry.preimage())

    return Result(tip, state, tuple(messages), tuple(weights), num(words[4]) // 1000, tuple(registries))
