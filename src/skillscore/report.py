"""Privacy-limited presentation of paired evaluation counts, without provider calls."""

from html import escape
import json

COVERAGE_FIELDS = (
    "union", "matched", "comparable", "unavailable", "criteria_mismatch",
    "test_total_mismatch", "baseline_only", "candidate_only",
)
RESULT_FIELDS = ("candidate_wins", "ties", "baseline_wins")
USAGE_FIELDS = (
    "baseline_input_tokens", "baseline_output_tokens", "candidate_input_tokens",
    "candidate_output_tokens", "delta_total_tokens",
)

PAIR_NOTE = (
    "Only comparable pairs count toward the outcomes. Single-condition cases, unavailable results, "
    "and changed criteria or test totals do not become losses or wins. A tie is not proof of equality."
)
TOKEN_NOTE = (
    "Token counts are recorded observations for comparable pairs with counts on both sides. "
    "They are not billing estimates or evidence about unrecorded cases."
)
CAUTION = (
    "Descriptive comparison only. These results do not establish statistical significance, "
    "cause, or which condition would work better on new tasks."
)
PRIVACY = "This report omits original case identifiers, input text, file paths and provider metadata."

OUTCOMES = (
    ("candidate_wins", "Candidate wins", "candidate"),
    ("ties", "Ties", "tie"),
    ("baseline_wins", "Baseline wins", "baseline"),
)
COVERAGE = (
    ("union", "Unique cases across both conditions"),
    ("matched", "Cases present in both conditions"),
    ("comparable", "Comparable outcome pairs"),
    ("unavailable", "Unavailable outcome"),
    ("criteria_mismatch", "Criteria mismatch"),
    ("test_total_mismatch", "Different test totals"),
    ("baseline_only", "Baseline only"),
    ("candidate_only", "Candidate only"),
)
EVIDENCE = (
    ("goal", "Explicit goal on both arms"),
    ("tests", "Compatible test totals on both arms"),
)


ROSTER = (
    ("planned", "Planned cases"),
    ("missing", "Planned cases missing from either condition"),
    ("unexpected", "Unexpected cases across either condition"),
)


