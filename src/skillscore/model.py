"""Bounded input for explicit, author-sanitized local manifests."""

from __future__ import annotations

import json
import math
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

MAX_BYTES = 2 * 1024 * 1024
MAX_CASES = 4096
MAX_IDENTIFIER_LENGTH = 128
MAX_COUNTER = 1_000_000_000
MAX_NESTING = 16

Variant = Literal["baseline", "candidate"]
Provenance = Literal["synthetic", "observed"]
Status = Literal["completed", "failed", "unavailable"]

ERRORS = {
    "language": "Manifest must be UTF-8 JSON.",
    "json": "Manifest does not contain a single valid JSON object.",
    "duplicate_key": "Manifest contains a duplicate JSON field.",
    "number": "Manifest numbers must be bounded JSON integers.",
    "limit": "Manifest exceeds a supported size, case count, or nesting limit.",
    "schema": "Manifest does not match the required schema fields or value types.",
    "version": "Manifest schema version is not supported.",
    "identifier": "Manifest identifiers must be short printable text without leading or trailing whitespace.",
    "duplicate_case": "Manifest contains a duplicate case identifier.",
    "metric": "Manifest metric counters are outside their valid ranges.",
    "source": "Manifest must be an unchanged regular local file, not a symlink.",
}


class ManifestError(ValueError):
    """Intentionally does not display input text, user keys, or paths."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(ERRORS.get(code, "Manifest is not usable."))


@dataclass(frozen=True, slots=True)
class Counts:
    passed: int
    total: int


@dataclass(frozen=True, slots=True)
class Tokens:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class Case:
    case_id: str
    criteria_id: str
    status: Status
    goal: bool | None
    tests: Counts | None
    usage: Tokens | None


@dataclass(frozen=True, slots=True)
class Manifest:
    experiment_id: str
    variant: Variant
    provenance: Provenance
    environment: dict[str, str]
    cases: dict[str, Case]
    schema_version: int = 1
    trial_id: str | None = None


@dataclass(frozen=True, slots=True)
class Roster:
    experiment_id: str
    provenance: Provenance
    environment: dict[str, str]
    case_ids: frozenset[str]
    schema_version: int = 1


_ROSTER = frozenset({"schema_version", "experiment_id", "provenance", "environment", "case_ids"})
_TOP = frozenset({"schema_version", "experiment_id", "variant", "provenance", "environment", "cases"})
_TOP_V2 = _TOP | {"trial_id"}
_ENV = ("model", "runtime", "suite_revision", "settings_id")
_CASE = frozenset({"id", "criteria_id", "status", "goal", "tests", "usage"})
_TESTS = frozenset({"passed", "total"})
_USAGE = frozenset({"input_tokens", "output_tokens"})


def _record(value: object, keys: frozenset[str] | tuple[str, ...]) -> dict[str, object]:
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ManifestError("schema")
    return value


def _identify(value: object) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= MAX_IDENTIFIER_LENGTH
        or value != value.strip()
        or not value.isprintable()
    ):
        raise ManifestError("identifier")
    return value


def _counter(value: object) -> int:
    if type(value) is not int or not 0 <= value <= MAX_COUNTER:
        raise ManifestError("metric")
    return value


def _distinct_object(items: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            raise ManifestError("duplicate_key")
        result[key] = value
    return result


def _reject_float(_: str) -> object:
    raise ManifestError("number")


def _parse_int(source: str) -> int:
    # Limit conversion before Python allocates or parses unusually long JSON integers.
    if len(source.removeprefix("-")) > len(str(MAX_COUNTER)):
        raise ManifestError("number")
    return int(source)


def _check_nesting(data: bytes) -> None:
    depth = 0
    quoted = False
    escaped = False
    for ch in data:
        if quoted:
            if escaped:
                escaped = False
            elif ch == 92:  # backslash
                escaped = True
            elif ch == 34:  # quote
                quoted = False
        elif ch == 34:
            quoted = True
        elif ch in (91, 123):  # [ {
            depth += 1
            if depth > MAX_NESTING:
                raise ManifestError("limit")
        elif ch in (93, 125):  # ] }
            depth -= 1
            # Let JSON syntax errors take precedence over later apparent depth.
            if depth < 0:
                raise ManifestError("json")


def _parse_case(value: object) -> Case:
    case = _record(value, _CASE)
    case_id = _identify(case["id"])
    criteria = _identify(case["criteria_id"])
    status = case["status"]
    if status not in ("completed", "failed", "unavailable"):
        raise ManifestError("schema")
    goal = case["goal"]
    if status == "completed":
        if type(goal) is not bool:
            raise ManifestError("schema")
    elif goal is not None:
        raise ManifestError("schema")

    tests = None
    if case["tests"] is not None:
        counters = _record(case["tests"], _TESTS)
        passed, total = _counter(counters["passed"]), _counter(counters["total"])
        if passed > total:
            raise ManifestError("metric")
        tests = Counts(passed=passed, total=total)

    usage = None
    if case["usage"] is not None:
        counters = _record(case["usage"], _USAGE)
        usage = Tokens(
            input_tokens=_counter(counters["input_tokens"]),
            output_tokens=_counter(counters["output_tokens"]),
        )
    return Case(case_id=case_id, criteria_id=criteria, status=status, goal=goal, tests=tests, usage=usage)


def _finite_float(source: str) -> float:
    if len(source) > 48:
        raise ManifestError("number")
    value = float(source)
    if not math.isfinite(value):
        raise ManifestError("number")
    return value


def _parse_json(data: bytes, *, allow_floats: bool = False) -> object:
    """Shared bounded JSON decoder; do not expose raw input in errors."""
    if type(data) is not bytes:
        raise ManifestError("language")
    if len(data) > MAX_BYTES:
        raise ManifestError("limit")
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeError:
        raise ManifestError("language") from None
    _check_nesting(data)
    try:
        raw = json.loads(
            text,
            object_pairs_hook=_distinct_object,
            parse_float=_finite_float if allow_floats else _reject_float,
            parse_int=_parse_int,
            parse_constant=_reject_float,
        )
    except ManifestError:
        raise
    except (ValueError, RecursionError):
        raise ManifestError("json") from None
    return raw


def parse_manifest(data: bytes) -> Manifest:
    """Parse a UTF-8 manifest; raw input is never attached to a public error."""
    raw = _parse_json(data)
    version = raw.get("schema_version") if isinstance(raw, dict) else None
    # Keep v1 exact; v2 explicitly requires one repeat identifier for the entire arm.
    source = _record(raw, _TOP_V2 if type(version) is int and version == 2 else _TOP)
    if type(version) is not int or version not in (1, 2):
        raise ManifestError("version")
    trial_id = _identify(source["trial_id"]) if version == 2 else None
    variant = source["variant"]
    if variant not in ("baseline", "candidate"):
        raise ManifestError("schema")
    provenance = source["provenance"]
    if provenance not in ("synthetic", "observed"):
        raise ManifestError("schema")
    exp_id = _identify(source["experiment_id"])
    env = _record(source["environment"], _ENV)
    environment = {key: _identify(env[key]) for key in _ENV}
    raw_cases = source["cases"]
    if not isinstance(raw_cases, list):
        raise ManifestError("schema")
    if len(raw_cases) > MAX_CASES:
        raise ManifestError("limit")
    cases: dict[str, Case] = {}
    for raw_case in raw_cases:
        case = _parse_case(raw_case)
        if case.case_id in cases:
            raise ManifestError("duplicate_case")
        cases[case.case_id] = case
    return Manifest(
        experiment_id=exp_id,
        variant=variant,
        provenance=provenance,
        environment=environment,
        cases=cases,
        schema_version=version,
        trial_id=trial_id,
    )


def parse_roster(data: bytes) -> Roster:
    """Read a bounded, versioned list of explicitly planned case identifiers."""
    source = _record(_parse_json(data), _ROSTER)
    if type(source["schema_version"]) is not int or source["schema_version"] != 1:
        raise ManifestError("version")
    provenance = source["provenance"]
    if provenance not in ("synthetic", "observed"):
        raise ManifestError("schema")
    environment = _record(source["environment"], _ENV)
    raw_ids = source["case_ids"]
    if not isinstance(raw_ids, list) or not raw_ids:
        raise ManifestError("schema")
    if len(raw_ids) > MAX_CASES:
        raise ManifestError("limit")
    ids = frozenset(_identify(value) for value in raw_ids)
    if len(ids) != len(raw_ids):
        raise ManifestError("duplicate_case")
    return Roster(
        experiment_id=_identify(source["experiment_id"]),
        provenance=provenance,
        environment={key: _identify(environment[key]) for key in _ENV},
        case_ids=ids,
    )


def _read_local(path: Path) -> bytes:
    """Read only the caller-named regular file, without following a final symlink."""
    path = os.fspath(path)
    descriptor = -1
    try:
        initial = os.lstat(path)
        if not stat.S_ISREG(initial.st_mode):
            raise ManifestError("source")
        if initial.st_size > MAX_BYTES:
            raise ManifestError("limit")
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        flags |= getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or not os.path.samestat(initial, before):
                raise ManifestError("source")
            if before.st_size > MAX_BYTES:
                raise ManifestError("limit")
            data = stream.read(MAX_BYTES + 1)
            after = os.fstat(stream.fileno())
            if len(data) > MAX_BYTES:
                raise ManifestError("limit")
            if (
                len(data) != before.st_size
                or after.st_size != before.st_size
                or after.st_mtime_ns != before.st_mtime_ns
                or after.st_ctime_ns != before.st_ctime_ns
            ):
                raise ManifestError("source")
    except ManifestError:
        raise
    except (OSError, ValueError):
        raise ManifestError("source") from None
    finally:
        if descriptor != -1:
            os.close(descriptor)
    return data


def load_manifest(path: Path) -> Manifest:
    return parse_manifest(_read_local(path))


def load_roster(path: Path) -> Roster:
    return parse_roster(_read_local(path))
