"""Generate only the isolated, finite 300-second comparison and check its source and compiler pins."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link import build as marker
from research.long_slim import build as slim

HERE = Path(__file__).resolve().parent
READER = "test/r19/compact/ReuseHistory.sol"


def derive(source):
    text = marker.replace(
        source,
        'import {StateFields}',
        'import {ReuseHistory} from "./ReuseHistory.sol";\nimport {StateFields}',
    )
    anchor = "    /// Every accepted state change"
    addition = (HERE / "reuse.sol.in").read_text(encoding="utf-8")
    return marker.replace(text, anchor, addition + "\n" + anchor)


def build(work):
    slim.pair(work)
    reference = work / "slim"
    target = work / "variant"
    target.mkdir()
    inputs = json.loads((marker.HERE / "sources.json").read_bytes())
    pins = json.loads((HERE / "build.json").read_bytes())
    for name in inputs:
        data = (reference / name).read_bytes()
        if name == marker.REC:
            data = derive(data.decode()).encode()
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
    reader = (HERE / "ReuseHistory.sol.in").read_text(encoding="utf-8")
    (target / READER).write_bytes(reader.encode())
    for name in (marker.REC, READER):
        check(sha256((target / name).read_bytes()).hexdigest() == pins["sources"][name], "different " + name)
    subprocess.run(
        ["forge", "build", "--root", str(target), "--offline", "-j", "2"],
        cwd=target, stdin=subprocess.DEVNULL, check=True,
    )
    out = target / "work/foundry-out"
    slim.verify_artifacts(out, pins)
    baseline = json.loads(Path(slim.__file__).with_name("build.json").read_bytes())["slim"]
    unchanged = {k: baseline["contracts"][k] for k in ("LinkProofs", "NativeEvidence")}
    slim.verify_artifacts(out, {"contracts": unchanged})
