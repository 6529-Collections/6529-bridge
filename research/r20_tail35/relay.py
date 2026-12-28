"""Run only the offline SDK in a fresh Node process for each decision."""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.shs_cost import hx, raw

ROOT = Path(__file__).resolve().parents[2] / "sdk"
HELPER = Path("test/continuation35-host.mjs")
ZERO = hx(bytes(32))


def files(sdk):
    check(
        (sdk / HELPER).read_bytes() == (ROOT / HELPER).read_bytes(),
        "SDK helper mismatch",
    )
    return {
        str(k.as_posix()): sha256((sdk / k).read_bytes()).hexdigest()
        for k in (HELPER, Path("dist/index.js"), Path("dist/continuation35.js"))
    }


@dataclass(frozen=True)
class Host:
    path: Path
    version: int


def execute(host: Host, offer, expect_error=False):
    sdk = host.path
    node = shutil.which("node")
    check(node is not None, "Node unavailable")
    paths = [
        sdk / HELPER,
        sdk / "dist",
        sdk / "node_modules",
        sdk / "package.json",
        ROOT / "node_modules",
        ROOT / "package.json",
    ]
    if sdk.is_relative_to(ROOT):
        for part in [sdk, *sdk.parents]:
            if part == ROOT:
                break
            paths.append(part / "node_modules" / "*")
    output = subprocess.run(
        [
            node,
            "--experimental-permission",
            *("--allow-fs-read=" + str(k) for k in paths),
            str(sdk / HELPER),
            str(host.version),
        ],
        input=json.dumps(offer).encode(),
        cwd=sdk,
        env={k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
        timeout=20,
        capture_output=True,
        check=False,
    )
    if expect_error:
        check(
            output.returncode == 1
            and not output.stdout
            and b"Rejected continuation input" in output.stderr,
            "wrong SDK refusal",
        )
        return None
    check(output.returncode == 0, "SDK declined offer")
    return json.loads(output.stdout)


def decision(sdk, offer, stop, method=None, reason=None):
    result = execute(sdk, offer)
    last = offer["recheck"]
    pin = offer["pin"]
    expected = {
        "ethereumBlock": last["ethereumBlock"],
        "blockNumber": str(last["blockNumber"]),
        "publishedRoot": last["publishedRoot"],
        "scope": last["scope"],
        "tag": offer["initial"]["progress"],
        "selected": pin["selectedRoot"],
        "start": last["stop"],
        "stop": stop,
    }
    data = None
    if method:
        data = raw(result["data"])
        expected.update(
            status="candidate",
            method=method,
            chainId="31337",
            to=pin["controller"]["address"],
            value="0",
            data=hx(data),
            digest=hx(keccak(data)),
        )
        expected["from"] = pin["operator"]
    elif reason:
        expected.update(status="suppressed", reason=reason)
    else:
        expected.update(status="need-ancestry")
    check(result == expected, "wrong relay decision")
    return data


def controls(sdk, offer, stop):
    # Different module identity matters even for identical controller runtime.
    last = offer["recheck"]
    other = hx(bytes([42]) * 32)
    cases = {
        "modules": other,
        "verifierVersion": 35 if sdk.version != 35 else 36,
        "weightsHash": other,
        "authorized": other,
        "scope": other,
        "progress": other,
        "frontierRoot": other,
        "publishedRoot": other,
        "ethereumBlock": other,
        "blockNumber": last["blockNumber"] - 1,
    }
    for key, value in cases.items():
        execute(sdk, {**offer, "recheck": {**last, key: value}}, True)
    missing = {
        **last,
        "progress": ZERO,
        "ethereumBlock": other,
        "blockNumber": last["blockNumber"] + 1,
    }
    decision(sdk, {**offer, "recheck": missing}, stop, reason="missing-progress")
    return list(cases)
