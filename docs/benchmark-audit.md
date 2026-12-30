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
