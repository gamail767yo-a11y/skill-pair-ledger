"""Calibration of the public CLI on wholly synthetic benchmark pairs."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src"
FIXTURES = SOURCE / "skillscore" / "fixtures"

IMPROVES = {
    "schema_version": 1,
    "provenance": "synthetic",
    "coverage": {
        "union": 8, "matched": 8, "comparable": 8, "unavailable": 0,
        "criteria_mismatch": 0, "test_total_mismatch": 0,
        "baseline_only": 0, "candidate_only": 0,
    },
    "results": {"candidate_wins": 3, "ties": 4, "baseline_wins": 1},
    "evidence": {
        "goal": {"observed_pairs": 8, "comparable_pairs": 8},
        "tests": {"observed_pairs": 8, "comparable_pairs": 8},
    },
    "usage": {
        "paired_cases": 8, "baseline_input_tokens": 5600,
        "baseline_output_tokens": 800, "candidate_input_tokens": 6800,
        "candidate_output_tokens": 1200, "delta_total_tokens": 1600,
    },
}
MIXED = {
    "schema_version": 1,
    "provenance": "synthetic",
    "coverage": {
        "union": 10, "matched": 8, "comparable": 5, "unavailable": 1,
        "criteria_mismatch": 1, "test_total_mismatch": 1,
        "baseline_only": 1, "candidate_only": 1,
    },
    "results": {"candidate_wins": 2, "ties": 2, "baseline_wins": 1},
    "evidence": {
        "goal": {"observed_pairs": 4, "comparable_pairs": 5},
        "tests": {"observed_pairs": 3, "comparable_pairs": 5},
    },
    "usage": {
        "paired_cases": 4, "baseline_input_tokens": 310,
        "baseline_output_tokens": 75, "candidate_input_tokens": 250,
        "candidate_output_tokens": 75, "delta_total_tokens": -60,
    },
}


class PairedFixtureCLI(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="skillscore-calibration-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)

    def cli(self, *args: str | Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-B", "-m", "skillscore", *(str(item) for item in args)],
            cwd=self.work,
            env={"PYTHONPATH": str(SOURCE), "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1", "PATH": os.defpath},
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )

    @staticmethod
    def read_pair(fixture: str) -> tuple[dict, dict]:
        return tuple(json.loads((FIXTURES / fixture / f"{side}.json").read_text(encoding="utf-8"))
                     for side in ("baseline", "candidate"))

    def write_pair(self, baseline: dict, candidate: dict) -> tuple[Path, Path]:
        paths = self.work / "private synthetic baseline.json", self.work / "private synthetic candidate.json"
        for path, manifest in zip(paths, (baseline, candidate)):
            path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return paths

    def compare(self, baseline: dict, candidate: dict) -> dict:
        response = self.cli("compare", *self.write_pair(baseline, candidate), "--format", "json")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(response.stderr, "")
        return json.loads(response.stdout)

    def assert_refused(self, baseline: dict, candidate: dict) -> str:
        result = self.cli("compare", *self.write_pair(baseline, candidate), "--format", "json")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr)
        self.assertNotIn(str(self.work), result.stderr)
        return result.stderr

    def selected(self, fixture: str, case_ids: set[str]) -> tuple[dict, dict]:
        left, right = self.read_pair(fixture)
        for side in (left, right):
            side["cases"] = [case for case in side["cases"] if case["id"] in case_ids]
        return left, right

    def test_tradeoff_demo_matches_manual_win_and_higher_usage_goldens(self) -> None:
        response = self.cli("demo", "--fixture", "improves", "--format", "json")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(json.loads(response.stdout), IMPROVES)

    def test_mixed_demo_reconciles_partial_coverage_and_lower_token_use(self) -> None:
        response = self.cli("demo", "--fixture", "mixed", "--format", "json")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(json.loads(response.stdout), MIXED)

    def test_reordering_cases_does_not_change_any_paired_metrics(self) -> None:
        baseline, candidate = self.read_pair("mixed")
        baseline["cases"].reverse()
        candidate["cases"] = candidate["cases"][2:] + candidate["cases"][:2]
        self.assertEqual(self.compare(baseline, candidate), MIXED)

    def test_removing_high_usage_unpaired_outliers_changes_coverage_not_metrics(self) -> None:
        baseline, candidate = self.read_pair("mixed")
        baseline["cases"] = [row for row in baseline["cases"] if row["id"] != "baseline-only"]
        candidate["cases"] = [row for row in candidate["cases"] if row["id"] != "candidate-only"]
        report = self.compare(baseline, candidate)
        self.assertEqual(report["coverage"]["union"], 8)
        self.assertEqual(report["coverage"]["matched"], 8)
        self.assertEqual(report["coverage"]["baseline_only"], 0)
        self.assertEqual(report["coverage"]["candidate_only"], 0)
        self.assertEqual(report["results"], MIXED["results"])
        self.assertEqual(report["evidence"], MIXED["evidence"])
        self.assertEqual(report["usage"], MIXED["usage"])

    def test_tokens_from_failed_arm_are_real_observations_when_recorded(self) -> None:
        report = self.compare(*self.selected("mixed", {"completion-win"}))
        self.assertEqual(report["results"], {"candidate_wins": 1, "ties": 0, "baseline_wins": 0})
        self.assertEqual(report["usage"], {
            "paired_cases": 1, "baseline_input_tokens": 20, "baseline_output_tokens": 5,
            "candidate_input_tokens": 70, "candidate_output_tokens": 30, "delta_total_tokens": 75,
        })

    def test_missing_usage_from_one_arm_is_not_zero(self) -> None:
        report = self.compare(*self.selected("mixed", {"stable-failure"}))
        self.assertEqual(report["coverage"]["comparable"], 1)
        self.assertEqual(report["usage"]["paired_cases"], 0)
        self.assertTrue(all(value is None for key, value in report["usage"].items() if key != "paired_cases"))

    def test_missing_tests_on_only_one_side_does_not_turn_into_a_loss(self) -> None:
        report = self.compare(*self.selected("mixed", {"missing-test-count"}))
        self.assertEqual(report["results"], {"candidate_wins": 0, "ties": 1, "baseline_wins": 0})
        self.assertEqual(report["evidence"], {
            "goal": {"observed_pairs": 1, "comparable_pairs": 1},
            "tests": {"observed_pairs": 0, "comparable_pairs": 1},
        })
        self.assertEqual(report["usage"]["delta_total_tokens"], -15)

    def test_explicit_false_goals_and_zero_test_totals_are_observed(self) -> None:
        baseline, candidate = self.selected("mixed", {"stable-failure"})
        for arm in (baseline, candidate):
            arm["cases"][0]["tests"] = {"passed": 0, "total": 0}
        report = self.compare(baseline, candidate)
        self.assertEqual(report["evidence"], {
            "goal": {"observed_pairs": 1, "comparable_pairs": 1},
            "tests": {"observed_pairs": 1, "comparable_pairs": 1},
        })

    def test_true_zero_usage_on_both_arms_is_observed_zero(self) -> None:
        baseline, candidate = self.selected("mixed", {"stable-failure"})
        for arm in (baseline, candidate):
            arm["cases"][0]["usage"] = {"input_tokens": 0, "output_tokens": 0}
        usage = self.compare(baseline, candidate)["usage"]
        self.assertEqual(usage["paired_cases"], 1)
        self.assertTrue(all(value == 0 for key, value in usage.items() if key != "paired_cases"))

    def test_criteria_drift_has_one_reason_even_if_candidate_also_unavailable(self) -> None:
        baseline, candidate = self.selected("mixed", {"criteria-changed"})
        candidate["cases"][0].update(status="unavailable", goal=None)
        report = self.compare(baseline, candidate)
        self.assertEqual(report["coverage"]["criteria_mismatch"], 1)
        self.assertEqual(report["coverage"]["unavailable"], 0)
        self.assertEqual(report["coverage"]["comparable"], 0)
        self.assertEqual(report["evidence"], {
            "goal": {"observed_pairs": 0, "comparable_pairs": 0},
            "tests": {"observed_pairs": 0, "comparable_pairs": 0},
        })

    def test_unavailable_precedes_unequal_test_total_without_double_counting(self) -> None:
        baseline, candidate = self.selected("mixed", {"test-count-changed"})
        candidate["cases"][0].update(status="unavailable", goal=None)
        report = self.compare(baseline, candidate)
        self.assertEqual(report["coverage"]["unavailable"], 1)
        self.assertEqual(report["coverage"]["test_total_mismatch"], 0)
        self.assertEqual(report["coverage"]["comparable"], 0)

    def test_aligning_criterion_recaptures_outcome_and_observed_tokens(self) -> None:
        baseline, candidate = self.selected("mixed", {"criteria-changed"})
        candidate["cases"][0]["criteria_id"] = baseline["cases"][0]["criteria_id"]
        report = self.compare(baseline, candidate)
        self.assertEqual(report["coverage"]["criteria_mismatch"], 0)
        self.assertEqual(report["coverage"]["comparable"], 1)
        self.assertEqual(report["results"]["candidate_wins"], 1)
        self.assertEqual(report["usage"]["baseline_input_tokens"], 3000)

    def test_aligning_test_totals_recaptures_the_baseline_win(self) -> None:
        baseline, candidate = self.selected("mixed", {"test-count-changed"})
        candidate["cases"][0]["tests"]["total"] = baseline["cases"][0]["tests"]["total"]
        report = self.compare(baseline, candidate)
        self.assertEqual(report["coverage"]["test_total_mismatch"], 0)
        self.assertEqual(report["results"]["baseline_wins"], 1)

    def test_recording_a_failure_is_distinct_from_missing_candidate_outcome(self) -> None:
        baseline, candidate = self.selected("mixed", {"temporarily-unavailable"})
        candidate["cases"][0]["status"] = "failed"
        report = self.compare(baseline, candidate)
        self.assertEqual(report["coverage"]["unavailable"], 0)
        self.assertEqual(report["coverage"]["comparable"], 1)
        self.assertEqual(report["results"]["baseline_wins"], 1)
        self.assertIsNone(report["usage"]["delta_total_tokens"])

    def test_changed_runner_settings_label_refuses_comparison_even_with_same_cases(self) -> None:
        baseline, candidate = self.read_pair("improves")
        candidate["environment"]["settings_id"] = "synthetic-seed-9999"
        stderr = self.assert_refused(baseline, candidate)
        self.assertNotIn("synthetic-seed-9999", stderr)
        self.assertIn("incompatible pairing metadata", stderr.lower())

    def test_changed_runner_revision_refuses_comparison(self) -> None:
        baseline, candidate = self.read_pair("improves")
        candidate["environment"]["runtime"] = "incompatible-synthetic-runner-v2"
        stderr = self.assert_refused(baseline, candidate)
        self.assertNotIn("incompatible-synthetic-runner-v2", stderr)
        self.assertIn("incompatible pairing metadata", stderr.lower())

    def test_changed_suite_revision_is_not_treated_as_ordinary_unpaired_cases(self) -> None:
        baseline, candidate = self.read_pair("mixed")
        candidate["environment"]["suite_revision"] = "a-new-private-synthetic-revision"
        stderr = self.assert_refused(baseline, candidate)
        self.assertNotIn("a-new-private-synthetic-revision", stderr)

    def test_environment_object_serialization_order_is_not_a_semantic_change(self) -> None:
        baseline, candidate = self.read_pair("improves")
        candidate["environment"] = dict(reversed(list(candidate["environment"].items())))
        self.assertEqual(self.compare(baseline, candidate), IMPROVES)

    def test_scope_mismatch_is_refused_even_when_no_case_rows_are_present(self) -> None:
        baseline, candidate = self.selected("improves", set())
        candidate["environment"]["settings_id"] = "settings-default-instead-of-fixed"
        stderr = self.assert_refused(baseline, candidate)
        self.assertNotIn("settings-default-instead-of-fixed", stderr)

    def test_fixture_inputs_are_byte_and_mtime_identical_after_each_report_mode(self) -> None:
        paths = self.write_pair(*self.read_pair("mixed"))
        snapshot = [(path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_mode) for path in paths]
        for mode in ("text", "json", "html"):
            result = self.cli("compare", *paths, "--format", mode)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout)
        self.assertEqual([(path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_mode)
                          for path in paths], snapshot)

    def test_fixture_case_aliases_are_redacted_in_every_report_mode(self) -> None:
        baseline, candidate = self.selected("mixed", {"grade-win"})
        canary = "SECRET_SHAPED_BUT_FAKE_CASE_CANARY"
        baseline["cases"][0]["id"] = candidate["cases"][0]["id"] = canary
        paths = self.write_pair(baseline, candidate)
        for mode in ("text", "json", "html"):
            result = self.cli("compare", *paths, "--format", mode)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(canary, result.stdout)
            self.assertNotIn(str(self.work), result.stdout)
            self.assertIn("synthetic", result.stdout.lower())

    def test_same_recorded_goal_different_tests_and_token_delta_remain_separate(self) -> None:
        baseline, candidate = self.selected("mixed", {"grade-win"})
        report = self.compare(baseline, candidate)
        self.assertEqual(report["results"]["candidate_wins"], 1)
        self.assertEqual(report["usage"]["delta_total_tokens"], -20)
        candidate["cases"][0]["usage"]["input_tokens"] += 200
        changed = self.compare(baseline, candidate)
        self.assertEqual(changed["results"], report["results"])
        self.assertEqual(changed["evidence"], report["evidence"])
        self.assertEqual(changed["usage"]["delta_total_tokens"], 180)

    def test_data_not_rooted_in_a_git_checkout_is_comparable(self) -> None:
        baseline, candidate = self.read_pair("improves")
        paths = self.write_pair(baseline, candidate)
        self.assertFalse((self.work / ".git").exists())
        result = self.cli("compare", paths[0].name, paths[1].name, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), IMPROVES)


if __name__ == "__main__":
    unittest.main()
