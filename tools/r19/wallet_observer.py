"""Read wallet and consolidated TDH on a local compact verifier.

Create the observer after compact_cost.Local on daily_cost.chain(). The
caller supplies the bootstrap, target root and wallet independently. The
bridge establishes native finality. A CLI record and wallet path only open
its accepted state. Each view is a read at one numbered local EVM block.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import array, blob, check, fields, parse

from . import daily_wallet
from .annual_cost_local import THIRD, artifact, bill
from .certified_standing import APP, DEPLOYER, FEED
from .compact_cost import tx_receipt
from .daily_cost import hx
from .local_record import day_keys, decode_bundle
from .sepolia import calldata, raw
from .state_fixture import DAILY_NETWORK, cycle_root

LATEST = "(bytes32,bytes32,bytes32,uint64,uint64,uint64,uint64,uint32,bytes32,bytes32,bytes32,uint32)"
RESULT = ["uint32", "bytes32", "(bytes32,uint64,uint64,uint8)"]


def _local(rpc):
    check(rpc("eth_chainId") == hex(31337) and rpc("web3_clientVersion").lower().startswith("anvil"),
          "local Anvil required")


def _getter(rpc, address, method, tag):
    tx = {"to": hx(address), "data": hx(keccak(method.encode())[:4])}
    return raw(rpc("eth_call", tx, tag))


def _inputs(snapshot, folder, wallet, accepted):
    """Open the four native-tdh rows and the selected wallet's daily Merkle path."""
    fields(snapshot, "record proofs")
    row = array(snapshot["proofs"], 4, 4)[2]
    fields(row, "key member stateProof")
    day = int.from_bytes(blob(row["key"], 6)[2:], "big")
    check(day > 0, "missing day")
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    sample = decode_bundle(canonical, day_keys(day, wallet), accepted[0])
    b = sample.block
    state = keccak(sample.record[-576:])
    check(accepted[:10] == (b.network, b.root, state, b.epoch, b.slot, b.height, b.native_ms,
                            b.rule, b.words[17], b.words[12]), "record differs from accepted state")

    final, meta, daily, auth = sample.proofs
    check(all(item[2] is not None for item in sample.proofs), "missing native opening")
    check(len(final[2]) == 145 and meta[2] == day.to_bytes(4, "big"), "wrong applied day")
    check(len(auth[2]) == 98 and auth[2][12:32] == wallet, "different validator wallet")
    check(cycle_root(day, daily[2]) == b.words[9], "different TDH export")

    source = (folder / f"{day}.json").read_bytes()
    d = parse(source)
    check(d["day"] == day and blob(d["network"]) == DAILY_NETWORK and blob(d["root"]) == b.words[9]
          and blob(d["dayValue"], 284) == b"\x0d\x03\x00\x01" + daily[2], "different daily record")
    selected = [o for o in d["openings"] if blob(o["wallet"], 20) == wallet]
    check(len(selected) == 1, "expected exactly one opening for the selected wallet")
    opening = {k: selected[0][k] for k in ("wallet", "standing", "index", "siblings")}
    _, subject, leaf = daily_wallet.verify({**d, **opening})
    check(subject == wallet, "wallet mismatch")
    standing, index, siblings = leaf
    arguments = (b.root, wallet, (meta[1], daily[1], standing, index, siblings))
    result = (day, daily[2][8:40], standing)
    info = {
        "network": hx(b.network), "root": hx(b.root), "stateCommitment": hx(state),
        "height": b.height, "slot": b.slot, "epoch": b.epoch, "rule": b.rule, "nativeMs": b.native_ms,
        "day": day, "ruleId": hx(result[1]), "wallet": hx(wallet), "cid": hx(standing[0]),
        "walletTDH": standing[2], "identityTDH": standing[1], "walletCount": standing[3],
        "recordSha256": sha256(sample.record).hexdigest(), "snapshotSha256": sha256(canonical).hexdigest(),
        "daySha256": sha256(source).hexdigest(),
    }
    return arguments, result, info


