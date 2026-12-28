"""Rebuild disposable wallet list openings from a local Validator source archive."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
CANDIDATE = "045fea33c8c455dc7f04073fa50e690288466fa9"
DAYS = range(20745, 20762)
FIELDS = ("network", "day", "root", "boundary", "cutoff", "block", "walletRoot", "tdh")


def check_days(openings, observations):
    matched = []
    for day in DAYS:
        expected = json.loads((openings / f"{day}.json").read_bytes())
        if expected["day"] != day:
            raise ValueError("wrong opening day")
        if observations is None:
            continue
        sample = observations / f"{day}.json"
        if not sample.exists():
            continue
        observed = json.loads(sample.read_bytes())
        for field in FIELDS:
            if observed[field] != expected[field]:
                raise ValueError(f"day {day} differs at {field}")
        matched.append(day)
    if observations is not None and not matched:
        raise ValueError("no observations in this range")
    return matched


def rebuild(validator, output, observations):
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        root = Path(scratch).resolve()
        client, archive, records = root / "client", root / "client.tar", root / "openings"
        env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
                   GIT_NO_REPLACE_OBJECTS="1", CARGO_NET_OFFLINE="true",
                   CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0", DAILY_OPENINGS=str(records))
        env.setdefault("CARGO_TARGET_DIR", str(HERE.parent / "work/daily-wallet-target"))
        subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", CANDIDATE],
                       stdin=subprocess.DEVNULL, cwd=validator, env=env, check=True)
        with tarfile.open(archive) as contents:
            contents.extractall(client, filter="data")
        tests = client / "crates/node-compute/tests"
        tests.mkdir(exist_ok=True)
        with (tests / "bridge_daily_wallet.rs").open("xb") as out:
            out.write((HERE / "daily_wallet.rs").read_bytes())
        subprocess.run(["cargo", "+1.96.0", "test", "--offline", "--locked", "-j", "2",
                        "-p", "node-compute", "--test", "bridge_daily_wallet", "--", "--exact", "daily_wallet"],
                       stdin=subprocess.DEVNULL, cwd=client, env=env, check=True)
        matched = check_days(records, observations)
        records.rename(output)
        print(f"Rebuilt {len(DAYS)} synthetic openings. Matched observed days: {matched}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="Local Validator repository with the candidate commit")
    parser.add_argument("output", type=Path, help="New directory for one JSON opening per day")
    parser.add_argument("--compare", type=Path, help="Compare any available matching daily observations")
    args = parser.parse_args()
    rebuild(args.validator, args.output, args.compare)
