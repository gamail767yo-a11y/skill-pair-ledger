#!/usr/bin/env python3
"""Reference gate for a separately planned set of v2 paired repeats.

Run from this checkout with PYTHONPATH=src. No agents, scoring, or pooling.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from skillscore.model import (
    ManifestError, _identify, _parse_json, _read_local, load_manifest, parse_roster,
)
from skillscore.paired import pair

MAX_TRIALS = 32
MAX_MANIFESTS = 2 * MAX_TRIALS
ROSTER_KEYS = {"schema_version", "experiment_id", "provenance", "environment", "case_ids"}


class FixedParser(argparse.ArgumentParser):
    def error(self, _message):
        # Default argparse errors can echo an unexpected source path or label.
        self.exit(2, "repeat plan: invalid invocation; use --help\n")


def load_plan(path):
    raw = _parse_json(_read_local(path))
    if not isinstance(raw, dict) or set(raw) != ROSTER_KEYS | {"trial_ids"}:
        raise ManifestError("schema")
    trials = raw["trial_ids"]
    if not isinstance(trials, list) or not 1 <= len(trials) <= MAX_TRIALS:
        raise ManifestError("limit")
    trial_ids = tuple(_identify(value) for value in trials)
    if len(set(trial_ids)) != len(trial_ids):
        raise ManifestError("identifier")
    # Reuse the existing bounded, exact v1 roster schema for case membership
    # and experiment/environment identity rather than extending the core parser.
    roster = parse_roster(
        json.dumps({key: raw[key] for key in ROSTER_KEYS}, ensure_ascii=False,
                   separators=(",", ":")).encode("utf-8")
    )
    return roster, trial_ids


def check(plan_path, manifests):
    roster, trials = load_plan(plan_path)
    if len(manifests) > MAX_MANIFESTS:
        raise ManifestError("limit")
    expected = {(trial, role) for trial in trials for role in ("baseline", "candidate")}
    seen = Counter()
    arms = {}
    unexpected = 0
    for path in manifests:
        record = load_manifest(path)
        if record.schema_version != 2 or record.trial_id is None:
            raise ManifestError("version")
        if (
            record.experiment_id != roster.experiment_id
            or record.provenance != roster.provenance
            or record.environment != roster.environment
        ):
            raise ManifestError("schema")
        slot = (record.trial_id, record.variant)
        if slot not in expected:
            unexpected += 1
            continue
        seen[slot] += 1
        # A duplicate arm is never silently selected or pooled.
        if seen[slot] == 1:
            arms[slot] = record
        else:
            arms.pop(slot, None)

    missing = expected.difference(seen)
    duplicate = sum(count - 1 for count in seen.values())
    missing_trials = sum(
        (trial, "baseline") in missing and (trial, "candidate") in missing
        for trial in trials
    )
    paired = complete = 0
    for trial in trials:
        a = arms.get((trial, "baseline"))
        b = arms.get((trial, "candidate"))
        if a is None or b is None:
            continue
        paired += 1
        result = pair(a, b, roster)
        membership = result["roster"]
        if (
            membership["missing"] == 0
            and membership["unexpected"] == 0
            and result["coverage"]["comparable"] == membership["planned"]
        ):
            complete += 1
        # Do not combine per-repeat wins, token deltas or other outcome metrics.

    return {
        "schema_version": 1,
        "coverage_complete": complete == len(trials) and not (missing or duplicate or unexpected),
        "planned_trials": len(trials),
        "supplied_manifests": len(manifests),
        "paired_trials": paired,
        "complete_trials": complete,
        "incomparable_trials": paired - complete,
        "missing_arms": len(missing),
        "missing_trials": missing_trials,
        "duplicate_arms": duplicate,
        "unexpected_manifests": unexpected,
    }


def main(argv=None):
    parser = FixedParser(description="Check an explicit repeat plan, without pooling outcomes.",
                         allow_abbrev=False)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("manifests", type=Path, nargs="*")
    args = parser.parse_args(argv)
    try:
        report = check(args.plan, args.manifests)
        print(json.dumps(report, indent=2), flush=True)
    except (ManifestError, OSError, ValueError):
        print("repeat plan: invalid plan, manifest, or comparison setup", file=sys.stderr)
        return 2
    return 0 if report["coverage_complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
