"""Exercise both observers on a frozen synthetic branch and compare independent closed exports.

All mutations happen inside a disposable scratch directory. No signing, running
node or RPC client is needed. The archive needs two consecutive checkpoints
with a gap of at least four observed blocks, and one supported regular link.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time

from reader.codec import check
from tools.r19.compact import Builder
from .run_native_history import checksum
from .run_native_stream import MODES


def read(path):
    return json.loads(path.read_bytes())


def same(a, b):
    check(a.read_bytes() == b.read_bytes(), f"Mismatch in {a.name}")


def frozen(args, folder):
    pin = args.pin.read_bytes()
    check(sha256(pin).hexdigest() == checksum(args.pin_sha256), "Wrong closed pin")
    pin = json.loads(pin)
    live = read(args.input / "LIVE.json")
    for key in ("name", "genesisRoot", "releaseSha256", "tdhFromSlot"):
        check(pin[key] == live[key], f"Different {key}")
    check(type(pin["height"]) is int and 0 < pin["height"] < 18 * 2880, "Invalid height")
    for name in ("days", "genesis", "blocks"):
        (folder / name).mkdir(parents=True)
    for name in ("identities", "network-id", "release-schedule", "roster", "schedule"):
        shutil.copyfile(args.input / "genesis" / name, folder / "genesis" / name)
    for path in (args.input / "days").glob("*.bin"):
        shutil.copyfile(path, folder / "days" / path.name)
    (folder / "LIVE.json").write_text(json.dumps(live), encoding="utf-8")
    history = sha256()
    stable = None
    for height in range(1, pin["height"] + 1):
        name = f"{height}.bin"
        data = (args.input / "blocks" / name).read_bytes()
        (folder / "blocks" / name).write_bytes(data)
        history.update(len(data).to_bytes(8, "big") + data)
        if height == pin["finalizedHeight"]:
            stable = history.hexdigest()
    check(stable and history.hexdigest() == checksum(pin["historySha256"]), "Different frozen branch")
    return pin, stable


def publish(folder, tip):
    path = folder / "tip.partial"
    path.write_text(json.dumps(tip), encoding="utf-8")
    path.replace(folder / "tip.json")


def read_tip(out, compact, expected, process):
    start = time.monotonic()
    while time.monotonic() - start < 90:
        check(process.poll() is None, "Observer stopped before reaching the requested tip")
        try:
            if not (out / "publishing").exists():
                tip = read(out / "tip.json" if compact else out / "tentative/tip.json")
                if tip["height"] == expected["height"] and not (out / "publishing").exists():
                    check(tip["head"] == expected["head"], "Wrong selected head")
                    return tip
        except (FileNotFoundError, PermissionError):
            pass
        time.sleep(0.02)
    raise TimeoutError("No completed publication")


def transitions(command, folder, out, compact, votes, records):
    """Exercise an actual moving tip, a tentative rewind and an orderly stop."""
    first, second = next((a, b) for a, b in zip(records, records[1:])
                         if b["seenAtHeight"] - a["seenAtHeight"] >= 4)
    start, end = first["seenAtHeight"], second["seenAtHeight"]
    (folder / "tip.json").unlink(missing_ok=True)
    with (out.parent / f"{out.name}.log").open("wb") as log, \
            subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT) as process:
        try:
            for height, branch in ((start, 0), (end - 1, 0), (start + 1, 1), (end, 1)):
                record = first if height < end else second
                tip = dict(height=height, head=read(votes / f"{height}.json")["root"],
                           finalizedHeight=record["height"], finalizedRoot=record["root"])
                publish(folder, tip)
                selected = read_tip(out, compact, tip, process)
                if compact:
                    check(selected["branch"] == branch, "Wrong branch generation")
                    check(selected["finalizedRoot"] == record["root"], "Changed finality")
                    check(not (out / "rows" / f"{height+1}.json").exists(), "Stale selected row")
                else:
                    check(read(out / "stable.json")["head"] == record["root"], "Changed stable head")
                    check(not (out / f"{height}.json").exists(), "Tentative data in finalized prefix")
        finally:
            if process.poll() is None:
                out.mkdir(exist_ok=True)
                (out / "STOP").touch()
                process.wait(timeout=90)
        check(process.returncode == 0, "Observer did not stop cleanly")
    (out / "STOP").unlink()
    publish(folder, dict(height=start, head=read(votes / f"{start}.json")["root"],
                         finalizedHeight=first["height"], finalizedRoot=first["root"]))
    rejected = subprocess.run([*command, "--once"], capture_output=True, stdin=subprocess.DEVNULL, timeout=90)
    check(rejected.returncode != 0 and b"regressing tip" in rejected.stderr, "Failed to reject finality regression")


def verify(args, out, compact, pin, stable, records):
    data = out / "rows" if compact else out
    check(not (out / "publishing").exists(), "Publication did not complete")
    summary = read(out / "tip.json" if compact else out / "stable.json")
    for key in ("finalizedRoot", "finalizedEpoch", "finalizedHeight"):
        check(summary[key] == pin[key], f"Wrong {key}")
    check(checksum(summary["recordSha256"]) == checksum(pin["recordSha256"]), "Wrong checkpoint")
    check(checksum(summary["finalizedHistorySha256" if compact else "historySha256"]) == stable,
          "Different stable prefix")
    if compact:
        check(summary["head"] == pin["head"] and summary["height"] == pin["height"], "Different tip")
        check(checksum(summary["historySha256"]) == checksum(pin["historySha256"]), "Wrong full history")
    for name in ("profile.json", "anchor.json", "record.bin", "records.jsonl"):
        same(data / name, args.votes / name)
    for index in range(1, pin["height"] + 1):
        target = data if compact or index <= pin["finalizedHeight"] else out / "tentative"
        same(target / f"{index}.json", args.votes / f"{index}.json")
    for record in records:
        binary = data / "records" / f"{record['epoch']}.bin"
        check(sha256(binary.read_bytes()).hexdigest() == checksum(record["recordSha256"]), "Changed checkpoint")
    # A closed export can also carry a future roster fixed only in a tentative block.
    rosters = read(data / "rosters.json")
    check(rosters and rosters == read(args.votes / "rosters.json")[:len(rosters)], "Roster disagreement")
    if compact:
        openings = out / "openings"
        filenames = {p.name for p in args.openings.glob("*.json") if p.stem.lstrip("hp").isdigit()}
        check(filenames and filenames == {p.name for p in openings.glob("*.json")}, "Different openings")
        for filename in filenames:
            same(openings / filename, args.openings / filename)
        observed = Builder(data, openings, slot_ms=args.slot_ms)
        reference = Builder(args.votes, args.openings, slot_ms=args.slot_ms)
        for epoch in args.epoch:
            check(observed.package(0, [epoch]) == reference.package(0, [epoch]), "Different compact package")
    return {"mode": "compact" if compact else "stable", "height": pin["height"],
            "stable": pin["finalizedHeight"], "records": len(records), "rosters": len(rosters)}


def run(args):
    records = [json.loads(row) for row in (args.votes / "records.jsonl").read_bytes().splitlines()]
    with TemporaryDirectory() as temp:
        root = Path(temp)
        folder = root / "input"
        pin, stable = frozen(args, folder)
        for mode in MODES:
            out = root / mode
            compact = mode == "compact"
            command = [args.observer.resolve(strict=True), "--slot-ms", str(args.slot_ms),
                       "--mode", mode, folder, folder / "LIVE.json", out]
            transitions(command, folder, out, compact, args.votes, records)
            publish(folder, {key: pin[key] for key in ("height", "head", "finalizedHeight", "finalizedRoot")})
            subprocess.run([*command, "--once"], stdin=subprocess.DEVNULL, check=True, timeout=1800)
            print(json.dumps(verify(args, out, compact, pin, stable, records)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("observer", "input", "pin", "votes", "openings"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--slot-ms", type=int, choices=(300000, 30000), default=300000)
    parser.add_argument("--pin-sha256", required=True)
    parser.add_argument("--epoch", type=int, required=True, action="append", help="A supported compact-link epoch")
    run(parser.parse_args())
