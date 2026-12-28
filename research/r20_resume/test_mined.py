"""Bind the local replay to a single mined transaction at one canonical height."""

from unittest import TestCase
from unittest.mock import Mock

from .host import mined_transaction


class Mined(TestCase):
    def setUp(self):
        self.txid = "0x" + "12" * 32
        self.location = {
            "blockNumber": "0x40",
            "transactionIndex": "0x0",
            "blockHash": "0x" + "56" * 32,
        }
        self.receipt = dict(self.location, transactionHash=self.txid)
        self.tx = dict(self.location, hash=self.txid)
        self.block = {
            "number": "0x40",
            "hash": self.location["blockHash"],
            "transactions": [self.tx],
        }

    def test_mined_while_pending_by_hash(self):
        def reply(method, *args):
            if method == "eth_getTransactionByHash":
                return dict(self.tx, blockHash=None)
            return self.block

        rpc = Mock(side_effect=reply)
        self.assertIs(mined_transaction(rpc, self.receipt, 64, self.txid), self.tx)
        rpc.assert_called_once_with("eth_getBlockByNumber", "0x40", True)

    def test_wrong_receipt(self):
        for key, value in [
            ("transactionHash", "other"),
            ("transactionIndex", "0x1"),
            ("blockNumber", "0x3f"),
            ("blockHash", None),
        ]:
            rpc = Mock()
            with self.subTest(key=key), self.assertRaises(ValueError):
                mined_transaction(rpc, {**self.receipt, key: value}, 64, self.txid)
            rpc.assert_not_called()

    def test_wrong_block(self):
        for block in [
            None,
            dict(self.block, hash="other"),
            dict(self.block, number="0x41"),
            dict(self.block, transactions=[]),
            dict(self.block, transactions=[self.tx, self.tx]),
        ]:
            with self.subTest(block=block), self.assertRaises(ValueError):
                mined_transaction(Mock(return_value=block), self.receipt, 64, self.txid)

    def test_wrong_mined_transaction(self):
        for key, value in [
            ("hash", "other"),
            ("transactionIndex", "0x1"),
            ("blockNumber", "0x3f"),
            ("blockHash", None),
            ("blockHash", "other"),
        ]:
            block = dict(self.block, transactions=[{**self.tx, key: value}])
            with self.subTest(key=key), self.assertRaises(ValueError):
                mined_transaction(Mock(return_value=block), self.receipt, 64, self.txid)
