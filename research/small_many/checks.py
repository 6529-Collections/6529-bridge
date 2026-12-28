"""Repeat all signed duties and isolated failure cases after modular setup."""
from hashlib import sha256
import json
from pathlib import Path
from sys import argv
from eth_hash.auto import keccak

from reader.codec import _unique, blob, check, ZERO
from research.many_roles.checks import check_suffix
from research.many_roles.install import inputs as reference
from research.ordered_roles.checks import Large
from research.ordered_roles.install import permutation
from research.wide_small_prefix import install as prefix
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata
from .build import ROLE
from .install import inputs, install, WIN
from .space import guard, budget

PINS = {
    2000: "53b2064b80e35a25d7993a03a0ddf3bb5d5c3ac74a2b8f36c45fb650291ffa29",
    4096: "c5a00848af58d6a43a5673b9938e5d97b3ab9c907514c92b62dda92bd26b5d74",
}


def sealed(archive, path, size):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == PINS[size], "unrecognized archive")
    pins = json.loads(raw, object_pairs_hook=_unique)
    for name, pin in pins.items():
        check(Path(name).name == name and sha256((archive / name).read_bytes()).hexdigest() == pin, "file mismatch")
    suffix = (archive / "suffix.json").read_bytes()
    check(sha256(suffix).hexdigest() == pins["suffix.json"], "changed suffix")
    return json.loads(suffix, object_pairs_hook=_unique)


class Audit(Large):
    def reject(self, label, expected, method, *args):
        # With 32 equal-width fragments, a reversed order is the right
        # length but the wrong registration commitment.
        if label == "misplaced tail" and len(self.table.hashes) == 4096:
            expected = "WrongRecord()"
        super().reject(label, expected, method, *args)

    def push(self, name, method, *args, **kwargs):
        if name == ROLE and method == "startVerifier":
            data = calldata(self.artifacts[ROLE], "constructor", self.addresses[WIN], self.addresses[WIN])
            self.rpc("eth_call", {"from": self.users[0], "data": data, "gas": hex(16_000_000)},
                     "latest", expected_error=hx(keccak(b"BadSetup()")[:4]))
            self.cases["wrong helper"] = "BadSetup()"
            self.reject("no verifier", "BadSetup()", "register", [], b"")
            self.reject("different verifier", "WrongVerifier()", method, args[0][:-1])
            check(self.call(ROLE, "verifier") == ZERO, "verifier creation persisted")
            self.reject("oversize fragment", "WrongChunk()", "publish", bytes(129 * 64))
        result = super().push(name, method, *args, **kwargs)
        if name == ROLE and method == "startVerifier":
            self.reject("repeat verifier", "BadSetup()", method, *args)
        return result


def run(root, archive, companion, size):
    root = root.resolve(strict=True)
    budget(root, 4)
    guard(root)
    out = root / f"checks{size}.json"
    group = 6 if size == 2000 else 7
    suffix = sealed(archive, root.parent / f"many/pin0{group}/all.json", size)
    with chain() as rpc:
        lab = Audit(rpc, root.parent / f"wide-small-prefix/n{size}/work/foundry-out")
        lab.table, _, _ = inputs(archive, size)
        lab.order, lab.contract, lab.cases = permutation(lab.table.pages), ROLE, {}
        prior = prefix(lab, archive, companion, seats=size)
        start = len(lab.receipts)
        lab.out = root / f"b{size}/work/foundry-out"
        manifest = install(lab, archive, size)
        check(manifest == blob(suffix["manifest_pin"]), "different signed enrollment")
        print("registered", size, hx(manifest), len(lab.cases), flush=True)
        # The original checker uses a 100-row local index. Verify the
        # identical packed data first, then reuse all its native checks.
        frozen, _, _ = reference(archive, size)
        check(b"".join(lab.table.pages) == b"".join(frozen.pages), "different installed keys")
        lab.table = frozen
        result = check_suffix(lab, archive, suffix, prior["weights"])
        result.update(manifest=hx(manifest), archiveDigest=PINS[size], prefixCalls=start,
                      refused=lab.cases, receipts=lab.receipts[start:])
        with out.open("x", encoding="utf8") as handle:
            json.dump(result, handle, indent=2)
        print(size, len(lab.cases), result["votes"], result["before"], sha256(out.read_bytes()).hexdigest())


if __name__ == "__main__":
    run(*map(Path, argv[2:]), int(argv[1]))
