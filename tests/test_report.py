import copy
import json
import unittest

from skillscore.report import render, sanitize


def make_report():
    return {
        "schema_version": 1, "provenance": "synthetic",
        "coverage": {
            "union": 7, "matched": 5, "comparable": 2, "unavailable": 1,
            "criteria_mismatch": 1, "test_total_mismatch": 1,
            "baseline_only": 1, "candidate_only": 1,
        },
        "results": {"candidate_wins": 1, "ties": 1, "baseline_wins": 0},
        "usage": {
            "paired_cases": 1,
            "baseline_input_tokens": 100, "baseline_output_tokens": 35,
            "candidate_input_tokens": 72, "candidate_output_tokens": 29,
            "delta_total_tokens": -34,
        },
    }


def clear_usage(report):
    report["usage"] = {key: (0 if key == "paired_cases" else None) for key in report["usage"]}


def make_evidence(goal=1, tests=0, comparable=2):
    return {
        "goal": {"observed_pairs": goal, "comparable_pairs": comparable},
        "tests": {"observed_pairs": tests, "comparable_pairs": comparable},
    }


class ReportTests(unittest.TestCase):
    def test_json_preserves_exact_counter_values_and_contract(self):
        source = make_report()
        self.assertEqual(json.loads(render(source, "json")), source)

    def test_json_preserves_zero_wins_without_confusing_it_with_missing_data(self):
        report = json.loads(render(make_report(), "json"))
        self.assertEqual(report["results"]["baseline_wins"], 0)
        self.assertIsNotNone(report["results"]["baseline_wins"])

    def test_outcome_evidence_shows_each_denominator_and_observed_zero(self):
        report = make_report()
        report["evidence"] = make_evidence()
        self.assertEqual(json.loads(render(report, "json"))["evidence"], make_evidence())
        text = render(report, "text")
        html = render(report, "html")
        self.assertIn("Outcome evidence coverage", text)
        self.assertIn('<h2 id="evidence">Outcome evidence coverage</h2>', html)
        for label, value in (
            ("Explicit goal on both arms", "1 of 2 comparable pairs"),
            ("Compatible test totals on both arms", "0 of 2 comparable pairs"),
        ):
            with self.subTest(label=label):
                self.assertIn(f"{label}: {value}", text)
                self.assertIn(f"<dt>{label}</dt><dd>{value}</dd>", html)

    def test_old_v1_report_without_evidence_keeps_it_absent(self):
        report = make_report()
        self.assertNotIn("evidence", json.loads(render(report, "json")))
        for form in ("text", "html"):
            with self.subTest(form=form):
                self.assertNotIn("Outcome evidence coverage", render(report, form))

    def test_outcome_evidence_with_no_comparable_pairs_has_zero_denominators(self):
        report = make_report()
        report["coverage"].update(comparable=0, unavailable=3)
        report["results"] = {key: 0 for key in report["results"]}
        clear_usage(report)
        report["evidence"] = make_evidence(goal=0, comparable=0)
        self.assertEqual(json.loads(render(report, "json"))["evidence"], make_evidence(goal=0, comparable=0))
        for form in ("text", "html"):
            with self.subTest(form=form):
                self.assertEqual(render(report, form).count("0 of 0 comparable pairs"), 2)

    def test_outcome_evidence_counts_must_be_nonnegative_integers(self):
        for field in ("observed_pairs", "comparable_pairs"):
            for value in (True, -1, 0.5, None, "1", 2**63):
                with self.subTest(field=field, value=value):
                    report = make_report()
                    report["evidence"] = make_evidence()
                    report["evidence"]["goal"][field] = value
                    with self.assertRaisesRegex(ValueError, "report counter"):
                        sanitize(report)

    def test_outcome_evidence_counts_must_reconcile(self):
        for observed, comparable in ((3, 2), (0, 1)):
            with self.subTest(observed=observed, comparable=comparable):
                report = make_report()
                report["evidence"] = make_evidence()
                report["evidence"]["tests"] = {
                    "observed_pairs": observed, "comparable_pairs": comparable,
                }
                with self.assertRaisesRegex(ValueError, "^inconsistent outcome evidence counts$"):
                    render(report, "html")

    def test_present_evidence_requires_both_sections_and_known_counter_names(self):
        report = make_report()
        report["evidence"] = {"goal": make_evidence()["goal"]}
        with self.assertRaisesRegex(ValueError, "^invalid report section$"):
            sanitize(report)
        report["evidence"]["tests"] = {"observed": 0, "comparable_pairs": 2}
        with self.assertRaisesRegex(ValueError, "^invalid report counter$"):
            sanitize(report)

    def test_outcome_evidence_renders_only_known_aggregate_counters(self):
        report = make_report()
        report["evidence"] = make_evidence()
        report["evidence"]["notes"] = "fictional-origin-path"
        report["evidence"]["goal"]["case_id"] = "fictional-case-canary"
        self.assertEqual(json.loads(render(report, "json"))["evidence"], make_evidence())
        for form in ("text", "html"):
            with self.subTest(form=form):
                result = render(report, form)
                self.assertNotIn("fictional-origin-path", result)
                self.assertNotIn("fictional-case-canary", result)

    def test_no_token_pairs_render_null_and_not_available(self):
        report = make_report()
        clear_usage(report)
        json_report = json.loads(render(report, "json"))
        self.assertEqual(json_report["usage"]["paired_cases"], 0)
        self.assertIsNone(json_report["usage"]["baseline_input_tokens"])
        for form in ("text", "html"):
            self.assertIn("Not available; no paired token observations.", render(report, form))

    def test_observed_zero_usage_is_not_null(self):
        report = make_report()
        report["usage"] = {key: 1 if key == "paired_cases" else 0 for key in report["usage"]}
        self.assertEqual(json.loads(render(report, "json"))["usage"]["candidate_output_tokens"], 0)
        self.assertIn("0 input + 0 output = 0 tokens", render(report, "html"))
        self.assertNotIn("Not available", render(report, "text"))

    def test_exclusion_breakdown_is_visible_for_every_reason(self):
        text = render(make_report(), "text")
        for item in (
            "Unavailable outcome: 1", "Criteria mismatch: 1", "Different test totals: 1",
            "Baseline only: 1", "Candidate only: 1", "Omitted from outcome comparison: 5."
        ):
            self.assertIn(item, text)

    def test_no_comparable_pairs_are_distinct_from_ties(self):
        source = make_report()
        source["coverage"].update(comparable=0, unavailable=3)
        source["results"] = {key: 0 for key in source["results"]}
        clear_usage(source)
        html = render(source, "html")
        self.assertIn("0 comparable pairs", html)
        self.assertIn("7 cases omitted", html)
        self.assertNotIn('style="width:NaN', html)
        self.assertIn("<dt>Ties</dt><dd>0</dd>", html)

    def test_render_uses_only_fixed_arm_labels(self):
        source = make_report()
        html = render(source, "html")
        self.assertIn("A · Baseline / B · Candidate", html)
        self.assertIn("Candidate wins", html)
        self.assertNotIn("Superior", html)

    def test_raw_extra_paths_and_provider_canaries_are_never_reflected(self):
        source = make_report()
        source["paths"] = ["/home/person/secret-path"]
        source["note"] = '<em>private_note</em>'
        source["coverage"]["project"] = "private_project"
        source["results"]["baseline_name"] = "private_baseline"
        source["usage"]["api_vendor"] = "private_vendor"
        for form in ("text", "json", "html"):
            with self.subTest(form=form):
                result = render(source, form)
                for text in ("/home/person", "private_note", "private_project", "private_baseline", "private_vendor"):
                    self.assertNotIn(text, result)

    def test_invalid_provenance_does_not_echo_supplied_text(self):
        source = make_report()
        source["provenance"] = "SECRET_PROVENANCE /private/path"
        with self.assertRaisesRegex(ValueError, "^unsupported report provenance$"):
            render(source, "html")

    def test_observed_and_synthetic_labels_are_distinct(self):
        source = make_report()
        observed = copy.deepcopy(source)
        observed["provenance"] = "observed"
        self.assertIn("Synthetic example", render(source, "text"))
        self.assertIn("Provided observations", render(observed, "html"))
        self.assertNotIn("Synthetic example", render(observed, "html"))

    def test_text_has_signed_token_difference_and_direction_label(self):
        text = render(make_report(), "text")
        self.assertIn("Difference (candidate − baseline): -34 tokens.", text)

    def test_html_token_chart_uses_common_scale_and_keeps_exact_counts(self):
        html = render(make_report(), "html")
        self.assertIn("100 input + 35 output = 135 tokens", html)
        self.assertIn("72 input + 29 output = 101 tokens", html)
        self.assertIn('class="input" style="width:74.07%"', html)
        self.assertIn('class="input" style="width:53.33%"', html)

    def test_outcome_chart_is_sized_on_comparable_pairs_not_union(self):
        html = render(make_report(), "html")
        self.assertIn('class="candidate" style="width:50.00%"', html)
        self.assertIn('class="tie" style="width:50.00%"', html)
        self.assertNotIn('class="baseline" style="width:', html)

    def test_html_is_static_offline_with_required_landmarks(self):
        html = render(make_report(), "html")
        for text in ('<!doctype html>', '<main>', 'default-src \'none\'', 'aria-labelledby="outcomes"', 'aria-labelledby="tokens"', 'aria-labelledby="coverage"'):
            self.assertIn(text, html)
        for text in ("https://", "http://", "<script", "<iframe", "src=", "href=", "@import"):
            self.assertNotIn(text, html)

    def test_report_distinguishes_tie_and_observation_from_general_claims(self):
        text = render(make_report(), "text")
        self.assertIn("A tie is not proof of equality.", text)
        self.assertIn("do not establish statistical significance", text)
        self.assertIn("not billing estimates", text)

    def test_invalid_output_format_is_rejected_without_reflecting_it(self):
        with self.assertRaisesRegex(ValueError, "^unsupported report format$"):
            render(make_report(), "PRIVATE_FORMAT /abs")

    def test_report_rendering_does_not_mutate_or_timestamp_data(self):
        source = make_report()
        snapshot = copy.deepcopy(source)
        for form in ("text", "json", "html"):
            self.assertEqual(render(source, form), render(source, form))
        self.assertEqual(source, snapshot)
        self.assertNotIn("timestamp", render(source, "json"))

    def test_noninteger_negative_and_nonfinite_counter_never_reaches_a_chart(self):
        for n in (True, -1, 1.5, float("inf"), float("nan")):
            with self.subTest(n=n):
                source = make_report()
                source["coverage"]["union"] = n
                with self.assertRaisesRegex(ValueError, "^invalid report counter$"):
                    render(source, "html")

    def test_bad_schema_boolean_or_version_is_rejected(self):
        for version in (True, "1", 2):
            with self.subTest(version=version):
                source = make_report()
                source["schema_version"] = version
                with self.assertRaisesRegex(ValueError, "^unsupported report schema$"):
                    sanitize(source)

    def test_bad_coverage_sum_is_rejected(self):
        source = make_report()
        source["coverage"]["criteria_mismatch"] += 1
        with self.assertRaisesRegex(ValueError, "^inconsistent report counts$"):
            render(source, "text")

    def test_wrong_result_total_is_rejected(self):
        source = make_report()
        source["results"]["candidate_wins"] = 2
        with self.assertRaisesRegex(ValueError, "^inconsistent report counts$"):
            render(source, "html")

    def test_unpaired_usage_fails_if_non_null_token_totals_are_present(self):
        source = make_report()
        source["usage"]["paired_cases"] = 0
        with self.assertRaisesRegex(ValueError, "^usage without paired observations$"):
            sanitize(source)

    def test_paired_usage_is_a_subset_of_comparable_results(self):
        source = make_report()
        source["usage"]["paired_cases"] = 3
        with self.assertRaisesRegex(ValueError, "^inconsistent report counts$"):
            sanitize(source)

    def test_inconsistent_delta_is_not_displayed_as_observation(self):
        source = make_report()
        source["usage"]["delta_total_tokens"] = 34
        with self.assertRaisesRegex(ValueError, "^inconsistent token delta$"):
            render(source, "json")

