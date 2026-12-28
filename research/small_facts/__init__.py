"""Install the helper, reader and original NIC application on a local Lab."""

from reader.codec import check
from tools.r19.sepolia import raw


def install(lab, link_address, pin):
    check(lab.rpc("eth_chainId") == "0x7a69", "local trial only")
    helper, _ = lab.push("ProofOpening", "constructor")
    check(helper == raw(lab.artifacts["ProofOpening"]["deployedBytecode"]["object"]),
          "unexpected opening runtime")
    lab.push("StateFacts", "constructor", link_address, pin, lab.addresses["ProofOpening"])
    lab.push("QuorumRead", "constructor", lab.addresses["StateFacts"], pin)
    check(lab.call("StateFacts", "bootstrap") == pin
          and lab.call("StateFacts", "bridge")[-20:] == raw(link_address)
          and lab.call("QuorumRead", "bridge")[-20:] == raw(link_address)
          and lab.call("QuorumRead", "reader")[-20:] == raw(lab.addresses["StateFacts"]),
          "wrong local reader installation")
