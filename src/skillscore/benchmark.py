"""Structural coverage of recorded skill-creator rows, not proof of an outcome."""
from collections import Counter
from pathlib import Path

from .model import MAX_CASES, MAX_COUNTER, ManifestError, _parse_json, _read_local

MAX_ROWS = 2 * MAX_CASES
# Explicit conventional labels only; never infer baseline from ordering or spelling.
BASELINES = ("without_skill", "old_skill")
CANDIDATES = ("with_skill", "new_skill")


def _number(value, lower=0):
    if type(value) is not int or not lower <= value <= MAX_COUNTER:
        raise ManifestError("schema")
    return value


def _ids(raw, lower):
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CASES:
        raise ManifestError("schema")
    ids = {_number(i, lower) for i in raw}
    if len(ids) != len(raw):
        raise ManifestError("schema")
    return ids


def _expected(plan):
    if not isinstance(plan, dict) or set(plan) != {
        "schema_version", "baseline", "candidate", "eval_ids", "run_numbers"
    }:
        raise ManifestError("schema")
    if _number(plan["schema_version"]) != 1:
        raise ManifestError("version")
    if plan["baseline"] not in BASELINES or plan["candidate"] not in CANDIDATES:
        raise ManifestError("schema")
    cases = _ids(plan["eval_ids"], 0)
    repeats = _ids(plan["run_numbers"], 1)
    if len(cases) * len(repeats) * 2 > MAX_ROWS:
        raise ManifestError("limit")
    names = {plan["baseline"]: "baseline", plan["candidate"]: "candidate"}
    return names, {(i, role, run) for i in cases for role in names.values() for run in repeats}


def audit_files(benchmark: Path, plan: Path, *, require_matched_assertion_counts: bool = False) -> dict:
    """Read only these two bounded files. Do not emit untrusted labels or free text."""
    names, expected = _expected(_parse_json(_read_local(plan)))
    report = _parse_json(_read_local(benchmark), allow_floats=True)
    if not isinstance(report, dict) or not isinstance(report.get("runs"), list):
        raise ManifestError("schema")
    rows = report["runs"]
    if len(rows) > MAX_ROWS:
        raise ManifestError("limit")
    seen = Counter()
    totals = {}
    unknown = empty = 0
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("configuration"), str):
            raise ManifestError("schema")
        case = _number(row.get("eval_id"))
        run = _number(row.get("run_number"), 1)
        counts = row.get("result")
        if not isinstance(counts, dict):
            raise ManifestError("schema")
        passed, failed, total = (_number(counts.get(k)) for k in ("passed", "failed", "total"))
        if passed + failed != total:
            raise ManifestError("schema")
        if total == 0:
            empty += 1
        role = names.get(row["configuration"])
        if role is None:
            unknown += 1
        else:
            slot = (case, role, run)
            seen[slot] += 1
            if require_matched_assertion_counts and slot in expected:
                totals[slot] = total
    missing = sorted(expected.difference(seen))
    extra = sum(n for slot, n in seen.items() if slot not in expected)
    duplicate = sum(n - 1 for n in seen.values())
    result = {
        "coverage_complete": not (missing or extra or duplicate or unknown or empty),
        "planned_slots": len(expected), "recorded_rows": len(rows),
        "missing_slots": len(missing), "unexpected_rows": extra, "duplicate_rows": duplicate,
        "unknown_role_rows": unknown, "no_assertion_rows": empty,
        # Only print bounded numeric IDs and our own role labels from the supplied plan.
        "missing_examples": [{"eval_id": case, "role": role, "run_number": run}
                             for case, role, run in missing[:8]],
    }
    if require_matched_assertion_counts:
        compared = mismatch_count = 0
        examples = []
        planned_pairs = sorted({(case, run) for case, _, run in expected})
        for case, run in planned_pairs:
            baseline, candidate = (case, "baseline", run), (case, "candidate", run)
            # Never choose among duplicate rows or compare missing/empty evidence.
            if seen[baseline] != 1 or seen[candidate] != 1:
                continue
            a, b = totals[baseline], totals[candidate]
            if not a or not b:
                continue
            compared += 1
            if a != b:
                mismatch_count += 1
                if len(examples) < 8:
                    examples.append({"eval_id": case, "run_number": run,
                                     "baseline_total": a, "candidate_total": b})
        unavailable = len(planned_pairs) - compared
        result["assertion_count_check"] = {
            "all_planned_pairs_match": not (unavailable or mismatch_count),
            "planned_pairs": len(planned_pairs), "compared_pairs": compared,
            "unavailable_pairs": unavailable, "mismatched_pairs": mismatch_count,
            "mismatch_examples": examples,
        }
    return result
