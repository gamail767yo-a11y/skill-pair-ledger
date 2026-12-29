from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from skillscore.model import (
    MAX_BYTES,
    MAX_CASES,
    MAX_COUNTER,
    Case,
    Counts,
    Manifest,
    ManifestError,
    Tokens,
    load_manifest,
    parse_manifest,
)


def sample_case(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "check-alpha",
        "criteria_id": "criteria/v1",
        "status": "completed",
        "goal": True,
        "tests": {"passed": 2, "total": 3},
        "usage": {"input_tokens": 40, "output_tokens": 14},
    }
    values.update(overrides)
    return values


def sample(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "schema_version": 1,
        "experiment_id": "weekend-fixture",
        "variant": "candidate",
        "provenance": "synthetic",
        "environment": {
            "model": "fixture-model",
            "runtime": "fixture-cli/1.3",
            "suite_revision": "static-2026-12",
            "settings_id": "constant",
        },
        "cases": [sample_case()],
    }
    values.update(overrides)
    return values


def encode(obj: object) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class ParseManifestTest(unittest.TestCase):
    def error(self, data: bytes, code: str) -> ManifestError:
        with self.assertRaises(ManifestError) as caught:
            parse_manifest(data)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_model_preserves_exact_typed_metrics_and_labels(self) -> None:
        manifest = parse_manifest(encode(sample()))
        self.assertIsInstance(manifest, Manifest)
        self.assertEqual(manifest.schema_version, 1)
        self.assertEqual(manifest.experiment_id, "weekend-fixture")
        self.assertEqual(
            manifest.cases["check-alpha"],
            Case("check-alpha", "criteria/v1", "completed", True, Counts(2, 3), Tokens(40, 14)),
        )

    def test_empty_case_set_is_explicitly_empty(self) -> None:
        manifest = parse_manifest(encode(sample(cases=[])))
        self.assertEqual(manifest.cases, {})

    def test_unicode_ids_are_not_case_folded_or_unicode_normalized(self) -> None:
        names = ["Задача", "задача", "élan", "e\u0301lan"]
        manifest = parse_manifest(encode(sample(cases=[sample_case(id=s) for s in names])))
        self.assertEqual(list(manifest.cases), names)

    def test_cases_must_not_share_a_stable_identifier(self) -> None:
        self.error(encode(sample(cases=[sample_case(), sample_case(criteria_id="criteria/v2")])), "duplicate_case")

    def test_explicit_false_is_not_treated_as_missing(self) -> None:
        manifest = parse_manifest(encode(sample(cases=[sample_case(goal=False, tests=None, usage=None)])))
        case = manifest.cases["check-alpha"]
        self.assertIs(case.goal, False)
        self.assertIsNone(case.tests)
        self.assertIsNone(case.usage)

    def test_unavailable_and_failed_cases_retain_unknown_goal(self) -> None:
        fixture = [
            sample_case(id="missing", status="unavailable", goal=None, tests=None, usage=None),
            sample_case(id="failed", status="failed", goal=None, tests=None, usage={"input_tokens": 9, "output_tokens": 0}),
        ]
        cases = parse_manifest(encode(sample(cases=fixture))).cases
        self.assertIsNone(cases["missing"].usage)
        self.assertEqual(cases["failed"].usage, Tokens(9, 0))
        self.assertIsNone(cases["failed"].goal)

    def test_completed_case_requires_boolean_goal(self) -> None:
        self.error(encode(sample(cases=[sample_case(goal=None)])), "schema")
        self.error(encode(sample(cases=[sample_case(goal=1)])), "schema")

    def test_incomplete_case_cannot_look_like_an_evaluated_failure(self) -> None:
        self.error(encode(sample(cases=[sample_case(status="unavailable", goal=False)])), "schema")

    def test_unknown_experiment_keys_do_not_appear_in_error(self) -> None:
        e = self.error(encode(sample(private_customer_project="anything")), "schema")
        self.assertNotIn("private_customer_project", str(e))

    def test_unknown_nested_environment_keys_are_not_a_separate_config(self) -> None:
        environment = dict(sample()["environment"])
        environment["candidate_runtime"] = "not allowed"
        self.error(encode(sample(environment=environment)), "schema")

    def test_required_usage_field_cannot_be_silently_filled_by_parser(self) -> None:
        case = sample_case()
        del case["usage"]
        self.error(encode(sample(cases=[case])), "schema")

    def test_duplicate_top_level_key_is_never_last_value_wins(self) -> None:
        content = encode(sample())
        duplicate = b'{"schema_version": 99,' + content[1:]
        self.error(duplicate, "duplicate_key")

    def test_duplicate_nested_keys_with_escaped_equivalent_rejected(self) -> None:
        content = encode(sample()).replace(b'"passed": 2', br'"p\u0061ssed": 1, "passed": 2')
        self.error(content, "duplicate_key")

    def test_version_number_does_not_coerce_json_true(self) -> None:
        self.error(encode(sample(schema_version=True)), "version")
        self.error(encode(sample(schema_version=3)), "version")

    def test_legacy_v1_rejects_repeat_identifier(self) -> None:
        self.error(encode(sample(trial_id="repeat-1")), "schema")
        self.assertIsNone(parse_manifest(encode(sample())).trial_id)

    def test_v2_requires_an_explicit_exact_repeat_identifier(self) -> None:
        manifest = parse_manifest(encode(sample(schema_version=2, trial_id="repeat-α")))
        self.assertEqual(2, manifest.schema_version)
        self.assertEqual("repeat-α", manifest.trial_id)
        self.error(encode(sample(schema_version=2)), "schema")
        for bad in (None, "", " repeat", "repeat\n1", "x" * 129, 1):
            with self.subTest(bad=repr(bad)):
                self.error(encode(sample(schema_version=2, trial_id=bad)), "identifier")

    def test_v2_rejects_unknown_fields_and_duplicate_trial_id(self) -> None:
        self.error(encode(sample(schema_version=2, trial_id="repeat-1", secret="hidden")), "schema")
        data = encode(sample(schema_version=2, trial_id="repeat-1"))
        self.error(b'{"trial_id": "repeat-2",' + data[1:], "duplicate_key")

    def test_invalid_utf8_is_not_lossily_decoded(self) -> None:
        self.error(encode(sample()).replace(b"fixture-model", b"fixture-\xff"), "language")

    def test_invalid_json_message_excludes_raw_content(self) -> None:
        e = self.error(b'{"private":===PRIVATE_RECORD}', "json")
        self.assertNotIn("PRIVATE_RECORD", str(e))

    def test_multiple_json_values_are_not_treated_as_single_manifest(self) -> None:
        self.error(encode(sample()) + b"\n{}", "json")

    def test_numeric_nonfinite_values_cannot_be_ingested(self) -> None:
        for number in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(number=number):
                self.error(encode(sample()).replace(b'"input_tokens": 40', b'"input_tokens": ' + number.encode()), "number")

    def test_metric_json_floats_are_not_coerced_even_if_integral(self) -> None:
        self.error(encode(sample(cases=[sample_case(tests={"passed": 1.0, "total": 3})])), "number")

    def test_boolean_metric_does_not_count_as_an_integer(self) -> None:
        self.error(encode(sample(cases=[sample_case(usage={"input_tokens": True, "output_tokens": 0})])), "metric")

    def test_zero_tests_is_an_observation_not_missing(self) -> None:
        for tests, expected in (({"passed": 0, "total": 0}, Counts(0, 0)), (None, None)):
            with self.subTest(tests=tests):
                manifest = parse_manifest(encode(sample(cases=[sample_case(tests=tests)])))
                self.assertEqual(manifest.cases["check-alpha"].tests, expected)

    def test_test_numerator_cannot_exceed_denominator(self) -> None:
        for passed, total in ((4, 3), (1, 0)):
            with self.subTest(passed=passed, total=total):
                self.error(encode(sample(cases=[sample_case(tests={"passed": passed, "total": total})])),
                           "metric")

    def test_zero_token_use_is_a_real_observation(self) -> None:
        manifest = parse_manifest(encode(sample(cases=[sample_case(usage={"input_tokens": 0, "output_tokens": 0})])))
        self.assertEqual(manifest.cases["check-alpha"].usage, Tokens(0, 0))

    def test_token_range_rejects_negative_and_large_counts(self) -> None:
        for invalid in (-1, MAX_COUNTER + 1):
            with self.subTest(invalid=invalid):
                self.error(encode(sample(cases=[sample_case(usage={"input_tokens": invalid, "output_tokens": 0})])), "metric")

    def test_massive_numeric_tokens_are_rejected_before_conversion(self) -> None:
        self.error(encode(sample()).replace(b'"input_tokens": 40', b'"input_tokens": ' + b"9" * 10000), "number")

    def test_global_byte_limit_precedes_decoding(self) -> None:
        self.error(b"\xff" * (MAX_BYTES + 1), "limit")

    def test_case_count_limit_precedes_per_case_work(self) -> None:
        self.error(encode(sample(cases=[{}] * (MAX_CASES + 1))), "limit")

    def test_nested_containers_are_bounded_but_quoted_brackets_do_not_count(self) -> None:
        self.error(b"[" * 17 + b"]" * 17, "limit")
        text = "[" * 40 + "\\ \"" + "}" * 40
        m = parse_manifest(encode(sample(experiment_id=text)))
        self.assertEqual(m.experiment_id, text)

    def test_hidden_or_edge_whitespace_is_not_an_identity(self) -> None:
        for bad in (" trailing ", "this\nthat", "surrogate\ud800"):
            with self.subTest(bad=repr(bad)):
                payload = json.dumps(sample(experiment_id=bad)).encode()
                self.error(payload, "identifier")


