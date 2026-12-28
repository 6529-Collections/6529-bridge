"""Install the signed role pages followed by a single ordered-key check."""

from hashlib import sha256

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import ZERO, check, u
from research.descriptor_keys.build import role
from research.many_roles.install import WIN, PUBLISHED, chunks, inputs, source
from research.thousand_roles.install import REGISTER, OPEN, READY
from tools.r19.daily_cost import hx
from tools.r19.native_delivery import LATEST
from tools.r19.sepolia import ROOT, raw


def permutation(pages):
    rows = b"".join(pages)
    check(len(rows) % 184 == 0, "unaligned enrollment")
    hashes = [keccak(rows[i + start:i + start + 40])
              for i in range(0, len(rows), 184) for start in (32, 72, 112)]
    return b"".join(u(i, 2) for i in sorted(range(len(hashes)), key=hashes.__getitem__))


def install(lab, archive, size):
    name = role(size)
    pins = source(size)
    table, proof, root = inputs(archive, size)
    state = decode(LATEST, lab.call(WIN, "latest"))
    check(state[:5] == (root, 33, 264, 264, 1) and lab.call(WIN, "head") == pins.head
          and lab.call(WIN, "authorized", 20747) == table.roster and lab.call(WIN, "bootstrap") == pins.anchor
          and lab.call(WIN, "plan") == pins.plan and lab.call(WIN, "grantPin") == ZERO, "different authority")
    lab.push(name, "constructor", lab.addresses[WIN], (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes())
    check(lab.call(name, "manifest") == ZERO and lab.call(name, "authority") == root
          and lab.call(name, "configPin") == table.config and lab.call(name, "roster") == table.roster
          and decode(["address"], lab.call(name, "prefix")) == (lab.addresses[WIN],), "wrong enrollment")

    def post(method, *args, seat):
        _, (event,) = lab.push(name, method, *args, seat=seat, preview=3 - seat)
        receipt = lab.receipts[-1]
        check(receipt["size"] <= 125000 and receipt["gas"] < 16000000
              and event["address"] == lab.addresses[name] and not event["removed"]
              and event["transactionHash"] == receipt["tx"] and event["blockHash"] == receipt["block"],
              "invalid enrollment receipt")
        check(lab.call(name, "manifest") == (table.pin if method == "complete" else ZERO), "wrong readiness")
        return event["topics"], event["data"]

    if size == 1000:
        evidence = table.hashes, table.heads, proof
        page_order = (9, 0, 8, 1, 7, 2, 6, 3, 5, 4)
    else:
        materials = list(chunks(table))
        for i, (digest, data) in enumerate(reversed(materials)):
            event = post("publish", data, seat=1 + i % 2)
            address = lab.call(name, "chunks", digest)
            check(event == ([PUBLISHED, hx(digest)], hx(address))
                  and lab.rpc("eth_getCode", hx(address[-20:]), "latest") == hx(b"\0" + data), "wrong fragment")
        evidence = [digest for digest, _ in materials], proof
        page_order = reversed(range(len(table.pages)))
    check(post("register", *evidence, seat=1) == ([REGISTER, hx(root)], hx(table.assignment + table.openings)),
          "registration mismatch")
    lab.receipts[-1].update(registrationSha256=sha256(proof).hexdigest(), registrationBlockRoot=hx(root))
    for step, page in enumerate(page_order, start=1):
        event = post("openPage", page, table.pages[page], seat=1 + step % 2)
        check(event == ([OPEN, hx(u(page, 32))], hx(table.commitments[page]))
              and lab.call(name, "opened") == u(step, 32), "bad page")
        lab.receipts[-1].update(page=page, commitment=hx(table.commitments[page]))
    order = permutation(table.pages)
    check(post("complete", order, seat=2) == ([READY, hx(table.pin)], "0x"), "bad completion")
    lab.receipts[-1].update(orderSha256=sha256(order).hexdigest())
    grant, tables = decode(["bytes32", "address[]"], lab.call(name, "descriptorTables"))
    check(grant == table.assignment, "wrong grant")
    for address, packed in zip(tables, table.pages, strict=True):
        check(raw(lab.rpc("eth_getCode", address, "latest")) == b"\0" + packed, "different installed keys")
    return table.pin
