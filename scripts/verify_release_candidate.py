"""Smoke-test an installed wheel or source distribution in a fresh venv."""

from importlib.metadata import version
from importlib.resources import files
import json
from pathlib import Path
import subprocess
import sys
import tempfile

EXPECTED = "0.3.0rc1"


def run(cwd, *args):
    return subprocess.run(
        [sys.executable, "-m", "skillscore", *args],
        cwd=cwd, encoding="utf-8", capture_output=True, timeout=15,
        check=False,
    )


def main():
    assert version("skill-pair-ledger") == EXPECTED
    fixtures = files("skillscore").joinpath("fixtures", "improves")
    with tempfile.TemporaryDirectory() as temp:
        assert run(temp, "--version").stdout.strip() == f"skill-pair-ledger {EXPECTED}"
        demo = run(temp, "demo", "--format", "json")
        assert demo.returncode == 0 and json.loads(demo.stdout)["provenance"] == "synthetic"
        left, right = Path(temp, "baseline.json"), Path(temp, "candidate.json")
        baseline = json.loads(fixtures.joinpath("baseline.json").read_text(encoding="utf-8"))
        candidate = json.loads(fixtures.joinpath("candidate.json").read_text(encoding="utf-8"))
        baseline.update(schema_version=2, trial_id="repeat-private-one")
        candidate.update(schema_version=2, trial_id="repeat-private-one")
        left.write_text(json.dumps(baseline), encoding="utf-8")
        right.write_text(json.dumps(candidate), encoding="utf-8")
        matched = run(temp, "compare", str(left), str(right), "--format", "json")
        assert matched.returncode == 0 and matched.stdout == demo.stdout
        candidate["trial_id"] = "repeat-private-two"
        right.write_text(json.dumps(candidate), encoding="utf-8")
        mismatched = run(temp, "compare", str(left), str(right), "--format", "json")
        assert mismatched.returncode == 2 and not mismatched.stdout
        assert "incompatible repeat identity" in mismatched.stderr
        assert "repeat-private" not in mismatched.stderr


if __name__ == "__main__":
    main()
