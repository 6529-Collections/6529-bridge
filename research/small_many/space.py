"""Bound private artifacts for both full journals."""
from pathlib import Path
import shutil
import sys
from reader.codec import check


def budget(root, extra):
    reserve = extra << 20
    check(shutil.disk_usage(root).free > 19 * (1 << 30) + reserve, "disk guard")
    check(sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) + reserve < 120 << 20, "output guard")


def guard(root):
    def on_open(event, args):
        if event == "open":
            name, mode, _ = args
            if isinstance(name, str) and mode and any(c in mode for c in "wax+"):
                path = Path(name).resolve()
                if path.is_relative_to(root):
                    budget(root, 36 if path.name == "calls.jsonl" else 1)
    sys.addaudithook(on_open)
