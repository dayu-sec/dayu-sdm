#!/usr/bin/env python3
"""HTTP 正文对象化、版本迁移和网络封装的正负例验收（无生产访问）。"""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "log-model/scripts"
EXAMPLES = ROOT / "log-model/examples/http-network-v2.02"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = load("validate_probe_observation")
behavior = load("validate_behavior_event")
generator = load("generate_behavior_v2_02_schema")
migration = load("generate_behavior_v2_02_event")
metadata = load("generate_metadata_backup")


class ProtocolV2_02Tests(unittest.TestCase):
    def setUp(self):
        self.event = json.loads((EXAMPLES / "transaction.expected-sdm-event.behavior.json").read_text())
        self.schema = generator.build()
        self.validator = Draft202012Validator(self.schema, format_checker=FormatChecker())

    def with_body(self, body):
        event = copy.deepcopy(self.event)
        event["facets"]["http"]["request"]["body"] = body
        return event

    def assert_body_invalid(self, body):
        self.assertTrue(probe.check_probe_extensions(self.with_body(body)))
        self.assertNotIn("http_request_body", probe.probe_inputs(self.with_body(body)))

    def test_generated_logical_and_kafka_are_current(self):
        Draft202012Validator.check_schema(self.schema)
        subprocess.run([sys.executable, str(SCRIPTS / "generate_behavior_v2_02_schema.py"), "--check"], check=True)
        kafka = generator.build_kafka(self.schema)
        event = copy.deepcopy(self.event)
        event["meta"]["occur_time"] = 1792742400000
        self.assertFalse(list(Draft202012Validator(kafka, format_checker=FormatChecker()).iter_errors(event)))
        self.assertTrue(list(self.validator.iter_errors(event)))
        self.assertEqual(kafka["$defs"], self.schema["$defs"])

    def test_synthetic_events_pass_both_validators(self):
        fields = json.loads(behavior.FIELDS.read_text())
        for path in EXAMPLES.glob("*.expected-sdm-event.behavior.json"):
            with self.subTest(path=path.name):
                self.assertEqual(behavior.validate_one(path, self.schema, fields), [])
                self.assertEqual(probe.check_probe_extensions(json.loads(path.read_text())), [])

    def test_complete_transaction_and_correlation(self):
        self.assertEqual(probe.check_probe_extensions(self.event), [])
        self.assertIn("http_request_body", probe.probe_inputs(self.event))
        self.assertIn("http_response_body", probe.probe_inputs(self.event))
        self.assertIsNotNone(probe.correlation_key(self.event, "http"))
        self.assertEqual(self.event["facets"]["http"]["transaction_id"], "0")

    def test_declared_length_does_not_replace_observed_original(self):
        self.event["facets"]["http"]["request"]["content_length"] = 999
        self.assertEqual(probe.check_probe_extensions(self.event), [])
        self.assertEqual(self.event["facets"]["http"]["request"]["body"]["original_bytes"], 7)

    def test_metadata_only_does_not_grant_body_capability(self):
        event = json.loads((EXAMPLES / "metadata-only.expected-sdm-event.behavior.json").read_text())
        self.assertEqual(probe.check_probe_extensions(event), [])
        self.assertFalse(any(name.endswith("_body") for name in probe.probe_inputs(event)))
        for group in event["facets"]["http"].values():
            group.pop("content_type")
        self.assertEqual(probe.probe_inputs(event), [])

    def test_single_sided_messages_are_valid(self):
        for direction, expected, absent in (("request", "http_request_body", "http_response_body"),
                                            ("response", "http_response_body", "http_request_body")):
            event = copy.deepcopy(self.event)
            event["facets"]["http"] = {direction: event["facets"]["http"][direction]}
            self.assertEqual(probe.check_probe_extensions(event), [])
            self.assertIn(expected, probe.probe_inputs(event))
            self.assertNotIn(absent, probe.probe_inputs(event))

    def test_utf8_bytes_not_characters(self):
        body = {"content": "中文", "encoding": "utf-8", "captured_bytes": 6,
                "observed_bytes": 6, "original_bytes": 6, "completeness": "complete"}
        self.assertEqual(probe.check_probe_extensions(self.with_body(body)), [])
        body["captured_bytes"] = 2
        self.assert_body_invalid(body)

    def test_binary_and_zero_length(self):
        for body in ({"content": "AP8=", "encoding": "base64", "captured_bytes": 2},
                     {"content": "", "encoding": "utf-8", "original_bytes": 0, "captured_bytes": 0,
                      "completeness": "complete"}):
            self.assertEqual(probe.check_probe_extensions(self.with_body(body)), [])
        self.assertNotIn("http_request_body", probe.probe_inputs(self.with_body({"content": "", "encoding": "utf-8"})))

    def test_content_requires_valid_encoding(self):
        for body in ({"content": "secret-example"}, {"encoding": "base64"},
                     {"content": "!", "encoding": "base64"},
                     {"content": "YQ===", "encoding": "base64"},
                     {"content": "x", "encoding": "gzip"}, {"content": "\ud800", "encoding": "utf-8"}):
            with self.subTest(body_type=type(body).__name__):
                self.assert_body_invalid(body)

    def test_invalid_body_shapes_and_legacy_siblings(self):
        for body in ("old text", None, {}, [], {"captured_bytes": 1, "unregistered": "secret-example"}):
            self.assert_body_invalid(body)
        self.event["facets"]["http"]["request"]["body_length"] = 7
        self.assertTrue(probe.check_probe_extensions(self.event))
        self.assertTrue(list(self.validator.iter_errors(self.event)))

    def test_byte_count_types_and_limits(self):
        for name in ("original_bytes", "observed_bytes", "captured_bytes"):
            for value in (-1, True, False, "0", 1.0, 1.5, None):
                with self.subTest(name=name, value_type=type(value).__name__):
                    self.assert_body_invalid({name: value})
        for encoding, content in (("utf-8", "a" * 32769), ("base64", "YWFh" * 10923)):
            self.assert_body_invalid({"content": content, "encoding": encoding})
        self.assertEqual(probe.check_probe_extensions(self.with_body({"captured_bytes": 1000000})), [])

    def test_counts_and_completeness_must_not_conflict(self):
        for body in ({"original_bytes": 3, "observed_bytes": 4},
                     {"observed_bytes": 1, "captured_bytes": 2},
                     {"content": "ab", "encoding": "utf-8", "original_bytes": 1},
                     {"content": "ab", "encoding": "utf-8", "observed_bytes": 1},
                     {"original_bytes": 3, "captured_bytes": 2, "completeness": "complete"},
                     {"original_bytes": 2, "captured_bytes": 2, "completeness": "partial"},
                     {"local_truncated": True, "completeness": "complete"},
                     {"original_bytes": 2, "captured_bytes": 2, "local_truncated": True},
                     {"original_bytes": 0, "completeness": "partial"},
                     {"completeness": "safe"}, {"local_truncated": "false"}, {"flush_reason": " "}):
            with self.subTest(keys=sorted(body)):
                self.assert_body_invalid(body)

    def test_empty_optional_strings_are_rejected_not_reinterpreted(self):
        for name in ("method", "host", "path", "query", "user_agent", "referer", "content_type"):
            event = copy.deepcopy(self.event)
            event["facets"]["http"]["request"][name] = ""
            with self.subTest(name=name):
                self.assertTrue(probe.check_probe_extensions(event))
                self.assertTrue(list(self.validator.iter_errors(event)))
        event = copy.deepcopy(self.event)
        event["facets"]["http"]["request"].pop("query", None)
        event["facets"]["http"]["request"].pop("referer", None)
        self.assertEqual(probe.check_probe_extensions(event), [])

    def test_body_representation_is_explicit_and_same_stage(self):
        # 同一对象的 content 与全部计数始终共用同一阶段，不与声明长度配平。
        for representation in ("content_encoded", "content_decoded", "parser_output"):
            body = {"content": "decoded", "encoding": "utf-8", "representation": representation,
                    "observed_bytes": 7, "captured_bytes": 7, "completeness": "unknown"}
            event = self.with_body(body)
            event["facets"]["http"]["request"]["content_length"] = 3
            with self.subTest(representation=representation):
                self.assertEqual(probe.check_probe_extensions(event), [])
                self.assertFalse(list(self.validator.iter_errors(event)))
                self.assertIn("http_request_body", probe.probe_inputs(event))
        for representation in ("", "gzip", "unknown", None):
            self.assert_body_invalid({"representation": representation, "captured_bytes": 0})

    def test_unknown_and_local_false_do_not_fabricate_complete(self):
        for body in ({"completeness": "unknown"}, {"local_truncated": False},
                     {"flush_reason": "timeout"}, {"captured_bytes": 0}):
            event = self.with_body(body)
            before = copy.deepcopy(event)
            self.assertEqual(probe.check_probe_extensions(event), [])
            self.assertNotIn("http_request_body", probe.probe_inputs(event))
            self.assertEqual(event, before)

    def test_unrelated_invalid_facts_do_not_erase_valid_inputs_or_keys(self):
        self.event["facets"]["http"]["request"]["body"]["encoding"] = "invalid"
        self.event["facets"]["http"]["version"] = ""
        self.assertTrue(probe.check_probe_extensions(self.event))
        self.assertIn("http_request", probe.probe_inputs(self.event))
        self.assertIn("http_response_body", probe.probe_inputs(self.event))
        self.assertNotIn("http_request_body", probe.probe_inputs(self.event))
        self.assertIsNotNone(probe.correlation_key(self.event, "http"))

    def test_nonnetwork_primary_behavior_stays_unchanged(self):
        self.event["behavior"] = {"layer": "application", "type": "read", "operation": "open", "outcome": "observed"}
        self.assertIn("http_context", probe.probe_inputs(self.event))
        self.assertIn("http_request_body", probe.probe_inputs(self.event))
        self.assertNotIn("http_request", probe.probe_inputs(self.event))

    def test_headers_preserve_duplicates_and_validate_shape(self):
        request = self.event["facets"]["http"]["request"]
        saved = copy.deepcopy(request["headers"])
        self.assertEqual(probe.check_probe_extensions(self.event), [])
        self.assertEqual(request["headers"], saved)
        for headers in ({"X-Example": "value"}, [], " ", [{"name": "", "value": "x"}]):
            request["headers"] = headers
            self.assertTrue(probe.check_probe_extensions(self.event))
        request["headers"] = [{"name": "X-Example", "value": ""}]
        self.assertEqual(probe.check_probe_extensions(self.event), [])

    def test_response_status_and_request_target(self):
        for status in (True, "200", 200.0, 99, 600):
            self.event["facets"]["http"]["response"]["status_code"] = status
            self.assertTrue(probe.check_probe_extensions(self.event))
        self.event["facets"]["http"]["response"]["status_code"] = 200
        for path in ("example.com:443", "/x?y=1", "/x#fragment"):
            self.event["facets"]["http"]["request"]["path"] = path
            self.assertTrue(probe.check_probe_extensions(self.event))

    def test_encapsulation_does_not_replace_inner_endpoints_or_infer_type(self):
        before = copy.deepcopy(self.event)
        self.assertEqual(probe.check_probe_extensions(self.event), [])
        self.assertEqual(self.event, before)
        self.assertNotIn("type", self.event["facets"]["network"]["encapsulation"][0])
        self.assertEqual(self.event["subject"]["endpoint"]["ip"], "192.0.2.10")

    def test_encapsulation_endpoint_and_layer_validation(self):
        for layer in ({}, {"source": {}}, {"source": {"ip": "not-an-ip"}},
                      {"destination": {"port": True}}, {"destination": {"port": 65536}},
                      {"depth": 0}, {"depth": True}, {"depth": 1.0},
                      {"source": {"port": 80.0}}, {"protocol": " "}, {"unknown": "secret-example"}):
            self.event["facets"]["network"]["encapsulation"] = [layer]
            self.assertTrue(probe.check_probe_extensions(self.event))
        self.event["facets"]["network"]["encapsulation"] = [{"source": {"port": 0}}, {"type": "gre"}]
        self.assertEqual(probe.check_probe_extensions(self.event), [])
        self.event["facets"]["network"]["encapsulation"] = []
        self.assertTrue(probe.check_probe_extensions(self.event))

    def test_depth_order_unique_and_partial_layers(self):
        for depths, valid in (((1, 2), True), ((1, 3), True), ((1, 1), False), ((2, 1), False)):
            self.event["facets"]["network"]["encapsulation"] = [{"depth": depth} for depth in depths]
            self.assertEqual(not probe.check_probe_extensions(self.event), valid)

    def test_capture_source_has_own_standard_slot(self):
        self.assertEqual(self.event["facets"]["network"]["capture"]["packet_source"], "wire/pcap")
        for capture in ({}, {"packet_source": ""}, {"packet_source": 1}):
            self.event["facets"]["network"]["capture"] = capture
            self.assertTrue(probe.check_probe_extensions(self.event))

    def test_old_and_new_versions_cannot_be_mixed(self):
        self.event["meta"]["schema_version"] = "2.0"
        self.assertTrue(probe.check_probe_extensions(self.event))
        self.event["meta"]["schema_version"] = "9.0"
        self.assertTrue(probe.check_probe_extensions(self.event))
        self.assertEqual(probe.probe_inputs(self.event), [])

    def test_version_is_exact_string_not_numeric_or_shortened(self):
        self.assertEqual(self.event["meta"]["schema_version"], "2.02")
        for version in ("2.1", 2.02):
            with self.subTest(version=version):
                self.event["meta"]["schema_version"] = version
                self.assertTrue(list(self.validator.iter_errors(self.event)))
                self.assertTrue(probe.check_probe_extensions(self.event))
                self.assertEqual(probe.probe_inputs(self.event), [])
        self.assertEqual(generator.build_kafka(self.schema)["x-sdm2-contract"]["status"], "candidate-2.02")

    def test_old_string_body_contract_still_works(self):
        event = json.loads((ROOT / "log-model/examples/probe-observation/http-response-body.expected-sdm-event.behavior.json").read_text())
        self.assertEqual(probe.check_probe_extensions(event), [])
        self.assertIn("http_response_body", probe.probe_inputs(event))

    def test_migration_preserves_content_scope_and_evidence(self):
        path = ROOT / "log-model/examples/probe-observation/http-response-body.expected-sdm-event.behavior.json"
        source = json.loads(path.read_text())
        before = copy.deepcopy(source)
        target = migration.migrate(source, "example.migrated.body.v2.02", {"response": "content_encoded"})
        self.assertEqual(source, before)
        self.assertEqual(target["meta"]["schema_version"], "2.02")
        body = target["facets"]["http"]["response"]["body"]
        self.assertEqual(body, {"content": "ok\n", "encoding": "utf-8", "captured_bytes": 3,
                                "original_bytes": 3, "completeness": "complete",
                                "representation": "content_encoded"})
        self.assertNotIn("observed_bytes", body)
        self.assertNotIn("local_truncated", body)
        self.assertEqual(target["observation"], source["observation"])
        self.assertNotIn("request", target["facets"]["http"])

    def test_migration_metadata_only_and_unknown_fields_not_dropped(self):
        path = ROOT / "log-model/examples/probe-observation/http-body-metadata-only.expected-sdm-event.behavior.json"
        source = json.loads(path.read_text())
        target = migration.migrate(source, "example.migrated.metadata.v2.02",
                                   {"request": "content_encoded", "response": "content_encoded"})
        self.assertEqual(target["facets"]["http"]["response"]["body"],
                         {"original_bytes": 0, "representation": "content_encoded"})
        source["facets"]["http"]["request"]["unregistered"] = "secret-example"
        with self.assertRaises(ValueError):
            migration.migrate(source, "example.rejected.v2.02")
        with self.assertRaises(ValueError):
            migration.migrate(target, "example.again.v2.02")

    def test_migration_does_not_guess_legacy_representation(self):
        path = ROOT / "log-model/examples/probe-observation/http-response-body.expected-sdm-event.behavior.json"
        source = json.loads(path.read_text())
        with self.assertRaises(ValueError):
            migration.migrate(source, "example.missing-stage.v2.02")
        target = migration.migrate(source, "example.confirmed-stage.v2.02", {"response": "parser_output"})
        self.assertEqual(target["facets"]["http"]["response"]["body"]["representation"], "parser_output")

    def test_migration_requires_new_mapping_identity(self):
        path = ROOT / "log-model/examples/probe-observation/http-response-body.expected-sdm-event.behavior.json"
        source = json.loads(path.read_text())
        for mapping_id in ("", source["meta"]["mapping_id"]):
            with self.assertRaises(ValueError):
                migration.migrate(source, mapping_id)

    def test_versioned_metadata_types_and_shapes(self):
        old = {row["path"]: row for row in metadata.logical_fields()}
        new = {row["path"]: row for row in metadata.logical_fields("2.02")}
        for direction in ("request", "response"):
            prefix = f"facets.http.{direction}.body"
            self.assertEqual(old[prefix]["base"], "Text")
            self.assertEqual(new[prefix]["base"], "JSON")
            for suffix, base in (("content", "Text"), ("captured_bytes", "Bigint"),
                                 ("observed_bytes", "Bigint"), ("original_bytes", "Bigint"),
                                 ("representation", "String"),
                                 ("local_truncated", "Boolean"), ("completeness", "String")):
                self.assertEqual(new[prefix + "." + suffix]["base"], base)
            self.assertNotIn(prefix + "_encoding", new)
            self.assertNotIn(prefix + "_length", new)
        self.assertIn("facets.network.encapsulation[].destination.ip", new)
        self.assertIn("facets.network.capture.packet_source", new)
        self.assertEqual(len(metadata.parse_031(metadata.DDL_031)), 39)
        self.assertEqual(metadata.infer_base("facets.http.duration", "2.02"), "JSON")

    def test_nonfinite_duration_is_rejected(self):
        for value in (float("nan"), float("inf"), -1, True):
            self.event["facets"]["http"]["duration"] = value
            self.assertTrue(probe.check_probe_extensions(self.event))
        self.event["facets"]["http"]["duration"] = 0.125
        self.assertEqual(probe.check_probe_extensions(self.event), [])

    def test_missing_schema_dependency_fails_closed(self):
        with patch.object(probe._v2_02, "validator", side_effect=ImportError):
            errors = probe.check_probe_extensions(self.event)
            self.assertTrue(any("requires jsonschema" in error for error in errors))
            self.assertNotIn("http_request_body", probe.probe_inputs(self.event))

    def test_diagnostics_do_not_echo_sensitive_values(self):
        event = self.with_body({"content": "example-secret-never-echo", "encoding": "bad-encoding"})
        errors = probe.check_probe_extensions(event)
        self.assertTrue(errors)
        self.assertNotIn("example-secret-never-echo", " ".join(errors))
        self.assertNotIn("bad-encoding", " ".join(errors))
        self.assertNotIn("192.0.2.100", " ".join(errors))


if __name__ == "__main__":
    unittest.main()
