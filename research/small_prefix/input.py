"""Frozen 1k reweight source set. Never write to the reference build."""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "finality/small-prefix"
BASE = ROOT.parent / "reweight-prefix/work1000"
WORK = ROOT / "reproduction" if "--small-prefix-rebuild" in sys.argv else ROOT
OUT = WORK / "work/foundry-out"


def files():
    for part in ("src", "research", "test"):
        for path in sorted((BASE / part).rglob("*.sol")):
            yield path.relative_to(BASE).as_posix(), path.read_bytes()
    yield "foundry.toml", (BASE / "foundry.toml").read_bytes()


def digest():
    return sha256("".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in files()).encode()).hexdigest()


if __name__ == "__main__":
    print(BASE, len(list(files())), digest())