class LoadManifestTest(unittest.TestCase):
    def test_reads_explicit_regular_file_and_does_not_modify_it(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "example with spaces.json"
            body = encode(sample())
            path.write_bytes(body)
            marker = path.stat().st_mtime_ns
            self.assertEqual(load_manifest(path), parse_manifest(body))
            self.assertEqual(path.read_bytes(), body)
            self.assertEqual(path.stat().st_mtime_ns, marker)

    def test_missing_path_error_never_echoes_the_path(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ManifestError) as caught:
                load_manifest(Path(d) / "internal-project-name.json")
            self.assertEqual(caught.exception.code, "source")
            self.assertNotIn("internal-project-name", str(caught.exception))

    def test_directory_is_not_an_input_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ManifestError) as caught:
                load_manifest(Path(d))
            self.assertEqual(caught.exception.code, "source")

    @unittest.skipUnless(os.name in ("posix", "nt"), "platform has no supported symlink creation")
    def test_symlink_to_valid_manifest_is_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "valid.json"
            target = Path(d) / "alias.json"
            source.write_bytes(encode(sample()))
            target.symlink_to(source)
            with self.assertRaises(ManifestError) as caught:
                load_manifest(target)
            self.assertEqual(caught.exception.code, "source")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "platform has no FIFO")
    def test_fifo_is_rejected_without_waiting_for_a_writer(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            fifo = Path(d) / "named-pipe"
            os.mkfifo(fifo)
            with self.assertRaises(ManifestError) as caught:
                load_manifest(fifo)
            self.assertEqual(caught.exception.code, "source")

    def test_regular_file_size_is_bounded_before_decoding(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "large.json"
            with source.open("wb") as stream:
                stream.truncate(MAX_BYTES + 1)
            with self.assertRaises(ManifestError) as caught:
                load_manifest(source)
            self.assertEqual(caught.exception.code, "limit")
