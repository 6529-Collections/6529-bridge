"""Action-c under the split V27 controller on a fresh local Prague simulator."""

import sys
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import rlp
from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, parse, u
from research.r20 import atomic, local
from research.r20.model import OBS, START, ZERO, commitment
from research.r20_compact import replay
from research.r20_compact.source import make_link
from research.r20_destination import capture
from research.r20_destination.storage import account, lookup
from research.r20_reuse import deliver, one_call
from research.r20_reuse import outbound as src
from research.r20_reuse.replay import table
from research.r20_reuse.tables import columns
from research.r20_small64 import run
from tools.r19 import shs_cost as harness
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw

from .build import CONTROLLER as NAME
from .build import GUARDS, OUT, READERS, WORK, reserve, save, v27

BUILD = "ec0848af266263142c3c9a57dfd9a96ec5e5e8657265d8b2b565aa95e65eb738"
REFERENCE = "6777b139e75bd97795f8a3ff65d84daaad64b05df4030e63c0799c86cb080ada"
RECEIVER = "ba911fa159288f9c7921aca3d7f151ee84cb7065256bd65733452a0c567effae"
CLOSED = "5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0"
COURIER, TARGET = GUARDS
APP = local.APP


def inspect_state(lab, evidence, pin, history):
    layout = lab.artifacts[NAME]["storageLayout"]
    fields = {item["label"]: item for item in layout["storage"]}
    ids = [
        int(fields[t]["slot"]) for t in ("bootstrap", "network", "schedule", "accepted")
    ]
    (root,) = [
        x
        for x in layout["types"][fields["accepted"]["type"]]["members"]
        if x["label"] == "blockRoot"
    ]
    check(
        ids == [2, 3, 4, 27] and int(root["slot"]) == 1 and root["offset"] == 0,
        "archive layout",
    )
    for stage in ("before", "after", "header", "expired"):
        e = evidence if stage == "header" else evidence[stage]
        proof = e["archive"]
        slots = [hx(u(i, 32)) for i in (2, 3, 23, 28)]
        extra = lab.rpc("eth_getProof", proof["address"], slots, e["header"]["number"])
        check(proof["storageHash"] == extra["storageHash"], "extra storage root")
        proof["storageProof"].extend(extra["storageProof"])
    storage(evidence, pin, history)


def storage(evidence, pin, history):
    slots = [hx(u(i, 32)) for i in (2, 3, 23, 28)]
    for stage in ("before", "after", "header", "expired"):
        e = evidence if stage == "header" else evidence[stage]
        head = e["header"]
        count = 2
        if pin["mode"] == "checked" and stage in ("before", "after"):
            count = int(stage == "after")
        check(head == pin[stage], "header")
        values = [
            (row["source"], row["stored"] if i < count else None)
            for i, row in enumerate(evidence["observations"])
        ]
        proof = e["archive"]
        account(
            head,
            pin["archive"],
            dict(proof, storageProof=proof["storageProof"][:2]),
            evidence["code"]["archive"],
            values,
        )
        account(
            head,
            pin["receiver"],
            e["receiver"],
            evidence["code"]["receiver"],
            [(pin["event"], None if stage == "before" else pin["payload"])],
        )
        expected = [
            src.PIN,
            src.NETWORK_ID,
            src.SCHEDULE,
            raw(history[count - 3]["root"]),
        ]
        for item, k, v in zip(proof["storageProof"][2:], slots, expected, strict=True):
            leaf = lookup(raw(proof["storageHash"]), keccak(raw(k)), item["proof"])
            check(
                item["key"] == k
                and leaf == rlp.encode(int.from_bytes(v, "big"))
                and int(item["value"], 16) == int.from_bytes(v, "big"),
                "origin storage",
            )


def setup(lab, loaded, mode, folder, manifest):
    _, pin, initial, *_ = loaded
    check(replay.start_pin(initial) == pin == src.PIN, "start")
    for name in v27.MODULES[:3]:
        lab.push(name, "constructor")
    lab.push(
        NAME, "constructor", pin, initial, *(lab.addresses[k] for k in v27.MODULES[:3])
    )
    for i, name in enumerate((*v27.MODULES, NAME)):
        row = lab.receipts[i]
        check(
            row["nonce"] == i
            and row["action"] == name + ".constructor"
            and raw(row["returnHash"]).hex()
            == manifest["artifacts"][name]["deployedBytecode"]["keccak"],
            "deployed archive",
        )
    trusted = local.origin(
        lab, NAME, pin, src.NETWORK_ID, src.SCHEDULE, verifier_version=27
    )
    local.deploy_receiver(lab, trusted, READERS)
    r = lab.receipts[-1]
    rpc = lab.rpc
    tx = rpc("eth_getTransactionByHash", r["tx"])
    data = raw(tx["input"])
    h = r["number"]
    check(
        tx["value"] == "0x0"
        and tx["nonce"] == "0x0"
        and int(tx["gas"], 16) == 16000000
        and not tx["to"],
        "receiver origin",
    )
    with (folder / f"{h}.bin").open("xb") as f:
        f.write(data)
    r.update(
        timestamp=int(rpc("eth_getBlockByNumber", hex(h), False)["timestamp"], 16),
        nonce=0,
        to=None,
        sha256=sha256(data).hexdigest(),
        dataFile=f"{h}.bin",
        returnHash=hx(keccak(raw(rpc("eth_getCode", lab.addresses[APP], "latest")))),
        logsHash=hx(keccak(rlp.encode([]))),
    )
    if mode == "checked":
        lab.push(COURIER, "constructor", *trusted[:3])
        lab.push(TARGET, "constructor", lab.addresses[COURIER], lab.addresses[APP])


