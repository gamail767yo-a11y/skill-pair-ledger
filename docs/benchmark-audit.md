# Are all planned runs present?

The `audit` command checks the shape of **one existing local skill-creator
benchmark.json** against a **separate plan**. No agent, grading, network,
API key, file discovery, or execution of benchmark contents. This is not the
`compare` manifest schema and does not produce a winner or token-cost estimate.

From this checkout (Python 3.11+), run each command separately:

```sh
PYTHONPATH=src python3 -m skillscore audit docs/benchmark-audit/complete.json --plan docs/benchmark-audit/plan.json
PYTHONPATH=src python3 -m skillscore audit docs/benchmark-audit/incomplete.json --plan docs/benchmark-audit/plan.json
```

Both fixtures are synthetic. The first records both planned slots and exits 0.
The second records only the candidate, exits 1, and identifies the missing
baseline slot: eval 0, run 1. With this checkout installed the equivalent
command is `skill-pair-ledger audit benchmark.json --plan plan.json`.

## Freeze the plan from the original evals.json

If you already author skills with skill-creator, start from the saved
`evals/evals.json` **before running the evaluations**. Its public
[documented schema](https://github.com/anthropics/skills/blob/main/skills/skill-creator/references/schemas.md)
assigns an integer ID to every planned case. The local
[reference helper](../examples/freeze_skill_creator_plan.py) creates a
new audit plan from these IDs without copying prompts, expected outputs,
assertions or referenced file paths. It does not open those files, run a
skill, access models or verify outcomes. It is a source-checkout example
which reuses the existing audit validation (tested with the released
v0.2.2 package); it is not a new bundled CLI command.

### Try the missing-whole-case example

From the current source checkout, using Python 3.11+ in an isolated
virtual environment, install the [published v0.2.2 wheel](https://github.com/gamail767yo-a11y/skill-pair-ledger/releases/tag/v0.2.2)
you downloaded (verify its published SHA-256). If it is in your current
directory:

```sh
python -m pip install --no-index --no-deps skill_pair_ledger-0.2.2-py3-none-any.whl
```

Run these on the included [synthetic saved evals](benchmark-audit/planned-evals.json).
The baseline, candidate, and every planned repeat number are deliberate
choices. Use a new output filename; the helper refuses to overwrite it.

```sh
python -I examples/freeze_skill_creator_plan.py docs/benchmark-audit/planned-evals.json \
  --baseline without_skill --candidate with_skill --run-number 1 --output frozen-plan.json
python -I -m skillscore audit docs/benchmark-audit/complete.json --plan frozen-plan.json
```

The command exits **1**: 4 planned slots, 2 recorded rows, 2 missing slots
(both roles of case 2, run 1), even though the candidate for case 0 passed
every assertion. Auditing that same benchmark against the original one-case
plan instead exits 0. These are invented data, not model performance. The
actual released wheel's local CLI has been checked against both cases.

For your own file, substitute your original `evals.json`, explicit role
labels and repeat numbers; repeat `--run-number` for each expected repeat.
Keep the frozen plan separate from the later `benchmark.json`; do not
derive planned membership from observed rows. The helper accepts only one
explicit bounded local regular file as input, validates unique numeric
case IDs and the audit's slot limit, and writes only the newly named plan.
Its numeric IDs may still describe a private evaluation; review before
sharing. On failure do not use an incomplete newly created plan. The
helper cannot establish that a plan was saved before a run or that the
reported results are authentic.

## Plan and supported format

Write the plan **before** the experiments. A list reconstructed from observed
rows cannot detect a case missing on both sides. The exact v1 plan keys are:

```json
{"schema_version":1,"baseline":"without_skill","candidate":"with_skill","eval_ids":[0,2],"run_numbers":[1,2]}
```

The example expects 8 distinct rows: two cases, two explicit roles, and two
run numbers. Identifiers in each list must be distinct integers; cases may
start at 0, repeat numbers at 1. Two conventional baseline labels
(`without_skill`, `old_skill`) and two candidate labels (`with_skill`,
`new_skill`) are supported. Specify one label per role; reversed or custom
plan labels fail. The tool never picks roles alphabetically or guesses by
scores. The plan uses the same repeats for every case and both roles.

The external JSON subset follows [skill-creator's documented report](https://github.com/anthropics/skills/blob/main/skills/skill-creator/references/schemas.md):
each element of `runs` needs integer `eval_id`, integer `run_number`, string
`configuration`, and `result` with non-negative integer `passed`, `failed`,
`total` (passed + failed must equal total). Row order does not matter.
Other fields can be present but do not establish evidence: summaries, pass
rates, model labels and self-declared run counts are not used. There is no
deduplication, automatic schema detection, or import of grading folders.
Prefer stripped exports: the JSON is decoded locally; free text is never
printed, used for scoring or followed as a file path. No other artifacts
are opened. Each explicit file must be regular, non-symlink, UTF-8, at most
2 MiB and 16 JSON nesting levels. Up to 8,192 slots/rows.

## Interpreting the exit code

| Exit | Meaning |
| --- | --- |
| 0 | Every planned slot has exactly one row with at least one assertion recorded. All assertions can have failed. |
| 1 | The JSON was understood but coverage was incomplete or untrustworthy: missing slot, extra case/repeat, duplicate, unknown role in a row, or zero assertions. |
| 2 | Invalid arguments/plan, unreadable, oversized, or malformed input. No partial result is printed. |

JSON output contains counts and up to eight missing examples using numeric
case IDs, role names assigned by the plan, and run numbers. Unexpected rows,
duplicates and rows with zero assertions may overlap: do not sum the counts.
In the current development checkout, a report write/flush failure also exits 2;
discard any partial stdout rather than treating it as a coverage result.

A missing or changed role *label* is detectable; a producer that swaps the
underlying outcomes while keeping valid labels cannot be detected. Completeness
does not prove shared seeds, identical criteria, authentic measurements, fair
test design, successful tasks, model identity, or a statistically significant effect.

## Optional assertion-count check (development checkout only)

A complete set of rows can still record different numbers of assertions.
For example, baseline 5/5 and candidate 1/1 both have a 100% pass rate,
but comparing them without noticing the different denominators is risky.
The upstream [grader guide](https://github.com/anthropics/skills/blob/main/skills/skill-creator/agents/grader.md)
asks graders to use a consistent standard for each expectation.

```sh
PYTHONPATH=src python3 -m skillscore audit docs/benchmark-audit/count-mismatch.json --plan docs/benchmark-audit/plan.json --require-matched-assertion-counts
```

The synthetic example has two uniquely matched rows and complete coverage,
but exits 1: one planned pair has totals 5 and 1. Without the flag the
same file exits 0 and the existing report is unchanged. The additional
`assertion_count_check` object reports planned, compared, unavailable and
mismatched pairs, plus up to eight sorted mismatch examples (numeric case
and repeat IDs, baseline/candidate totals). A pair is compared only when
both planned roles have exactly one row and both totals are positive.
Missing, duplicated or zero-assertion pairs are unavailable instead of
being counted as an agreement or mismatch. Unplanned rows never form
pairs, and the original coverage rules still apply. Exit 0 with the flag
requires both complete coverage and every planned pair's counts to match.

Equal counts do not establish identical assertions, authentic grading,
identical seeds, or a fair comparison. This compares **counts only**, not
outcomes or assertion text. It does not run evals or follow referenced files.
The published stable v0.2.2 and v0.3.0rc1 packages predate this flag.
