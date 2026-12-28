"""Rebuild a six-wallet synthetic chain list in isolation, without a running node.

Input is an ordered list of six objects with public wallet and rank fields.
It contains no key material. A bundle can prove Meta and TdhDay under one
independently pinned block. Only the day named by that Meta is checked.
The caller must establish finality independently.
"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
CANDIDATE = "c11947b582b7626466d4e1b94cc23483ed28ecf3"
DAYS = range(20745, 20762)
DAILY_NETWORK = "0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070"


def seats(path):
    rows = json.loads(path.read_bytes())
    if type(rows) is not list or len(rows) != 6:
        raise ValueError("expected six public test addresses")
    seen = set()
    for rank, row in enumerate(rows, 1):
        if type(row) is not dict or set(row) != {"rank", "wallet"}:
            raise ValueError("supply only wallet and rank")
        if type(row["rank"]) is not int or row["rank"] != rank:
            raise ValueError("ranks must run from 1 to 6")
        wallet = row["wallet"]
        if type(wallet) is not str or not re.fullmatch(r"0x[0-9a-fA-F]{40}", wallet):
            raise ValueError("invalid test address")
        if int(wallet, 16) == 0 or wallet.lower() in seen:
            raise ValueError("duplicate or zero test address")
        seen.add(wallet.lower())
    return rows


def check_output(directory, expected):
    for day in DAYS:
        row = json.loads((directory / f"{day}.json").read_bytes())
        if row["day"] != day or row["network"] != DAILY_NETWORK or row["beforeActivation"] is not (day == DAYS.start):
            raise ValueError("different day or daily network")
        value = bytes.fromhex(row["dayValue"].removeprefix("0x"))
        if len(value) != 284 or value[:4] != bytes.fromhex("0d030001"):
            raise ValueError("wrong TdhDay encoding")
        if (value[92:124].hex() != row["walletRoot"][2:] or
                int.from_bytes(value[124:128], "big") != row["walletCount"] or
                int.from_bytes(value[132:140], "big") != row["tdh"]):
            raise ValueError("TdhDay differs from the reconstructed list")
        for seat, proof in zip(expected, row["openings"], strict=True):
            if seat["wallet"].lower() != proof["wallet"] or seat["rank"] != proof["rank"]:
                raise ValueError("wrong seat")


def rebuild(validator, public_seats, output, bundle=None, root_pin=None, devnet="proof18"):
    if not re.fullmatch(r"[a-z0-9-]{1,32}", devnet):
        raise ValueError("invalid synthetic devnet name")
    if (bundle is None) != (root_pin is None):
        raise ValueError("supply --bundle and --root together")
    if bundle is not None:
        if not re.fullmatch(r"0x[0-9a-fA-F]{64}", root_pin) or int(root_pin, 16) == 0:
            raise ValueError("expected an independent 32-byte block root")
        bundle = bundle.resolve(strict=True)
    expected = seats(public_seats)
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        root = Path(scratch)
        client, archive, records = root / "client", root / "client.tar", root / "openings"
        source = root / "seats.json"
        source.write_text(json.dumps(expected), encoding="ascii")
        env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
                   GIT_NO_REPLACE_OBJECTS="1", CARGO_NET_OFFLINE="true", RUSTUP_AUTO_INSTALL="0",
                   CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0",
                   BLOCK_SEATS=str(source), BLOCK_OPENINGS=str(records), BLOCK_DEVNET=devnet)
        env.setdefault("CARGO_TARGET_DIR", str(output.parent / "block-wallet-target"))
        env.pop("BLOCK_BUNDLE", None)
        env.pop("BLOCK_ROOT", None)
        if bundle is not None:
            env.update(BLOCK_BUNDLE=str(bundle), BLOCK_ROOT=root_pin)
        subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", CANDIDATE],
                       stdin=subprocess.DEVNULL, cwd=validator, env=env, check=True)
        with tarfile.open(archive) as files:
            files.extractall(client, filter="data")
        with (client / "crates/node/tests/bridge_block_wallet.rs").open("xb") as out:
            out.write((HERE / "block_wallet.rs").read_bytes())
        subprocess.run(["cargo", "+1.96.0", "test", "--offline", "--locked", "-j", "2",
                        "-p", "node", "--test", "bridge_block_wallet", "--", "--exact", "block_wallet"],
                       stdin=subprocess.DEVNULL, cwd=client, env=env, check=True)
        check_output(records, expected)
        records.rename(output)
    print(f"Rebuilt six openings for each of {len(DAYS)} days. The first day precedes chain activation.")
    if bundle is not None:
        print("Checked the current day, complete TdhDay record and remapped cycle root at the supplied block.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="Local repository with the candidate commit")
    parser.add_argument("public_seats", type=Path, help="Synthetic wallet and rank pairs only")
    parser.add_argument("output", type=Path, help="New directory for one JSON file per day")
    parser.add_argument("--devnet", default="proof18", help="Synthetic network name for the original dual replay")
    parser.add_argument("--bundle", type=Path, help="Native finalized-record JSON with Meta first and TdhDay second")
    parser.add_argument("--root", help="Independently trusted block root, 0x and 64 hex digits")
    args = parser.parse_args()
    rebuild(args.validator, args.public_seats, args.output, args.bundle, args.root, args.devnet)
