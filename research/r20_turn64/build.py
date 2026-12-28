"""A fresh compile of the V25 template with the sealed 64e bootstrap."""

from hashlib import sha256
from pathlib import Path

from reader.codec import check, parse
from research.r20_medium import build as v25

from .source import CLOCK, pins


def dependencies():
    v25.dependencies()
    for key, value in parse(
        Path(__file__).with_name("sources.json").read_bytes()
    ).items():
        data = (v25.ROOT / key).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == value, "source drift " + key)


def build(dest, pin):
    # Reuse every source transform. Do not extend the old builder's profile map.
    dependencies()
    check(pin.hex() == pins()["bootstrap"], "different immutable anchor")
    v25.reserve(dest.parent)
    work = v25.generate(dest, CLOCK)
    for path in (Path("src/Outbox.sol"), Path("test/r19/state/NativeHistory.sol")):
        v25.put(work, path, v25.original(path))
    path = v25.NATIVE / "R20Roster.sol"
    v25.put(work, path, v25.roster((work / path).read_text()))
    proofs = v25.DIR / "R20Proofs.sol"
    helper = v25.base.HELPER
    v25.put(work, proofs, v25.wide_proofs(CLOCK))
    v25.put(work, helper, v25.permit(CLOCK))
    v25.external_body(work, pin)
    v25.forge(work, "build", proofs.as_posix(), helper.as_posix())
    out = work / "work/foundry-out"
    native = (work / v25.NATIVE / "R20Relay.sol").read_text()
    code = v25.compact(CLOCK, pin, v25.base.codehash(out, "R20Proofs"), native)
    path = v25.DIR / (v25.NAME + ".sol")
    s = v25.medium(code, v25.base.codehash(out, "PairPermit"), pin)
    v25.put(work, path, s)
    v25.reserve(work)
    v25.forge(work, "build", path.as_posix())
    compiled = v25.fingerprint(out)
    print("compiled", compiled[v25.NAME]["sizes"], flush=True)
    return out
