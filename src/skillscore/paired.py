"""Deterministic aggregate comparison of explicitly validated paired runs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .model import Case, Manifest, Roster

class RepeatIdentityError(ValueError):
    """An explicit repeat identity cannot safely be paired."""


Outcome = Literal["candidate_wins", "ties", "baseline_wins"]
Exclusion = Literal["unavailable", "criteria_mismatch", "test_total_mismatch"]


@dataclass
class _TokenTotals:
    """Count observations only where both sides supplied input and output."""

    paired_cases: int = 0
    baseline_input: int = 0
    baseline_output: int = 0
    candidate_input: int = 0
    candidate_output: int = 0

    def add(self, baseline: Case, candidate: Case) -> None:
        left, right = baseline.usage, candidate.usage
        if left is None or right is None:
            return
        self.paired_cases += 1
        self.baseline_input += left.input_tokens
        self.baseline_output += left.output_tokens
        self.candidate_input += right.input_tokens
        self.candidate_output += right.output_tokens

    def result(self) -> dict[str, int | None]:
        observed = self.paired_cases > 0
        return {
            "paired_cases": self.paired_cases,
            "baseline_input_tokens": self.baseline_input if observed else None,
            "baseline_output_tokens": self.baseline_output if observed else None,
            "candidate_input_tokens": self.candidate_input if observed else None,
            "candidate_output_tokens": self.candidate_output if observed else None,
            "delta_total_tokens": (
                self.candidate_input + self.candidate_output
                - self.baseline_input - self.baseline_output
                if observed else None
            ),
        }


def _exclude(baseline: Case, candidate: Case) -> Exclusion | None:
    # Assign one exclusion reason per matched case so coverage reconciles.
    if baseline.criteria_id != candidate.criteria_id:
        return "criteria_mismatch"
    if baseline.status == "unavailable" or candidate.status == "unavailable":
        return "unavailable"
    left, right = baseline.tests, candidate.tests
    if (
        left is not None and right is not None
        and left.total > 0 and right.total > 0 and left.total != right.total
    ):
        return "test_total_mismatch"
    return None


def _outcome(baseline: Case, candidate: Case) -> Outcome:
    if baseline.status != candidate.status:
        return "candidate_wins" if candidate.status == "completed" else "baseline_wins"
    if baseline.status == "failed":
        return "ties"
    if baseline.goal is not None and candidate.goal is not None and baseline.goal != candidate.goal:
        return "candidate_wins" if candidate.goal else "baseline_wins"
    left, right = baseline.tests, candidate.tests
    if left is not None and right is not None and left.total == right.total:
        if left.passed != right.passed:
            return "candidate_wins" if right.passed > left.passed else "baseline_wins"
    return "ties"


def pair(baseline: Manifest, candidate: Manifest, roster: Roster | None = None) -> dict[str, object]:
    """Compare validated runs after exact experiment and environment checks.

    Returns only aggregate observations. A tie means no ordering under this
    policy, not equivalent quality. Token deltas are observed, not billed cost.
    """
    if baseline.variant != "baseline" or candidate.variant != "candidate":
        raise ValueError("comparison requires baseline and candidate variants in that order")
    if baseline.experiment_id != candidate.experiment_id:
        raise ValueError("runs describe different experiments")
    if baseline.schema_version != candidate.schema_version:
        raise RepeatIdentityError("runs have different manifest schema versions")
    if baseline.schema_version == 2 and (
        baseline.trial_id is None or candidate.trial_id is None
        or baseline.trial_id != candidate.trial_id
    ):
        raise RepeatIdentityError("runs lack matching repeat identity")
    if baseline.provenance != candidate.provenance:
        raise ValueError("runs have different provenance")
    if baseline.environment != candidate.environment:
        raise ValueError("runs have different environment settings")

    if roster is not None and (
        roster.experiment_id != baseline.experiment_id
        or roster.provenance != baseline.provenance
        or roster.environment != baseline.environment
    ):
        raise ValueError("roster describes a different experiment")

    left, right = baseline.cases.keys(), candidate.cases.keys()
    matched = left & right
    coverage = {
        "union": len(left | right),
        "matched": len(matched),
        "comparable": 0,
        "unavailable": 0,
        "criteria_mismatch": 0,
        "test_total_mismatch": 0,
        "baseline_only": len(left - right),
        "candidate_only": len(right - left),
    }
    results = {"candidate_wins": 0, "ties": 0, "baseline_wins": 0}
    totals = _TokenTotals()
    goal_evidence = 0
    test_evidence = 0
    for case_id in sorted(matched):
        left_case, right_case = baseline.cases[case_id], candidate.cases[case_id]
        exclusion = _exclude(left_case, right_case)
        if exclusion is not None:
            coverage[exclusion] += 1
            continue
        coverage["comparable"] += 1
        results[_outcome(left_case, right_case)] += 1
        totals.add(left_case, right_case)
        if left_case.goal is not None and right_case.goal is not None:
            goal_evidence += 1
        left_tests, right_tests = left_case.tests, right_case.tests
        if left_tests is not None and right_tests is not None and left_tests.total == right_tests.total:
            test_evidence += 1

    report = {
        "schema_version": 1,
        "provenance": baseline.provenance,
        "coverage": coverage,
        "results": results,
        "usage": totals.result(),
        "evidence": {
            "goal": {"observed_pairs": goal_evidence, "comparable_pairs": coverage["comparable"]},
            "tests": {"observed_pairs": test_evidence, "comparable_pairs": coverage["comparable"]},
        },
    }
    if roster is not None:
        report["roster"] = {
            "planned": len(roster.case_ids),
            "missing": len(roster.case_ids - matched),
            "unexpected": len((left | right) - roster.case_ids),
        }
    return report
