# A repeat plan catches runs missing from both arms

This **source-checkout reference example** is for explicit schema-2
manifests from the development checkout. It is not a command in the
published v0.2.2 release, a benchmark runner or a statistical estimator.

Why check a plan? A [skill-creator user report](https://github.com/anthropics/skills/issues/1383#issuecomment-5832443708) describes an aggregate delta calculated from different case sets when one configuration was missing. A
[separate report](https://github.com/anthropics/claude-plugins-official/issues/3926)
describes an empty benchmark succeeding after run directories were omitted.
These are reports about another tool, not experiments performed by this
project. For its documented benchmark JSON, use this project's existing
[structural audit](benchmark-audit.md). The example below is for generic,
caller-prepared paired manifests and their predeclared repeats; it does
not fix either upstream issue or claim compatibility with an external
evaluation runner.

## Reproduce without an install or model call

All five input files are invented: the plan describes one dummy case in
two repeat IDs and the four separately recorded arms. Repeat 1 favors the
candidate; repeat 2 favors the baseline. That is not a measured model or
skill result. The point is to check coverage, not average the outcomes.

From the development source checkout (Python 3.11+):

```sh
PYTHONPATH=src python3 examples/check_repeat_plan.py \
  --plan docs/repeat-plan/plan.json \
  docs/repeat-plan/repeat-01-baseline.json \
  docs/repeat-plan/repeat-01-candidate.json \
  docs/repeat-plan/repeat-02-baseline.json \
  docs/repeat-plan/repeat-02-candidate.json
```

The example reports 2 planned, 2 completely comparable repeats, no missing
arms, and exits **0**.

Now pretend the second repeat was never recorded. Comparing the first
baseline and candidate alone still exits **0**, because an individual
comparison cannot know about a planned but entirely absent repeat:

```sh
PYTHONPATH=src python3 -m skillscore compare \
  docs/repeat-plan/repeat-01-baseline.json \
  docs/repeat-plan/repeat-01-candidate.json --format json
```

Keep the same original plan but supply only those two files:

```sh
PYTHONPATH=src python3 examples/check_repeat_plan.py \
  --plan docs/repeat-plan/plan.json \
  docs/repeat-plan/repeat-01-baseline.json \
  docs/repeat-plan/repeat-01-candidate.json
```

This emits an aggregate coverage report including `planned_trials: 2`,
`complete_trials: 1`, `missing_trials: 1` and `missing_arms: 2`;
it exits **1**. It never silently combines the available trial with an
unrelated baseline or candidate.

## Plan and interpretation

Create the independent plan **before** collecting results. Its version-1
keys are the existing roster keys (`schema_version`, `experiment_id`,
`provenance`, `environment`, `case_ids`) plus `trial_ids`. Use 1–32
unique repeat identifiers with the same printable identifier constraints
as the manifest. Each supplied arm must be a schema-2 manifest with
matching experiment, provenance, environment and one declared repeat ID.
The reference example accepts at most 64 explicitly named regular
manifest files; each file has the existing parser's 2 MiB/case-count
limits. It does not scan folders or infer a plan from filenames.

- Exit 0: exactly one baseline and one candidate for every planned
  repeat, with precisely the roster and all pairs comparable.
- Exit 1: missing arm or entire repeat, duplicate planned arm,
  unexpected repeat, or a paired repeat with incomplete membership or
  incomparable cases. The report keeps these counts separate; don't sum
  overlapping categories.
- Exit 2: invalid plan/manifest, unreadable file, legacy schema, or
  conflicting experiment metadata. No report is emitted.

A duplicate arm is not automatically selected, and input order has no
effect. The example calls the unchanged paired comparison for each
uniquely matched repeat but never emits or pools outcome counts or token
measurements. Read only the reports for repeats you intentionally compare.
The coverage report contains counts, not trial IDs, case IDs, paths,
criteria names or input strings. Aggregate data can still be sensitive.

A successful coverage gate does not establish that the agent actually
loaded a skill, that labels represent genuine independent trials,
that the grading scheme is valid, that the candidate won, or that its
outcomes differ with statistical significance. For live skill evaluation,
tools such as [NVIDIA SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator/blob/main/docs/reports.mdx)
offer distinct scoring, repeat and statistical analysis workflows. This
reference is only an offline completeness check of already recorded
matched evidence.

Tests execute the reference CLI and individual `compare` entry point:
```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_repeat_plan_example.py' -v
```
