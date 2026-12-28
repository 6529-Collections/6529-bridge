"""Frozen 2k and 4k reweight source set. Never write to the reference build."""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "finality/wide-small-prefix"
SIZE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] in ("2000","4096") else None
BASE = ROOT.parent / f"reweight-prefix/work{SIZE}"
WORK = ROOT / f"n{SIZE}"
if "--wide-prefix-rebuild" in sys.argv:
    WORK = WORK / "reproduction"
OUT = WORK / "work/foundry-out"


def files():
    for part in ("src", "research", "test"):
        for path in sorted((BASE / part).rglob("*.sol")):
            yield path.relative_to(BASE).as_posix(), path.read_bytes()
    yield "foundry.toml", (BASE / "foundry.toml").read_bytes()


def digest():
    return sha256("".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in files()).encode()).hexdigest()


if __name__ == "__main__":
    assert SIZE
    print(BASE, len(list(files())), digest())
