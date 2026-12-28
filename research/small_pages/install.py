"""Install the 1,000-seat proof helper, duty checks and ordered pages."""

from dataclasses import replace
from hashlib import sha256
from eth_abi import decode
from eth_hash.auto import keccak
from reader.codec import check, ZERO, u
from research.ordered_roles.install import permutation
from research.thousand_roles.install import (
    WIN, NAME, OPEN, READY, REGISTER, HEAD, inputs as frozen, _event,
)
from research.thousand_prefix.source import ANCHOR, PLAN
from tools.r19.native_delivery import LATEST
from tools.r19.sepolia import ROOT, raw
from tools.r19.daily_cost import hx
from .build import PROOF, PAGE, COUNT


def inputs(archive):
    table, proof, root = frozen(archive)
    packed = b"".join(table.pages)
    pages, commitments = [], []
    for offset in range(0, COUNT, PAGE):
        data = packed[184 * offset:184 * (offset + PAGE)]
        check(len(data) == 184 * PAGE, "incomplete page")
        part = ZERO
        for j in range(offset, offset + PAGE):
            part = keccak(part + table.hashes[j] + table.heads[j])
        commitments.append(part)
        pages.append(data)
    return replace(table, pages=tuple(pages), commitments=tuple(commitments)), proof, root


def install(lab, archive):
    table, proof, root = inputs(archive)
    state = decode(LATEST, lab.call(WIN, "latest"))
    check(state[:5] == (root, 33, 264, 264, 1) and lab.call(WIN, "head") == HEAD
          and lab.call(WIN, "authorized", 20747) == table.roster and lab.call(WIN, "bootstrap") == ANCHOR
          and lab.call(WIN, "plan") == PLAN and lab.call(WIN, "grantPin") == ZERO, "different old authority")
    start = len(lab.receipts)
    lab.push(PROOF, "constructor")
    helper = lab.addresses[PROOF]
    check(lab.rpc("eth_getCode", helper, "latest") == lab.artifacts[PROOF]["deployedBytecode"]["object"],
          "wrong role proof code")
    init = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    lab.push(NAME, "constructor", lab.addresses[WIN], helper)
    check(lab.call(NAME, "verifier") == ZERO, "early verifier")
    lab.push(NAME, "startVerifier", init, seat=2, preview=1)
    check(lab.call(NAME, "manifest") == ZERO and lab.call(NAME, "authority") == root
          and lab.call(NAME, "configPin") == table.config and lab.call(NAME, "roster") == table.roster
          and decode(["address"], lab.call(NAME, "prefix")) == (lab.addresses[WIN],)
          and decode(["address"], lab.call(NAME, "proofReader")) == (helper,)
          and lab.call(NAME, "verifier") != ZERO, "different enrollment")
    _, (log,) = lab.push(NAME, "register", table.hashes, table.heads, proof, seat=1, preview=2)
    _event(lab, log, REGISTER, root, table.assignment + table.openings)
    check(lab.call(NAME, "manifest") == ZERO, "premature grant")
    lab.receipts[-1].update(registrationSha256=sha256(proof).hexdigest(), registrationBlockRoot=hx(root))
    for i, page in enumerate([9] + [k for k in range(len(table.pages)) if k != 9]):
        seat = 2 - i % 2
        _, (log,) = lab.push(NAME, "openPage", page, table.pages[page], seat=seat, preview=3-seat)
        _event(lab, log, OPEN, u(page, 32), table.commitments[page])
        check(lab.call(NAME, "manifest") == ZERO and lab.call(NAME, "opened") == u(i + 1, 32), "early readiness")
        lab.receipts[-1].update(page=page, commitment=hx(table.commitments[page]))
    order = permutation(table.pages)
    _, (log,) = lab.push(NAME, "complete", order, seat=2, preview=1)
    _event(lab, log, READY, table.pin)
    lab.receipts[-1].update(orderSha256=sha256(order).hexdigest())
    grant, pages = decode(["bytes32", "address[]"], lab.call(NAME, "descriptorTables"))
    check(lab.call(NAME, "manifest") == table.pin and grant == table.assignment, "different role assignment")
    for address, packed in zip(pages, table.pages, strict=True):
        check(raw(lab.rpc("eth_getCode", address, "latest")) == b"\0" + packed, "different installed keys")
    check(all(r["gas"] < 16000000 and r["size"] <= 125000 for r in lab.receipts[start:]), "over cap")
    return table.pin
