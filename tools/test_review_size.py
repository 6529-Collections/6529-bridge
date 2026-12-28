"""Regression tests for the offline review size estimate."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import review_size as review


class ReviewSizeTests(unittest.TestCase):
    def test_exact_limits_and_one_over_each(self):
        rows = b"20\t80\tfile\0" * 300
        self.assertTrue(review.count(rows).result()["within_limits"])
        self.assertFalse(review.count(rows + b"-\t-\tbinary\0").result()["within_limits"])
        self.assertFalse(review.count(rows.replace(b"20", b"21", 1)).result()["within_limits"])

    def test_names_and_renamed_binary(self):
        size = review.count(b"-\t-\t\0old\tname\0new\nname\0" b"6\t4\todd\t\xff\0")
        self.assertEqual(size, review.Size(2, 6, 4, 1, 1))

    def test_empty_diff(self):
        self.assertEqual(review.count(b""), review.Size())

    def test_incomplete_or_unknown_records_do_not_pass(self):
        for raw in (b"1\t2\tfile", b"0\t0\t\0old\0", b"1\t-\tfile\0",
                    b"\0trailing\0", b"-3\t4\tfile\0", b"0\t0\t\0\0new\0"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                review.count(raw)

    def test_oversized_json_identifies_all_commits(self):
        summary = dict(base="target", head="tip", merge_base="parent",
                       **review.Size(1, 1, 30_000).result())
        output = io.StringIO()
        with patch.object(review, "measure", return_value=summary), contextlib.redirect_stdout(output):
            self.assertEqual(review.main(["--base", "target", "--json"]), 1)
        self.assertEqual(json.loads(output.getvalue()), summary)

    def test_unavailable_base_is_an_error(self):
        with patch.object(review, "measure", side_effect=subprocess.CalledProcessError(128, "git")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(review.main(["--base", "unknown"]), 2)

    def test_git_uses_merge_base_and_ignores_uncommitted_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                return subprocess.run(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "-c", "commit.gpgSign=false", "-c", "core.autocrlf=false", *args],
                    cwd=root, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                ).stdout.strip().decode("ascii")

            git("init", "-q", "-b", "base")
            (root / "old").write_bytes(b"keep\n" * 10)
            git("add", "old")
            git("commit", "-q", "-m", "fixture")
            ancestor = git("rev-parse", "HEAD")
            git("branch", "topic")
            (root / "base-only").write_bytes(b"ignore\n")
            git("add", "base-only")
            git("commit", "-q", "-m", "parallel work")
            git("switch", "-q", "topic")
            git("mv", "old", "new")
            (root / "new").write_bytes(b"keep\n" * 9 + b"change\n")
            (root / "image").write_bytes(b"a\0b")
            git("add", ".")
            git("commit", "-q", "-m", "change")
            (root / "new").write_bytes(b"uncommitted\n")
            measured = review.measure(root, "base", "HEAD")
            self.assertEqual(measured, dict(
                base=git("rev-parse", "base"), head=git("rev-parse", "HEAD"), merge_base=ancestor,
                **review.Size(2, 1, 1, 1, 1).result()))


if __name__ == "__main__":
    unittest.main()
