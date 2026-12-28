"""Estimate the size of a complete, committed pull request using local Git data."""
import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MAX_FILES = 300
MAX_LINES = 30_000


@dataclass
class Size:
    files: int = 0
    additions: int = 0
    deletions: int = 0
    binaries: int = 0
    renames: int = 0

    def result(self):
        lines = self.additions + self.deletions
        return dict(asdict(self), lines=lines, max_files=MAX_FILES, max_lines=MAX_LINES,
                    within_limits=self.files <= MAX_FILES and lines <= MAX_LINES)


def count(data):
    """Parse git diff --numstat -z, including the extra old/new name pair."""
    records = iter(data.split(b"\0"))
    size = Size()
    for record in records:
        if not record:
            if next(records, None) is not None:
                raise ValueError("empty record in Git output")
            return size
        added, removed, path = record.split(b"\t", 2)
        if not path:
            if not next(records, None) or not next(records, None):
                raise ValueError("incomplete rename in Git output")
            size.renames += 1
        if added == removed == b"-":
            size.binaries += 1
        elif added.isdigit() and removed.isdigit():
            size.additions += int(added)
            size.deletions += int(removed)
        else:
            raise ValueError("unknown Git line count")
        size.files += 1
    raise ValueError("truncated Git output")


def measure(root, base, head):
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=root, check=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0"),
        ).stdout

    def resolve(ref):
        return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip().decode("ascii")

    target, tip = resolve(base), resolve(head)
    bases = git("merge-base", "--all", target, tip).splitlines()
    if len(bases) != 1:
        raise ValueError("expected exactly one merge base")
    ancestor = bases[0].decode("ascii")
    data = git("diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
               "--find-renames=50%", "--numstat", "-z", ancestor, tip, "--")
    return dict(base=target, head=tip, merge_base=ancestor, **count(data).result())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="local ref or commit of the intended target")
    parser.add_argument("--head", default="HEAD", help="committed tip to review (default HEAD)")
    parser.add_argument("--json", action="store_true", help="print machine-readable sizes and commits")
    args = parser.parse_args(argv)
    try:
        report = measure(ROOT, args.base, args.head)
    except (subprocess.CalledProcessError, OSError, ValueError) as error:
        print(f"Could not measure the full diff ({type(error).__name__}). "
              "Check local Git refs and history.", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print("merge base {merge_base} -> {head}".format(**report))
        print("{files}/{max_files} files ({renames} renames, {binaries} binary), "
              "{lines}/{max_lines} text lines (+{additions} -{deletions})".format(**report))
        print("Within local size limits." if report["within_limits"] else "Over budget. Split by behavior.")
    return 0 if report["within_limits"] else 1


if __name__ == "__main__":
    sys.exit(main())
