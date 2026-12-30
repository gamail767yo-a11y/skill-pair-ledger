#!/usr/bin/env python3
"""Reference: freeze numeric case IDs from a saved skill-creator evals.json."""
import argparse
import json
import os
from pathlib import Path

from skillscore.benchmark import BASELINES, CANDIDATES, _expected
from skillscore.model import MAX_CASES, MAX_COUNTER, ManifestError, _parse_json, _read_local


class FixedParser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "freeze plan: invalid arguments; use --help\n")


def positive_number(value):
    if not value.isascii() or not value.isdecimal() or len(value) > len(str(MAX_COUNTER)):
        raise argparse.ArgumentTypeError("invalid run number")
    number = int(value)
    if not 1 <= number <= MAX_COUNTER:
        raise argparse.ArgumentTypeError("invalid run number")
    return number


def freeze(source, baseline, candidate, repeats):
    raw = _parse_json(_read_local(source), allow_floats=True)
    if not isinstance(raw, dict) or not isinstance(raw.get("evals"), list):
        raise ManifestError("schema")
    rows = raw["evals"]
    if not 1 <= len(rows) <= MAX_CASES:
        raise ManifestError("limit")
    if any(not isinstance(row, dict) or "id" not in row for row in rows):
        raise ManifestError("schema")
    plan = {
        "schema_version": 1,
        "baseline": baseline,
        "candidate": candidate,
        "eval_ids": [row["id"] for row in rows],
        "run_numbers": repeats,
    }
    # Apply the exact audit command's numeric, uniqueness and Cartesian limits.
    # Only the draft plan is validated; prompts/files are never followed.
    _expected(plan)
    plan["eval_ids"].sort()
    plan["run_numbers"].sort()
    return plan


def main(argv=None):
    parser = FixedParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("evals", type=Path)
    parser.add_argument("--baseline", required=True, choices=BASELINES)
    parser.add_argument("--candidate", required=True, choices=CANDIDATES)
    parser.add_argument("--run-number", action="append", required=True, type=positive_number)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        plan = freeze(args.evals, args.baseline, args.candidate, args.run_number)
    except (OSError, ValueError):
        parser.exit(2, "freeze plan: invalid saved evaluation or plan.\n")
    try:
        # No overwrite: the plan should remain independent of later runs.
        with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       "w", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(plan, sort_keys=True) + "\n")
    except (OSError, ValueError):
        parser.exit(2, "freeze plan: cannot create the requested new plan.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
