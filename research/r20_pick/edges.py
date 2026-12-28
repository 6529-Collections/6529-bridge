"""Offline, deterministic V33 versus V35 comparisons for authenticated daily rows."""

import argparse
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check

from . import transform

HERE = Path(__file__).resolve().parent
PINS = {
    "foundry.toml": "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
    "test/r19/CheckpointBls.sol": "91c86f574d16e8a95a7cd340658b902357c00a31ca47a3135ec615325911dc0a",
    "test/r19/native/R20Roster.sol": "1402f689b5771abd7802277a09571e4432346b228451120a56c67da1f1ab8011",
    "test/r19/compact/R20Medium.sol": "a4da5b5fbeafca12359ee380aeef6018931dbc38b7bd24675bec063cf4af7af9",
}


def word(n):
    return n.to_bytes(32, "big")


def fixture(n, out):
    # Model pre-existing immutable identity pages. There are no signing keys or
    # signatures in this library test. Multiple slices share an account.
    rows, data, accounts, nodes = bytearray(), bytearray(), [], []
    active = first = 0
    for i in range(n):
        account = word(1 + ((n - i) * 73 % (n // 3)))
        accounts.append(account)
        key = word(1 + i)
        data.extend(key + account + key * 3)
        w = 0 if i % 13 == 1 else ((i * 97) % 65536 + 1) << 25
        if i == 0:
            w = 1 << 48
        flag = i % 3
        first += w if flag == 1 else 0
        active += w if flag == 2 else 0
        rows.extend(w.to_bytes(8, "big") + bytes([flag]))
        leaf = keccak(
            encode(
                ["bytes32", "bytes32", "bytes32", "uint64", "bool", "bool"],
                [
                    keccak(b"6529.ChainRosterLeaf.v1"),
                    key,
                    account,
                    w,
                    flag == 1,
                    flag == 2,
                ],
            )
        )
        nodes.append((leaf, w))
    order = b"".join(
        i.to_bytes(2, "big") for i in sorted(range(n), key=accounts.__getitem__)
    )
    while len(nodes) > 1:
        layer = []
        for i in range(0, len(nodes) - 1, 2):
            a, b = nodes[i], nodes[i + 1]
            layer.append(
                (
                    keccak(
                        encode(
                            ["bytes32", "bytes32", "uint64", "bytes32", "uint64"],
                            [keccak(b"6529.MerkleSumNode.v1"), *a, *b],
                        )
                    ),
                    a[1] + b[1],
                )
            )
        nodes = layer + (nodes[-1:] if len(nodes) % 2 else [])
    root = keccak(
        encode(
            ["bytes32", "uint32", "uint256", "bytes32", "uint64", "uint64", "uint64"],
            [keccak(b"6529.ChainRosterRoot.v1"), 20746, n, *nodes[0], active, first],
        )
    )
    (out / str(n)).write_bytes(root + rows + order + data)


def exercise(lab, work):
    check(
        not any(work.is_relative_to(x.resolve()) for x in [HERE.parents[1], lab]),
        "outside sources",
    )
    check(shutil.disk_usage(work.parent).free > 8 * 2**30, "storage")
    work.mkdir()
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    for name, pin in PINS.items():
        text = (lab / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(text).hexdigest() == pin, "source changed " + name)
        target = work / name
        if name.endswith("/R20Medium.sol"):
            transform.host(text.decode())
            continue
        target.parent.mkdir(exist_ok=True, parents=True)
        if name.endswith("/R20Roster.sol"):
            target.with_name("OldRoster.sol").write_bytes(text)
            text = transform.roster(text.decode()).encode()
        target.write_bytes(text)
    out = work / "fixtures"
    out.mkdir()
    for n in (256, 257, 1024):
        fixture(n, out)
    (work / "test/Pick.t.sol").write_bytes((HERE / "Pick.sol.inc").read_bytes())
    subprocess.run(
        [
            "forge",
            "test",
            "--offline",
            "-j",
            "2",
            "--match-path",
            "test/Pick.t.sol",
            "-vv",
        ],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    exercise(args.lab.resolve(), args.work.resolve())
