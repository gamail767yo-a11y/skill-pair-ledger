"""Run the pre-run plan reference and stable-shaped audit through their CLIs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "freeze_skill_creator_plan.py"
FIXTURE = ROOT / "docs" / "benchmark-audit" / "planned-evals.json"
BENCHMARK = ROOT / "docs" / "benchmark-audit" / "complete.json"
PRIVATE = "synthetic-private-text"


def invoke(args):
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
    env.update(PYTHONPATH=str(ROOT / "src"), PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, *map(str, args)], cwd=ROOT, env=env,
        capture_output=True, text=True, encoding="utf-8", timeout=15,
    )


class FreezePlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.output = self.path / (PRIVATE + "-plan.json")

    def freeze(self, source=FIXTURE, *, baseline="without_skill", candidate="with_skill",
               repeats=("1",), output=None, code=0):
        args = [EXAMPLE, source, "--baseline", baseline, "--candidate", candidate]
        for repeat in repeats:
            args.extend(["--run-number", repeat])
        result = invoke([*args, "--output", output or self.output])
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn(PRIVATE, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if code == 0:
            self.assertEqual(result.stderr, "")
        return result

    def test_stable_audit_detects_whole_case_missing_from_both_arms(self):
        self.freeze()
        plan = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(plan, {
            "schema_version": 1, "baseline": "without_skill", "candidate": "with_skill",
            "eval_ids": [0, 2], "run_numbers": [1],
        })
        self.assertNotIn("dummy", self.output.read_text(encoding="utf-8"))
        result = invoke(["-m", "skillscore", "audit", BENCHMARK, "--plan", self.output])
        self.assertEqual((result.returncode, result.stderr), (1, ""))
        report = json.loads(result.stdout)
        self.assertEqual((report["planned_slots"], report["recorded_rows"],
                          report["missing_slots"]), (4, 2, 2))
        self.assertEqual(report["missing_examples"], [
            {"eval_id": 2, "role": "baseline", "run_number": 1},
            {"eval_id": 2, "role": "candidate", "run_number": 1},
        ])
        # An observed-only plan would incorrectly appear complete for the same record.
        observed = invoke(["-m", "skillscore", "audit", BENCHMARK,
                           "--plan", BENCHMARK.parent / "plan.json"])
        self.assertEqual((observed.returncode, observed.stderr), (0, ""))
        self.assertTrue(json.loads(observed.stdout)["coverage_complete"])

    def test_explicit_repeat_numbers_and_roles_are_sorted_not_inferred(self):
        self.freeze(baseline="old_skill", candidate="new_skill", repeats=("3", "1"))
        data = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual((data["baseline"], data["candidate"], data["run_numbers"]),
                         ("old_skill", "new_skill", [1, 3]))

    def test_refuses_to_replace_existing_plan_even_if_input_changes(self):
        self.output.write_bytes(b"untouched")
        self.freeze(code=2)
        self.assertEqual(self.output.read_bytes(), b"untouched")

    def test_invalid_inputs_fail_without_creating_plan(self):
        source = self.path / (PRIVATE + "-evals.json")
        for raw in ({"runs": []}, {"evals": []}, {"evals": [{}]},
                    {"evals": [{"id": True}]}, {"evals": [{"id": -1}]},
                    {"evals": [{"id": 1}, {"id": 1}]}, {"evals": [{"id": PRIVATE}]}):
            source.write_text(json.dumps(raw), encoding="utf-8")
            self.freeze(source, code=2)
            self.assertFalse(self.output.exists())
        source.write_text('{"evals":[],"evals":[]}', encoding="utf-8")
        self.freeze(source, code=2)
        self.freeze(self.path / (PRIVATE + "-missing.json"), code=2)
        self.freeze(self.path, code=2)
        for repeats in (("1", "1"), ("0",), ("12345678901",), (PRIVATE,)):
            self.freeze(repeats=repeats, code=2)
        self.freeze(baseline=PRIVATE, code=2)
        self.assertFalse(self.output.exists())

    def test_cartesian_slot_limit_is_checked_before_writing(self):
        source = self.path / (PRIVATE + "-large.json")
        source.write_text(json.dumps({"evals": [{"id": i} for i in range(4096)]}),
                          encoding="utf-8")
        self.freeze(source, repeats=("1", "2"), code=2)
        self.assertFalse(self.output.exists())
        self.freeze(source)
        self.assertEqual(len(json.loads(self.output.read_text(encoding="utf-8"))["eval_ids"]),
                         4096)
