"""Export a branch of native synthetic blocks from a closed public copy.

Pass a local Validator checkout, a separate private work directory, the
snapshot, a target pin and a fresh output directory. Add --descendant PIN
to select a later tip whose replay should finalize that earlier target.
The snapshot contains genesis/, store/anchor.bin and store/blocks/<day>.seg.
The output contains blocks/<height>.bin and a replay pin. Supply matching
genesis/ and days/ separately to run_native_history. Only replay evaluates
consensus, votes and finality. An export checksum grants no authority.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

VALIDATOR = "4a1921b44b1923706c4a0ebec6cb48c298b2751a"
SOURCE = Path(__file__).with_name("native_extract.rs")


def digest(text):
    if not isinstance(text, str) or not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{64}", text):
        raise ValueError("Expected a 32-byte hexadecimal value")
    return text.removeprefix("0x").lower()


def number(value, name, minimum=0):
    if type(value) is not int or not minimum <= value < 2**64:
        raise ValueError(f"Invalid {name}")
    return value


def validate(pin):
    if not isinstance(pin, dict) or not isinstance(pin.get("name"), str) or not re.fullmatch(
            r"[a-z0-9-]{1,32}", pin["name"]):
        raise ValueError("Invalid synthetic devnet name")
    number(pin.get("height"), "height", 1)
    for key in ("genesisRoot", "releaseSha256", "head"):
        digest(pin.get(key))
    for key in ("historySha256", "recordSha256"):
        if key in pin:
            digest(pin[key])
    for key in ("tdhFromSlot", "finalizedEpoch", "slot"):
        if pin.get(key) is not None:
            number(pin[key], key)
    if "finalizedHeight" in pin or "finalizedRoot" in pin:
        number(pin.get("finalizedHeight"), "finalizedHeight", 1)
        digest(pin.get("finalizedRoot"))
        if pin["finalizedHeight"] >= pin["height"]:
            raise ValueError("Finalized target must precede the selected tip")


def select(target, later):
    validate(target)
    if later is None:
        if "finalizedHeight" in target:
            earlier = {k: target[k] for k in ("name", "genesisRoot", "releaseSha256", "tdhFromSlot") if k in target}
            earlier.update(height=target["finalizedHeight"], head=target["finalizedRoot"])
            return {"target": earlier, "selected": target}
        return {"target": target, "selected": target}
    validate(later)
    if any(target.get(key) != later.get(key) for key in ("name", "tdhFromSlot")) or any(
            digest(target[key]) != digest(later[key]) for key in ("genesisRoot", "releaseSha256")):
        raise ValueError("Different devnet, genesis, release schedule or TDH switch")
    if later.get("finalizedHeight") != target["height"] or digest(later.get("finalizedRoot")) != digest(target["head"]):
        raise ValueError("Descendant pin must name the earlier target")
    return {"target": target, "selected": later}


def build(validator, work):
    work.mkdir(exist_ok=True, parents=True)
    target = work / "target"
    source = SOURCE.read_bytes()
    with tempfile.TemporaryDirectory(dir=work) as temp:
        archive, client = Path(temp) / "validator.tar", Path(temp) / "validator"
        env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1",
                   GIT_NO_LAZY_FETCH="1", CARGO_NET_OFFLINE="true", CARGO_TARGET_DIR=str(target),
                   CARGO_INCREMENTAL="0", RUSTUP_AUTO_INSTALL="0", TEMP=temp, TMP=temp, TMPDIR=temp)
        subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", VALIDATOR],
                       cwd=validator, env=env, stdin=subprocess.DEVNULL, check=True)
        with tarfile.open(archive) as files:
            files.extractall(client, filter="data")
        bins = client / "crates/chain-node/src/bin"
        bins.mkdir(exist_ok=True)
        with (bins / "native_extract.rs").open("xb") as f:
            f.write(source)
        subprocess.run(["cargo", "+1.96.0", "build", "--offline", "--locked", "--release",
                        "-j", "2", "-p", "chain-node", "--bin", "native_extract"],
                       cwd=client, env=env, stdin=subprocess.DEVNULL, check=True)
    return target / "release" / ("native_extract.exe" if os.name == "nt" else "native_extract"), sha256(source).hexdigest()


def check_output(path, pins):
    """Read back exactly the published prefix, including the intermediate target."""
    summary = json.loads((path / "summary.json").read_bytes())
    if digest(summary["anchor"]) != digest(pins["target"]["genesisRoot"]):
        raise ValueError("Wrong genesis anchor in export")
    last = pins["selected"]["height"]
    if sum(1 for _ in (path / "blocks").iterdir()) != last:
        raise ValueError("Unexpected number of blocks")
    transcript = sha256()
    size = 0
    for height in range(1, last + 1):
        raw = (path / "blocks" / f"{height}.bin").read_bytes()
        if not raw:
            raise ValueError(f"Empty block at height {height}")
        size += len(raw)
        transcript.update(len(raw).to_bytes(8, "big"))
        transcript.update(raw)
        for role, pin in pins.items():
            if height != pin["height"]:
                continue
            info = summary[role]
            if number(info["height"], "endpoint height") != height or digest(info["root"]) != digest(pin["head"]):
                raise ValueError(f"Wrong {role} endpoint")
            slot = number(info["slot"], "endpoint slot", height)
            if pin.get("slot") is not None and pin["slot"] != slot:
                raise ValueError(f"Wrong {role} slot")
            if digest(info["historySha256"]) != transcript.hexdigest() or (
                    "historySha256" in pin and digest(pin["historySha256"]) != transcript.hexdigest()):
                raise ValueError(f"Wrong {role} history checksum")
    target, tip = summary["target"], summary["selected"]
    if target["height"] < last and target["slot"] >= tip["slot"]:
        raise ValueError("Expected increasing slots")
    if summary["bytes"] != size or summary["missedSlots"] != tip["slot"] - last:
        raise ValueError("Block size or missed slot count disagrees")
    return transcript.hexdigest()


def write_json(path, value):
    path.write_bytes((json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8"))


def run(args):
    source, validator = args.input.resolve(strict=True), args.validator.resolve(strict=True)
    output, work = args.output.resolve(), args.work.resolve()
    if output.exists() or args.output.is_symlink():
        raise ValueError("Use a fresh output directory")
    if any(path.is_relative_to(root) for root in (source, validator) for path in (work, output)):
        raise ValueError("Keep work and output outside the input and Validator directories")
    if work.is_relative_to(output):
        raise ValueError("Keep work outside the output directory")
    raw = args.pin.read_bytes()
    later = args.descendant.read_bytes() if args.descendant is not None else None
    pins = select(json.loads(raw), json.loads(later) if later is not None else None)
    exe, source_hash = build(validator, work)
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        dest = root / "export"
        selected = root / "pins.json"
        write_json(selected, pins)
        subprocess.run([exe, source, selected, root / "scratch", dest], stdin=subprocess.DEVNULL, check=True)
        history = check_output(dest, pins)
        write_json(dest / "replay-pin.json", {**pins["selected"], "historySha256": history})
        write_json(dest / "reproduction.json", {
            "validator": VALIDATOR, "sourceSha256": source_hash, "targetPinSha256": sha256(raw).hexdigest(),
            "selectedPinSha256": sha256(later if later is not None else raw).hexdigest(),
            "sha256U64BeLengthAndBlock": "0x" + history,
        })
        if output.exists():
            raise ValueError("Output appeared while extracting")
        dest.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("input", type=Path, help="Closed public snapshot copy")
    parser.add_argument("pin", type=Path, help="Earlier checkpoint or standalone endpoint pin")
    parser.add_argument("output", type=Path, help="Fresh directory for the export")
    parser.add_argument("--descendant", type=Path, help="Later selected tip and expected earlier checkpoint")
    run(parser.parse_args())
