# Skill Pair Ledger

**[▶ Watch the original v0.2.0 walkthrough (MP4)](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/download/v0.2.0/skill-pair-ledger-motion.mp4)**

[**Try the no-install proof demo**](https://gamail767yo-a11y.github.io/skill-pair-ledger/) · [**Download the latest stable release**](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/latest)

For opt-in repeat identity checks, see the [v0.3.0rc1 prerelease](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/tag/v0.3.0rc1). Stable remains v0.2.2.

**Compare recorded skill-on and skill-off results without rerunning the agent.**

Skill Pair Ledger is a small, local Python CLI for checking how an agent skill changed an already recorded set of matched trials. A paired report makes improvements, regressions and results that stayed the same visible, rather than letting a single pass-rate number hide the changes.

It does not launch agents, execute Skill contents, call a model or model judge, evaluate task outputs, or read transcripts or credentials. Inputs must be outcomes or measurements from a separate run that you choose to supply. The bundled demonstration is invented data, not a result for a real skill, model, benchmark suite or harness.

[Worked example: Ten case IDs, only five fair comparisons](docs/field-note.md)

**Check an existing skill-creator benchmark:** [audit planned cases, roles and repeats](docs/benchmark-audit.md) without rerunning a model. The command is included in the [published v0.2.2 release](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/tag/v0.2.2). It is also available in the development checkout. See [release notes](#release-notes-v022). [Freeze the planned IDs directly from the saved skill-creator evals.json](docs/benchmark-audit.md#freeze-the-plan-from-the-original-evalsjson).

## See the difference in one minute

**Same synthetic paired records, different CI result:** five of ten cases are comparable. A report alone is not enough to pass a coverage requirement. v0.2 can enforce an explicit threshold while preserving every aggregate finding.

| Before (report only) | After (95% minimum coverage) |
| --- | --- |
| 5/10 comparable, 2 candidate wins, 2 ties, 1 baseline win | Same evidence, still 5/10 comparable |
| Exit **0** | Exit **1**; CI can detect inadequate coverage |

```sh
git clone https://github.com/gamail767yo-a11y/skill-pair-ledger.git
cd skill-pair-ledger
PYTHONPATH=src python3 -m skillscore demo --fixture mixed
PYTHONPATH=src python3 -m skillscore demo --fixture mixed --min-coverage 95
```

The second command prints the full report and exits 1 (as intended). No packages, agents, keys, or model calls are needed after you have the checkout and Python 3.11+. The inputs are invented, not measured agent results. See [fixture notes](docs/fixtures.md), [how the v0.2 gate differs](docs/updates-0.2.md), and [the exact paired inputs](src/skillscore/fixtures/mixed/).

**Help improve it:** try the [expected-case roster contributed in PR #3](https://github.com/gamail767yo-a11y/skill-pair-ledger/pull/3) or [audit a benchmark](docs/benchmark-audit.md). If you tested it, [report what happened](https://github.com/gamail767yo-a11y/skill-pair-ledger/issues) with the release or commit, OS, Python version and expected versus observed behavior; discuss [independent repeated paired trials in issue #4](https://github.com/gamail767yo-a11y/skill-pair-ledger/issues/4). Share only minimal dummy manifests, not private evaluations.

[Compare raw goal-success percentages with matched outcomes](docs/pass-rate-vs-paired.md) on the same synthetic records.

## Try it without installing anything

From the extracted source folder, use Python 3.11 or newer:

```sh
PYTHONPATH=src python3 -m skillscore demo
```

The command reads two embedded synthetic records and prints a text report.
It uses only the standard library. To see partial coverage and the offline,
self-contained HTML report:

```sh
PYTHONPATH=src python3 -m skillscore demo --fixture mixed --format html > ledger-demo.html
```

Open `ledger-demo.html` locally. The [fixture notes](docs/fixtures.md) explain
which outcomes and token totals to expect.

**Windows PowerShell (64-bit Python 3.11 or 3.12):** the source checkout also supports this no-install demonstration. In a new PowerShell window, use the tested development revision:

```powershell
git clone https://github.com/gamail767yo-a11y/skill-pair-ledger.git
Set-Location skill-pair-ledger
git checkout --detach 9c7ee714a1ac3d70ab2d2c778f8a2eee85ad020d
$env:PYTHONPATH = 'src'
python -m skillscore demo
python -m unittest discover -s tests
```

[Native Windows CI](https://github.com/gamail767yo-a11y/skill-pair-ledger/actions/runs/51568203826) ran the source demo and suite on both Python versions. Each ran 176 tests with 175 passing and one POSIX-only FIFO test skipped. It also built and installed a fresh wheel in a clean Windows virtual environment; the installed `.exe` entry point passed the JSON coverage gate and HTML smoke checks. The UTF-8 redirected-output fix is newer than the published v0.2.2 tag. The CI-built wheel is not the same file as the published wheel, so this is Windows evidence for the checked source and rebuilt wheel, not a verification of the old downloadable wheel.

If you already use
[uv](https://docs.astral.sh/uv/), the equivalent offline source command is:

```sh
PYTHONPATH=src uv run --offline --no-project --no-python-downloads python -m skillscore demo
```

### Opt-in prerelease: 0.3.0rc1

[v0.3.0rc1 on GitHub](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/tag/v0.3.0rc1)
is a published release candidate, pinned to source commit
`33a567302b5dfb20465d5d5597af70e8c7f32dbe`. Stable remains v0.2.2.
Changes in the candidate since v0.2.2:

- Opt-in manifest schema 2 detects mismatched declared repeat identities before comparison. See [repeat identity](#keep-independent-repeats-from-being-accidentally-paired).
- Redirected reports use UTF-8; native Windows Python 3.11/3.12 source, rebuilt-wheel and exact published-wheel checks passed.
- Legacy manifest schema 1 and report shapes remain unchanged.

To try the candidate without replacing a stable installation, download the wheel,
source archive and `SHA256SUMS` from the prerelease page into a new empty
directory. On Linux with Python 3.11 or newer, verify both archives before
installing the wheel in a new isolated environment:

```sh
sha256sum -c SHA256SUMS && \
  python3 -m venv .venv-rc && \
  .venv-rc/bin/python -m pip install --no-index --no-deps ./skill_pair_ledger-0.3.0rc1-py3-none-any.whl && \
  .venv-rc/bin/skill-pair-ledger --version && \
  .venv-rc/bin/skill-pair-ledger demo --fixture mixed
```

Expected version: `0.3.0rc1`. Stop if either checksum fails. The
[release notes](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/tag/v0.3.0rc1)
link the native Windows and Linux checks and explain PowerShell checksum
verification. macOS was not tested. The demo is synthetic; no pooling,
statistical significance, proof of actual skill use, PyPI or Homebrew
prerelease publication is claimed. Newer development checkout changes are not
included in these pinned release assets, even if the checkout reports the same version.

### Release notes: v0.2.2

- Audit planned cases, explicit role labels and repeats in a supplied skill-creator benchmark, with bounded local JSON parsing. The audit checks coverage, not task success or authentic model performance.
- Retain offline comparison and the documented matched-case safeguards; no runtime dependency or model call is added.
- Include reproducible synthetic audit fixtures in the source package.

### Optional install and your own records

```sh
python3 -m pip install .
skill-pair-ledger demo
skill-pair-ledger compare baseline.json candidate.json --format json
```

That installs from this extracted source tree, not an online registry. The [v0.2.2 GitHub release](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/tag/v0.2.2) also provides a universal Python wheel and source distribution, with SHA-256 checksums; its release verification covers Linux. The Homebrew formula is still pinned to v0.2.1. Use
a virtual environment if you do not want to change your default Python
environment. The install's build backend may require its packages; the
zero-install source command above does not.

Exit **0** means a valid report with no requested gate failure, even when
the candidate lost. Exit **1** means a requested coverage or roster gate failed;
stdout still contains the full report. Exit **2** means invalid input,
conflicting experiment metadata, or another comparison setup error.
In the current development checkout, a report write/flush failure also exits 2;
discard any partial stdout rather than treating it as a coverage verdict.
Choose `--format text`, `json`, or `html`; reports go to stdout.

### Prevent a partial comparison from passing CI

```sh
skill-pair-ledger compare baseline.json candidate.json --format json \
  --min-coverage 95 --expected-cases 100 > ledger.json
```

The gate uses comparable pairs divided by the observed union of case IDs.
`--expected-cases` optionally declares a larger planned count, so missing
records in both arms are not silently lost from the denominator. It must be
used with `--min-coverage` and cannot be smaller than the observed union.
The flag accepts whole percentages 1–100, uses exact arithmetic, and
does not pass a zero-case comparison. It does not demand that the candidate
win, verify the planned roster by ID, or establish statistical significance.
See [maintainer reports, the comparison and remaining gaps](docs/updates-0.2.md).

### Pin the planned case roster

For an ID-level gate, use an explicitly supplied `--roster FILE` when
comparing local manifests. The roster must be decided independently of the
observed run IDs, so equal-count substitutions cannot satisfy the gate.
For a reproducible **synthetic** example from this repository:

```sh
python3 - <<'PYTHON'
import json
from pathlib import Path
source = Path("src/skillscore/fixtures/improves/baseline.json")
fixture = json.loads(source.read_text())
roster = {k: fixture[k] for k in ("schema_version", "experiment_id", "provenance", "environment")}
roster["case_ids"] = [case["id"] for case in fixture["cases"]]
Path("roster.json").write_text(json.dumps(roster), encoding="utf-8")
PYTHON
PYTHONPATH=src python3 -m skillscore compare \
  src/skillscore/fixtures/improves/baseline.json \
  src/skillscore/fixtures/improves/candidate.json --roster roster.json --format json
```

The version-1 roster schema consists of exactly these fields:

| Field | Required value |
| --- | --- |
| `schema_version` | Integer 1. |
| `experiment_id`, `provenance`, `environment` | Exactly match both run manifests. |
| `case_ids` | Nonempty list of up to 4,096 unique, printable stable IDs, each 1–128 characters and without edge whitespace. IDs are compared exactly. |

The same 2 MiB file limit, strict JSON validation and explicit regular-file
reader apply to the roster. No roster files are discovered automatically.
With a roster, every planned ID must be present in **both** arms and
neither arm may contain unexpected IDs. By default all planned pairs must
also be comparable; use `--min-coverage 95` to relax only comparability,
not membership. `--expected-cases` cannot be combined with `--roster`.
A malformed roster or incompatible metadata exits 2 without a report;
a valid but unmet membership or coverage gate exits 1 with the full report.
The optional `roster` report section contains only `planned`, `missing`
(planned IDs absent from one or both arms), and `unexpected` (unique
unplanned IDs in either arm). The observed outcome and usage counts are
still reported unchanged for diagnosis; substituted pairs may appear in
those observations but can never pass the roster gate. No identifiers
appear in the report. Without `--roster`, CLI behavior and report shape
are unchanged. A matching roster does not prove that an agent used a skill.

### Manifest shape

Use the bundled [baseline](src/skillscore/fixtures/mixed/baseline.json) and
[candidate](src/skillscore/fixtures/mixed/candidate.json) as templates.
Identify only the records you want to compare; do not put prompts,
credentials, paths or logs in them.

| Field | What to record |
| --- | --- |
| `schema_version`, `experiment_id` | Version `1` and one shared experiment label. |
| `variant`, `provenance` | `baseline` then `candidate`, and the same `synthetic` or `observed` label on both. |
| `environment` | Identical `model`, `runtime`, `suite_revision` and `settings_id` strings. |
| Each `cases` entry | A unique `id`, `criteria_id`, and `status` of `completed`, `failed`, or `unavailable`. A completed row requires a boolean `goal`; otherwise use `null`. |
| `tests`, `usage` on each row | `null` or integer `passed`/`total` counts; `null` or integer `input_tokens`/`output_tokens` counts. |

Use regular UTF-8 JSON files up to 2 MiB and 4,096 cases each. The report
aggregates results and does not expose case IDs, validation input or file
paths. Aggregate measurements may still describe a private experiment;
review a report before sharing.

<a id="keep-independent-repeats-from-being-accidentally-paired-development-checkout-only"></a>

### Keep independent repeats from being accidentally paired

When running the same cases multiple times, decide each repeat identifier in advance.
In the published v0.3.0rc1 prerelease and the development checkout, manifest schema **2** has the same exact fields as
v1 plus one required top-level `trial_id`, a printable identifier of 1–128
characters. Both arms of one repeat must declare schema 2 and the exact same
`trial_id`. A mismatched or missing identifier, or a v1/v2 mixture, exits **2**
with no report or input labels. The comparison report has the existing schema
and does not print repeat identifiers. Legacy schema 1 remains unchanged.

For example, add `"schema_version": 2, "trial_id": "repeat-01"` (as a
replacement for the existing `schema_version` and a new key) to both
manifests for the independently planned first repeat. Keep `repeat-02` in
its own baseline and candidate files, then run `compare` separately per
repeat. Do not concatenate the manifests or rerun only one arm under a
previous identifier. You can reuse the experiment’s v1 roster to check case
membership in every repeat. The stable v0.2.2 release does **not**
support schema 2.

This check prevents mismatched declared repeats; it does not prove the
labels are authentic, account for an entirely missing repeat, pool trials,
or estimate statistical significance. For planned repeat-slot coverage in
a skill-creator export, use the separate [audit command](docs/benchmark-audit.md).
Try the [checked repeat-plan reference](docs/repeat-plan.md) for generic
schema-2 manifests: it detects an entire missing repeat, not just a
mismatch between two supplied arms. It is a source-checkout example,
not a packaged command. Generic repeat handling remains
[open work](https://github.com/gamail767yo-a11y/skill-pair-ledger/issues/4).

## Interpret the comparison

- Supply one baseline and one candidate manifest from the same experiment.
  Versions/settings, case IDs and evaluation criteria should be fixed by
  your experiment; matching labels are not proof that your external runs
  were randomized, reproducible or equivalent.
- Case IDs pair the records. The report separates comparable pairs from
  one-sided cases, unavailable results and incompatible criteria/test totals.
- For comparable pairs, completed execution wins over failed execution.
  Between completed cases, the tool compares an explicit goal result first,
  then passed tests when the two totals agree. Otherwise it records a tie.
  A tie means the supplied evidence did not order the pair, not that the
  outputs are equivalent. A completion win may still have missed the goal.
- Token totals compare only the subset of comparable pairs where both arms
  supply usage. Missing usage is not zero, token savings do not mean billed
  savings, and token use does not alter the outcome verdict. No significance,
  prices, or quality of an artifact are inferred.

Run the tests with
`PYTHONPATH=src python3 -m unittest discover -s tests`.

## Related projects and motivation

- The [open-source SkillsBench framework](https://github.com/benchflow-ai/skillsbench) executes evaluations on curated tasks with and without skills.
- [RELAI's December 17, 2026 evaluation](https://relai.ai/blog/1-2m-github-stars-6-skills-most-made-claude-code-codex-and-antigravity-worse) reported fewer merge-ready fixes in 18 of its 24 skill-agent configurations on 15 selected bug fixes. The [December 1 skill-uptake study](https://arxiv.org/abs/2612.01715) also reported both improvements and regressions. These are scoped experiments by their authors, not universal results or measurements by Skill Pair Ledger.
- [SkillBench](https://github.com/helloJamest/SkillBench) and [agent-eval-loop](https://github.com/relai-ai/agent-eval-loop) are existing frameworks that can evaluate agent runs. Skill Pair Ledger is narrower: it reads and compares already recorded pairs offline. It is not a replacement for a benchmark harness, and no runtime, accuracy, or overall superiority comparison with those tools has been measured.

[MIT License](LICENSE).
