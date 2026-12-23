"""Independent hand totals for the two supplied synthetic calibration bundles."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "src" / "skillscore" / "fixtures"

# These are manual totals from the separately maintained docs/fixtures.md.
EXPECTED = {
    "improves": {
        "coverage": {"union": 8, "matched": 8, "comparable": 8, "unavailable": 0,
                     "criteria_mismatch": 0, "test_total_mismatch": 0,
                     "baseline_only": 0, "candidate_only": 0},
        "results": {"candidate_wins": 3, "ties": 4, "baseline_wins": 1},
        "evidence": {"goal": {"observed_pairs": 8, "comparable_pairs": 8},
                     "tests": {"observed_pairs": 8, "comparable_pairs": 8}},
        "usage": {"paired_cases": 8, "baseline_input_tokens": 5600,
                  "baseline_output_tokens": 800, "candidate_input_tokens": 6800,
                  "candidate_output_tokens": 1200, "delta_total_tokens": 1600},
    },
    "mixed": {
        "coverage": {"union": 10, "matched": 8, "comparable": 5, "unavailable": 1,
                     "criteria_mismatch": 1, "test_total_mismatch": 1,
                     "baseline_only": 1, "candidate_only": 1},
        "results": {"candidate_wins": 2, "ties": 2, "baseline_wins": 1},
        "evidence": {"goal": {"observed_pairs": 4, "comparable_pairs": 5},
                     "tests": {"observed_pairs": 3, "comparable_pairs": 5}},
        "usage": {"paired_cases": 4, "baseline_input_tokens": 310,
                  "baseline_output_tokens": 75, "candidate_input_tokens": 250,
                  "candidate_output_tokens": 75, "delta_total_tokens": -60},
    },
}


def read(command, *args, directory, status=0):
    result = subprocess.run([*command, *map(str, args)], cwd=directory,
                            capture_output=True, text=True, timeout=10)
    if result.returncode != status:
        raise RuntimeError(f"CLI returned {result.returncode}, expected {status}")
    if status == 0:
        assert not result.stderr
        return json.loads(result.stdout)
    assert not result.stdout
    assert "incompatible" in result.stderr
    return None


def verify(command, scenario, directory):
    typed = dict(EXPECTED[scenario], schema_version=1, provenance="synthetic")
    fixture = FIXTURES / scenario
    left, right = fixture / "baseline.json", fixture / "candidate.json"
    imported = read(command, "compare", left, right, "--format", "json", directory=directory)
    packaged = read(command, "demo", "--fixture", scenario, "--format", "json", directory=directory)
    assert imported == packaged == typed, (scenario, imported, packaged, typed)
    unpinned = json.loads(right.read_text(encoding="utf-8"))
    unpinned["environment"]["suite_revision"] += "-intentionally-different"
    changed = Path(directory) / "changed.json"
    changed.write_text(json.dumps(unpinned), encoding="utf-8")
    read(command, "compare", left, changed, "--format", "json", directory=directory, status=2)
    return typed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, help="installed skill-pair-ledger executable")
    args = parser.parse_args()
    command = [str(args.cli.resolve())] if args.cli else [sys.executable, "-m", "skillscore"]
    with tempfile.TemporaryDirectory(prefix="skill-pair-ledger-check-") as directory:
        report = {name: verify(command, name, directory) for name in EXPECTED}
    print(json.dumps({"basis": "manual expected totals; no model executions",
                      "passed": len(report), "fixtures": report}, indent=2))


if __name__ == "__main__":
    main()
