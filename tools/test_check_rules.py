"""Regression tests for the offline rule index."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if __package__:
    from . import check_rules as rules
else:
    import check_rules as rules


class RuleTests(unittest.TestCase):
    row = "| PAY-1 | Credit once. | `RelayTest.testCredit` |"
    index = {"RelayTest.testCredit": ["test/Relay.t.sol:12"]}

    def errors(self, rows, *, index=None, required=(), series=None, gaps=()):
        return rules.scan(rows, index if index is not None else self.index, set(required),
                          series or {"PAY": 1}, set(gaps))[1]

    def test_qualified_selector(self):
        self.assertEqual(self.errors(self.row), [])
        for selector in ("OtherTest.testCredit", "RelayTest.test*", "RelayTest.testMissing",
                         "testCredit", "test/Relay.t.sol"):
            with self.subTest(selector=selector):
                self.assertTrue(self.errors(self.row.replace("RelayTest.testCredit", selector)))

    def test_bad_second_ref_fails_even_with_good_first_ref(self):
        self.assertTrue(self.errors(self.row[:-1] + "`RelayTest.testMisspelled` |"))

    def test_ambiguous_binding_fails(self):
        self.assertTrue(self.errors(self.row, index={"RelayTest.testCredit": ["a:1", "b:2"]}))

    def test_missing_duplicate_and_unknown_rows(self):
        for rows in ("", self.row + "\n" + self.row, self.row.replace("PAY-1", "NEW-1")):
            self.assertTrue(self.errors(rows))
        self.assertIn("missing rule PAY-2", self.errors(self.row, series={"PAY": 2}))

    def test_known_gaps_only(self):
        gap = "| PAY-1 | Credit once. | OPEN |"
        self.assertEqual(self.errors(gap, gaps={"PAY-1"}), [])
        self.assertIn("unexpected gap PAY-1", self.errors(gap))
        self.assertIn("stale gap PAY-1", self.errors(self.row, gaps={"PAY-1"}))

    def test_malformed_evidence(self):
        for value in ("", "OPEN `RelayTest.testCredit`", "known", "`RelayTest.testCredit` unknown",
                      "`RelayTest.testCredit` `RelayTest.testCredit`"):
            self.assertTrue(self.errors(self.row.replace("`RelayTest.testCredit`", value)))
        self.assertTrue(self.errors(self.row[:-1]))

    def test_new_unmapped_test(self):
        self.assertIn("unmapped test RelayTest.testLimit",
                      self.errors(self.row, required=["RelayTest.testLimit"]))

    def test_contract_scope_ignores_comments_literals_and_stubs(self):
        source = """
        abstract contract Base { function testBase() public { assert(true); } }
        contract One {
            // function testComment() public { assert(true); }
            string x = "function testString() public { assert(true); }";
            function testInternal() internal { assert(true); }
            function testUnused() external { /* no assertions */ }
            function testForward() public;
            function testVisible(uint256 seed) public pure { if (seed > 1) { assert(seed != 0); } }
        }
        /* contract Another { function testComment2() public { assert(true); } } */
        contract Two is Base {
            function invariant_live() external view { assert(true); }
        }
        """
        result = list(rules.solidity_tests(source))
        self.assertEqual(result, [("One", "testVisible", 9), ("Two", "invariant_live", 13)])

    def test_python_scope_and_no_import(self):
        source = """
raise SystemExit()
def run():
    def nested(): assert True
    return nested()
def other(): assert True
class Example:
    def test_stub(self): pass
    def test_value(self): assert True
"""
        self.assertEqual(list(rules.python_tests(source, {"run", "nested"})),
                         [("run", 3), ("Example.test_value", 9)])

    def test_binding_is_local_to_file_and_contract(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "test").mkdir()
            (root / "test" / "Model.t.sol").write_text(
                "contract Ledger { function check_credit() external { assert(true); } }",
                encoding="utf-8")
            (root / "demo.py").write_text("def check(): assert True", encoding="utf-8")
            with patch.object(rules, "RUNNERS", {"demo.py": {"check"}}):
                found, required = rules.index_tests(root)
            self.assertEqual(required, {"Ledger.check_credit", "demo.py::check"})
            self.assertEqual(found["Ledger.check_credit"], ["test/Model.t.sol:1"])
            self.assertEqual(found["demo.py::check"], ["demo.py:1"])


if __name__ == "__main__":
    unittest.main()
