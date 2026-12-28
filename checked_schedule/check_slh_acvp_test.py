"""Check NIST case selection and command wiring without external data or executables."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import check_slh_acvp as acvp


def inputs():
    # Synthetic lengths and distinct bytes for command wiring only.
    prompt = dict(parameterSet="SLH-DSA-SHAKE-128s", signatureInterface="external", preHash="pure", tests=[])
    results = dict(tests=[])
    for case, size, context in [(337, 6408, 141), (345, 6810, 136)]:
        prompt["tests"].append(dict(tcId=case, message="01" * size, context="02" * context,
                                    pk="03" * 32, signature="04" * 7856))
        results["tests"].append(dict(tcId=case, testPassed=True))
    return prompt, results


class AcvpRunner(TestCase):
    def test_pins_source_bytes_before_loading_json(self):
        with TemporaryDirectory() as workspace:
            path = Path(workspace) / "prompt.json"
            raw = b'{"testGroups":[{"tgId":1},{"tgId":25}]}'
            path.write_bytes(raw)
            self.assertEqual(acvp.group(path, sha256(raw).hexdigest()), {"tgId": 25})
            with self.assertRaisesRegex(ValueError, "SHA-256"), patch.object(acvp.json, "loads") as loads:
                acvp.group(path, acvp.PROMPT)
            loads.assert_not_called()

    def test_only_external_pure_shake_128s(self):
        prompt, results = inputs()
        for change in (dict(signatureInterface="internal"), dict(preHash="preHash"),
                       dict(parameterSet="SLH-DSA-SHA2-128s")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "profile"):
                list(acvp.examples(dict(prompt, **change), results))

    def test_requires_both_positive_cases_and_their_contexts(self):
        prompt, results = inputs()
        with self.assertRaisesRegex(ValueError, "positive cases"):
            list(acvp.examples(prompt, dict(tests=results["tests"][:1])))
        prompt["tests"][0]["context"] = ""
        with self.assertRaisesRegex(ValueError, "lengths"):
            list(acvp.examples(prompt, results))

    def test_passes_public_inputs_to_both_verifiers(self):
        def invoke(command, *, cwd, env, stdin, check, **options):
            self.assertEqual(stdin, subprocess.DEVNULL)
            self.assertTrue(check)
            if command[1] == "version":
                return subprocess.CompletedProcess(command, 0, "OpenSSL 3.5.6")
            if command[1] == "pkeyutl":
                self.assertEqual(command[2:5], ("-verify", "-rawin", "-pubin"))
                msg = command[command.index("-in") + 1]
                size, context = acvp.CASES[int(msg.parent.name)]
                self.assertEqual(msg.read_bytes(), bytes([1]) * size)
                self.assertEqual(command[-1], "hexcontext-string:" + "02" * context)
                key = command[command.index("-inkey") + 1]
                self.assertEqual(key.read_bytes(), acvp.SPKI + bytes([3]) * 32)
            if command[0] == "cargo":
                self.assertIn("--offline", command)
                self.assertIn("--locked", command)
                package = command[command.index("--manifest-path") + 1].parent
                self.assertEqual(package.parent, cwd)
                expected = acvp.MANIFEST.with_name("Cargo.lock").read_bytes()
                self.assertEqual((package / "Cargo.lock").read_bytes(), expected)
                self.assertTrue((package / "examples/check_slh_acvp.rs").is_file())
                self.assertEqual(command[-1], cwd)

        with TemporaryDirectory() as workspace, redirect_stdout(StringIO()), \
                patch.object(acvp, "group", side_effect=inputs()) as group, \
                patch.object(acvp.subprocess, "run", side_effect=invoke) as calls:
            args = acvp.arguments([workspace, "prompt", "results", "--openssl", sys.executable,
                                   "--rustcrypto"])
            acvp.run(args)
            self.assertEqual([c.args for c in group.call_args_list],
                             [(args.prompt, acvp.PROMPT), (args.results, acvp.RESULTS)])
            commands = [c.args[0] for c in calls.call_args_list]
            self.assertEqual(sum(c[1] == "pkeyutl" for c in commands), 2)
            self.assertEqual(commands[-1][0], "cargo")
            self.assertFalse(commands[-1][-1].exists())
