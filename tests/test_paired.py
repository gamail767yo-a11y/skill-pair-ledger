from __future__ import annotations

from dataclasses import replace
import json
import unittest

from skillscore.model import Case, Counts, Manifest, Tokens
from skillscore.paired import pair

ENV = {
    "model": "model-private-canary",
    "runtime": "runtime-private-canary",
    "suite_revision": "suite-private-canary",
    "settings_id": "settings-private-canary",
}


def case(
    case_id: str = "case-private-canary", *, criteria: str = "criteria-private-canary",
    status: str = "completed", goal: bool = True, tests: tuple[int, int] | None = None,
    usage: tuple[int, int] | None = None,
) -> Case:
    return Case(
        case_id, criteria, status, goal if status == "completed" else None,
        Counts(*tests) if tests is not None else None,
        Tokens(*usage) if usage is not None else None,
    )


def run(variant: str, *cases: Case, provenance: str = "synthetic") -> Manifest:
    return Manifest(
        "experiment-private-canary", variant, provenance, dict(ENV),
        {c.case_id: c for c in cases},
    )


def compare(left: Case, right: Case) -> dict:
    return pair(run("baseline", left), run("candidate", right))


class PairedTests(unittest.TestCase):
    def test_requires_different_known_roles_in_requested_order(self):
        with self.assertRaisesRegex(ValueError, "variants"):
            pair(run("candidate", case()), run("baseline", case()))

    def test_experiment_id_mismatch_does_not_leak_identifiers(self):
        with self.assertRaisesRegex(ValueError, "^runs describe different experiments$"):
            pair(run("baseline", case()), replace(run("candidate", case()), experiment_id="SECRET"))

    def test_repeat_identity_prevents_cross_repeat_pairing(self):
        left = replace(run("baseline", case()), schema_version=2, trial_id="repeat-private-1")
        right = replace(run("candidate", case()), schema_version=2, trial_id="repeat-private-2")
        with self.assertRaisesRegex(ValueError, "^runs lack matching repeat identity$"):
            pair(left, right)
        with self.assertRaisesRegex(ValueError, "manifest schema versions"):
            pair(left, run("candidate", case()))
        with self.assertRaisesRegex(ValueError, "matching repeat identity"):
            pair(left, replace(right, trial_id=None))

    def test_same_repeat_keeps_legacy_report_values_and_no_labels(self):
        left = run("baseline", case())
        right = run("candidate", case())
        report = pair(replace(left, schema_version=2, trial_id="repeat-private-1"),
                      replace(right, schema_version=2, trial_id="repeat-private-1"))
        self.assertEqual(pair(left, right), report)
        self.assertNotIn("repeat-private", json.dumps(report))

    def test_refuses_mixed_observed_and_synthetic_provenance(self):
        with self.assertRaisesRegex(ValueError, "provenance"):
            pair(run("baseline", case()), run("candidate", case(), provenance="observed"))

    def test_exact_model_revision_must_match(self):
        right = replace(run("candidate", case()), environment={**ENV, "model": "next-model"})
        with self.assertRaisesRegex(ValueError, "environment"):
            pair(run("baseline", case()), right)

    def test_exact_harness_runtime_must_match(self):
        right = replace(run("candidate", case()), environment={**ENV, "runtime": "next-runtime"})
        with self.assertRaisesRegex(ValueError, "environment"):
            pair(run("baseline", case()), right)

    def test_exact_suite_revision_must_match(self):
        right = replace(run("candidate", case()), environment={**ENV, "suite_revision": "next-suite"})
        with self.assertRaisesRegex(ValueError, "environment"):
            pair(run("baseline", case()), right)

    def test_exact_settings_label_must_match(self):
        right = replace(run("candidate", case()), environment={**ENV, "settings_id": "next-settings"})
        with self.assertRaisesRegex(ValueError, "environment"):
            pair(run("baseline", case()), right)

    def test_same_configuration_in_different_key_order_is_aligned(self):
        right = replace(run("candidate", case()), environment=dict(reversed(list(ENV.items()))))
        self.assertEqual(pair(run("baseline", case()), right)["coverage"]["comparable"], 1)

    def test_report_preserves_observed_evidence_label(self):
        report = pair(
            run("baseline", case(), provenance="observed"),
            run("candidate", case(), provenance="observed"),
        )
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["provenance"], "observed")

    def test_disjoint_cases_never_pair_by_record_position_or_criteria(self):
        report = compare(case("left"), case("right"))
        self.assertEqual(report["coverage"], {
            "union": 2, "matched": 0, "comparable": 0, "unavailable": 0,
            "criteria_mismatch": 0, "test_total_mismatch": 0,
            "baseline_only": 1, "candidate_only": 1,
        })
        self.assertEqual(report["results"], {"candidate_wins": 0, "ties": 0, "baseline_wins": 0})

    def test_multicase_coverage_reconciles_every_record_once(self):
        left = run("baseline", case("alignment"), case("missing"), case("suite", tests=(1, 2)),
                   case("criteria"), case("left-only"))
        right = run("candidate", case("alignment"), case("missing", status="unavailable"),
                    case("suite", tests=(1, 3)), case("criteria", criteria="next"), case("right-only"))
        report = pair(left, right)
        self.assertEqual(report["coverage"], {
            "union": 6, "matched": 4, "comparable": 1, "unavailable": 1,
            "criteria_mismatch": 1, "test_total_mismatch": 1,
            "baseline_only": 1, "candidate_only": 1,
        })

    def test_case_criteria_mismatch_is_not_a_win_or_loss(self):
        report = compare(case(goal=False), case(criteria="different", goal=True))
        self.assertEqual(report["coverage"]["criteria_mismatch"], 1)
        self.assertEqual(sum(report["results"].values()), 0)

    def test_criteria_mismatch_takes_priority_over_unavailable(self):
        report = compare(case(status="unavailable"), case(criteria="different"))
        self.assertEqual(report["coverage"]["criteria_mismatch"], 1)
        self.assertEqual(report["coverage"]["unavailable"], 0)

    def test_missing_baseline_observation_does_not_count_against_baseline(self):
        report = compare(case(status="unavailable"), case())
        self.assertEqual(report["coverage"]["unavailable"], 1)
        self.assertEqual(report["results"]["candidate_wins"], 0)

    def test_missing_candidate_observation_does_not_count_against_candidate(self):
        report = compare(case(), case(status="unavailable"))
        self.assertEqual(report["coverage"]["unavailable"], 1)
        self.assertEqual(report["results"]["baseline_wins"], 0)

    def test_different_test_denominators_exclude_before_scoring(self):
        report = compare(case(goal=False, tests=(0, 1)), case(goal=True, tests=(5, 5)))
        self.assertEqual(report["coverage"]["test_total_mismatch"], 1)
        self.assertEqual(report["coverage"]["comparable"], 0)
        self.assertEqual(sum(report["results"].values()), 0)

    def test_goal_and_test_evidence_are_counted_independently(self):
        examples = (
            ("both tests absent", case(goal=False), case(goal=True), 1, 0, "candidate_wins"),
            ("tests on one arm", case(), case(tests=(2, 2)), 1, 0, "ties"),
            ("explicit false and recorded zero", case(goal=False, tests=(0, 0)),
             case(goal=False, tests=(0, 0)), 1, 1, "ties"),
            ("failed without a goal", case(status="failed", tests=(0, 0)),
             case(goal=False, tests=(0, 0)), 0, 1, "candidate_wins"),
            ("zero vs positive totals", case(tests=(0, 0)), case(tests=(2, 2)),
             1, 0, "ties"),
        )
        for label, left, right, goal, tests, outcome in examples:
            with self.subTest(label=label):
                report = compare(left, right)
                self.assertEqual(report["coverage"]["comparable"], 1)
                self.assertEqual(report["results"][outcome], 1)
                self.assertEqual(report["evidence"], {
                    "goal": {"observed_pairs": goal, "comparable_pairs": 1},
                    "tests": {"observed_pairs": tests, "comparable_pairs": 1},
                })

    def test_evidence_denominators_exclude_noncomparable_and_one_sided_cases(self):
        left = run(
            "baseline", case("compared", tests=(1, 1)), case("one-sided", tests=(0, 0)),
            case("different-totals", tests=(1, 1)), case("different-criteria", tests=(0, 0)),
        )
        right = run(
            "candidate", case("compared", tests=(1, 1)),
            case("different-totals", tests=(2, 2)),
            case("different-criteria", criteria="different", tests=(0, 0)),
        )
        report = pair(left, right)
        self.assertEqual(report["coverage"]["union"], 4)
        self.assertEqual(report["coverage"]["comparable"], 1)
        self.assertEqual(report["evidence"], {
            "goal": {"observed_pairs": 1, "comparable_pairs": 1},
            "tests": {"observed_pairs": 1, "comparable_pairs": 1},
        })

        no_pairs = compare(case(tests=(1, 1)), case(tests=(2, 2)))
        self.assertEqual(no_pairs["coverage"]["comparable"], 0)
        self.assertEqual(no_pairs["evidence"], {
            "goal": {"observed_pairs": 0, "comparable_pairs": 0},
            "tests": {"observed_pairs": 0, "comparable_pairs": 0},
        })

    def test_candidate_completion_precedes_goal_outcome(self):
        report = compare(case(status="failed"), case(goal=False))
        self.assertEqual(report["results"]["candidate_wins"], 1)

    def test_baseline_completion_precedes_candidate_failure(self):
        report = compare(case(goal=False), case(status="failed"))
        self.assertEqual(report["results"]["baseline_wins"], 1)

    def test_both_failed_is_comparable_tie(self):
        report = compare(case(status="failed"), case(status="failed"))
        self.assertEqual(report["coverage"]["comparable"], 1)
        self.assertEqual(report["results"]["ties"], 1)

    def test_goal_win_precedes_test_disadvantage(self):
        report = compare(case(goal=False, tests=(10, 10)), case(goal=True, tests=(0, 10)))
        self.assertEqual(report["results"]["candidate_wins"], 1)

    def test_goal_regression_precedes_test_advantage(self):
        report = compare(case(goal=True, tests=(0, 10)), case(goal=False, tests=(10, 10)))
        self.assertEqual(report["results"]["baseline_wins"], 1)

    def test_equal_goals_use_candidate_passed_checks(self):
        report = compare(case(tests=(2, 10)), case(tests=(3, 10)))
        self.assertEqual(report["results"]["candidate_wins"], 1)

    def test_equal_goals_use_baseline_passed_checks(self):
        report = compare(case(goal=False, tests=(3, 10)), case(goal=False, tests=(2, 10)))
        self.assertEqual(report["results"]["baseline_wins"], 1)

    def test_tie_when_one_checks_observation_is_missing(self):
        report = compare(case(), case(tests=(5, 5)))
        self.assertEqual(report["coverage"]["comparable"], 1)
        self.assertEqual(report["results"]["ties"], 1)

    def test_explicit_goal_comparison_does_not_require_checks(self):
        report = compare(case(goal=True), case(goal=False, tests=(5, 5)))
        self.assertEqual(report["results"]["baseline_wins"], 1)

    def test_totals_in_absence_of_joint_usage_are_null_not_zero(self):
        report = compare(case(usage=(100, 50)), case())
        self.assertEqual(report["usage"]["paired_cases"], 0)
        self.assertTrue(all(v is None for k, v in report["usage"].items() if k != "paired_cases"))

    def test_observed_zero_usage_is_not_null_and_never_a_tiebreaker(self):
        report = compare(case(usage=(10, 10)), case(usage=(0, 0)))
        self.assertEqual(report["usage"]["paired_cases"], 1)
        self.assertEqual(report["usage"]["candidate_input_tokens"], 0)
        self.assertEqual(report["usage"]["candidate_output_tokens"], 0)
        self.assertEqual(report["usage"]["delta_total_tokens"], -20)
        self.assertEqual(report["results"]["ties"], 1)

    def test_usage_samples_reconcile_and_ignore_ineligible_or_one_sided_observations(self):
        left = run("baseline", case("first", usage=(100, 40)), case("second", usage=(0, 1)),
                   case("unobserved-side", usage=(20, 50)), case("conflict", usage=(999, 999)),
                   case("only-left", usage=(999, 999)))
        right = run("candidate", case("first", usage=(90, 35)), case("second", usage=(0, 5)),
                    case("unobserved-side"), case("conflict", criteria="different", usage=(1, 2)))
        self.assertEqual(pair(left, right)["usage"], {
            "paired_cases": 2, "baseline_input_tokens": 100, "baseline_output_tokens": 41,
            "candidate_input_tokens": 90, "candidate_output_tokens": 40, "delta_total_tokens": -11,
        })

    def test_large_valid_counts_stay_exact_nonwrapping_integers(self):
        top = 1_000_000_000
        left = run("baseline", case("a", usage=(0, 0)), case("b", usage=(0, 0)))
        right = run("candidate", case("a", usage=(top, top)), case("b", usage=(top, top)))
        usage = pair(left, right)["usage"]
        self.assertEqual(usage["delta_total_tokens"], 4_000_000_000)
        self.assertIs(type(usage["delta_total_tokens"]), int)

    def test_order_independent_report_bytes_do_not_expose_any_run_labels(self):
        left = [case("one-private-canary", goal=False), case("two-private-canary", goal=True),
                case("three-private-canary", usage=(1, 2))]
        right = [case("two-private-canary", goal=False), case("one-private-canary", goal=True),
                 case("three-private-canary", usage=(2, 4))]
        first = pair(run("baseline", *left), run("candidate", *right))
        second = pair(run("baseline", *reversed(left)), run("candidate", *reversed(right)))
        self.assertEqual(json.dumps(first), json.dumps(second))
        self.assertNotIn("private-canary", json.dumps(first))
        self.assertEqual(first["results"], {"candidate_wins": 1, "ties": 1, "baseline_wins": 1})
