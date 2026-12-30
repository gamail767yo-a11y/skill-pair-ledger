"""Exercise the real CLI dispatcher with explicit temporary local files."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from skillscore.cli import main
from skillscore.model import MAX_BYTES


def row(i, config, run=1):
    return {"eval_id": i, "configuration": config, "run_number": run,
            "result": {"passed": 2, "failed": 0, "total": 2, "pass_rate": 1.0}}


class BenchmarkAuditTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.b = Path(directory.name) / "PRIVATE-BENCHMARK.json"
        self.p = Path(directory.name) / "PRIVATE-PLAN.json"
        self.plan = {"schema_version": 1, "baseline": "without_skill", "candidate": "with_skill",
                     "eval_ids": [0, 2], "run_numbers": [1, 2]}
        self.rows = [row(i, c, n) for i in [0, 2] for c in ["without_skill", "with_skill"] for n in [1, 2]]

    def invoke_raw(self, *flags):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["audit", str(self.b), "--plan", str(self.p), *flags])
        self.assertNotIn("PRIVATE", out.getvalue() + err.getvalue())
        return code, out.getvalue()

    def invoke(self, *flags):
        code, output = self.invoke_raw(*flags)
        return code, json.loads(output) if output else None

    def run_files(self, rows=None, plan=None):
        self.b.write_text(json.dumps({"runs": self.rows if rows is None else rows,
                                     "notes": ["PRIVATE-TRANSCRIPT"], "metadata": {"runs_per_configuration": 99}}))
        self.p.write_text(json.dumps(self.plan if plan is None else plan))
        return self.invoke()

    def test_valid_is_order_independent(self):
        code, a = self.run_files()
        self.assertEqual((code, a["coverage_complete"], a["planned_slots"], a["recorded_rows"]), (0, True, 8, 8))
        self.assertEqual(self.run_files(list(reversed(self.rows))), (code, a))

    def test_empty(self):
        code, a = self.run_files([])
        self.assertEqual((code, a["missing_slots"]), (1, 8))

    def test_missing_complete_case(self):
        code, a = self.run_files(self.rows[:4])
        self.assertEqual((code, a["missing_slots"]), (1, 4))
        self.assertEqual(a["missing_examples"][0]["eval_id"], 2)

    def test_replaced_case_equal_count(self):
        for r in self.rows[4:]:
            r["eval_id"] = 1
        code, a = self.run_files()
        self.assertEqual((code, a["missing_slots"], a["unexpected_rows"]), (1, 4, 4))

    def test_duplicate_replaces_one_arm(self):
        self.rows[-1] = self.rows[0]
        code, a = self.run_files()
        self.assertEqual((code, a["missing_slots"], a["duplicate_rows"]), (1, 1, 1))

    def test_absent_repeat(self):
        code, a = self.run_files([r for r in self.rows if r["run_number"] != 2])
        self.assertEqual((code, a["missing_slots"]), (1, 4))

    def test_empty_assertions_are_not_evidence(self):
        self.rows[0]["result"] = {"passed": 0, "failed": 0, "total": 0}
        code, a = self.run_files()
        self.assertEqual((code, a["no_assertion_rows"]), (1, 1))

    def test_zero_passed_assessments_are_recorded(self):
        self.rows[0]["result"] = {"passed": 0, "failed": 2, "total": 2}
        self.assertEqual(self.run_files()[0], 0)

    def test_old_and_new_roles(self):
        self.plan.update(baseline="old_skill", candidate="new_skill")
        for r in self.rows:
            r["configuration"] = "old_skill" if r["configuration"] == "without_skill" else "new_skill"
        self.assertEqual(self.run_files()[0], 0)

    def test_report_unknown_role_is_not_echoed(self):
        self.rows[0]["configuration"] = "PRIVATE-CUSTOM"
        code, a = self.run_files()
        self.assertEqual((code, a["missing_slots"], a["unknown_role_rows"]), (1, 1, 1))

    def test_swapped_roles_in_plan_fail(self):
        self.plan.update(baseline="with_skill", candidate="without_skill")
        self.assertEqual(self.run_files()[0], 2)

    def test_malformed_plans(self):
        for field, val in (("schema_version", True), ("schema_version", 2),
                           ("eval_ids", [0, False]), ("eval_ids", [0, 0]),
                           ("eval_ids", []), ("run_numbers", [0]), ("extra", "PRIVATE"),
                           ("candidate", "PRIVATE-role"), ("baseline", [])):
            with self.subTest(field=field, value=val):
                self.assertEqual(self.run_files(plan={**self.plan, field: val})[0], 2)

    def test_cartesian_size_is_bounded(self):
        plan = {**self.plan, "eval_ids": list(range(200)), "run_numbers": list(range(1, 201))}
        self.assertEqual(self.run_files(plan=plan)[0], 2)

    def test_bounded_preview(self):
        code, a = self.run_files([], {**self.plan, "eval_ids": list(range(30))})
        self.assertEqual((code, a["missing_slots"], len(a["missing_examples"])), (1, 120, 8))

    def test_bad_rows(self):
        for key, v in (("eval_id", True), ("run_number", -1), ("configuration", []),
                       ("result", {"passed": 3, "failed": 1, "total": 1}),
                       ("result", {"passed": False, "failed": 1, "total": 1}), ("result", None)):
            with self.subTest(key=key, v=v):
                self.assertEqual(self.run_files([{**self.rows[0], key: v}])[0], 2)

    def test_bad_json_never_leaks_paths_or_fields(self):
        self.p.write_text(json.dumps(self.plan))
        for data in (b'{"runs":[],"runs":[]}', b"{}", b"[", b'{"runs":[],"PRIVATE":1e9999}',
                     b'{"runs":[],"PRIVATE":NaN}', b"["*18 + b"]"*18,
                     b"x" * (MAX_BYTES + 1), b'\xff'):
            self.b.write_bytes(data)
            self.assertEqual(self.invoke(), (2, None))

    def test_local_explicit_files_only(self):
        self.p.write_text(json.dumps(self.plan))
        self.assertEqual(self.invoke(), (2, None))
        self.b.symlink_to(self.p)
        self.assertEqual(self.invoke(), (2, None))

    def test_no_summary_only_or_permissive_format_guessing(self):
        self.p.write_text(json.dumps(self.plan))
        self.b.write_text(json.dumps({"metadata": {"evals_run": [0, 2]}, "run_summary": {}}))
        self.assertEqual(self.invoke(), (2, None))
        for field in ("result", "configuration", "eval_id", "run_number"):
            rows = deepcopy(self.rows)
            del rows[0][field]
            self.assertEqual(self.run_files(rows)[0], 2)

    def test_optional_count_gate_matches_same_case_and_repeat_not_totals(self):
        flag = "--require-matched-assertion-counts"
        self.rows[0]["result"] = {"passed": 5, "failed": 0, "total": 5}
        self.rows[2]["result"] = {"passed": 1, "failed": 0, "total": 1}
        code, legacy = self.run_files()
        self.assertEqual((code, legacy["coverage_complete"]), (0, True))
        raw_before = self.invoke_raw()
        code, gated = self.invoke(flag)
        self.assertEqual(code, 1)
        check = gated.pop("assertion_count_check")
        self.assertEqual(gated, legacy)
        self.assertEqual(check, {"all_planned_pairs_match": False, "planned_pairs": 4,
                                 "compared_pairs": 4, "unavailable_pairs": 0, "mismatched_pairs": 1,
                                 "mismatch_examples": [{"eval_id": 0, "run_number": 1,
                                                        "baseline_total": 5, "candidate_total": 1}]})
        self.assertEqual(self.invoke_raw(), raw_before)
        self.run_files(list(reversed(self.rows)))
        self.assertEqual(self.invoke(flag), (1, {**legacy, "assertion_count_check": check}))

    def test_optional_count_gate_accepts_equal_nonzero_even_when_all_fail(self):
        for r in self.rows:
            r["result"] = {"passed": 0, "failed": 2, "total": 2}
        self.run_files()
        code, result = self.invoke("--require-matched-assertion-counts")
        self.assertEqual(code, 0)
        self.assertEqual(result["assertion_count_check"], {
            "all_planned_pairs_match": True, "planned_pairs": 4, "compared_pairs": 4,
            "unavailable_pairs": 0, "mismatched_pairs": 0, "mismatch_examples": []})

    def test_optional_count_gate_does_not_choose_missing_duplicate_empty_pairs(self):
        flag = "--require-matched-assertion-counts"
        rows = deepcopy(self.rows)
        rows[2]["result"] = {"passed": 1, "failed": 0, "total": 1}
        rows[3]["result"] = {"passed": 0, "failed": 0, "total": 0}
        rows.append(deepcopy(rows[0]))  # ambiguous pair (0,1), despite different candidate total
        rows.pop(4)  # missing baseline (2,1)
        self.run_files(rows)
        code, report = self.invoke(flag)
        self.assertEqual(code, 1)
        self.assertEqual(report["assertion_count_check"], {
            "all_planned_pairs_match": False, "planned_pairs": 4, "compared_pairs": 1,
            "unavailable_pairs": 3, "mismatched_pairs": 0, "mismatch_examples": []})
        self.run_files([])
        self.assertEqual(self.invoke(flag)[1]["assertion_count_check"]["unavailable_pairs"], 4)

    def test_count_gate_report_bounded_and_never_compares_unplanned_pairs(self):
        plan = {**self.plan, "eval_ids": list(range(10)), "run_numbers": [1]}
        rows = [row(i,c) for i in range(10) for c in ["without_skill", "with_skill"]]
        for r in rows[1::2]:
            r["result"] = {"passed": 1, "failed": 0, "total": 1, "note": "PRIVATE-CHECK"}
        rows += [row(99,"without_skill"), row(99,"with_skill")]
        rows.append(row(0,"PRIVATE-ROLE"))
        self.run_files(rows, plan)
        code, result = self.invoke("--require-matched-assertion-counts")
        self.assertEqual(code, 1)
        check = result["assertion_count_check"]
        self.assertEqual((check["planned_pairs"], check["compared_pairs"], check["mismatched_pairs"],
                          check["unavailable_pairs"], len(check["mismatch_examples"])), (10,10,10,0,8))
        self.assertEqual([x["eval_id"] for x in check["mismatch_examples"]], list(range(8)))
        self.assertEqual((result["unexpected_rows"], result["unknown_role_rows"]), (2,1))

    def test_optional_count_gate_malformed_input_still_exits_two_without_report(self):
        self.run_files([{**self.rows[0], "result": {"passed": 1, "failed": 0, "total": 2}}])
        self.assertEqual(self.invoke("--require-matched-assertion-counts"), (2, None))
