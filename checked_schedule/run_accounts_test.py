"""Check runner inputs and the optional command without executing a policy rehearsal."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import run_accounts


class AccountRunner(TestCase):
    def test_requires_openssl_35(self):
        for version in ("OpenSSL 3.5.0", "OpenSSL 3.5.6 7 Apr 2026", "OpenSSL 4.0.0"):
            run_accounts.check_openssl(version)
        for version in ("OpenSSL 3.4.99", "LibreSSL 3.9.0", "OpenSSL 3.5.0-beta1"):
            with self.assertRaises(ValueError):
                run_accounts.check_openssl(version)

    def test_requires_both_policy_inputs(self):
        for extra in (["--anchor", "01" * 32], ["--reference", __file__],
                      ["--reference", __file__, "--anchor", "01" * 31]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                run_accounts.arguments(["target", *extra])
            self.assertEqual(error.exception.code, 2)

    def test_optional_policy_uses_the_same_release_binary(self):
        anchor = "0x" + "01" * 32
        with TemporaryDirectory() as workspace, redirect_stdout(StringIO()), \
                patch.object(run_accounts.subprocess, "run") as call:
            call.return_value.stdout = "OpenSSL 3.5.6"
            args = run_accounts.arguments([workspace, "--openssl", sys.executable,
                                           "--reference", __file__, "--anchor", anchor])
            run_accounts.run(args)
            commands = [c.args[0] for c in call.call_args_list]
            self.assertEqual(commands[-2][-1], "tools.r19.account_vectors_test")
            exe = Path(workspace).resolve() / "release" / ("pq-verify.exe" if os.name == "nt" else "pq-verify")
            self.assertEqual(commands[-1], (sys.executable, "-B", "-m", "tools.r19.account_policy",
                                            Path(__file__).resolve(), exe, anchor))
