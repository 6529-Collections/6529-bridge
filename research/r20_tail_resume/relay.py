"""Invoke the independent offline SDK once per offer with an allowlist of readable files."""

import json
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.r20_resume.archive import CONTROLLER
from tools.r19.shs_cost import hx, raw

HELPER = Path("test/continuation34-host.mjs")


def sdk_files(sdk):
    check(
        (sdk / HELPER).read_bytes()
        == (Path(__file__).resolve().parents[2] / "sdk" / HELPER).read_bytes(),
        "SDK helper",
    )
    return {
        p.as_posix(): sha256((sdk / p).read_bytes()).hexdigest()
        for p in (HELPER, Path("dist/continuation34.js"), Path("dist/types.js"))
    }


def plan(sdk, offer, status, reason=None):
    node = shutil.which("node")
    check(node is not None, "Node unavailable")
    access = [
        "--allow-fs-read=" + str(sdk / name)
        for name in (HELPER, "dist", "node_modules", "package.json")
    ]
    dependencies = (sdk / "node_modules").resolve()
    if dependencies != sdk / "node_modules":
        check(
            dependencies
            == (Path(__file__).resolve().parents[2] / "sdk/node_modules").resolve(),
            "unknown dependency junction",
        )
        access.append("--allow-fs-read=" + str(dependencies))
    output = subprocess.run(
        [node, "--experimental-permission", *access, str(sdk / HELPER)],
        input=json.dumps(offer).encode(),
        cwd=sdk,
        env={k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
        timeout=20,
        capture_output=True,
        check=False,
    )
    if status == "rejected":
        check(
            output.returncode == 1
            and not output.stdout
            and b"Rejected V34 continuation input" in output.stderr,
            "wrong SDK refusal",
        )
        return None
    check(output.returncode == 0, "SDK refused offer")
    result = json.loads(output.stdout)
    last = offer["recheck"]
    expected = {
        "status": status,
        "ethereumBlock": last["ethereumBlock"],
        "blockNumber": str(last["blockNumber"]),
        "publishedRoot": last["publishedRoot"],
        "scope": last["scope"],
        "tag": offer["preparation"]["event"]["topics"][3],
        "selected": offer["pin"]["selectedRoot"],
    }
    candidate = None
    if reason:
        expected["reason"] = reason
    if status == "candidate":
        candidate = raw(result["data"])
        check(
            candidate[:4] == keccak(b"advance(bytes)")[:4] and len(candidate) == 15780,
            "wrong recovered ABI",
        )
        expected.update(
            method="advance",
            chainId="31337",
            to=CONTROLLER,
            value="0",
            data=hx(candidate),
            digest=hx(keccak(candidate)),
        )
        expected["from"] = offer["pin"]["operator"]
    check(result == expected, "SDK response differs from host view")
    return candidate


def controls(sdk, offer):
    old = offer["initial"]
    alt = hx(bytes([47]) * 32)
    cases = {
        "controller": ("controller", {**old["controller"], "runtimeHash": alt}),
        "weights": ("weightsHash", alt),
        "roster": ("authorized", alt),
        "scope": ("scope", alt),
        "tag": ("progress", alt),
        "earlier": ("blockNumber", 118),
        "conflict": ("ethereumBlock", alt),
        "frontier": ("frontierRoot", alt),
        "publication": ("publishedRoot", alt),
    }
    for name, value in cases.values():
        plan(sdk, {**offer, "recheck": {**old, name: value}}, "rejected")
    plan(
        sdk,
        {
            **offer,
            "recheck": {
                **old,
                "progress": hx(bytes(32)),
                "ethereumBlock": alt,
                "blockNumber": old["blockNumber"] + 1,
            },
        },
        "suppressed",
        "missing-progress",
    )
    return list(cases)
