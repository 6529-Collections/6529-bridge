"""Finalized dummy receipts and local ownership consistency checks."""
import unittest
from eth_abi import encode
from ethproof import Log
from ethproof.fixtures import make_chain
from .continuity import Holding
from .test_ledger import (A, B, BRIDGE, D, EXPIRED, IMPORTS, ORIGINALS, ERC721, RECIPIENT,
                          ack, advance, genesis, lock, word)


class Continuity(unittest.TestCase):
    def test_one_owner_across_escrow_transfer_and_return(self):
        history = Holding((ERC721,5),A,1,10)
        identities = {RECIPIENT:B}
        receipts = []
        s = advance(genesis(),receipts,[lock(ERC721,5,1)]).seal(1).seal(2)
        with self.assertRaisesRegex(ValueError,"unsettled"):
            history.observe(s,11,ERC721,identities)
        s = advance(s,receipts,[ack(s,1)])
        history = history.observe(s,11,ERC721,identities)
        self.assertEqual((history.owner,history.since),(A,1))
        with self.assertRaisesRegex(ValueError,"two claims"):
            history.observe(s,12,RECIPIENT,identities)
        with self.assertRaisesRegex(ValueError,"missing"):
            history.observe(s,13,ERC721,identities)
        s = s.transfer(A,1,ERC721,B,5,1).seal(3).seal(4)
        s = advance(s,receipts,[ack(s,2),ack(s,3)])
        history = history.observe(s,12,ERC721,identities)
        self.assertEqual((history.owner,history.since),(B,12))
        s = s.withdraw(B,1,ERC721,RECIPIENT,5,1,200)
        with self.assertRaisesRegex(ValueError,"unsettled"):
            history.observe(s,13,ERC721,identities)
        self.assertEqual(history.observe(s,13,RECIPIENT,identities).since,12)

    def test_refund_all_seven_routes_once(self):
        batches = []
        s = advance(genesis(),batches,[lock(*x) for x in IMPORTS]).seal(1).seal(2)
        s = advance(s,batches,[ack(s,1)])
        rows = IMPORTS + ORIGINALS
        for nonce,(vault,token_id,amount) in enumerate(rows,1):
            s = s.withdraw(A,nonce,vault,RECIPIENT,token_id,amount,103)
        s = s.seal(3).seal(4)
        s = advance(s,batches,[ack(s,2),ack(s,3)])
        logs = [Log(BRIDGE,(EXPIRED,D,word(m.nonce),m.leaf),
                    encode(["address","uint64"],[m.adapter,m.deadline])) for m in s.outbox]
        s = advance(s,batches,logs)
        for v,i,n in rows:
            self.assertEqual((s.balance(A,v,i),s.pending_balance(A,v,i)),(0,n))
        for proof in make_chain(batches)[-1]:
            with self.assertRaises(ValueError):
                s.relay(proof)
        s = s.seal(5).seal(6)
        s = advance(s,batches,[ack(s,4),ack(s,5)])
        for v,i,n in rows:
            self.assertEqual((s.balance(A,v,i),s.balance(B,v,i)),(n,0))
        self.assertEqual(s.check().escrow,())
