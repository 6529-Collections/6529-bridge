"""Offline harness tests. The integrated replay uses real contracts in the indexed CI job."""
import contextlib
import io
import json
import subprocess
import unittest
from unittest.mock import patch

from tools import bridge_demo as demo


class BridgeDemoTest(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((demo.INDEXED / "choice.json").read_bytes())
        route = self.spec["tests"]["two"]
        first, last = route["steps"]
        payment = 380 * 10**18
        reserve = 8975396 * 10**15
        self.receipt = dict(
            profile="choice", statement="291585502ccf7293bb87095d92717d3ba421f572be6852835d8a907d8e462cac",
            gateGas=route["setup"], initialGas=first["gas"],
            directGas=last["gas"], endpointGas=283937, prepGas=1552736, paidUpdateGas=5559254,
            scenarios={
                "scheduled": dict(confirmedGas=4006518, nativePaid=payment, reserve=reserve-payment),
                "accelerated": dict(confirmedGas=4006518, nativePaid=payment, reserve=reserve),
                "late": dict(confirmedGas=4006518, nativePaid=0, reserve=reserve),
                "timeout": dict(confirmedGas=0, nativePaid=0, reserve=reserve),
            })

    def test_delivery_states_are_independent(self):
        for name in self.receipt["scenarios"]:
            for key in ("confirmedGas", "reserve", "nativePaid"):
                record = json.loads(json.dumps(self.receipt))
                record["scenarios"][name][key] += 1
                with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                    demo.validate_payment(json.dumps(record), "choice", self.spec)

    def invoke(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(demo, "preflight", return_value={"fixtures": 11}):
            status = demo.main(["--json", *args])
        result = json.loads(out.getvalue())
        self.assertEqual(result["schema"], "bridge-demo-v2")
        self.assertEqual(status, int(not result["ok"]))
        return result

    def test_preflight_only(self):
        with patch.object(demo, "execute") as execute:
            result = self.invoke("--check")
            execute.assert_not_called()
            self.assertEqual(result["mode"], "check")
            self.assertNotIn("result", result)
        self.assertGreater(demo.check_inputs("choice", self.spec), 0)
        self.spec["pageHash"] = "00"*32
        with self.assertRaisesRegex(ValueError, "Fixture mismatch"):
            demo.check_inputs("choice", self.spec)

    def test_verifier_routes(self):
        for profile in ("choice", "cached"):
            spec = json.loads((demo.INDEXED / (profile+".json")).read_bytes())
            lines = [profile+" matched all eight creation hashes"]
            for route, vector in spec["tests"].items():
                lines.extend(f"{profile} {route} {s['height']} {s['gas']}" for s in vector["steps"])
            routes = demo.validate_verifier("\n".join(lines), profile, spec)
            self.assertEqual(routes["two"]["steps"][-1]["height"], 304)
            for invalid in [lines[:-1], lines[::-1], lines + [lines[-1]], lines[:-1]+[lines[-1]+"0"]]:
                with self.assertRaises(ValueError):
                    demo.validate_verifier("\n".join(invalid), profile, spec)

    def test_payment_reconciliation(self):
        success = subprocess.CompletedProcess([], 0, stdout=json.dumps(self.receipt))
        with patch.object(demo.subprocess, "run", return_value=success) as run:
            result = self.invoke()
            self.assertTrue(result["ok"])
            self.assertEqual(result["result"], self.receipt)
            self.assertEqual(result["mode"], "paid")
            self.assertEqual(run.call_args.args[0][3:], ["research.paid_relay.cycle", "choice"])
            self.assertEqual(run.call_args.kwargs["cwd"], demo.ROOT)

    def test_untrusted_payment_output(self):
        for field, value in (
            ("profile", "cached"), ("statement", "00"*32), ("statement", "xyz"), ("statement", "11"*32),
            ("gateGas", 1), ("initialGas", 2), ("directGas", 3), ("endpointGas", 0),
            ("prepGas", 0), ("paidUpdateGas", 0), ("scenarios", {}),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                demo.validate_payment(json.dumps({**self.receipt, field:value}), "choice", self.spec)

    def test_subprocess_failure(self):
        for status, payload in [(1, json.dumps(self.receipt)), (0, "{}"), (0, "invalid")]:
            with patch.object(demo.subprocess, "run", return_value=subprocess.CompletedProcess([], status, payload)):
                result = self.invoke()
                self.assertFalse(result["ok"])
                self.assertIn("error", result)
                self.assertNotIn("result", result)

    def test_no_external_rpc(self):
        with contextlib.redirect_stderr(io.StringIO()), patch.object(demo, "execute") as execute:
            for option in ("--rpc-url", "--profile"):
                with self.assertRaises(SystemExit):
                    demo.main([option, "https://example.invalid"])
            execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
