"""Measure real, zero-value 02b delivery on a private ephemeral Prague chain."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns, sleep

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.link_packing.packet import pack, unpack
from tools.r19.compact_cost import tx_record
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import (
    ADVANCED,
    NIC,
    PREFIX,
    REGISTERED,
    STATE,
    Lab,
    fixed,
    install,
)
from tools.r19.shs_link_cost import ENDORSED, REGISTERED_LINK_SHA
from tools.r19.shs_links import CASES, LINK, RUNS

from .prover import PROFILES, WORDS, prepare

E = bytes.fromhex("5500d12879b176d6fe06feb36d5c25b1f8e93f43cda078db56d9692dd3578a0d")
T = bytes.fromhex("2d0ba4e92db93729f1a070304c9d7f776618a6030813b448352b518f08a8b7a6")
STATE_ROOT = bytes.fromhex(
    "da5889896c91a68e67c20ef901ed6ad16884738c9d52b75815439f43ed455a59"
)
PROVEN = hx(keccak(b"Proven(bytes32,bytes32,bytes32)"))
READ = hx(keccak(b"Observed(bytes32,bytes32,int128,uint64)"))
EXPECTED = encode(["bytes32", "int128", "uint64"], [E, 36, 1])


def test_case():
    first, epochs, packets = decode(
        RUNS, fixed(PREFIX.with_name("links-02.abi"), REGISTERED_LINK_SHA)
    )
    check(list(zip(first, epochs, strict=True)) == CASES, "wrong test ordering")
    packet = packets[1]
    (link,) = decode([LINK], packet)
    check(
        encode([LINK], [link]) == packet
        and link[0][0][2] == 296
        and link[1][0][2] == 311,
        "wrong selection",
    )
    check([b[0][2] for b in link[6]] == list(range(312, 321)), "wrong suffix")
    check(
        not link[6][0][6] and sum(bool(b[6]) for b in link[6]) == 6, "wrong vote count"
    )
    return packet, link


def rename(lab, old, new):
    for d in (lab.artifacts, lab.addresses):
        d[new] = d.pop(old)


def setup(lab, workspace, verifier, runtime, packed):
    from tools.r19.shs_frames import BUNDLE

    old_pin, _, claim, weights = install(lab, direct=True, trial=REGISTERED)
    check(list(weights) == WORDS[:6], "wrong registered weights")
    check(
        lab.call("ShsLink", "latest")
        and lab.call("StateFacts", "bootstrap") == old_pin,
        "wrong direct reader",
    )
    shared = len(lab.receipts) - 2
    lab.push("QuorumRead", "constructor", lab.addresses["StateFacts"], old_pin)
    if packed:
        lab.push("PacketRead", "constructor", lab.addresses["QuorumRead"], False)
        rename(lab, "PacketRead", "directPacked")
    rename(lab, "QuorumRead", "directRead")
    rename(lab, "StateFacts", "directFacts")
    baseline = len(lab.receipts)
    base = lab.out
    lab.out = workspace
    answer, _ = lab.push(verifier, "constructor")
    check(answer == runtime, "different verifier runtime")
    lab.out = base
    prior = decode(
        BUNDLE, fixed(PREFIX.with_name("suffix-02.abi"), REGISTERED.bundle_sha)
    )[0][0]
    address = lab.addresses[verifier]
    lab.push(
        "QuorumLink",
        "constructor",
        lab.addresses["TrialDuties"],
        prior,
        address,
        keccak(runtime),
    )
    pin = lab.call("QuorumLink", "bootstrap")
    check(
        pin != old_pin
        and lab.call("QuorumLink", "program") == keccak(runtime)
        and lab.call("QuorumLink", "verifier")[-20:] == raw(address),
        "wrong proof contract",
    )
    lab.push("StateFacts", "constructor", lab.addresses["QuorumLink"], pin)
    lab.push("QuorumRead", "constructor", lab.addresses["StateFacts"], pin)
    if packed:
        lab.push("PacketRead", "constructor", lab.addresses["QuorumRead"], True)
    check(lab.call("QuorumRead", "SUBJECT") == NIC[3:35], "wrong subject")
    return claim, {"shared": shared, "direct": baseline, "proved": len(lab.receipts)}


def mined(lab, work, contract, label, payload, seat, accept):
    """Run only against this rehearsal's disposable accounts and contracts."""
    rpc = lab.rpc
    check(rpc("eth_chainId") == hex(31337) and seat in (1, 2), "wrong destination")
    to = lab.addresses[contract]
    data = raw(payload)
    check(len(data) <= 262144, "application input limit")
    tx = {"to": to, "data": payload, "gas": hex(16000000), "value": "0x0"}
    path = work / (label + ".abi")
    path.write_bytes(data)
    start = perf_counter_ns()
    if accept:
        for sender in (3 - seat, seat):
            tx["from"] = lab.users[sender]
            check(
                raw(rpc("eth_call", tx, "latest")) == EXPECTED,
                "preview disagrees with native NIC",
            )
    tx["from"] = lab.users[seat]
    at = perf_counter_ns()
    tid = rpc("eth_sendTransaction", tx)
    for _ in range(100):
        receipt = rpc("eth_getTransactionReceipt", tid)
        if receipt is not None:
            break
        sleep(0.02)
    after = perf_counter_ns()
    check(
        receipt
        and receipt["transactionHash"] == tid
        and receipt["from"] == tx["from"]
        and receipt["to"] == to
        and receipt["status"] == hex(int(accept)),
        "wrong destination status for " + label,
    )
    block = rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
    check(
        receipt["blockHash"] == block["hash"] and block["transactions"] == [tid],
        "wrong local block",
    )
    sent = rpc("eth_getTransactionByHash", tid)
    check(
        raw(sent["input"]) == data and int(sent["value"], 16) == 0 and sent["to"] == to,
        "different application data",
    )
    check(
        accept or (not receipt["logs"] and int(receipt["gasUsed"], 16) < 16000000),
        "invalid refusal",
    )
    record = tx_record(receipt, label, payload)
    record.update(
        accepted=accept,
        recipient=to,
        seat=seat,
        simulationSeat=(3 - seat if accept else None),
        simulationMs=(at - start) / 1e6,
        inclusionMs=(after - at) / 1e6,
        calldataSha256=sha256(data).hexdigest(),
        events=[
            {"address": g["address"], "topics": g["topics"], "data": g["data"]}
            for g in receipt["logs"]
        ],
    )
    lab.receipts.append(record)
    print(label, record["gas"], record["size"], flush=True)
    return record


