"""Exercise the source-checkout repeat-plan example through its real CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "docs" / "repeat-plan"
PLAN = FIX / "plan.json"
ARMS = [
    FIX / "repeat-01-baseline.json",
    FIX / "repeat-01-candidate.json",
    FIX / "repeat-02-baseline.json",
    FIX / "repeat-02-candidate.json",
]
EXAMPLE = ROOT / "examples" / "check_repeat_plan.py"
PRIVATE = "synthetic-private-path-or-label"


def invoke(args):
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
    env.update(PYTHONPATH=str(ROOT / "src"), PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, *map(str, args)], cwd=ROOT, env=env,
        capture_output=True, text=True, encoding="utf-8", timeout=15,
    )


class RepeatPlanExampleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.scratch = Path(self.temporary.name)

    def modified(self, path, edit):
        value = json.loads(path.read_text(encoding="utf-8"))
        edit(value)
        dest = self.scratch / (PRIVATE + str(len(list(self.scratch.iterdir()))) + ".json")
        dest.write_text(json.dumps(value), encoding="utf-8")
        return dest

    def gate(self, arms, plan=PLAN, code=0):
        result = invoke([EXAMPLE, "--plan", plan, *arms])
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn(PRIVATE, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if code == 2:
            self.assertEqual(result.stdout, "")
            return None
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertNotIn("repeat-01", result.stdout)
        self.assertNotIn("demo-case", result.stdout)
        self.assertNotIn("candidate_wins", result.stdout)
        self.assertNotIn("delta_total_tokens", result.stdout)
        self.assertEqual(report["coverage_complete"], code == 0)
        return report

    def test_complete_plan_is_order_independent_without_pooling(self):
        a = self.gate(ARMS)
        self.assertEqual(a, self.gate(list(reversed(ARMS))))
        self.assertEqual(a, {
            "schema_version": 1, "coverage_complete": True, "planned_trials": 2,
            "supplied_manifests": 4, "paired_trials": 2, "complete_trials": 2,
            "incomparable_trials": 0, "missing_arms": 0, "missing_trials": 0,
            "duplicate_arms": 0, "unexpected_manifests": 0,
        })

    def test_individual_compare_cannot_see_entire_missing_repeat(self):
        plain = invoke(["-m", "skillscore", "compare", ARMS[0], ARMS[1], "--format", "json"])
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertEqual(json.loads(plain.stdout)["coverage"]["comparable"], 1)
        a = self.gate(ARMS[:2], code=1)
        self.assertEqual((a["complete_trials"], a["missing_trials"], a["missing_arms"]),
                         (1, 1, 2))
        absent = self.gate([], code=1)
        self.assertEqual((absent["missing_trials"], absent["missing_arms"]), (2, 4))

    def test_large_unicode_roster_remains_within_byte_cap(self):
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        plan["case_ids"] = ["界" * 122 + f"{i:06d}" for i in range(4096)]
        encoded = json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertLessEqual(len(encoded), 2 * 1024 * 1024)
        self.assertGreater(len(json.dumps(plan).encode("utf-8")), 2 * 1024 * 1024)
        path = self.scratch / (PRIVATE + "-unicode.json")
        path.write_bytes(encoded)
        report = self.gate([], plan=path, code=1)
        self.assertEqual((report["planned_trials"], report["missing_trials"], report["missing_arms"]),
                         (2, 2, 4))

    def test_missing_arm_and_mismatched_trial_are_not_paired(self):
        a = self.gate(ARMS[:3], code=1)
        self.assertEqual((a["paired_trials"], a["missing_arms"], a["missing_trials"]), (1, 1, 0))
        a = self.gate([ARMS[0], ARMS[3]], code=1)
        self.assertEqual((a["paired_trials"], a["missing_arms"], a["missing_trials"]), (0, 2, 0))

    def test_duplicate_arm_not_selected_or_pooled(self):
        a = self.gate([*ARMS, ARMS[0]], code=1)
        self.assertEqual((a["duplicate_arms"], a["paired_trials"], a["complete_trials"]), (1, 1, 1))

    def test_unplanned_trial_is_reported_without_its_label(self):
        extra = self.modified(ARMS[0], lambda x: x.update(trial_id=PRIVATE))
        a = self.gate([*ARMS, extra], code=1)
        self.assertEqual((a["complete_trials"], a["unexpected_manifests"]), (2, 1))

    def test_mismatched_criteria_or_roster_do_not_pass(self):
        changed = self.modified(ARMS[1], lambda x: x["cases"][0].update(criteria_id=PRIVATE))
        a = self.gate([ARMS[0], changed, *ARMS[2:]], code=1)
        self.assertEqual((a["paired_trials"], a["incomparable_trials"]), (2, 1))
        missing = self.modified(ARMS[1], lambda x: x.update(cases=[]))
        self.assertEqual(self.gate([ARMS[0], missing, *ARMS[2:]], code=1)["complete_trials"], 1)
        substituted = self.modified(ARMS[1], lambda x: x["cases"][0].update(id=PRIVATE))
        self.assertEqual(self.gate([ARMS[0], substituted, *ARMS[2:]], code=1)["complete_trials"], 1)

    def test_invalid_legacy_and_conflicting_experiment_are_setup_errors(self):
        def legacy(x):
            x.pop("trial_id")
            x["schema_version"] = 1
        self.gate([self.modified(ARMS[0], legacy), *ARMS[1:]], code=2)
        conflict = self.modified(ARMS[0], lambda x: x.update(experiment_id=PRIVATE))
        self.gate([conflict, *ARMS[1:]], code=2)

    def test_bad_plan_and_private_path_errors_do_not_echo(self):
        invalid = self.modified(PLAN, lambda x: x.update(trial_ids=[PRIVATE, PRIVATE]))
        self.gate(ARMS, plan=invalid, code=2)
        invalid = self.modified(PLAN, lambda x: x.update(trial_ids=[]))
        self.gate(ARMS, plan=invalid, code=2)
        missing = self.scratch / PRIVATE
        self.gate([missing], code=2)
        missing.mkdir()
        self.gate([missing], code=2)
        malformed = self.scratch / (PRIVATE + ".bad")
        malformed.write_text(PRIVATE, encoding="utf-8")
        self.gate([malformed], code=2)
        unexpected_arg = invoke([EXAMPLE, "--plan", PLAN, "--" + PRIVATE])
        self.assertEqual(unexpected_arg.returncode, 2)
        self.assertNotIn(PRIVATE, unexpected_arg.stdout + unexpected_arg.stderr)
        self.assertEqual(unexpected_arg.stdout, "")


if __name__ == "__main__":
    unittest.main()
