"""Explicit file inputs and packaged synthetic demos; no runner or network I/O."""
import argparse
from importlib import resources
from io import TextIOWrapper
import os
from pathlib import Path
import sys
from typing import Sequence

from . import __version__
from .model import load_manifest, load_roster, parse_manifest
from .paired import RepeatIdentityError, pair
from .report import render

FORMATS = ("text", "json", "html")
DEMOS = ("improves", "mixed")
PROGRAM = "skill-pair-ledger"


class _UsageError(Exception):
    """Arguments may contain private paths; never echo parser errors."""


class _PrivateParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise _UsageError from None


def _integer_between(lower: int, upper: int):
    def validate(raw: str) -> int:
        if not raw.isascii() or not raw.isdecimal() or len(raw) > len(str(upper)):
            raise argparse.ArgumentTypeError("expected a bounded non-negative integer")
        value = int(raw)
        if not lower <= value <= upper:
            raise argparse.ArgumentTypeError("integer exceeds allowed range")
        return value
    return validate


def _coverage_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--min-coverage", type=_integer_between(1, 100), metavar="PERCENT",
                        help="fail when comparable pairs cover less than 1–100% of the case count")
    parser.add_argument("--expected-cases", type=_integer_between(1, 8192), metavar="COUNT",
                        help="use this planned count instead of the observed union for the coverage gate")


def _options() -> argparse.ArgumentParser:
    parser = _PrivateParser(
        prog=PROGRAM,
        allow_abbrev=False,
        description="Compare paired supplied outcomes offline. No agent runs or scoring API.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {__version__}")
    commands = parser.add_subparsers(dest="action", required=True, parser_class=_PrivateParser)
    compare = commands.add_parser(
        "compare", allow_abbrev=False, help="compare two explicit local JSON manifests"
    )
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.add_argument("--format", choices=FORMATS, default="text")
    _coverage_flags(compare)
    compare.add_argument("--roster", type=Path, metavar="FILE",
                         help="require exact planned case IDs in both manifests")
    demo = commands.add_parser(
        "demo", allow_abbrev=False, help="use only bundled synthetic manifests"
    )
    demo.add_argument("--fixture", choices=DEMOS, default="improves")
    demo.add_argument("--format", choices=FORMATS, default="text")
    _coverage_flags(demo)
    audit = commands.add_parser("audit", allow_abbrev=False,
                                help="check skill-creator benchmark run coverage against an explicit plan")
    audit.add_argument("benchmark", type=Path)
    audit.add_argument("--plan", type=Path, required=True, metavar="FILE",
                       help="independently planned cases, run numbers, and role labels")
    audit.add_argument("--require-matched-assertion-counts", action="store_true",
                       help="also require equal nonzero assertion totals in every unique planned pair")
    return parser


def _demo(name: str):
    base = resources.files("skillscore").joinpath("fixtures", name)
    return tuple(parse_manifest(base.joinpath(f"{variant}.json").read_bytes())
                 for variant in ("baseline", "candidate"))


def _emit_report(output: str) -> bool:
    """Do not return a coverage verdict until stdout accepts the full report."""
    stream = sys.stdout
    try:
        stream.write(output if output.endswith("\n") else output + "\n")
        stream.flush()
    except (OSError, ValueError):
        # CPython flushes standard streams again when it exits. If the normal
        # process stdout is broken, replace its descriptor with the null device
        # so that a second flush cannot overwrite exit 2 with exit 120.
        # Do not alter a substituted stream belonging to an embedded caller.
        if stream is sys.__stdout__ and isinstance(stream, TextIOWrapper):
            try:
                if stream.fileno() == 1:
                    fd = os.open(os.devnull, os.O_WRONLY)
                    if fd != 1:
                        try:
                            os.dup2(fd, 1)
                        finally:
                            os.close(fd)
            except (OSError, ValueError):
                pass
        sys.stderr.write(f"{PROGRAM}: could not write the complete report.\n")
        return False
    return True


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 for a report, 1 for policy failure, 2 for invalid input or report failure."""
    # The formats contain Unicode. Windows redirected standard output may
    # otherwise default to a legacy code page and fail before writing a report.
    # Apply the CLI's UTF-8 contract only to actual text streams; embedded
    # callers substituting StringIO still receive their ordinary Python text.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    try:
        args = _options().parse_args(argv)
        roster_path = getattr(args, "roster", None)
        if getattr(args, "expected_cases", None) is not None and (
            args.min_coverage is None or roster_path is not None
        ):
            raise _UsageError
    except _UsageError:
        sys.stderr.write(f"{PROGRAM}: invalid arguments. Use --help.\n")
        return 2

    if args.action == "audit":
        import json
        from .benchmark import audit_files

        try:
            result = audit_files(args.benchmark, args.plan,
                                 require_matched_assertion_counts=args.require_matched_assertion_counts)
        except (OSError, ValueError):
            sys.stderr.write(f"{PROGRAM}: invalid local benchmark or plan. See audit documentation.\n")
            return 2
        if not _emit_report(json.dumps(result, sort_keys=True)):
            return 2
        counts_match = result.get("assertion_count_check", {}).get("all_planned_pairs_match", True)
        return 0 if result["coverage_complete"] and counts_match else 1

    try:
        if args.action == "demo":
            baseline, candidate = _demo(args.fixture)
        else:
            baseline, candidate = load_manifest(args.baseline), load_manifest(args.candidate)
        roster = load_roster(roster_path) if roster_path is not None else None
    except (OSError, ValueError):
        sys.stderr.write(f"{PROGRAM}: could not read valid local manifests.\n")
        return 2

    try:
        result = pair(baseline, candidate, roster)
    except RepeatIdentityError:
        sys.stderr.write(f"{PROGRAM}: manifests have incompatible repeat identity or schema version.\n")
        return 2
    except ValueError:
        sys.stderr.write(f"{PROGRAM}: manifests have incompatible pairing metadata.\n")
        return 2

    coverage = result["coverage"]
    if args.expected_cases is not None and args.expected_cases < coverage["union"]:
        sys.stderr.write(f"{PROGRAM}: expected case count is smaller than the observed union.\n")
        return 2
    denominator = args.expected_cases if args.expected_cases is not None else coverage["union"]
    comparable = coverage["comparable"]
    output = render(result, args.format)
    if not _emit_report(output):
        return 2
    if roster is not None:
        counts = result["roster"]
        if counts["missing"] or counts["unexpected"]:
            sys.stderr.write(f"{PROGRAM}: roster gate failed: {counts['planned']} planned, "
                             f"{counts['missing']} missing from either arm, "
                             f"{counts['unexpected']} unexpected.\n")
            return 1
        # With an exact roster match, comparable pairs cannot be substitutions.
        # Require full comparable coverage unless explicitly relaxed.
        denominator = counts["planned"]
        if args.min_coverage is None:
            args.min_coverage = 100
    if args.min_coverage is not None and (
        denominator == 0 or 100 * comparable < args.min_coverage * denominator
    ):
        basis = "planned" if roster is not None else ("expected" if args.expected_cases is not None else "observed")
        sys.stderr.write(f"{PROGRAM}: coverage gate failed: {comparable}/{denominator} {basis} "
                         f"cases compared; requires {args.min_coverage}%.\n")
        return 1
    return 0
