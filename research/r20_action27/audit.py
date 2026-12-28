"""Offline verification of the local receipts, origin storage, event openings and code deltas."""

import sys
from copy import deepcopy
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from identity.verify import member
from reader.codec import check, parse, u
from research.r20.model import OBS
from research.r20_destination.verify import history
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw

from .build import BASE, GUARDS, OUT, READERS, WORK, diff, reserve, save, v27
from .replay import APP, BUILD, CLOSED, NAME, REFERENCE, src, storage


def deployed(artifact, report, name, version):
    addresses = report["destination"]["addresses"]
    controller = NAME if version == 27 else "R20Pair"
    trust = (raw(addresses[controller]), raw(report["runtime"][controller]), src.PIN)
    origin = {
        APP: (*trust, src.NETWORK_ID, src.SCHEDULE, u(version, 32)),
        GUARDS[0]: trust,
        GUARDS[1]: (raw(addresses[GUARDS[0]]), raw(addresses[APP])),
    }
    layout = artifact["deployedBytecode"]
    template = bytearray(raw(layout["object"]))
    refs = layout["immutableReferences"]
    for key, value in zip(sorted(refs, key=int), origin[name], strict=True):
        for item in refs[key]:
            pos = item["start"]
            check(
                item["length"] == 32 and template[pos : pos + 32] == bytes(32),
                "solc placeholder",
            )
            template[pos : pos + 32] = value.rjust(32, b"\0")
    check(hx(keccak(template)) == report["runtime"][name], "deployed immutable bytes")
    return bytes(template)


def compare(folder, old, trial):
    report = parse(v27.load(folder / "manifest.json", BUILD))
    for name, item in report["artifacts"].items():
        base = (
            READERS
            if name == APP
            else v27.FINAL / "r20-precheck/out"
            if name in GUARDS
            else BASE / OUT
        )
        a, b = [parse(v27.artpath(d, name).read_bytes()) for d in (base, folder / OUT)]
        meta = [z["rawMetadata"].encode() for z in (a, b)]
        check(
            [sha256(x).hexdigest() for x in meta] == item["metadata"], "metadata digest"
        )
        item["rawMetadataChanges"] = diff(*meta)
        for k in ("bytecode", "deployedBytecode"):
            x, y = [raw(z[k]["object"]) for z in (a, b)]
            check(
                diff(x, y) == item[k]["changes"]
                and item[k]["base"] == keccak(x).hex()
                and item[k]["keccak"] == keccak(y).hex(),
                "template",
            )
        if name in (*GUARDS, APP):
            prior = deployed(a, old, name, 24)
            current = deployed(b, trial, name, 27)
            item["runtime"] = {
                "V24": hx(keccak(prior)),
                "V27": hx(keccak(current)),
                "changes": diff(prior, current),
            }
        else:
            check(
                trial["runtime"][name] == "0x" + item["deployedBytecode"]["keccak"],
                "unexpected runtime",
            )
    return report


def signed_event(obs, proof, action):
    fields = proof[6:38]
    offset = 38
    words = [keccak(b"6529.State.v2")]
    for i in range(1, 18):
        n = {2: 4, 3: 8, 4: 8, 5: 8, 14: 8}.get(i, 32)
        words.append(proof[offset : offset + n].rjust(32, b"\0"))
        offset += n
    state = keccak(b"".join(words))
    block = keccak(keccak(b"6529.BlockRoot.v1") + u(1, 32) + state + fields)
    check(offset == 458 and (block, state) == obs[0][1:3], "proof origin")
    check(
        src.SCHEMA + member(hx(proof), fields, words, action.key) == action.value,
        "event bytes",
    )


