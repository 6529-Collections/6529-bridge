"""Install the code-pinned helper set on a new local rehearsal chain."""

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.sepolia import raw

HELPERS = ("ThousandOpenings", "Projection", "StartCheck", "FrameCheck")
GETTERS = ("openings", "projection", "startCheck", "frameCheck")
BRIDGE = "SliceLink"


def install(lab, duty_address, pin, prior):
    check(lab.rpc("eth_chainId") == hex(31337), "expected a local rehearsal")
    addresses = []
    for name in HELPERS:
        code, logs = lab.push(name, "constructor")
        expected = raw(lab.artifacts[name]["deployedBytecode"]["object"])
        check(code == expected and not logs, "wrong module " + name)
        addresses.append(lab.addresses[name])
        lab.receipts[-1]["runtimeKeccak"] = keccak(code).hex()
    deployed, logs = lab.push(BRIDGE, "constructor", duty_address, pin, prior, *addresses)
    check(not logs and lab.call(BRIDGE, "bootstrap") == pin, "wrong installed bridge")
    for getter, expected in zip(GETTERS, addresses, strict=True):
        check(decode(["address"], lab.call(BRIDGE, getter)) == (expected,), "wrong module address")
    lab.receipts[-1]["runtimeKeccak"] = keccak(deployed).hex()
    return lab.addresses[BRIDGE]
