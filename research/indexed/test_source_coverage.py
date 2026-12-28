"""Test the runtime mapper independently of solc and the replay."""
import unittest

from .source_coverage import CONTRACTS, METRICS, check_floors, measure, report, verify_runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        # PUSH1 4, JUMPI, STOP, JUMPDEST, PUSH0, STOP, separator and data.
        self.obj = {
            "object": "600457005b5f00fe57",
            "immutableReferences": {},
            "generatedSources": [{"id": 2}],
            "sourceMap": "0:2:0:-:0;3:1;5;;0:1:2;-1:-1:-1",
        }
        self.files = {0: ("test.sol", "é\na\nb".encode())}
        self.trace = {"runtime": "0x" + self.obj["object"], "pcs": [0, 2, 4, 5, 6], "edges": [[2, 4]]}

    def result(self):
        return measure(self.obj, self.files, self.trace)

    def test_push_width_inherited_rows_utf8_generated_and_unmapped(self):
        actual = self.result()
        self.assertEqual(actual["instructions"], [5, 6])
        self.assertEqual(actual["unmappedInstructions"], [2, 2])
        self.assertEqual(actual["sourceStartLines"], [3, 3])
        self.assertEqual(actual["sources"]["test.sol"]["jumpiStartLines"], {2: 2})
        self.assertEqual(actual["missedPCs"], [3])
        self.assertEqual(actual["excludedTailBytes"], 2)
        self.assertEqual(actual["jumpiSuccessors"], [1, 2])
        self.assertEqual(actual["missedNextPCs"], [2])
        self.assertEqual(actual["missedOtherPCs"], [])

    def test_counts_both_successors_once_across_replays(self):
        self.trace["pcs"].append(3)
        self.trace["edges"].extend([[2, 3], [2, 4]])
        self.assertEqual(self.result()["jumpiSuccessors"], [2, 2])

    def test_unvisited_module_stays_in_denominator(self):
        self.trace.update(pcs=[], edges=[])
        actual = self.result()
        self.assertEqual(actual["instructions"], [0, 6])
        self.assertEqual(actual["jumpiSuccessors"], [0, 2])
        self.assertEqual(actual["sources"]["test.sol"]["missedLines"], [1, 2, 3])

    def test_pc_must_be_instruction_and_inside_executable_region(self):
        for pc in (True, 1, 7, 8, -1):
            with self.subTest(pc=pc), self.assertRaisesRegex(ValueError, "invalid PC"):
                self.trace["pcs"] = [0, pc]
                self.result()

    def test_missing_jump_invalid_target_or_unseen_endpoint(self):
        for edges in ([], [[2, 3]], [[4, 5]], [[2, 6]], [[2, False]]):
            with self.subTest(edges=edges), self.assertRaises(ValueError):
                self.trace["edges"] = edges
                self.result()

    def test_source_file_must_exist_and_spans_must_fit_bytes(self):
        for row in ("0:1:1", "6:1:0", "-1:1:0", "0:-1:0"):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.obj["sourceMap"] = row + ";;;;;"
                self.result()

    def test_source_map_must_end_at_separator_or_end_of_code(self):
        for suffix in ("", ";;;;", ";;;;;;;;"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                self.obj["sourceMap"] = "0:1:0" + suffix
                self.result()

    def test_only_consistent_immutable_replacements(self):
        obj = {"object": "60006000", "immutableReferences": {
            "4": [{"start": 1, "length": 1}, {"start": 3, "length": 1}]}}
        self.assertEqual(verify_runtime(obj, "0x60016001"), bytes.fromhex("60016001"))
        for raw in ("0x600160", "0x60016002", "0x61016001"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                verify_runtime(obj, raw)
        obj["immutableReferences"]["4"][1]["start"] = 1
        with self.assertRaisesRegex(ValueError, "range"):
            verify_runtime(obj, "0x60016001")

    def test_reports_require_complete_profile(self):
        trace = {"profile": "choice", "contracts": {}}
        with self.assertRaisesRegex(ValueError, "profile"):
            report("cached", {}, trace)
        with self.assertRaisesRegex(ValueError, "inventory"):
            report("choice", {}, trace)

    def test_floors_are_per_module_with_fixed_denominators_and_runtime(self):
        result = {"contracts": {name: self.result() for name in CONTRACTS}}
        floors = {name: {key: item[key] for key in (*METRICS, "runtimeSha256", "missedNextPCs", "missedOtherPCs")}
                  for name, item in result["contracts"].items()}
        check_floors(result, floors)
        # Same conditional count on the opposite path must fail. A strict superset passes.
        trial = result["contracts"]["Trial"]
        trial.update(missedNextPCs=[], missedOtherPCs=[2])
        with self.assertRaisesRegex(ValueError, "Trial new missedOtherPCs"):
            check_floors(result, floors)
        trial.update(missedOtherPCs=[], jumpiSuccessors=[2, 2])
        check_floors(result, floors)
        floors["Trial"]["instructions"] = [4, 6]
        check_floors(result, floors)
        for metric, expected in (("instructions", [6, 6]), ("jumpiSuccessors", [1, 1]),
                                 ("sourceStartLines", [3, 4]), ("runtimeSha256", "different")):
            with self.subTest(metric=metric), self.assertRaisesRegex(ValueError, "Burst"):
                check_floors(result, {**floors, "Burst": {**floors["Burst"], metric: expected}})
        del floors["Trial"]
        with self.assertRaisesRegex(ValueError, "inventory"):
            check_floors(result, floors)


if __name__ == "__main__":
    unittest.main()