@dataclass(frozen=True)
class WalletObserver:
    rpc: Callable
    contract: dict
    bootstrap: bytes
    deployment: dict
    address = THIRD

    @property
    def gas(self):
        return self.deployment["gas"]

    @property
    def code_sha256(self):
        return self.deployment["codeSha256"]

    def view(self, snapshot: dict, folder: Path, wallet: bytes, expected_root: bytes) -> dict:
        """Return checked values and a gas estimate. No read transaction is sent."""
        rpc = self.rpc
        _local(rpc)
        check(type(expected_root) is bytes and len(expected_root) == 32 and any(expected_root), "expected root")
        block = rpc("eth_getBlockByNumber", "latest", False)
        tag = block["number"]
        code = raw(rpc("eth_getCode", hx(self.address), tag))
        check(sha256(code).hexdigest() == self.code_sha256 and
              _getter(rpc, APP, "bootstrap()", tag) == self.bootstrap, "reader or bootstrap changed")
        latest = _getter(rpc, APP, "latest()", tag)
        accepted, = decode([LATEST], latest)
        check(encode([LATEST], [accepted]) == latest and accepted[1] == expected_root, "wrong accepted root")
        inputs, expected, info = _inputs(snapshot, folder, wallet, accepted)
        data = calldata(self.contract, "walletTdh", *inputs)
        tx = {"to": hx(self.address), "from": hx(wallet), "data": data}
        answer = raw(rpc("eth_call", tx, tag))
        check(answer == encode(RESULT, expected), "StateFacts.walletTdh disagrees with native opening")
        estimate = int(rpc("eth_estimateGas", tx, tag), 16)
        check(estimate > 0 and rpc("eth_getBlockByNumber", tag, False)["hash"] == block["hash"],
              "missing estimate or replaced local block")
        info.update(gasEstimate=estimate, callBytes=len(raw(data)), calldataSha256=sha256(raw(data)).hexdigest(),
                    destinationBlock=int(tag, 16), destinationHash=block["hash"])
        return info


def deploy(rpc, bridge_address: bytes, bootstrap: bytes, artifacts: Path) -> WalletObserver:
    """Install StateFacts at the third creation by the local first account."""
    _local(rpc)
    check(type(bridge_address) is bytes and bridge_address == APP, "expected local APP")
    check(type(bootstrap) is bytes and len(bootstrap) == 32 and any(bootstrap), "expected bootstrap")
    check(rpc("eth_accounts")[0] == hx(DEPLOYER) and
          int(rpc("eth_getTransactionCount", hx(DEPLOYER), "latest"), 16) == 2 and
          rpc("eth_getCode", hx(FEED), "latest") != "0x" and
          _getter(rpc, APP, "bootstrap()", "latest") == bootstrap, "expected pinned local helper and bridge")
    contract = artifact(artifacts, "StateFacts", "StateFacts")
    data = calldata(contract, "constructor", APP, bootstrap)
    costs = bill(rpc, data, None, created=THIRD)
    receipt = tx_receipt(rpc)
    tag = receipt["blockNumber"]
    code = raw(rpc("eth_getCode", hx(THIRD), tag))
    check(receipt["contractAddress"] == hx(THIRD) and int(receipt["gasUsed"], 16) == costs["gas"]
          and _getter(rpc, THIRD, "bridge()", tag) == APP.rjust(32, b"\0")
          and _getter(rpc, THIRD, "bootstrap()", tag) == bootstrap, "wrong deployed reader")
    deployment = {
        "gas": costs["gas"], "tx": receipt["transactionHash"], "block": receipt["blockHash"],
        "number": int(tag, 16), "address": hx(THIRD), "codeKeccak": hx(keccak(code)),
        "codeSha256": sha256(code).hexdigest(),
    }
    return WalletObserver(rpc, contract, bootstrap, deployment)
