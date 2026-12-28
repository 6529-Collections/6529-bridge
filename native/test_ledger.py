"""Local fixtures reproduce Ethereum proofs. No external network or wallet access."""
from dataclasses import replace
from unittest import TestCase, main

from eth_abi import encode
from eth_hash.auto import keccak

from ethproof import Log
from ethproof.fixtures import make_chain, make_proof
from native.ledger import ACCEPTED, EXPIRED, LOCKED, ZERO, Asset, Ledger


def addr(i):
    return bytes([i]) * 20


def word(i):
    return i.to_bytes(32)


D = keccak(b"unit-test-domain")
BRIDGE, CALL, RECIPIENT, TARGET = map(addr, (1, 2, 0x22, 4))
A, B = word(10), word(11)
ETH, ERC20, ERC721, ERC1155 = map(addr, range(0x11, 0x15))
N20, N721, N1155 = map(addr, range(0x15, 0x18))
ASSETS = (Asset(ETH, "ETH"), Asset(ERC20, "ERC20", False, addr(50)),
          Asset(ERC721, "ERC721", False, addr(51)), Asset(ERC1155, "ERC1155", False, addr(52)),
          Asset(N20, "ERC20", True, addr(53)), Asset(N721, "ERC721", True, addr(54)),
          Asset(N1155, "ERC1155", True, addr(55)))
ORIGINALS = ((N20, 0, 300), (N721, 5, 1), (N1155, 5, 61))
IMPORTS = ((ETH, 0, 1234), (ERC20, 0, 1400), (ERC721, 5, 1), (ERC1155, 5, 17))


def genesis(domain=D):
    return Ledger.genesis(domain, BRIDGE, CALL, ASSETS,
                          [(v, i, A, n) for v, i, n in ORIGINALS])


def lock(v=ETH, token_id=0, amount=1234, account=A, nonce=1):
    return Log(v, (LOCKED, D, word(nonce), account), word(token_id) + word(amount))


def ack(state, height):
    snap = state.seals[height - 1]
    return Log(BRIDGE, (ACCEPTED, D, word(height), snap.checkpoint),
               snap.state_root + snap.outbox_root)


def advance(state, batches, logs):
    batches.append(logs)
    for proof in make_chain(batches)[-1]:
        state = state.relay(proof)
    return state


def command(state, number=1, **changes):
    args = dict(decision_id=word(number), target=TARGET, code_hash=keccak(b"program"), value=13,
                gas_limit=250_000, data=b"\xde\xad\xbe\xef" + word(number), return_hash=keccak(b""),
                deadline=1200)
    return state.decide(**(args | changes))


