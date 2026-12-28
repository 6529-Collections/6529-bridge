"""Install reassembled, source-bound arrays with no designated submitter."""
from dataclasses import replace
from hashlib import sha256

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check, u, ZERO
from research.many_roles.install import WIN, PUBLISHED, inputs as frozen, source
from research.ordered_roles.install import permutation
from research.thousand_roles.install import REGISTER, OPEN, READY
from tools.r19.daily_cost import hx
from tools.r19.native_delivery import LATEST
from tools.r19.sepolia import ROOT, raw
from .build import ROLE, PROOF, GROUP, PAGE


def inputs(archive, size):
    table, proof, root = frozen(archive, size)
    packed = b"".join(table.pages)
    check(len(packed) == size * 184 and len(table.hashes) == len(table.heads) == size, "incomplete inputs")
    pages, parts = [], []
    for offset in range(0, size, PAGE):
        part = ZERO
        for j in range(offset, min(offset + PAGE, size)):
            part = keccak(part + table.hashes[j] + table.heads[j])
        parts.append(part)
        pages.append(packed[184 * offset:184 * (offset + PAGE)])
    return replace(table, pages=tuple(pages), commitments=tuple(parts)), proof, root


def chunks(table):
    for i in range(0, len(table.hashes), GROUP):
        data = b"".join(table.hashes[i:i + GROUP] + table.heads[i:i + GROUP])
        yield keccak(data), data


def install(lab, archive, size):
    pins = source(size)
    table, proof, root = inputs(archive, size)
    state = decode(LATEST, lab.call(WIN, "latest"))
    check(state[:5] == (root, 33, 264, 264, 1) and lab.call(WIN, "head") == pins.head
          and lab.call(WIN, "authorized", 20747) == table.roster and lab.call(WIN, "bootstrap") == pins.anchor
          and lab.call(WIN, "plan") == pins.plan and lab.call(WIN, "grantPin") == ZERO, "different old authority")
    start = len(lab.receipts)
    lab.push(PROOF, "constructor")
    helper = lab.addresses[PROOF]
    check(lab.rpc("eth_getCode", helper, "latest") == lab.artifacts[PROOF]["deployedBytecode"]["object"],
          "wrong proof reader")
    lab.push(ROLE, "constructor", lab.addresses[WIN], helper)
    check(lab.call(ROLE, "verifier") == ZERO, "early verifier")
    lab.push(ROLE, "startVerifier", (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes(), seat=2, preview=1)
    check(lab.call(ROLE, "manifest") == ZERO and lab.call(ROLE, "authority") == root
          and lab.call(ROLE, "configPin") == table.config and lab.call(ROLE, "roster") == table.roster
          and decode(["address"], lab.call(ROLE, "prefix")) == (lab.addresses[WIN],)
          and decode(["address"], lab.call(ROLE, "proofReader")) == (helper,)
          and lab.call(ROLE, "verifier") != ZERO and lab.call(ROLE, "COUNT") == u(size, 32), "wrong grant context")

    def post(method, *args, seat):
        _, (event,) = lab.push(ROLE, method, *args, seat=seat, preview=3-seat)
        bill = lab.receipts[-1]
        check(event["address"] == lab.addresses[ROLE] and not event["removed"]
              and event["transactionHash"] == bill["tx"] and event["blockHash"] == bill["block"], "wrong event")
        check(lab.call(ROLE, "manifest") == (table.pin if method == "complete" else ZERO), "wrong readiness")
        return event["topics"], event["data"]

    def code(addr, data):
        check(raw(lab.rpc("eth_getCode", addr, "latest")) == b"\0" + data, "mismatched immutable table")

    materials = list(chunks(table))
    for i, (digest, data) in enumerate(reversed(materials)):
        event = post("publish", data, seat=1 + i % 2)
        addr = lab.call(ROLE, "chunks", digest)
        check(event == ([PUBLISHED, hx(digest)], hx(addr)), "different chunk")
        code(hx(addr[-20:]), data)
    check(post("register", [d for d, _ in materials], proof, seat=1)
          == ([REGISTER, hx(root)], hx(table.assignment + table.openings)), "different assignment")
    lab.receipts[-1].update(registrationSha256=sha256(proof).hexdigest(), registrationBlockRoot=hx(root))
    addr, = decode(["address"], lab.call(ROLE, "pages"))
    code(addr, b"".join(table.commitments))
    for step, page in enumerate(reversed(range(len(table.pages))), start=1):
        event = post("openPage", page, table.pages[page], seat=1 + step % 2)
        check(event == ([OPEN, hx(u(page, 32))], hx(table.commitments[page]))
              and lab.call(ROLE, "opened") == u(step, 32), "bad page")
        lab.receipts[-1].update(page=page, commitment=hx(table.commitments[page]))
    order = permutation(table.pages)
    check(post("complete", order, seat=2) == ([READY, hx(table.pin)], "0x"), "bad completion")
    lab.receipts[-1].update(orderSha256=sha256(order).hexdigest())
    grant, locations = decode(["bytes32", "address[]"], lab.call(ROLE, "descriptorTables"))
    check(grant == table.assignment, "different grant")
    for address, data in zip(locations, table.pages, strict=True):
        code(address, data)
    check(all(r["gas"] < 16000000 and r["size"] <= 125000 for r in lab.receipts[start:]), "over cap")
    return table.pin
