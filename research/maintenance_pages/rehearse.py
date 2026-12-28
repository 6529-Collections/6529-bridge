"""Rehearse the consumer with captured command responses and a simulated monotonic clock."""

import argparse
import json
import shutil
import tempfile
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from reader.codec import check

from . import Archive, Reader, resume

PINS = {
    "nic-04": (
        "5424a0e887246727cca882d12852840a7e16a705c3e4e8c26e104cea87fb7778",
        "93c53eb2f1aa020c75a0b6526625dcbaa2863a1e2a6bbc4138716c5597a3bb9e",
        "f724490c19a32536cdcdce0abceb06484de1274c7a1af9ab62a54136b8cd6b35",
    ),
    "proofnic-01": (
        "67fc4d8cc6a0ec55d338e061c0306bb7177fe0314af7a58997b35326a14c5797",
        "172fb9f27b8f14d8032965d5c28bd2792022c9659413eff408292e1b015333c1",
        "d67c6afc52288a539d7e9f959d99961c6d5e77d27d47ab7b82b887b9bf0398e5",
    ),
}
NAMES = ("record.json", "pages.jsonl", "support.jsonl")


def read(path, digest):
    with path.open("rb") as source:
        raw = source.read(10_000_001)
    check(
        len(raw) <= 10_000_000 and sha256(raw).hexdigest() == digest,
        "wrong capture digest",
    )
    return raw


def capture(base, name):
    record, pages, support = [
        read(Path(base) / name / n, d) for n, d in zip(NAMES, PINS[name])
    ]
    return Archive(
        record, tuple(pages.splitlines(True)), tuple(support.splitlines(True))
    )


class Clock:
    def __init__(self):
        self.at = 0.0

    def now(self):
        return self.at

    def sleep(self, elapsed):
        self.at += elapsed


def run(base, output=None, *, extra=None, digest=None):
    previous, target = [capture(base, n) for n in PINS]
    if extra is None:
        check(digest is None, "missing unaligned capture")
        lines = target.pages[118:]
        start = 1889
    else:
        all_lines = tuple(read(Path(extra), digest).splitlines(True))
        check(all_lines[:119] == previous.pages, "old pages were modified")
        lines = all_lines[119:]
        start = 1896
    check(
        len(lines) == 189 and len(target.support) == 2, "incomplete command transcript"
    )
    rows = dict(zip(range(start, 4912, 16), lines, strict=True))
    rows.update(zip((4912, 4928), target.support))
    clock = Clock()

    def fetch(first, count, deadline):
        clock.sleep(0.025)
        check(clock.now() < deadline, "simulated deadline")
        return rows.pop(first)

    reader = Reader(fetch, 300, now=clock.now, sleep=clock.sleep)
    result = resume(previous, target.record, reader, aligned=extra is None)
    check(not rows, "unexpected remaining response")
    files = (result.record, b"".join(result.pages), b"".join(result.support))
    summary = dict(
        asdict(reader.status),
        retainedBytes=sum(map(len, previous.pages[: reader.status.retained_pages])),
        fetchedBytes=sum(map(len, lines)),
        simulatedSeconds=round(clock.now(), 6),
        sha256={n: sha256(b).hexdigest() for n, b in zip(NAMES, files)},
    )
    if output is not None:
        output = Path(output).resolve()
        check(
            not output.exists()
            and not output.is_relative_to(Path(__file__).resolve().parents[2])
            and not output.is_relative_to(Path(base).resolve())
            and shutil.disk_usage(output.parent).free > 19.75 * 2**30,
            "use fresh external output",
        )
        with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
            stage = Path(temporary) / "ready"
            stage.mkdir()
            for name, raw in zip(NAMES, files):
                (stage / name).write_bytes(raw)
            (stage / "summary.json").write_text(
                json.dumps(summary, indent=2) + "\n", encoding="utf8"
            )
            stage.rename(output)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures")
    parser.add_argument("output")
    parser.add_argument(
        "--extra",
        help="sealed pages file with a fresh response sequence from height 1896",
    )
    parser.add_argument("--digest", help="expected SHA-256 of that entire file")
    options = parser.parse_args()
    print(
        json.dumps(
            run(
                options.captures,
                options.output,
                extra=options.extra,
                digest=options.digest,
            )
        )
    )
