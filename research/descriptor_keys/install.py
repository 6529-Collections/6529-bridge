"""Install the isolated role getter and read-only frame constructor on a local Lab."""

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check, u
from tools.r19.daily_cost import hx
from tools.r19.annual_cost_local import artifact
from tools.r19.sepolia import raw, calldata
from .build import role

READER = "DescriptorKeys"


def install_roles(lab, archive, size):
    if size == 1000:
        from research.thousand_roles.install import install as old
        return old(lab, archive)
    from research.many_roles.install import install as larger
    return larger(lab, archive, size)


def deploy_reader(lab, size):
    name = role(size)
    lab.push(READER, "constructor", lab.addresses[name], size)
    check(lab.call(READER, "count") == u(size, 32)
          and decode(["address"], lab.call(READER, "duties")) == (lab.addresses[name],), "wrong reader")
    result = {}
    for contract in (name, READER):
        art = artifact(lab.out, contract, contract)
        code = raw(lab.rpc("eth_getCode", lab.addresses[contract], "latest"))
        tx = next(r for r in lab.receipts if r["action"] == contract + ".constructor")
        result[contract] = dict(address=lab.addresses[contract], tx=tx["tx"], init=tx["calldata"],
                                creation=hx(keccak(raw(art["bytecode"]["object"]))), runtime=hx(keccak(code)),
                                runtimeBytes=len(code), gas=tx["gas"])
    return result


def install(lab, archive, size):
    manifest = install_roles(lab, archive, size)
    return dict(manifest=hx(manifest), contracts=deploy_reader(lab, size))