class LedgerTests(TestCase):
    def test_authenticated_expiry_credits_only_original_sender_once(self):
        s = genesis().withdraw(A, 1, N721, RECIPIENT, 5, 1, 101).seal(1).seal(2)
        m = s.outbox[0]
        event = Log(BRIDGE, (EXPIRED, D, word(1), m.leaf),
                    encode(["address", "uint64"], [N721, m.deadline]))
        with self.assertRaises(ValueError):
            s.relay(make_proof([event]))
        batches = []
        s = advance(s, batches, [ack(s, 1)])
        for bad in (replace(event, emitter=N721),
                    replace(event, data=encode(["address", "uint64"], [N20, m.deadline])),
                    replace(event, data=encode(["address", "uint64"], [N721, m.deadline+1])),
                    replace(event, topics=(EXPIRED, D, word(2), m.leaf)),
                    replace(event, topics=(EXPIRED, D, word(1), word(99)))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                s.relay(make_chain(batches + [[bad]])[1][0])
        s = advance(s, batches, [event])
        self.assertEqual(s.balance(A, N721, 5), 0)
        self.assertEqual(s.pending_balance(A, N721, 5), 1)
        self.assertEqual(s.escrow, ())
        with self.assertRaises(ValueError):
            s.relay(make_chain(batches)[1][0])
        s = s.seal(3).seal(4)
        s = advance(s, batches, [ack(s, 2), ack(s, 3)])
        self.assertEqual(s.balance(A, N721, 5), 1)
        self.assertEqual(s.balance(B, N721, 5), 0)

    def test_even_authenticated_expiry_before_deadline_fails(self):
        s = genesis().withdraw(A, 1, N721, RECIPIENT, 5, 1, 102).seal(1).seal(2)
        m = s.outbox[0]
        event = Log(BRIDGE, (EXPIRED, D, word(1), m.leaf),
                    encode(["address", "uint64"], [N721, m.deadline]))
        batches = []
        s = advance(s, batches, [ack(s, 1)])
        with self.assertRaisesRegex(ValueError, "expiry binding"):
            advance(s, batches, [event])

    def test_ethereum_to_native_transfer_and_back(self):
        batches = []
        s = advance(genesis(), batches, [lock(*row) for row in IMPORTS]).seal(1).seal(2)
        for vault, i, amount in IMPORTS:
            self.assertEqual((s.balance(A, vault, i), s.pending_balance(A, vault, i)), (0, amount))
            with self.assertRaises(ValueError):
                s.withdraw(A, 1, vault, RECIPIENT, i, 1, 999)
        s = advance(s, batches, [ack(s, 1)])
        for tx, (vault, i, amount) in enumerate(IMPORTS, 1):
            self.assertEqual(s.balance(A, vault, i), amount)
            s = s.transfer(A, tx, vault, B, i, amount)
        s = s.seal(3).seal(4)
        s = advance(s, batches, [ack(s, 2)])
        self.assertEqual(s.balance(B, ERC721, 5), 0)
        self.assertEqual(s.pending_balance(B, ERC721, 5), 1)
        s = advance(s, batches, [ack(s, 3)])
        for tx, (vault, i, amount) in enumerate(IMPORTS, 1):
            s = s.withdraw(B, tx, vault, RECIPIENT, i, amount, 999)
            m = s.outbox[-1]
            self.assertEqual((m.adapter, m.nonce, m.deadline), (vault, 1, 999))
            self.assertEqual(m.payload, bytes(12) + RECIPIENT + word(i) + word(amount))
            self.assertEqual(s.balance(B, vault, i), 0)
            self.assertNotIn((vault, i), dict(s.supply))
        s = s.seal(5).seal(6)
        # Independent cast abi-encode + cast keccak vector for this fixture.
        self.assertEqual(s.outbox[0].leaf.hex(),
                         "ebaa2b2912cd38ad1487478565f60aeb270f805bcae65a1f0057654176b492d3")
        self.assertEqual(s.messages(4), ())
        self.assertEqual(s.messages(5), s.messages(6))

    def test_native_originals_lock_then_proven_burn(self):
        s, batches = genesis(), []
        for tx, (vault, i, amount) in enumerate(ORIGINALS, 1):
            s = s.withdraw(A, tx, vault, RECIPIENT, i, amount, 500)
            self.assertEqual(s.balance(A, vault, i), 0)
            self.assertEqual(dict(s.escrow)[vault, i], amount)
        s = s.seal(1).seal(2)
        s = advance(s, batches, [ack(s, 1)])
        s = advance(s, batches, [lock(*row, account=B) for row in ORIGINALS])
        self.assertEqual(s.escrow, ())
        s = s.seal(3).seal(4)
        s = advance(s, batches, [ack(s, 2), ack(s, 3)])
        for vault, i, amount in ORIGINALS:
            self.assertEqual(s.balance(B, vault, i), amount)
            self.assertEqual(s.pending_balance(B, vault, i), 0)
            self.assertEqual(dict(s.supply)[vault, i], amount)
        with self.assertRaises(ValueError):
            s.relay(make_chain(batches + [[lock(N721, 5, 1, nonce=2)]])[-1][0])

    def test_proven_log_still_requires_the_right_protocol(self):
        original = lock()
        for event in (lock(addr(90)), lock(ETH, 2), lock(amount=0), lock(account=ZERO),
                      lock(nonce=0), lock(nonce=2**64), lock(ERC721, 1, 2),
                      lock(N20, 0, 5), replace(original, data=original.data + b"\0"),
                      replace(original, topics=(keccak(b"Other"), D, word(1), A))):
            with self.subTest(event=event), self.assertRaises(ValueError):
                genesis().relay(make_proof([event]))
        with self.assertRaises(ValueError):
            genesis(keccak(b"next-generation")).relay(make_proof([original]))

    def test_replays_competing_history_and_late_logs(self):
        first, another, next_log = lock(), lock(ERC20), lock(nonce=2)
        chain = [[first, another], [next_log]]
        frames = make_chain(chain)
        s = genesis().relay(make_proof(chain[0]))
        # Same log, different valid witness proving a later finalized descendant.
        with self.assertRaises(ValueError):
            s.relay(frames[0][0])
        with self.assertRaises(ValueError):
            s.relay(make_proof([next_log]))
        with self.assertRaises(ValueError):
            s.relay(make_chain([[another], [next_log]])[1][0])
        with self.assertRaises(ValueError):
            s.relay(make_chain(chain + [[lock(nonce=3)]])[2][0])
        s = s.relay(frames[1][0]).relay(frames[0][1])
        self.assertEqual(s.pending_balance(A, ETH), 2468)
        self.assertEqual(s.pending_balance(A, ERC20), 1234)
        with self.assertRaises(ValueError):
            s.relay(make_chain(chain + [[lock(account=B)]])[2][0])

    def test_duplicate_nft_and_overflow_before_and_after_credit(self):
        for asset, n in ((ERC721, 1), (ERC1155, 2**256 - 1)):
            batch = [lock(asset, 7, n)]
            s = genesis().relay(make_proof(batch))
            repeated = [lock(asset, 7, 1, B, 2)]
            with self.assertRaises(ValueError):
                s.relay(make_chain([batch, repeated])[1][0])
            s = s.seal(1).seal(2)
            accepted = [ack(s, 1)]
            s = s.relay(make_chain([batch, accepted])[1][0])
            with self.assertRaises(ValueError):
                s.relay(make_chain([batch, accepted, repeated])[2][0])

    def test_only_exact_sequential_acknowledgement_releases(self):
        batch = [lock()]
        parent = genesis().relay(make_proof(batch)).seal(1)
        s = parent.seal(2).seal(3)
        first = ack(s, 1)
        with self.assertRaises(ValueError):
            parent.relay(make_chain([batch, [first]])[1][0])
        for wrong in (ack(s, 2), replace(first, emitter=CALL),
                      replace(first, data=ZERO + first.data[32:]),
                      replace(first, data=first.data[:32] + word(1)),
                      replace(first, topics=(*first.topics[:3], word(999)))):
            with self.assertRaises(ValueError):
                s.relay(make_chain([batch, [wrong]])[1][0])
        proof = make_chain([batch, [first]])[1][0]
        settled = s.relay(proof)
        with self.assertRaises(ValueError):
            settled.relay(proof)
        self.assertEqual(settled.balance(A, ETH), 1234)
        self.assertEqual(s.balance(A, ETH), 0)

    def test_profile_closes_before_it_can_strand_another_checkpoint(self):
        s = genesis()
        for i in range(1, 65):
            s = command(s, i)
        with self.assertRaises(ValueError):
            command(s, 65)
        self.assertEqual(len(s.outbox), 64)
        s = genesis()
        for height in range(1, 6):
            s = s.seal(height)
        with self.assertRaises(ValueError):
            command(s)
        with self.assertRaises(ValueError):
            s.relay(make_proof([lock()]))
        with self.assertRaises(ValueError):
            s.transfer(A, 1, N20, B, 0, 1)
        with self.assertRaises(ValueError):
            s.withdraw(A, 1, N20, RECIPIENT, 0, 1, 150)
        s = s.seal(6)
        with self.assertRaises(ValueError):
            s.seal(7)
        accepted = [ack(s, h) for h in range(1, 7)]
        frames = make_chain([accepted])[0]
        for frame in frames[:5]:
            s = s.relay(frame)
        with self.assertRaises(ValueError):
            s.relay(frames[5])
        self.assertEqual(s.accepted, 5)

    def test_no_receipt_or_finality_bypass(self):
        proof = make_proof([lock()])
        proof["nodes"][-1] = proof["nodes"][-1][:-2] + "00"
        for invalid in (proof, make_proof([lock()], participants=341),
                        make_proof([lock()], success=False), {"trusted": True}):
            with self.assertRaises(ValueError):
                genesis().relay(invalid)

    def test_account_ownership_atomicity_deadlines_and_replay(self):
        s = genesis().relay(make_proof([lock()]))
        for args in ((B, 1, N721, RECIPIENT, 5, 1, 102), (A, 1, N721, RECIPIENT, 6, 1, 102),
                     (A, 1, N721, RECIPIENT, 5, 1, 101), (A, 1, N20, RECIPIENT, 0, 301, 102),
                     (A, 1, N20, N20, 0, 1, 102), (A, 1, N20, addr(53), 0, 1, 102),
                     (A, 2, N20, RECIPIENT, 0, 1, 102), (A, True, N20, RECIPIENT, 0, 1, 102)):
            with self.assertRaises(ValueError):
                s.withdraw(*args)
        self.assertEqual((s.outbox, s.nonces, s.escrow), ((), (), ()))
        s = s.withdraw(A, 1, N721, RECIPIENT, 5, 1, 102)
        with self.assertRaises(ValueError):
            s.transfer(A, 1, N20, B, 0, 1)
        with self.assertRaises(ValueError):
            s.withdraw(A, 2, N721, RECIPIENT, 5, 1, 102)
        # Time alone cannot refund an entry that may already have executed.
        s = s.relay(make_chain([[lock()], [lock(nonce=2)]])[1][0])
        s = s.relay(make_chain([[lock()], [lock(nonce=2)], [lock(nonce=3)]])[2][0])
        self.assertEqual(s.eth_block, 103)
        self.assertEqual(dict(s.escrow)[N721, 5], 1)

    def test_call_binding_and_domain(self):
        s = command(genesis()).seal(1)
        message = s.outbox[0]
        self.assertEqual(dict(s.decisions)[word(1)], message.leaf)
        self.assertEqual(message.payload, encode(
            ["address", "bytes32", "uint256", "uint64", "bytes", "bytes32"],
            [TARGET, keccak(b"program"), 13, 250_000, bytes.fromhex("deadbeef") + word(1),
             keccak(b"")]))
        with self.assertRaises(ValueError):
            command(s, value=14)
        for changed in (dict(target=addr(9)), dict(code_hash=word(13)), dict(value=14),
                        dict(gas_limit=150_000), dict(data=b"test"), dict(return_hash=word(5)),
                        dict(deadline=911)):
            self.assertNotEqual(command(genesis(), **changed).outbox[0].leaf, message.leaf)
        for bad in (dict(target=CALL), dict(target=ETH), dict(target=BRIDGE), dict(target=addr(0)),
                    dict(code_hash=ZERO), dict(gas_limit=4999), dict(gas_limit=5_000_001),
                    dict(data=b"bad"), dict(data=bytes(4)), dict(data=b"a"*8193),
                    dict(return_hash=ZERO), dict(value=2**256), dict(deadline=0)):
            with self.assertRaises(ValueError):
                command(genesis(), **bad)
        self.assertNotEqual(command(genesis(word(70))).outbox_root, s.outbox_root)
        self.assertEqual(command(genesis(), decision_id=word(77)).outbox_root, s.outbox_root)
        self.assertNotEqual(command(genesis(), decision_id=word(77)).seal(1).state_root, s.state_root)

    def test_cumulative_outbox_with_promotion_and_historical_openings(self):
        s = genesis().seal(1)
        self.assertEqual(s.outbox_root, ZERO)
        for n in range(1, 6):
            s = command(s, n)
            if n in (1, 3, 5):
                s = s.seal(len(s.seals) + 1)
        for snap in s.seals:
            for i, m in enumerate(s.messages(snap.height)):
                self.assertEqual(m.nonce, i + 1)
                node, pos, width = m.leaf, i, snap.count
                path = iter(s.path(snap.height, i))
                while width > 1:
                    if pos % 2 or pos + 1 != width:
                        other = next(path)
                        pair = other + node if pos % 2 else node + other
                        node = keccak(keccak(b"6529.MerkleNode.v1") + pair)
                    pos, width = pos // 2, (width + 1) // 2
                self.assertIsNone(next(path, None))
                self.assertEqual(keccak(keccak(b"6529.OutboxRoot.v2") + word(snap.count) + node),
                                 snap.outbox_root)
            with self.assertRaises(ValueError):
                s.path(snap.height, snap.count)
        self.assertEqual(len(s.path(3, 2)), 1)
        with self.assertRaises(ValueError):
            s.seal(6)

    def test_origin_and_issuance_uniqueness(self):
        for assets in (ASSETS + (ASSETS[0],), ASSETS + (Asset(addr(70), "ERC20", False, addr(50)),),
                       (Asset(CALL, "ETH"),)):
            with self.assertRaises(ValueError):
                Ledger.genesis(D, BRIDGE, CALL, assets)
        with self.assertRaises(ValueError):
            Asset(ETH, "ETH", True)
        for initial in (((ETH, 0, A, 1),), ((N721, 1, A, 1), (N721, 1, B, 1))):
            with self.assertRaises(ValueError):
                Ledger.genesis(D, BRIDGE, CALL, ASSETS, initial)
        a = Ledger.genesis(D, BRIDGE, CALL, ASSETS).seal(1)
        b = Ledger.genesis(D, BRIDGE, CALL, reversed(ASSETS)).seal(1)
        self.assertEqual(a.state_root, b.state_root)


if __name__ == "__main__":
    main()
