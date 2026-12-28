"""Read pinned reference vectors without checking out or changing either branch."""
from argparse import ArgumentParser
import json
from pathlib import Path
from subprocess import check_output
from eth_abi import encode

from ethproof.historical import REV
from native.commitment import commit, pack
from native.ledger import list_root

F10 = "3cab0c280f19793bd31fbf07f91f332449191a6e"
FIX = Path(__file__).resolve().parents[1] / "fixtures"


def read(repo, ref, name):
    obj = f"{ref}:crates/chain-tx/vectors/spec/{name}.json"
    return json.loads(check_output(["git", "-C", str(repo.resolve()), "show", obj]))


def binary(value):
    return bytes.fromhex(value.removeprefix("0x"))


def run(repo, write=False):
    if not __debug__:
        raise ValueError("assertions required")
    vectors = read(repo, REV, "chain-spec-vectors")["2"]
    cases = []
    for block in ("block1", "block2", "block3"):
        item = vectors[block]
        fields = {k: binary(v) if isinstance(v, str) else v
                  for k, v in item["stateCommitmentFields"].items()}
        expected = binary(item["stateCommitment"])
        assert commit(fields) == expected
        cases.append((pack(fields), expected))
    packet = encode(["(bytes,bytes32)[]"], [cases])
    if write:
        (FIX / "state.abi").write_bytes(packet)
    assert packet == (FIX / "state.abi").read_bytes()

    v = read(repo, F10, "vectors-bridge")["outboxEntry"]
    leaves = list(map(binary, v["entryIds"]))
    for n, name in enumerate(("rootEmpty", "root1", "root2", "root3")):
        assert list_root(leaves[:n])[0] == binary(v[name])
    assert list_root(leaves, 1)[1] == tuple(map(binary, v["proof1"]["siblings"]))
    print("Matched 3 release State.v2 commitments, 4 F10 outbox roots and the F10 middle opening.")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("validator_repo", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    run(args.validator_repo, args.write)