def expected(frames, slot):
    state = frames[slot - 1][1]
    at, root, state_root, _ = replay.describe(frames[slot - 1])
    check(at == slot == state[2] == state[4] * 8, "dense checkpoint")
    target = replay.describe(frames[slot + 15])[1]
    selected = (
        state[0],
        root,
        state_root,
        slot // 8,
        slot,
        slot,
        state[3],
        state[1],
        state[-1],
        state[11],
        target,
        27,
    )
    return selected, slot + 16, slot + 23, state[11]


def verify(lab, frames, obs, logs, history):
    s, t, last, _ = obs
    slot, root, target = s[4], s[1], s[10]
    terminal = replay.describe(frames[last - 1])[1]
    (record,) = [log for log in logs if log["topics"][0] == replay.REMEMBERED]
    (endorsed,) = [log for log in logs if log["topics"][0] == replay.SUPPORT]
    check(
        record["address"] == endorsed["address"] == lab.addresses[NAME]
        and record["topics"][1:] == [hx(root), hx(commitment(obs))]
        and raw(record["data"]) == encode([OBS], [obs])
        and lab.call(NAME, "observation", root) == commitment(obs)
        and lab.call(NAME, "latest") == encode([replay.STATE], [s]),
        "record",
    )
    stop, v, w, x, f = decode(["uint64"] * 5, raw(endorsed["data"]))
    check(
        endorsed["topics"][1:] == [hx(u(t // 8, 32)), hx(target), hx(terminal)]
        and stop == last
        and lab.call(NAME, "supportedSlot") == u(stop, 32)
        and lab.call(NAME, "observation", target) == ZERO
        and 6 * v > 2 * max(2 * x, w - f),
        "support",
    )
    history.append(
        {
            "slot": slot,
            "root": hx(root),
            "stored": hx(commitment(obs)),
            "tally": [v, w, x, f],
            "through": last,
        }
    )


def exercise(folder, mode, out, loaded, action, manifest, ref):
    clock, _, _, rows, frames, paths = loaded
    history = []
    with (
        chain(timestamp=START // 1000) as rpc,
        patch.object(harness, "artifact", run.artifact),
    ):
        lab = run.delivery(folder, 27, rows)(rpc, out)
        setup(lab, loaded, mode, folder, manifest)

        def advance(at, seat, installed=False):
            deliver.clock(lab, at + 23)
            link = make_link(
                clock,
                rows,
                frames,
                paths,
                history[-1]["slot"] if history else 0,
                at,
                installed=installed,
            )
            obs = expected(frames, at)
            check(
                lab.call(NAME, "authorized", clock.first_day + at // clock.slots)
                == obs[3],
                "prior authority",
            )
            answer, logs = lab.push(
                NAME, "advance", replay.evidence(link), seat=seat, preview=3 - seat
            )
            check(answer == encode([replay.STATE], [obs[0]]), "selected")
            verify(lab, frames, obs, logs, history)
            return obs

        for i, at in enumerate(range(264, 5760, 288)):
            prior = advance(at, 1 + i % 2)
        check(len(history) == 20 and prior[2] == 5759, "prefix")
        first, last = src.SLOTS
        if mode == "checked":
            _, args = one_call.plan(loaded, action, prior)
            req, old, proposal, payload, proof = args
            obs = expected(frames, first)
            check(old == ((*obs[0][:-1], 24), *obs[1:]), "V24 delta")
            args = req, obs, proposal, payload, proof

            def reject(bad, error):
                def state():
                    return (
                        lab.call(NAME, "latest"),
                        lab.call(NAME, "supportedSlot"),
                        lab.call(NAME, "observation", req[1]),
                        lab.call(NAME, "table", src.DAY),
                        lab.call(APP, "records", action.event_id),
                    )

                before = state()
                lab.push(TARGET, "publish", *bad, seat=1, refused=error)
                check(before == state(), "partial effect")

            deliver.clock(lab, 5771)
            reject(args, "NotUsable()")
            digest = lab.receipts[-1]["calldata"]
            deliver.clock(lab, 5799)
            reject((req, obs, proposal, bytes([2]) * 32, proof), "WrongAction()")
            reject(
                ((*req[:5], columns(rows[src.DAY - 1])[1], req[-1]), *args[1:]),
                "InvalidWeights()",
            )
            reject(
                (req, (obs[0], obs[1], obs[2] + 1, obs[3]), *args[2:]), "Unavailable()"
            )
            reject((*args[:-1], deliver.proof_for(paths, last, action)), "WrongBlock()")
            check(lab.call(NAME, "table", src.DAY) == ZERO * 6, "uninstalled")
            answer, logs = lab.push(TARGET, "publish", *args, seat=2, preview=1)
            check(
                answer == action.event_id and lab.receipts[-1]["calldata"] == digest,
                "delivery",
            )
            verify(lab, frames, obs, logs, history)
            atomic.published(lab, NAME, obs, action, logs)
            reject(args, "Stale()")
            check(lab.receipts[-1]["calldata"] == digest, "duplicate")
        else:
            obs = advance(first, 2)
        check(
            lab.call(NAME, "table", src.DAY)
            == table(rows[src.DAY], obs[3], src.DAY - 1 if mode == "checked" else 0),
            "table",
        )
        later = advance(last, 1, True)
        if mode == "direct":
            local.consume(
                lab, later, action, deliver.proof_for(paths, last, action), seat=2
            )
        report = deliver.finish(
            lab,
            NAME,
            (obs, later),
            paths,
            action,
            first if mode == "checked" else last,
            extra_delivery=TARGET + ".publish",
        )
        for item, o in zip(ref["observations"], (obs, later), strict=True):
            check(
                decode([OBS], raw(item["abi"]))[0] == ((*o[0][:-1], 24), *o[1:]),
                "V24 reference",
            )
        check(
            [h["tally"] for h in history[-2:]]
            == [[118040, 138648, 138648, 0], [115040, 138648, 138648, 0]],
            "support totals",
        )
        empty = []
        head = 0
        for row in lab.receipts:
            for n in range(head + 1, row["number"]):
                block = rpc("eth_getBlockByNumber", hex(n), False)
                check(not block["transactions"], "unrecorded tx")
                empty.append(n)
            head = row["number"]
            check(
                row["size"] <= 125000 and row["gas"] <= 16000000, "transaction budget"
            )
            row.pop("simulationMs", None)
            row.pop("inclusionMs", None)
        report.update(
            mode=mode,
            version=27,
            history=history,
            emptyBlocks=empty,
            build=BUILD,
            reference=REFERENCE,
            seal=src.CLOSED,
            blocks=src.BLOCKS,
            profile=src.PROFILE,
            pin=hx(src.PIN),
            event=hx(action.event_id),
            record=hx(action.value),
        )
        digest = save(folder / "run.json", report)
        print(mode, digest, history[-2:], flush=True)
        with (
            patch.object(capture, "source_name", lambda _: NAME),
            patch.object(capture, "EFFECTS", capture.EFFECTS + (TARGET + ".publish",)),
        ):
            evidence, pin = capture.capture(lab, report, mode, digest)
        inspect_state(lab, evidence, pin, history)
        capture.save(folder / "evidence.json", evidence)
        capture.save(folder / "pin.json", pin)
        return report


def main(source, build, prefix):
    reserve()
    out = WORK / build
    check(out.resolve().parent == WORK and (not prefix or prefix.isalnum()), "scratch")
    manifest = parse(v27.load(out / "manifest.json", BUILD))
    for name, item in manifest["artifacts"].items():
        blob = parse(v27.artpath(out / OUT, name).read_bytes())
        for k in ("bytecode", "deployedBytecode"):
            check(keccak(raw(blob[k]["object"])).hex() == item[k]["keccak"], "binary")
    v27.load(v27.artpath(READERS, APP), RECEIVER)
    ref = parse(v27.load(v27.FINAL / "r20-precheck/run02.json", REFERENCE))
    check(src.CLOSED == CLOSED, "different history")
    loaded, action = src.load(source)
    previous = None
    for mode in ("checked", "direct"):
        folder = WORK / (prefix + mode)
        folder.mkdir()
        report = exercise(
            folder,
            mode,
            out / OUT,
            loaded,
            action,
            manifest,
            ref["trials"]["single"]["CheckedPairRecord"],
        )
        if previous:
            check(
                report["history"] == previous["history"]
                and all(
                    previous["runtime"][k] == v for k, v in report["runtime"].items()
                ),
                "different core",
            )
        previous = report
        reserve()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else "")