def _section(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("invalid report section")
    return value


def _counter(value: object, *, signed: bool = False) -> int:
    if type(value) is not int or (not signed and value < 0):
        raise ValueError("invalid report counter")
    if not -(2**63) <= value < 2**63:
        raise ValueError("report counter out of range")
    return value


def sanitize(report: dict) -> dict:
    """Project onto known fields only; unexpected text never reaches an output format."""
    root = _section(report)
    if type(root.get("schema_version")) is not int or root["schema_version"] != 1:
        raise ValueError("unsupported report schema")
    provenance = root.get("provenance")
    if not isinstance(provenance, str) or provenance not in ("synthetic", "observed"):
        raise ValueError("unsupported report provenance")
    raw_coverage = _section(root.get("coverage"))
    raw_results = _section(root.get("results"))
    raw_usage = _section(root.get("usage"))
    coverage = {key: _counter(raw_coverage.get(key)) for key in COVERAGE_FIELDS}
    results = {key: _counter(raw_results.get(key)) for key in RESULT_FIELDS}
    pairs = _counter(raw_usage.get("paired_cases"))
    if (
        coverage["matched"] + coverage["baseline_only"] + coverage["candidate_only"] != coverage["union"]
        or sum(coverage[key] for key in ("comparable", "unavailable", "criteria_mismatch", "test_total_mismatch")) != coverage["matched"]
        or pairs > coverage["comparable"]
        or sum(results.values()) != coverage["comparable"]
    ):
        raise ValueError("inconsistent report counts")
    usage = {"paired_cases": pairs}
    for key in USAGE_FIELDS:
        value = raw_usage.get(key)
        if pairs == 0:
            if value is not None:
                raise ValueError("usage without paired observations")
            usage[key] = None
        else:
            usage[key] = _counter(value, signed=key == "delta_total_tokens")
    if pairs:
        baseline = usage["baseline_input_tokens"] + usage["baseline_output_tokens"]
        candidate = usage["candidate_input_tokens"] + usage["candidate_output_tokens"]
        if usage["delta_total_tokens"] != candidate - baseline:
            raise ValueError("inconsistent token delta")
    safe = {
        "schema_version": 1, "provenance": provenance, "coverage": coverage,
        "results": results, "usage": usage,
    }
    if "evidence" in root:
        raw_evidence = _section(root["evidence"])
        evidence = {}
        for key, _ in EVIDENCE:
            raw_counts = _section(raw_evidence.get(key))
            observed = _counter(raw_counts.get("observed_pairs"))
            comparable = _counter(raw_counts.get("comparable_pairs"))
            if observed > comparable or comparable != coverage["comparable"]:
                raise ValueError("inconsistent outcome evidence counts")
            evidence[key] = {"observed_pairs": observed, "comparable_pairs": comparable}
        safe["evidence"] = evidence
    if "roster" in root:
        raw_roster = _section(root["roster"])
        roster = {key: _counter(raw_roster.get(key)) for key in ("planned", "missing", "unexpected")}
        if (
            not 1 <= roster["planned"] <= 4096
            or roster["missing"] > roster["planned"]
            or roster["unexpected"] > coverage["union"]
            or not roster["planned"] - roster["missing"] <= coverage["union"] - roster["unexpected"] <= roster["planned"]
            or roster["planned"] - roster["missing"] > coverage["matched"]
        ):
            raise ValueError("inconsistent roster counts")
        safe["roster"] = roster
    return safe


def _dataset(provenance: str) -> str:
    return "Synthetic example" if provenance == "synthetic" else "Provided observations"


def _human(n: int) -> str:
    return format(n, ",")


def _evidence_rows(evidence: dict) -> list[tuple[str, str]]:
    rows = []
    for key, label in EVIDENCE:
        counts = evidence[key]
        observed = _human(counts["observed_pairs"])
        comparable = _human(counts["comparable_pairs"])
        rows.append((label, f"{observed} of {comparable} comparable pairs"))
    return rows


def _signed(n: int) -> str:
    return format(n, "+,") if n else "0"


def _stat(label: str, value: str) -> str:
    return '<div class="stat"><dt>' + escape(label) + '</dt><dd>' + escape(value) + '</dd></div>'


def _pct(part: int, full: int) -> str:
    amount = part * 10_000 // full if full else 0
    return f"{amount // 100}.{amount % 100:02d}"


def _render_text(data: dict) -> str:
    coverage, results, usage = data["coverage"], data["results"], data["usage"]
    lines = [
        f"Skill Pair Ledger | {_dataset(data['provenance'])}", "",
        f"Comparable pairs: {_human(coverage['comparable'])} of {_human(coverage['union'])} cases.",
        f"Omitted from outcome comparison: {_human(coverage['union'] - coverage['comparable'])}.",
        "A = baseline, B = candidate.",
        "",
        "Recorded outcomes",
    ]
    lines.extend(f"  {label}: {_human(results[key])}" for key, label, _ in OUTCOMES)
    lines.extend(("", "Pair coverage"))
    lines.extend(f"  {label}: {_human(coverage[key])}" for key, label in COVERAGE)
    if "evidence" in data:
        lines.extend(("", "Outcome evidence coverage"))
        lines.extend(f"  {label}: {value}" for label, value in _evidence_rows(data["evidence"]))
    if "roster" in data:
        lines.extend(("", "Planned case roster"))
        lines.extend(f"  {label}: {_human(data['roster'][key])}" for key, label in ROSTER)
    lines.extend((PAIR_NOTE, "", "Recorded token usage", f"  Pairs with usage on both sides: {_human(usage['paired_cases'])}"))
    if usage["paired_cases"]:
        for arm in ("baseline", "candidate"):
            prompt = _human(usage[f"{arm}_input_tokens"])
            completion = _human(usage[f"{arm}_output_tokens"])
            lines.append(f"  {arm.capitalize()}: {prompt} input / {completion} output tokens")
        lines.append(f"  Difference (candidate − baseline): {_signed(usage['delta_total_tokens'])} tokens.")
    else:
        lines.append("  Not available; no paired token observations.")
    lines.extend((TOKEN_NOTE, "", CAUTION, PRIVACY))
    return "\n".join(lines) + "\n"


STYLE = """
:root{color-scheme:light;--bg:#edf0f4;--paper:#fffefa;--ink:#182638;--muted:#465a72;--line:#d4dce5;--baseline:#7394bc;--tie:#c7ccd7;--candidate:#468b6d;--input:#567aa5;--output:#82aa9e;font:16px/1.5 system-ui,-apple-system,sans-serif;color:var(--ink);background:var(--bg)}
*{box-sizing:border-box}body{margin:0}main{max-width:1160px;margin:auto;padding:27px 20px}.hero{border-radius:22px;background:radial-gradient(ellipse at 100% 0,#435c64,transparent 70%),#20344d;color:#f0f7ff;padding:clamp(18px,4vw,41px)}.hero h1{margin:.16em 0 .22em;font-size:clamp(2rem,7vw,4.3rem);line-height:1.03;letter-spacing:-.065em}.hero p:not(.eyebrow){margin:.45em 0;color:#d6e6f0;max-width:61ch}
.eyebrow{font:740 .72rem/1.3 ui-monospace,SFMono-Regular,monospace;letter-spacing:.13em;text-transform:uppercase;margin:0;color:var(--muted)}.hero .eyebrow{color:#b0e5d9}.badge{display:inline-block;margin:.35em .3em .12em 0;padding:4px 8px;border:1px solid #82a09b;background:#30495d;border-radius:999px;color:#f4fafc;font-size:.8rem}
.dashboard{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1fr);gap:11px;margin-top:14px}.panel{border:1px solid var(--line);background:var(--paper);border-radius:16px;padding:15px 18px;min-width:0}.panel h2{font-size:1.28rem;letter-spacing:-.026em;margin:0 0 .45em}.panel p{margin:.48em 0}.wide{grid-column:1/-1}.hint{color:var(--muted);font-size:.85rem}.big{font-weight:760;font-size:clamp(1.45rem,4vw,2.1rem);letter-spacing:-.031em}.stat{display:flex;align-items:baseline;justify-content:space-between;gap:14px;border-top:1px solid var(--line);padding:.38em 0;font-size:.88rem}.stat dt{color:var(--muted)}.stat dd{font-weight:690;margin:0;text-align:right;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}dl{margin:.7em 0 0}
.bar{display:flex;width:100%;height:13px;overflow:hidden;border-radius:7px;background:#e8edf1;margin:.7em 0}.bar span{display:block;flex:none}.bar .candidate{background:var(--candidate)}.bar .baseline{background:var(--baseline)}.bar .tie{background:var(--tie)}.bar .input{background:var(--input)}.bar .output{background:var(--output)}.token-row{display:grid;grid-template-columns:9em minmax(0,1fr);gap:7px;align-items:center}.token-row p{margin:0;font-size:.86rem}.token-row .bar{margin:.34em 0}.token-label{font-weight:650}.empty{border:1px dashed #a1aeb9;border-radius:8px;padding:6px 9px}.facts{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:18px}.sign{color:#254c48;font-weight:680}
footer{border-top:1px solid var(--line);margin:14px 0 0;padding:8px 0;color:var(--muted);font-size:.85rem}footer p{margin:.28em 0}@media(max-width:680px){main{padding:12px}.dashboard,.facts{grid-template-columns:1fr}.panel{padding:12px}.token-row{grid-template-columns:7em minmax(0,1fr)}}
"""


def _render_html(data: dict) -> str:
    coverage, results, usage = data["coverage"], data["results"], data["usage"]
    comparable = coverage["comparable"]
    outcome_widths = "".join(
        f'<span class="{css}" style="width:{_pct(results[key], comparable)}%"></span>'
        for key, _, css in OUTCOMES if results[key]
    )
    outcome_rows = "".join(_stat(label, _human(results[key])) for key, label, _ in OUTCOMES)
    coverage_rows = "".join(_stat(label, _human(coverage[key])) for key, label in COVERAGE)

    if usage["paired_cases"]:
        total_b = usage["baseline_input_tokens"] + usage["baseline_output_tokens"]
        total_c = usage["candidate_input_tokens"] + usage["candidate_output_tokens"]
        maximum = max(total_b, total_c)
        token_rows = []
        for arm, title, total in (
            ("baseline", "A · Baseline", total_b), ("candidate", "B · Candidate", total_c)
        ):
            prompt = usage[f"{arm}_input_tokens"]
            completion = usage[f"{arm}_output_tokens"]
            token_rows.append(
                f'<div class="token-row"><p class="token-label">{title}</p>'
                f'<div class="bar" aria-hidden="true"><span class="input" style="width:{_pct(prompt, maximum)}%"></span>'
                f'<span class="output" style="width:{_pct(completion, maximum)}%"></span></div></div>'
                f'<p class="hint">{_human(prompt)} input + {_human(completion)} output = {_human(total)} tokens</p>'
            )
        token_layout = "".join(token_rows)
        token_layout += '<p class="sign">Difference (candidate − baseline): ' + _signed(usage["delta_total_tokens"]) + ' tokens</p>'
    else:
        token_layout = '<p class="empty">Not available; no paired token observations.</p>'

    evidence_panel = ""
    if "evidence" in data:
        rows = "".join(_stat(label, value) for label, value in _evidence_rows(data["evidence"]))
        evidence_panel = (
            '<section class="panel wide" aria-labelledby="evidence"><h2 id="evidence">'
            'Outcome evidence coverage</h2><dl class="facts">' + rows + '</dl></section>'
        )

    roster_panel = ""
    if "roster" in data:
        rows = "".join(_stat(label, _human(data["roster"][key])) for key, label in ROSTER)
        roster_panel = (
            '<section class="panel wide" aria-labelledby="roster"><h2 id="roster">'
            'Planned case roster</h2><dl class="facts">' + rows + '</dl></section>'
        )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Skill Pair Ledger | Paired evaluation report</title><style>{STYLE}</style></head><body><main>
<header class="hero"><p class="eyebrow">Local report / Paired observations</p><h1>Skill Pair Ledger</h1>
<p>See how often the candidate and baseline differ on comparable pairs, and which observations were left out.</p>
<span class="badge">{_dataset(data['provenance'])}</span><span class="badge">A · Baseline / B · Candidate</span></header>
<div class="dashboard">
<section class="panel" aria-labelledby="outcomes"><h2 id="outcomes">Recorded outcomes</h2>
<p class="big">{_human(comparable)} comparable pairs</p>
<p class="hint">{_human(coverage['union'] - comparable)} cases omitted from this comparison.</p>
<div class="bar" aria-hidden="true">{outcome_widths}</div>
<dl>{outcome_rows}</dl>
<p class="hint">{PAIR_NOTE}</p></section>
<section class="panel" aria-labelledby="tokens"><h2 id="tokens">Recorded tokens</h2>
<p class="hint">Pairs with usage on both sides: <strong>{_human(usage['paired_cases'])}</strong></p>
{token_layout}<p class="hint">{TOKEN_NOTE}</p></section>
<section class="panel wide" aria-labelledby="coverage"><h2 id="coverage">Pair coverage</h2>
<dl class="facts">{coverage_rows}</dl></section>{evidence_panel}{roster_panel}
</div><footer><p>{CAUTION}</p><p>{PRIVACY}</p></footer>
</main></body></html>
"""


def render(report: dict, format: str) -> str:
    """Render only numeric paired summaries and a validated provenance enum."""
    if format not in ("text", "json", "html"):
        raise ValueError("unsupported report format")
    safe = sanitize(report)
    if format == "json":
        return json.dumps(safe, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if format == "text":
        return _render_text(safe)
    return _render_html(safe)

