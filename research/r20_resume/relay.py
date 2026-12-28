"""Run the candidate generator from public JSON in a new process each time."""

import json
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.shs_cost import hx, raw

from .archive import CONTROLLER, DAY


def sdk_files(sdk):
    helper = Path("test/relay-v29-host.mjs")
    check(
        (sdk / helper).read_bytes()
        == (Path(__file__).resolve().parents[2] / "sdk" / helper).read_bytes(),
        "SDK helper",
    )
    return {
        p.as_posix(): sha256((sdk / p).read_bytes()).hexdigest()
        for p in (helper, Path("dist/relay-v29.js"), Path("dist/index.js"))
    }


def recover(sdk, request, refuse=False):
    node = shutil.which("node")
    check(node is not None, "Node unavailable")
    env = {k: os.environ[k] for k in ("SystemRoot",) if k in os.environ}
    access = [
        "--allow-fs-read=" + str(sdk / k)
        for k in ("dist", "node_modules", "package.json", "test/relay-v29-host.mjs")
    ]
    result = subprocess.run(
        [
            node,
            "--experimental-permission",
            *access,
            str(sdk / "test/relay-v29-host.mjs"),
        ],
        input=json.dumps(request).encode(),
        capture_output=True,
        check=False,  # A rejected offer must return code 1 with a structured reason.
        cwd=sdk,
        env=env,
        timeout=20,
    )
    row = json.loads(result.stdout)
    if refuse:
        check(
            result.returncode == 1
            and row["status"] == "rejected"
            and row.get("reason")
            and "data" not in row,
            "unrefused offer",
        )
        return row["reason"]
    check(result.returncode == 0 and row["status"] == "candidate", "no candidate")
    topics = request["preparation"]["event"]["topics"]
    data = raw(row["data"])
    expected = {
        "status": "candidate",
        "chainId": "31337",
        "to": CONTROLLER,
        "value": "0",
        "data": hx(data),
        "digest": hx(keccak(data)),
        "method": "advance",
        "scope": topics[1],
        "tag": topics[3],
        "start": 4,
        "stop": 8,
        "day": DAY,
        "selected": request["pins"]["selectedRoot"],
        "ethereumBlock": request["recheck"]["ethereumBlock"],
    }
    check(
        row == expected and data[:4] == keccak(b"advance(bytes)")[:4],
        "wrong continuation",
    )
    return data


def controls(sdk, request):
    other_hash = hx(bytes([99]) * 32)
    cases = {
        "controller": (
            "pins",
            "controller",
            dict(request["pins"]["controller"], runtimeHash=other_hash),
        ),
        "selection": ("pins", "selectedRoot", other_hash),
        "schedule": ("pins", "scheduleRoot", other_hash),
        "authorization": ("recheck", "authorized", other_hash),
        "weights": ("recheck", "weightsHash", other_hash),
        "progress": ("recheck", "prepared", False),
        "conflictingBlock": ("recheck", "ethereumBlock", other_hash),
        "earlierBlock": ("recheck", "blockNumber", 138),
    }
    refused = {}
    for name, (part, key, other) in cases.items():
        mutated = {**request, part: {**request[part], key: other}}
        refused[name] = recover(sdk, mutated, True)
    return refused