def compare(lab, name, receipt, program=None, proof=None):
    (state,) = decode([STATE], lab.call(name, "latest"))
    version = 3 if program is None else 4
    check(
        state[1:6] == (E, STATE_ROOT, 37, 296, 296)
        and state[6] == 20746 * 86400000 + 296 * 300000
        and state[7] == 2
        and state[-1] == version,
        "unexpected state",
    )
    address = lab.addresses[name]
    events = []
    if program is not None:
        statement = keccak(encode(["uint256[]"], [WORDS]))
        events.append(
            {
                "address": address,
                "topics": [PROVEN, hx(program), hx(statement)],
                "data": hx(keccak(proof)),
            }
        )
    events.extend(
        [
            {
                "address": address,
                "topics": [ENDORSED, hx(E), hx(T)],
                "data": hx(encode(["uint64", "uint64"], [89000, 87500])),
            },
            {
                "address": address,
                "topics": [ADVANCED, hx(E), hx((296).to_bytes(32, "big"))],
                "data": hx(encode(["bytes32", "uint64"], [STATE_ROOT, state[6]])),
            },
            {
                "address": lab.addresses[
                    "directRead" if program is None else "QuorumRead"
                ],
                "topics": [READ, hx(E), hx(NIC[3:35])],
                "data": hx(EXPECTED[32:]),
            },
        ]
    )
    check(receipt["events"] == events, "wrong proof, weight, root or NIC event")
    return state[:-1]


