import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "src" / "skillscore" / "fixtures"


class TestPublicEntryPoint(unittest.TestCase):
    def run_cli(self, *arguments, cwd=None):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        # Exercise portable output under an intentionally restrictive locale.
        env["PYTHONIOENCODING"] = "ascii"
        return subprocess.run(
            [sys.executable, "-m", "skillscore", *map(str, arguments)],
            cwd=cwd or ROOT, env=env, encoding='utf-8', capture_output=True, timeout=10,
        )

    def test_help_exposes_both_actions(self):
        out = self.run_cli("--help")
        self.assertEqual(0, out.returncode)
        self.assertIn("compare", out.stdout)
        self.assertIn("demo", out.stdout)

    def test_each_subcommand_help(self):
        for action in ("compare", "demo", "audit"):
            with self.subTest(action=action):
                out = self.run_cli(action, "--help")
                self.assertEqual(0, out.returncode, out.stderr)
                self.assertIn(f"usage: skill-pair-ledger {action}", out.stdout)
                self.assertEqual("", out.stderr)
                if action in ("compare", "demo"):
                    self.assertIn("--min-coverage", out.stdout)

    def test_version_matches_release(self):
        out = self.run_cli("--version")
        self.assertEqual(0, out.returncode)
        self.assertEqual("skill-pair-ledger 0.3.0rc1\n", out.stdout)
        self.assertEqual("", out.stderr)

    def test_wrong_cli_flag_does_not_echo_position(self):
        out = self.run_cli("compare", "PRIVATE-base", "PRIVATE-candidate", "--unknown-private")
        self.assertEqual(2, out.returncode)
        self.assertEqual("", out.stdout)
        self.assertNotIn("PRIVATE", out.stderr)
        self.assertNotIn("unknown-private", out.stderr)

    def test_cli_valid_but_missing_file_does_not_echo_path(self):
        out = self.run_cli("compare", "private-missing-arg", "nobody-requested-this-file")
        self.assertEqual(2, out.returncode)
        self.assertNotIn("private-missing-arg", out.stderr)
        self.assertFalse(out.stdout)

    def test_nonexistent_demo_is_closed_selector(self):
        out = self.run_cli("demo", "--fixture", "../../../NO_READ_PAYLOAD")
        self.assertEqual(2, out.returncode)
        self.assertEqual("", out.stdout)
        self.assertNotIn("NO_READ_PAYLOAD", out.stderr)

    def test_demo_resources_from_unrelated_cwd(self):
        with tempfile.TemporaryDirectory() as directory:
            out = self.run_cli("demo", "--format", "json", cwd=directory)
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertEqual("synthetic", json.loads(out.stdout)["provenance"])

    def test_demo_and_explicit_comparison_have_same_reports(self):
        for scenario in ("improves", "mixed"):
            with self.subTest(scenario=scenario):
                explicit = self.run_cli("compare", FIXTURES/scenario/"baseline.json",
                                        FIXTURES/scenario/"candidate.json", "--format", "json")
                demo = self.run_cli("demo", "--fixture", scenario, "--format", "json")
                self.assertEqual((0, 0), (explicit.returncode, demo.returncode))
                self.assertEqual(json.loads(explicit.stdout), json.loads(demo.stdout))

    def test_incompatible_order_is_setup_not_a_loss(self):
        root = FIXTURES/"improves"
        out = self.run_cli("compare", root/"candidate.json", root/"baseline.json", "--format", "json")
        self.assertEqual(2, out.returncode)
        self.assertEqual("", out.stdout)
        self.assertIn("incompatible", out.stderr)

    def test_explicit_repeat_identity_gate(self):
        root = FIXTURES/"improves"
        baseline = json.loads((root/"baseline.json").read_text(encoding="utf-8"))
        candidate = json.loads((root/"candidate.json").read_text(encoding="utf-8"))
        legacy = self.run_cli("compare", root/"baseline.json", root/"candidate.json", "--format", "json")
        self.assertEqual(0, legacy.returncode)
        with tempfile.TemporaryDirectory() as directory:
            left, right = Path(directory)/"baseline.json", Path(directory)/"candidate.json"
            baseline.update(schema_version=2, trial_id="repeat-PRIVATE-1")
            candidate.update(schema_version=2, trial_id="repeat-PRIVATE-1")
            left.write_text(json.dumps(baseline), encoding="utf-8")
            right.write_text(json.dumps(candidate), encoding="utf-8")
            matched = self.run_cli("compare", left, right, "--format", "json")
            self.assertEqual((0, legacy.stdout), (matched.returncode, matched.stdout))
            for mode in ("text", "json", "html"):
                candidate["trial_id"] = "repeat-PRIVATE-2"
                right.write_text(json.dumps(candidate), encoding="utf-8")
                wrong = self.run_cli("compare", left, right, "--format", mode)
                self.assertEqual((2, ""), (wrong.returncode, wrong.stdout))
                self.assertIn("incompatible repeat identity", wrong.stderr)
                self.assertNotIn("PRIVATE", wrong.stderr)
            del candidate["trial_id"]
            right.write_text(json.dumps(candidate), encoding="utf-8")
            missing = self.run_cli("compare", left, right, "--format", "json")
            self.assertEqual((2, ""), (missing.returncode, missing.stdout))
            candidate["schema_version"] = 1
            right.write_text(json.dumps(candidate), encoding="utf-8")
            mixed = self.run_cli("compare", left, right, "--format", "json")
            self.assertEqual((2, ""), (mixed.returncode, mixed.stdout))

    def test_mixed_provenance_refused_in_cli(self):
        root = FIXTURES/"improves"
        candidate = json.loads((root/"candidate.json").read_text(encoding="utf-8"))
        candidate["provenance"] = "observed"
        with tempfile.TemporaryDirectory() as temp:
            other = Path(temp)/"candidate-private.json"
            other.write_text(json.dumps(candidate), encoding="utf-8")
            out = self.run_cli("compare", root/"baseline.json", other, "--format", "json")
        self.assertEqual(2, out.returncode)
        self.assertFalse(out.stdout)
        self.assertNotIn(other.name, out.stderr)

    def test_invalid_manifest_value_not_echoed(self):
        root = FIXTURES/"improves"
        candidate = json.loads((root/"candidate.json").read_text(encoding="utf-8"))
        candidate["cases"][0]["status"] = "PRIVATE-status-data"
        with tempfile.TemporaryDirectory() as temp:
            other = Path(temp)/"candidate.json"
            other.write_text(json.dumps(candidate), encoding="utf-8")
            out = self.run_cli("compare", root/"baseline.json", other, "--format", "json")
        self.assertEqual(2, out.returncode)
        self.assertNotIn("PRIVATE-status-data", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_valid_no_overlap_keeps_report_and_zero_exit(self):
        root = FIXTURES/"improves"
        baseline = json.loads((root/"baseline.json").read_text(encoding="utf-8"))
        candidate = json.loads((root/"candidate.json").read_text(encoding="utf-8"))
        baseline["cases"] = candidate["cases"] = []
        with tempfile.TemporaryDirectory() as temp:
            left, right = Path(temp)/"baseline.json", Path(temp)/"candidate.json"
            left.write_text(json.dumps(baseline), encoding="utf-8")
            right.write_text(json.dumps(candidate), encoding="utf-8")
            out = self.run_cli("compare", left, right, "--format", "json")
        self.assertEqual(0, out.returncode, out.stderr)
        summary = json.loads(out.stdout)
        self.assertEqual(0, summary["coverage"]["comparable"])
        self.assertEqual(0, summary["usage"]["paired_cases"])
        self.assertIsNone(summary["usage"]["delta_total_tokens"])

    def test_coverage_gate_exact_half_passes_and_keeps_json(self):
        default = self.run_cli("demo", "--fixture", "mixed", "--format", "json")
        gated = self.run_cli("demo", "--fixture", "mixed", "--format", "json",
                             "--min-coverage", "50")
        self.assertEqual((0, "", default.stdout), (gated.returncode, gated.stderr, gated.stdout))

    def test_coverage_gate_keeps_report_when_below_threshold(self):
        fail = self.run_cli("demo", "--fixture", "mixed", "--format", "json",
                            "--min-coverage", "51")
        self.assertEqual(1, fail.returncode)
        self.assertEqual(5, json.loads(fail.stdout)["coverage"]["comparable"])
        self.assertIn("5/10 observed", fail.stderr)

    def test_coverage_gate_does_not_reinterpret_existing_losses(self):
        strict = self.run_cli("demo", "--fixture", "improves", "--format", "json",
                              "--min-coverage", "100")
        self.assertEqual(0, strict.returncode)
        self.assertEqual(1, json.loads(strict.stdout)["results"]["baseline_wins"])

    def test_planned_count_detects_when_both_arms_miss_cases(self):
        strict = self.run_cli("demo", "--fixture", "improves", "--format", "json",
                              "--min-coverage", "100", "--expected-cases", "9")
        self.assertEqual(1, strict.returncode)
        self.assertEqual(8, json.loads(strict.stdout)["coverage"]["union"])
        self.assertIn("8/9 expected", strict.stderr)

    def test_gate_uses_exact_fraction_without_rounding(self):
        args = ("demo", "--fixture", "improves", "--min-coverage")
        passing = self.run_cli(*args, "88", "--expected-cases", "9")
        failing = self.run_cli(*args, "89", "--expected-cases", "9")
        self.assertEqual((0, 1), (passing.returncode, failing.returncode))
        self.assertEqual(passing.stdout, failing.stdout)

    def test_planned_count_smaller_than_observed_is_invalid(self):
        fail = self.run_cli("demo", "--fixture", "mixed", "--min-coverage", "50",
                            "--expected-cases", "9")
        self.assertEqual(2, fail.returncode)
        self.assertEqual("", fail.stdout)
        self.assertIn("smaller than the observed union", fail.stderr)

    def test_planned_count_without_gate_is_invalid(self):
        fail = self.run_cli("demo", "--expected-cases", "10")
        self.assertEqual((2, ""), (fail.returncode, fail.stdout))

    def test_gate_rejects_malformed_threshold_without_echoing_it(self):
        for value in ("0", "101", "3.5", "-1", "٣", "ARG-PRIVATE-CANARY"):
            with self.subTest(value=value):
                bad = self.run_cli("demo", "--min-coverage", value)
                self.assertEqual((2, ""), (bad.returncode, bad.stdout))
                self.assertNotIn("ARG-PRIVATE-CANARY", bad.stderr)

    def test_empty_valid_comparison_is_not_a_passing_coverage_gate(self):
        root = FIXTURES/"improves"
        with tempfile.TemporaryDirectory() as tmp:
            sides = []
            for side in ("baseline", "candidate"):
                payload = json.loads((root/f"{side}.json").read_text(encoding="utf-8"))
                payload["cases"] = []
                path = Path(tmp)/f"{side}.json"
                path.write_text(json.dumps(payload), encoding="utf-8")
                sides.append(path)
            fail = self.run_cli("compare", *sides, "--format", "json", "--min-coverage", "1")
        self.assertEqual(1, fail.returncode)
        self.assertEqual(0, json.loads(fail.stdout)["coverage"]["union"])
        self.assertIn("0/0 observed", fail.stderr)

    def test_closed_report_pipe_is_output_error_not_gate_verdict(self):
        audit = ROOT / "docs" / "benchmark-audit"
        cases = [
            ("demo", "--format", "json"),
            ("demo", "--fixture", "mixed", "--format", "json", "--min-coverage", "95"),
            ("demo", "--format", "html"),
            ("compare", FIXTURES / "improves" / "baseline.json",
             FIXTURES / "improves" / "candidate.json", "--format", "text"),
            ("audit", audit / "complete.json", "--plan", audit / "plan.json"),
            ("audit", audit / "incomplete.json", "--plan", audit / "plan.json"),
        ]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        env["PYTHONIOENCODING"] = "ascii"
        for arguments in cases:
            with self.subTest(arguments=arguments):
                read_fd, write_fd = os.pipe()
                os.close(read_fd)
                try:
                    result = subprocess.run(
                        [sys.executable, "-m", "skillscore", *map(str, arguments)],
                        cwd=ROOT, env=env, stdout=write_fd, stderr=subprocess.PIPE,
                        encoding="utf-8", timeout=10,
                    )
                finally:
                    os.close(write_fd)
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertEqual("skill-pair-ledger: could not write the complete report.\n",
                                 result.stderr)

    def test_failed_gate_still_writes_complete_html(self):
        normal = self.run_cli("demo", "--fixture", "mixed", "--format", "html")
        fail = self.run_cli("demo", "--fixture", "mixed", "--format", "html", "--min-coverage", "51")
        self.assertEqual(1, fail.returncode)
        self.assertEqual(normal.stdout, fail.stdout)
        self.assertIn("</html>", fail.stdout)
