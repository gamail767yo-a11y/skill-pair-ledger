# A pass-rate table and a paired outcome report are not the same thing

This reproducible comparison uses the project's checked-in
[Mixed synthetic fixture](../src/skillscore/fixtures/mixed/). Both arms are
invented records, not actual model or skill evaluation results. No agents,
API keys, benchmarks, or external packages are required.

## 1. Count goals across available records

One reasonable first look is to report the number of explicitly achieved
goals divided by the number of records actually received for each arm. For
this illustration, failed or unavailable outcomes do not contribute to the
numerator but remain in the denominator.

From a source checkout of [v0.2.1](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/tag/v0.2.1):

```sh
python3 - <<'PY'
import json
from pathlib import Path

directory = Path("src/skillscore/fixtures/mixed")
for arm in ("baseline", "candidate"):
    rows = json.loads((directory / f"{arm}.json").read_text())["cases"]
    wins = sum(row["goal"] is True for row in rows)
    print(f"{arm}: {wins}/{len(rows)} ({100 * wins / len(rows):.1f}%)")
PY
```

Observed on these fixtures:

```text
baseline: 6/9 (66.7%)
candidate: 3/9 (33.3%)
```

The count is correct for this definition. But it does not compare the same
nine cases in both arms, distinguish incompatible grading criteria, or expose
which pairs are actually comparable. It is also a goal-only metric: the
paired report's outcome definition includes completion and compatible test
evidence and is not an alternative way to calculate the same percentage.

## 2. Compare the records by matched case

```sh
PYTHONPATH=src python3 -m skillscore demo --fixture mixed --min-coverage 95
```

Observed with the public v0.2.1 CLI and Python 3 on this same dummy dataset:

| Observation | Result |
| --- | ---: |
| Union of case IDs | 10 |
| IDs present in both arms | 8 |
| Comparable pairs | 5 |
| Candidate wins / ties / baseline wins | 2 / 2 / 1 |
| Omitted pairs or single-arm cases | 5 |
| Exit from the 95% coverage gate | 1 (blocked) |

The omissions comprise one absent result in each arm, one unavailable
outcome, one criteria mismatch, and one incompatible test total. The report
makes these reasons visible before a reviewer tries to draw conclusions.

A matched comparison is not proof that a candidate is better. The fixture
demonstrates how unsafe it would be to conclude that a particular skill helps
or harms a model from this data. It provides descriptive evidence on comparable
pairs and blocks the requested minimum-coverage policy while keeping the
report available.

## Decide what to measure

- Use goal counts if your question is the fraction of received records with a
  recorded goal success, and explicitly state your denominator.
- Use paired evidence to examine changes on matching tasks and detect missing
  or incompatible observations.
- Predeclare the expected case IDs with the roster option when equal-count
  substitutions must not satisfy a coverage gate. See
  [the README](../README.md#pin-the-planned-case-roster).

The two summaries answer distinct questions; neither establishes statistical
significance, causation, real skill use, or performance on unseen tasks. This
is a synthetic functional demonstration, not a benchmark against live models
or a performance-speed comparison. The [independent reference arithmetic](comparison.md)
documents more verification details.