def transcript(lab, work):
    """Export only unsigned call data and public receipt fields from the private simulator."""
    rows = []
    for i, item in enumerate(lab.receipts, 1):
        tx = lab.rpc("eth_getTransactionByHash", item["tx"])
        r = lab.rpc("eth_getTransactionReceipt", item["tx"])
        block = lab.rpc("eth_getBlockByNumber", r["blockNumber"], False)
        data = raw(tx["input"])
        check(
            len(data) == item["size"]
            and hx(keccak(data)) == item["calldata"]
            and tx["from"] in lab.users
            and int(tx["value"], 16) == 0
            and int(tx["chainId"], 16) == 31337
            and int(tx["blockNumber"], 16) == item["number"] == i
            and int(r["gasUsed"], 16) == item["gas"]
            and tx["blockHash"] == r["blockHash"] == block["hash"]
            and block["transactions"] == [item["tx"]]
            and not tx.get("accessList"),
            "replay transcript mismatch",
        )
        row = {
            key: tx[key]
            for key in (
                "from",
                "to",
                "input",
                "value",
                "nonce",
                "gas",
                "chainId",
                "type",
            )
        }
        row.update(
            index=i,
            action=item["action"],
            created=r["contractAddress"],
            success=item["accepted"],
            gasUsed=item["gas"],
            timestamp=block["timestamp"],
            baseFeePerGas=block["baseFeePerGas"],
            logHash=hx(
                keccak(
                    encode(
                        ["(address,bytes32[],bytes)[]"],
                        [
                            [
                                (
                                    g["address"],
                                    [raw(v) for v in g["topics"]],
                                    raw(g["data"]),
                                )
                                for g in r["logs"]
                            ]
                        ],
                    )
                )
            ),
        )
        rows.append(row)
    content = b"".join(
        (json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n").encode()
        for x in rows
    )
    (work / "calls.jsonl").write_bytes(content)
    return sha256(content).hexdigest()


def run(work, program, artifacts, compiler, profile, packed=False, controls=False):
    work.mkdir(parents=True)
    proof, verifier, runtime, meta = prepare(program, profile, compiler, work)
    packet, link = test_case()
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        claim, counts = setup(lab, work, verifier, runtime, packed)
        baseline = "directPacked" if packed else "directRead"
        target = "PacketRead" if packed else "QuorumRead"
        if packed:
            compact = pack(packet, claim)
            check(unpack(compact) == (packet, claim), "packet round trip")
            plain = calldata(lab.artifacts[baseline], "deliver", compact, b"", 36, 1)
        else:
            plain = calldata(lab.artifacts[baseline], "deliver", packet, claim, 36, 1)
        direct = mined(lab, work, baseline, "direct", plain, 1, True)
        canonical = compare(lab, "ShsLink", direct)

        def payload(row=link, witness=proof, nic=claim, score=36, raters=1):
            if packed:
                packed_link = pack(encode([LINK], [row]), nic)
                return calldata(
                    lab.artifacts[target],
                    "deliver",
                    packed_link,
                    witness,
                    score,
                    raters,
                )
            evidence = encode([LINK, "bytes"], [row, witness])
            return calldata(
                lab.artifacts["QuorumRead"], "deliver", evidence, nic, score, raters
            )

        history = lab.call("QuorumLink", "latest")
        check(decode([STATE], history)[0][5] == 264, "prior not finalized")
        print("setup OK", len(lab.receipts), flush=True)

        def refused(label, data, before):
            storage = rpc("eth_getProof", lab.addresses["QuorumLink"], [], "latest")[
                "storageHash"
            ]
            mined(lab, work, target, label, data, 1, False)
            check(
                before == lab.call("QuorumLink", "latest")
                and storage
                == rpc("eth_getProof", lab.addresses["QuorumLink"], [], "latest")[
                    "storageHash"
                ],
                "failed update changed storage",
            )

        valid = payload()
        if controls:
            from .controls import checks

            check(profile == "tiny", "controls pin the 64-row proof program")
            for label, data in checks(
                program, lab, verifier, link, proof, claim, packed, payload, target
            ):
                refused(label, data, history)
        proved = mined(lab, work, target, "proved", valid, 2, True)
        check(
            compare(lab, "QuorumLink", proved, keccak(runtime), proof) == canonical,
            "disagreement",
        )
        check(
            lab.call("QuorumRead", "read", E, claim) == EXPECTED[32:],
            "wrong subsequent query",
        )
        final = lab.call("QuorumLink", "latest")
        rpc(
            "eth_call",
            dict(
                to=lab.addresses[target],
                data=valid,
                gas=hex(16000000),
                **{"from": lab.users[1]},
            ),
            "latest",
            expected_error=hx(keccak(b"WrongStep()")[:4]),
        )
        refused("duplicate", valid, final)
        result = {
            "profile": meta,
            "packed": packed,
            "atSetup": counts,
            "callsSha256": transcript(lab, work),
            "chainId": 31337,
            "direct": direct,
            "proved": proved,
            "addresses": lab.addresses,
            "receipts": lab.receipts,
            "prior": hx(history),
            "latest": hx(final),
        }
        (work / "result.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("app", type=Path)
    p.add_argument("artifacts", type=Path)
    p.add_argument("compiler", type=Path)
    p.add_argument("--profile", choices=tuple(PROFILES), default="tiny")
    p.add_argument("--packed", action="store_true")
    p.add_argument("--controls", action="store_true")
    a = p.parse_args()
    run(a.work, a.app, a.artifacts, a.compiler, a.profile, a.packed, a.controls)
