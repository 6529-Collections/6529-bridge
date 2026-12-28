"""Lifecycle checks for the private replay's loopback connection."""
import json
import unittest
from unittest.mock import MagicMock, patch

from . import replay


class LocalTests(unittest.TestCase):
    def setUp(self):
        self.process = self.enterContext(patch.object(replay.subprocess, "Popen"))
        self.child = self.process.return_value.__enter__.return_value
        self.child.poll.return_value = None
        handle = self.enterContext(patch.object(replay.socket, "socket"))
        handle.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 12345)
        self.open = self.enterContext(patch.object(replay.http.client, "HTTPConnection"))

    @staticmethod
    def channel(*responses):
        conn = MagicMock()
        conn.getresponse.return_value.read.side_effect = [
            json.dumps({"result": "0x7a69"}), json.dumps({"result": "0x0"}), *responses,
        ]
        return conn

    def test_connection_lives_for_one_chain_including_rpc_errors(self):
        first = self.channel('{"error":{"code":3}}', '{"result":1}')
        second = self.channel('{"result":2}')
        self.open.side_effect = [first, second]
        with replay.local() as rpc:
            with self.assertRaises(ValueError):
                rpc("eth_call")
            first.close.assert_not_called()
            self.assertEqual(rpc("eth_blockNumber"), 1)
        first.close.assert_called_once()
        with replay.local() as rpc:
            self.assertEqual(rpc("eth_blockNumber"), 2)
        second.close.assert_called_once()
        self.assertEqual(self.open.call_count, 2)

    def test_readiness_can_reconnect(self):
        conn = self.channel('{"result":3}')
        conn.request.side_effect = [ConnectionRefusedError(), None, None, None]
        self.open.return_value = conn
        with patch.object(replay.time, "sleep"), replay.local() as rpc:
            self.assertEqual(rpc("eth_blockNumber"), 3)
            conn.close.assert_called_once()
        self.assertEqual(conn.close.call_count, 2)

    def test_failed_submission_does_not_retry(self):
        conn = self.channel(ConnectionResetError())
        self.open.return_value = conn
        with self.assertRaises(ConnectionResetError), replay.local() as rpc:
            rpc("eth_sendTransaction", {})
        calls = [json.loads(call.args[2])["method"] for call in conn.request.call_args_list]
        self.assertEqual(calls, ["eth_chainId", "eth_blockNumber", "eth_sendTransaction"])
        conn.close.assert_called()
        self.child.terminate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
