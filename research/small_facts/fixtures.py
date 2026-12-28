"""Build a disposable test project from unchanged fixture assertions and the linked reader."""

import argparse
from pathlib import Path
import re
import subprocess

from reader.codec import check
from research.windows_job import bound_windows_job

from .build import BASE, guard, read
from .change import OPENING, READER, split


def generate(work):
    work.mkdir(parents=True)
    source = Path.cwd()
    config = Path("foundry.toml").read_text().replace('path = "./fixtures"', f'path = "{source.as_posix()}/fixtures"')
    (work / "foundry.toml").write_text(config)
    versions = split(read())
    pending = list(source.glob("test/r19/state/StateFacts*.t.sol"))
    copied = set()
    while pending:
        src = pending.pop()
        key = src.relative_to(source).as_posix()
        if key in copied:
            continue
        copied.add(key)
        body = versions.get(key) or src.read_text()
        body = body.replace('"fixtures/', f'"{source.as_posix()}/fixtures/')
        if "new StateFacts(" in body:
            relative = "../" * len(Path(key).parent.parts)
            body = body.replace("pragma solidity 0.8.37;", 'pragma solidity 0.8.37;\nimport {ProofOpening} from "'
                                +relative+OPENING+'";', 1)
            body = re.sub(r'new StateFacts\(((?:[^();]|\([^();]*\))+)\)',
                          r'new StateFacts(\1, new ProofOpening())', body)
            # Deploy before expectRevert so it applies to the reader creation.
            if key.endswith("/StateFacts.t.sol"):
                body = body.replace("IStateBridge source = reader.bridge();",
                                    "IStateBridge source = reader.bridge();\n        ProofOpening helper = new ProofOpening();")
                body = body.replace('keccak256("another anchor"), new ProofOpening()',
                                    'keccak256("another anchor"), helper')
        dest = work / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body, encoding="utf8", newline="\n")
        for imported in re.findall(r'import\s+(?:[^;]*?from\s+)?"([^"]+)";', body):
            pending.append((src.parent/imported).resolve())
    check(READER in copied and OPENING in copied, "reader setup missing")
    (work/"test/r19/state/StateFactsHelper.t.sol").write_text(Path("research/small_facts/Helper.t.sol.in").read_text())
    guard()


def run(label):
    check(label.isalnum(), "use a fresh label")
    guard()
    work = BASE / label
    generate(work)
    command = ["forge", "test", "--offline", "-j", "2", "--match-path", "test/r19/state/StateFacts*.t.sol"]
    result = subprocess.run(command, cwd=work, capture_output=True, timeout=420)
    output = result.stdout + result.stderr
    (work/"test.log").write_bytes(output)
    guard()
    print(output.decode("utf8", errors="replace")[-1700:])
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    bound_windows_job()
    parser = argparse.ArgumentParser()
    parser.add_argument("label")
    run(parser.parse_args().label)
