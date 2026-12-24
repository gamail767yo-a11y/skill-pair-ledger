"""The optional roster checks exact membership without reflecting identifiers."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from skillscore.model import MAX_BYTES, MAX_CASES, ManifestError, load_roster, parse_roster
from skillscore.report import render
import test_cli
from test_cli import FIXTURES
from test_report import make_report


class RosterTests(unittest.TestCase):
    run_cli = test_cli.TestPublicEntryPoint.run_cli

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.baseline = json.loads((FIXTURES / "improves" / "baseline.json").read_text())
        self.candidate = json.loads((FIXTURES / "improves" / "candidate.json").read_text())
        self.roster = {key: self.baseline[key] for key in
                       ("schema_version", "experiment_id", "provenance", "environment")}
        self.roster["case_ids"] = [case["id"] for case in self.baseline["cases"]]
        self.paths = [self.root / f"PRIVATE-{name}.json"
                      for name in ("baseline", "candidate", "roster")]

    def write_inputs(self):
        for path, value in zip(self.paths, (self.baseline, self.candidate, self.roster)):
            path.write_text(json.dumps(value), encoding="utf-8")

    def compare(self, *args, form="json", write=True):
        if write:
            self.write_inputs()
        return self.run_cli("compare", *self.paths[:2], "--roster", self.paths[2],
                            "--format", form, *args)

    def assert_counts(self, output, expected, status=1):
        self.assertEqual(status, output.returncode, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual(expected, report["roster"])
        self.assertNotIn("PRIVATE", output.stdout + output.stderr)
        return report

    def test_full_match_and_original_report_preserved(self):
        out = self.compare()
        report = self.assert_counts(out, {"planned": 8, "missing": 0, "unexpected": 0}, 0)
        self.assertFalse(out.stderr)
        del report["roster"]
        original = self.run_cli("compare", *self.paths[:2], "--format", "json")
        self.assertEqual(json.loads(original.stdout), report)

    def test_missing_in_both_arms(self):
        self.baseline["cases"].pop()
        self.candidate["cases"].pop()
        out = self.compare("--min-coverage", "1")
        self.assert_counts(out, {"planned": 8, "missing": 1, "unexpected": 0})

    def test_missing_in_only_one_arm(self):
        self.candidate["cases"].pop()
        self.assert_counts(self.compare(), {"planned": 8, "missing": 1, "unexpected": 0})

    def test_same_size_substitutions_never_pass(self):
        for arm in (self.baseline, self.candidate):
            arm["cases"][0]["id"] = "PRIVATE-substitute"
        out = self.compare("--min-coverage", "1")
        report = self.assert_counts(out, {"planned": 8, "missing": 1, "unexpected": 1})
        self.assertEqual(8, report["coverage"]["comparable"])

    def test_unexpected_case_alone_is_a_policy_failure(self):
        self.baseline["cases"].append(dict(self.baseline["cases"][0], id="PRIVATE-extra"))
        self.assert_counts(self.compare(), {"planned": 8, "missing": 0, "unexpected": 1})

    def test_no_comparable_pairs_is_a_policy_failure_even_with_matching_ids(self):
        for arm in (self.baseline, self.candidate):
            for case in arm["cases"]:
                case.update(status="unavailable", goal=None, tests=None, usage=None)
        report = self.assert_counts(self.compare(), {"planned": 8, "missing": 0, "unexpected": 0})
        self.assertEqual(0, report["coverage"]["comparable"])

    def test_explicit_coverage_relaxation_only_relaxes_comparability(self):
        self.candidate["cases"][0].update(status="unavailable", goal=None)
        counts = {"planned": 8, "missing": 0, "unexpected": 0}
        self.assert_counts(self.compare(), counts)
        self.assert_counts(self.compare("--min-coverage", "87"), counts, 0)
        self.assert_counts(self.compare("--min-coverage", "88"), counts)

    def test_expected_cases_and_roster_conflict(self):
        out = self.compare("--expected-cases", "8", "--min-coverage", "100")
        self.assertEqual((2, ""), (out.returncode, out.stdout))
        self.assertNotIn("PRIVATE", out.stderr)

    def test_metadata_mismatch_is_invalid_setup(self):
        for key, value in (("experiment_id", "PRIVATE-id"), ("provenance", "observed"),
                           ("environment", dict(self.roster["environment"], model="PRIVATE-model"))):
            with self.subTest(key=key):
                original = self.roster[key]
                self.roster[key] = value
                out = self.compare()
                self.assertEqual((2, ""), (out.returncode, out.stdout))
                self.assertNotIn("PRIVATE", out.stderr)
                self.roster[key] = original

    def test_duplicate_id_invalid_setup(self):
        self.roster["case_ids"].append(self.roster["case_ids"][0])
        out = self.compare()
        self.assertEqual((2, ""), (out.returncode, out.stdout))
        self.assertNotIn("PRIVATE", out.stderr)

    def test_invalid_or_unreadable_roster(self):
        self.write_inputs()
        self.paths[2].unlink()
        for blob in (None, b"PRIVATE-not-json", b"\xff", b'{"case_ids":[],"case_ids":[]}'):
            with self.subTest(blob=blob):
                if blob is not None:
                    self.paths[2].write_bytes(blob)
                out = self.compare(write=False)
                self.assertEqual((2, ""), (out.returncode, out.stdout))
                self.assertNotIn("PRIVATE", out.stderr)

    def test_roster_is_not_discovered_implicitly(self):
        self.write_inputs()
        self.paths[2].write_bytes(b"invalid")
        out = self.run_cli("compare", *self.paths[:2], "--format", "json")
        self.assertEqual(0, out.returncode)
        self.assertNotIn("roster", json.loads(out.stdout))

    def test_policy_failure_full_reports_in_all_formats(self):
        self.roster["case_ids"].append("PRIVATE-missing")
        out = self.compare(form="text")
        self.assertEqual(1, out.returncode)
        self.assertIn("Planned cases missing from either condition: 1", out.stdout)
        self.assertIn("Recorded token usage", out.stdout)
        self.assertNotIn("PRIVATE", out.stdout + out.stderr)
        out = self.compare(form="html")
        self.assertEqual(1, out.returncode)
        self.assertIn("<dt>Planned cases missing from either condition</dt><dd>1</dd>", out.stdout)
        self.assertIn("</html>", out.stdout)
        self.assertNotIn("PRIVATE", out.stdout + out.stderr)

    def test_parse_roster_rejects_invalid_shapes_and_bounds(self):
        for changes, code in (
            ({"case_ids": []}, "schema"),
            ({"case_ids": "case"}, "schema"),
            ({"case_ids": [" PRIVATE"]}, "identifier"),
            ({"case_ids": ["x" * 129]}, "identifier"),
            ({"case_ids": ["x"] * (MAX_CASES + 1)}, "limit"),
            ({"schema_version": True}, "version"),
            ({"schema_version": 2}, "version"),
            ({"extra": "PRIVATE-extra"}, "schema"),
        ):
            with self.subTest(code=code), self.assertRaises(ManifestError) as error:
                parse_roster(json.dumps(dict(self.roster, **changes)).encode())
            self.assertEqual(code, error.exception.code)
        with self.assertRaises(ManifestError) as error:
            parse_roster(b" " * (MAX_BYTES + 1))
        self.assertEqual("limit", error.exception.code)

    @unittest.skipUnless(os.name in ("posix", "nt"), "platform has no supported symlink creation")
    def test_roster_file_rejects_symlink(self):
        self.write_inputs()
        alias = self.root / "PRIVATE-link.json"
        alias.symlink_to(self.paths[2])
        with self.assertRaises(ManifestError) as error:
            load_roster(alias)
        self.assertEqual("source", error.exception.code)

    def test_roster_report_projects_only_valid_numeric_fields(self):
        source = make_report()
        source["roster"] = {"planned": 7, "missing": 2, "unexpected": 0, "id": "PRIVATE-id"}
        for form in ("text", "html", "json"):
            self.assertNotIn("PRIVATE", render(source, form))
        for invalid in (True, -1, 8, "PRIVATE-counter"):
            with self.subTest(invalid=invalid):
                source["roster"]["missing"] = invalid
                with self.assertRaises(ValueError):
                    render(source, "json")