def audit(directory, pin_digest, ref):
    pin = parse(v27.load(directory / "pin.json", pin_digest))
    trial = parse(v27.load(directory / "run.json", pin["reference"]))
    data = parse((directory / "evidence.json").read_bytes())
    checked = pin["mode"] == "checked"
    check(
        pin["chainId"] == data["chainId"] == 31337
        and pin["mode"] == data["mode"] == trial["mode"] in ("checked", "direct")
        and trial["version"] == 27
        and trial["seal"] == CLOSED
        and trial["pin"] == hx(src.PIN)
        and pin["receiver"]["address"] == hx(src.DEST)
        and pin["event"] == hx(src.EVENT)
        and trial["observations"] == data["observations"],
        "trial",
    )
    for what, name in (("archive", NAME), ("receiver", APP)):
        check(
            pin[what]
            == {
                "address": trial["destination"]["addresses"][name],
                "codeHash": trial["runtime"][name],
            },
            "deployment",
        )
    # Direct capture starts one block before consume, after the first root was already stored.
    excerpt = data if checked else dict(data, observations=data["observations"][1:])
    rows, tid = history(excerpt, pin)
    check(tid == trial["delivered"], "delivery receipt")
    lookup = {row["number"]: row for row in trial["receipts"]}
    for n, op, revert, k, gas, sender, to in rows:
        r = lookup[n]
        check(
            [op, revert, k, gas, sender, to]
            == [r[t] for t in ("action", "refused", "calldata", "gas", "sender", "to")],
            "receipt projection",
        )
        if r["tx"] == tid:
            check(r["seat"] == 2 and r["preview"] == 1, "relay")
    storage(data, pin, trial["history"])
    action = src.Action(
        src.NETWORK_ID,
        src.PROPOSAL,
        bytes([1]) * 32,
        src.ISSUE,
        src.VALID_FROM,
        src.UNTIL,
    )
    check(
        hx(action.value) == trial["record"] and action.event_id == src.EVENT,
        "signed value",
    )
    duplicates = [r for r in trial["receipts"] if r["refused"] == "AlreadyRecorded()"]
    for i, (row, old, r) in enumerate(
        zip(data["observations"], ref["observations"], duplicates, strict=True)
    ):
        encoded = raw(row["abi"])
        obs = decode([OBS], encoded)[0]
        check(
            encoded == encode([OBS], [obs])
            and obs[0][-1] == 27
            and hx(keccak(encoded)) == row["stored"]
            and obs[0][1] == raw(row["source"])
            and row["deliveredHere"] is (i == int(not checked))
            and encode([OBS], [((*obs[0][:-1], 24), *obs[1:])]) == raw(old["abi"]),
            "signed selection",
        )
        payload = v27.load(directory / f"{r['number']}.bin", r["sha256"])
        check(hx(keccak(payload)) == r["calldata"], "duplicate bytes")
        abi = [OBS, "bytes32", "bytes32", "bytes"]
        args = decode(abi, payload[4:])
        check(
            args[:3] == (obs, action.proposal, action.payload)
            and encode(abi, args) == payload[4:],
            "receiver args",
        )
        signed_event(obs, args[3], action)
    bad = deepcopy(data)
    bad["after"]["archive"]["storageProof"][2]["value"] = "0x0"
    try:
        storage(bad, pin, trial["history"])
    except ValueError:
        pass
    else:
        raise ValueError("changed bootstrap accepted")
    return trial


def main(build, name, d1, p1, d2, p2):
    reserve()
    for path in (build, name, d1, d2):
        check((WORK / path).resolve().parent == WORK, "private scratch")
    old = parse(v27.load(v27.FINAL / "r20-precheck/run02.json", REFERENCE))
    ref = old["trials"]["single"]["CheckedPairRecord"]
    trial = audit(WORK / d1, p1, ref)
    direct = audit(WORK / d2, p2, ref)
    check(
        trial["mode"] == "checked"
        and direct["mode"] == "direct"
        and trial["history"] == direct["history"],
        "route mismatch",
    )
    delta = compare(WORK / build, ref, trial)
    costs = old["costs"]["single"]
    current = [
        r for r in trial["receipts"] if r["action"].startswith("CheckedPairRecord.")
    ]
    for row, now in zip(costs, current, strict=True):
        check(
            (now["refused"] or now["action"].split(".")[1]) == row["result"]
            and row["bytes"][1] == now["size"],
            "control",
        )
        row["checkedV27"] = now["gas"]
    delta.update(V24reference=REFERENCE, comparison=costs, checkedPin=p1, directPin=p2)
    print("audit", save(WORK / name, delta))
    reserve()


if __name__ == "__main__":
    main(*sys.argv[1:])
