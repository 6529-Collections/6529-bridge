from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from research.thousand_prefix.source import fixed as original

from .build import build
from .replay import _install

COMPANIONS = {
    1000: "c44917e885ff357e38e73b4258f92436c5660d5ff9b9d0a928d120a4d84920f8",
    2000: "99aea535170ca253a13db0354c3d6ec1586d885ebe068a13a75c221117d3da26",
    4096: "e59a2842d3b6fa3f076be97399c6592ffa16898c529338a6ab0a9b1124677463",
}


def companion_paths(archive, companion, seats):
    check(seats in COMPANIONS, "unsupported companion")
    data = Path(companion).read_bytes()
    check(sha256(data).hexdigest() == COMPANIONS[seats], "unexpected predecessor companion")
    document = parse(data)
    src = document["source"]
    archive = Path(archive)
    if seats == 1000:
        fixed = original
    else:
        from research.many_prefix.source import fixed as many

        def fixed(path):
            return many(path, seats)
    states = parse(fixed(archive / "states.json"))
    check(document["synthetic"] is True and document["seats"] == seats and document["finalizedSlot264At"] == 280
          and document["replayedThrough"] == 287 and src["height"] == src["slot"] == 279
          and src["stateCE"] == states[279]["stateCE"] and src["fieldsHash"] == states[279]["fieldsHash"]
          and src["blockRoot"] == states[279]["root"]
          and blob(document["prefixKeccak"]) == keccak(fixed(archive / "blocks.bin"))
          and blob(document["profileKeccak"]) == keccak(fixed(archive / "profile.json")), "wrong companion scope")
    result = []
    for row, (epoch, tag) in zip(src["openings"], ((32,17), (33,17), (34,17), (33,24), (34,24)), strict=True):
        family = bytes((12, tag))
        value = states[epoch * 8 + 7]["randaoMix"] if tag == 17 else states[epoch * 8]["root"]
        check(row["member"] is True and row["epoch"] == epoch and row["decoded"] == value
              and row["kind"] == ("mix" if tag == 17 else "checkpoint")
              and blob(row["key"], 10) == family + u(epoch)
              and blob(row["value"], 36) == family + u(1, 2) + blob(value), "different parent opening")
        result.append(blob(row["stateProof"], None))
    return result


def install(lab, archive, companion, seats=1000):
    return _install(lab, archive, companion_paths(archive, companion, seats), seats)


__all__ = ["build", "install"]
