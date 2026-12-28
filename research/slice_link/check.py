"""Compare repeated-list and fixed-page calls on an offline ABI package."""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import encode

from reader.codec import check
from research.thousand_input import wire as full

from . import wire


def read_inputs(directory, expected):
    directory = Path(directory)
    raw = (directory/"summary.json").read_bytes()
    check(sha256(raw).hexdigest() == expected, "wrong signed input summary")
    summary = json.loads(raw)
    roots = {int(k):bytes.fromhex(v[2:]) for k,v in summary["roots"].items()}
    frames, votes = {}, defaultdict(list)
    data = {"roots": roots, "votes": votes}
    for item in summary["calls"]:
        slot, method = item["slot"], item["method"]
        check(Path(item["file"]).name == item["file"], "invalid input path")
        raw = (directory/item["file"]).read_bytes()
        check(sha256(raw).hexdigest() == item["sha256"], "wrong call digest")
        args = full.readback(method, raw)
        if method == "begin":
            data["meta"] = args[0]
        elif method == "openFrame":
            check(args[0] == roots[slot-1], "different parent")
            frames[slot] = args[1]
        else:
            head,start,indices,hashes,payload = args
            check(head == roots[slot] and start == len(votes[slot]), "different start")
            check((indices,hashes) == frames[slot][5:7], "different vote list")
            votes[slot].extend(payload)
    data["frames"] = [frames[i] for i in range(312,321)]
    return data


def floor(raw):
    """Prague transaction data floor for an ordinary contract call."""
    return 21000 + 10 * (4*len(raw) - 3*raw.count(0))


def compare(data, size, cases=None):
    original = list(full.payloads(data, size=32, seats=size))
    compact = list(wire.payloads(data))
    totals = defaultdict(int)
    for (method,slot,old),(m,s,new) in zip(original,compact,strict=True):
        check((method,slot)==(m,s),"sequence changed")
        if method != "votes":
            check(old == new,"different proposal")
            continue
        before = full.readback(method,old)
        after = wire.readback(method,new)
        frame = data["frames"][slot-312]
        check(before == wire.expand(after,frame),"different vote page")
        check(len(new)<len(old), "no reduction")
        if cases is not None and slot == 312:
            sample = encode(("uint32[]","bytes32[]","bytes32[]","uint32","bytes"),
                            (frame[5],frame[6],after[2],after[1],after[3]))
            (Path(cases)/f"{after[1]}.abi").write_bytes(sample)
        for name,raw in (("before",old),("after",new)):
            totals[name+"Bytes"] += len(raw)
            totals[name+"Floor"] += floor(raw)
            totals[name+"Max"] = max(totals[name+"Max"], len(raw))
        totals["pages"] += 1
        totals["signatures"] += len(before[-1])
    return dict(totals)
