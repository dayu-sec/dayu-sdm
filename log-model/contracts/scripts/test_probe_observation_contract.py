"""Consumer-facing probe qualification, body safety, and correlation boundaries."""
import base64
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "probe_observation_validator", ROOT / "log-model/scripts/validate_probe_observation.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def event(operation="http_request"):
    return {
        "meta": {
            "tenant_id": "tenant-a",
            "source_record": {"log_type": "suricata.http"},
            "data_source": {"vendor": "OISF", "product": "Suricata", "instance_id": "collector-a"},
        },
        "event_kind": "behavior",
        "behavior": {"layer": "network", "type": "flow", "operation": operation},
        "observation": {"observer": {"ref_id": "device::probe-a"}},
        "subject": {"entity_type": "endpoint", "endpoint": {"ip": "192.0.2.1"}},
        "object": {"entity_type": "endpoint", "endpoint": {"ip": "198.51.100.1"}},
        "facets": {"network": {"protocol": "tcp", "session_id": "0"},
                   "http": {"transaction_id": "0", "request": {"method": "GET", "path": "/"}}},
    }


class ProbeQualificationTests(unittest.TestCase):
    def test_source_identity_does_not_change_any_input(self):
        cases = []
        http = event()
        http["facets"]["http"]["response"] = {"status_code": 200}
        http["facets"]["http"]["request"].update({"body": "x", "body_encoding": "utf-8"})
        cases.append((http, ["http_request", "http_response", "http_context", "http_request_body"]))
        response_body = event("http_response")
        response_body["facets"]["http"] = {"response": {"body": "eA==", "body_encoding": "base64"}}
        cases.append((response_body, ["http_response", "http_context", "http_response_body"]))
        dns = event("dns_query")
        dns["facets"] = {"dns": {"question": {"name": "example.com"}, "response": {"code": 0}}}
        cases.append((dns, ["dns_query", "dns_response"]))
        flow = event("transfer")
        flow["facets"].pop("http")
        cases.append((flow, ["network_flow"]))
        auth = event("authenticate")
        auth["behavior"].update({"layer": "application", "type": "appear"})
        auth["facets"] = {"authentication": {"auth_type": "password"}}
        cases.append((auth, ["authentication"]))
        execution = event("execve")
        execution["behavior"].update({"layer": "system", "type": "appear"})
        execution["facets"] = {}
        execution["object"] = {"entity_type": "process", "process": {"command_line": "id"}}
        cases.append((execution, ["process_execution"]))
        file_event = event("open")
        file_event["behavior"].update({"layer": "application", "type": "read"})
        file_event["facets"] = {}
        file_event["object"] = {"entity_type": "file", "file": {"path": "/etc/passwd"}}
        cases.append((file_event, ["file_activity"]))
        finding = event("transfer")
        finding["facets"] = {}
        finding["observation"].update({"action": "detect", "assertion": {"title": "Source verdict"}})
        cases.append((finding, ["source_finding"]))
        for original, expected in cases:
            for product in ("Suricata", "Nginx", "Linux audit", "Other"):
                renamed = copy.deepcopy(original)
                renamed["meta"]["source_record"] = {"log_type": product + ".private", "log_name": "SQL attack"}
                renamed["meta"]["data_source"] = {"vendor": "Other", "product": product, "instance_id": "other"}
                renamed["extensions"] = {"source_private": {"operation": "login", "body": "private"}}
                self.assertEqual(probe.probe_inputs(renamed), expected, product)

    def test_standard_examples_expose_consumer_inputs(self):
        examples = ROOT / "log-model/examples/probe-observation"
        expected = {
            "http-suricata": ["http_request", "http_response", "http_context"],
            "http-other-probe": ["http_request", "http_response", "http_context"],
            "http-response-body": ["http_response", "http_context", "http_response_body"],
            "http-body-metadata-only": ["http_request", "http_response", "http_context"],
            "authentication-http-context": ["http_context", "http_request_body", "authentication"],
            "process-http-context": ["http_context", "http_response_body", "process_execution"],
            "file-http-context": ["http_context", "file_activity"],
            "source-finding-http-context": ["http_context", "source_finding"],
        }
        for name, inputs in expected.items():
            value = json.loads((examples / (name + ".expected-sdm-event.behavior.json")).read_text(encoding="utf-8"))
            before = copy.deepcopy(value)
            self.assertEqual(probe.check_probe_extensions(value), [], name)
            self.assertEqual(probe.probe_inputs(value), inputs, name)
            self.assertEqual(value, before, name)

    def test_titles_and_private_payloads_do_not_promote_behavior_facts(self):
        value = event("transfer")
        value["facets"].pop("http")
        value["meta"]["source_record"].update({"log_type": "http_request", "record_kind": "finding"})
        value["observation"].update({"action": "detect", "assertion": {"title": "HTTP exec login attack"}})
        value["extensions"] = {"source_private": {
            "http": {"request": {"method": "GET", "body": "secret"}},
            "authentication": {"auth_type": "password"}, "process": {"command_line": "id"}}}
        self.assertEqual(probe.probe_inputs(value), ["network_flow", "source_finding"])
        value["behavior"]["operation"] = "login"
        self.assertEqual(probe.probe_inputs(value), ["source_finding"])
        value["observation"].pop("assertion")
        self.assertEqual(probe.probe_inputs(value), [])

    def test_encrypted_and_generic_flows_do_not_invent_http(self):
        for operation in ("connect", "disconnect", "transfer"):
            for protocol in ("tcp", "tls", "http"):
                value = event(operation)
                value["facets"].pop("http")
                value["facets"]["network"]["protocol"] = protocol
                value["facets"]["tls"] = {"server_name": "example.com"}
                self.assertEqual(probe.probe_inputs(value), ["network_flow"])

    def test_only_valid_behavior_envelopes_qualify(self):
        for scope, name, bad in ((None, "event_kind", "finding"),
                                 ("behavior", "layer", "unknown"),
                                 ("behavior", "type", "alert"),
                                 ("behavior", "type", None)):
            value = event()
            (value[scope] if scope else value)[name] = bad
            self.assertEqual(probe.probe_inputs(value), [])
        value = event()
        value["behavior"].pop("type")
        self.assertEqual(probe.probe_inputs(value), ["http_context"])
        value["behavior"]["operation"] = "unknown"
        self.assertEqual(probe.probe_inputs(value), ["http_context"])

    def test_http_context_preserves_main_behavior_and_event(self):
        for layer, kind, operation in (("application", "read", "download"),
                                        ("system", "read", "open"),
                                        ("network", "flow", "transfer")):
            value = event(operation)
            value["behavior"].update({"layer": layer, "type": kind})
            before = copy.deepcopy(value)
            expected = ["network_flow", "http_context"] if operation == "transfer" else ["http_context"]
            self.assertEqual(probe.probe_inputs(value), expected)
            self.assertEqual(value, before)
        for only_context in ({"version": "HTTP/1.1"}, {"transaction_id": "id"}, {"request": {}}, {}):
            value = event()
            value["facets"]["http"] = only_context
            self.assertEqual(probe.probe_inputs(value), [])

    def test_request_and_response_keep_directional_semantics(self):
        value = event()
        value["facets"]["http"]["response"] = {"status_code": 204}
        self.assertEqual(probe.probe_inputs(value), ["http_request", "http_response", "http_context"])
        del value["facets"]["http"]["request"]
        self.assertEqual(probe.probe_inputs(value), ["http_response", "http_context"])
        value["behavior"]["operation"] = "http_response"
        value["facets"]["http"]["request"] = {"method": "GET"}
        self.assertEqual(probe.probe_inputs(value), ["http_response", "http_context"])
        value["facets"]["http"].pop("response")
        self.assertEqual(probe.probe_inputs(value), ["http_context"])

    def test_http_requires_usable_standard_values(self):
        for bad in (None, "", " ", 1, True, {}, [], ["GET"]):
            for field in ("method", "host", "path", "query", "user_agent", "referer", "headers", "content_type"):
                value = event()
                value["facets"]["http"]["request"] = {field: bad}
                self.assertEqual(probe.probe_inputs(value), [], (field, bad))
        for bad in (None, "200", True, 99, 600, {}, []):
            value = event("http_response")
            value["facets"]["http"] = {"response": {"status_code": bad}}
            self.assertEqual(probe.probe_inputs(value), [], bad)
        for status in (100, 200, 599):
            value = event("http_response")
            value["facets"]["http"] = {"response": {"status_code": status}}
            self.assertEqual(probe.probe_inputs(value), ["http_response", "http_context"])

    def test_headers_accept_raw_or_ordered_entries_without_mutation(self):
        headers_cases = ("X-Test: a\r\nX-Test: b", [
            {"name": "X-Test", "value": "a"}, {"name": "X-Test", "value": "b"},
            {"name": "X-Empty", "value": ""}])
        for direction in ("request", "response"):
            for headers in headers_cases:
                value = event("http_" + direction)
                value["facets"]["http"] = {direction: {"headers": copy.deepcopy(headers)}}
                before = copy.deepcopy(value)
                self.assertEqual(probe.check_probe_extensions(value), [])
                self.assertEqual(probe.probe_inputs(value), ["http_" + direction, "http_context"])
                self.assertEqual(value, before)
            for bad in ({"x": "y"}, ["x: y"], [], [{}], [{"name": "", "value": "x"}],
                        [{"name": "X", "value": None}], [{"name": "X", "value": "ok"}, False], 1, True):
                value = event("http_" + direction)
                value["facets"]["http"] = {direction: {"headers": bad}}
                self.assertTrue(probe.check_probe_extensions(value), bad)
                self.assertEqual(probe.probe_inputs(value), [], bad)

    def test_invalid_targets_are_local_not_event_wide(self):
        for name, bad in (("path", "https://example.com/"), ("path", "example.com:443"),
                          ("path", "/x?q=1"), ("path", "/x#fragment"),
                          ("query", "?q=1"), ("query", "q=x#fragment"), ("query", "")):
            value = event()
            value["facets"]["http"]["request"] = {name: bad}
            self.assertTrue(probe.check_probe_extensions(value), (name, bad))
            self.assertEqual(probe.probe_inputs(value), [], (name, bad))
            value["facets"]["http"]["request"]["method"] = "GET"
            self.assertEqual(probe.probe_inputs(value), ["http_request", "http_context"])
        for target in ("/x", "*"):
            value = event()
            value["facets"]["http"]["request"] = {"path": target}
            self.assertEqual(probe.probe_inputs(value), ["http_request", "http_context"])
        value = event()
        value["object"] = {"entity_type": "url", "url": {"full": "https://example.com/"}}
        self.assertTrue(probe.check_probe_extensions(value))
        self.assertEqual(probe.probe_inputs(value), ["http_request", "http_context"])
        value["facets"]["http"]["request"].pop("method")
        self.assertEqual(probe.probe_inputs(value), [])

    def test_dns_query_and_response_facts_keep_network_flow_scope(self):
        value = event("dns_query")
        value["facets"] = {"dns": {"question": {"name": "example.com"}}}
        self.assertEqual(probe.probe_inputs(value), ["dns_query"])
        value["facets"]["dns"]["response"] = {"code": 0}
        self.assertEqual(probe.probe_inputs(value), ["dns_query", "dns_response"])
        value["behavior"]["operation"] = "dns_response"
        self.assertEqual(probe.probe_inputs(value), ["dns_response"])
        value["facets"]["dns"] = {"answers": [{"address": "192.0.2.2"}]}
        self.assertEqual(probe.probe_inputs(value), ["dns_response"])
        value["behavior"]["layer"] = "application"
        self.assertEqual(probe.probe_inputs(value), [])
        value["behavior"]["layer"] = "network"
        for bad in (None, "", True, {}, [], -1):
            value["facets"]["dns"] = {"response": {"code": bad}}
            self.assertEqual(probe.probe_inputs(value), [], bad)
        for bad in ("example.com", {}, [None], [True], [{}], [{"private": "x"}]):
            value["facets"]["dns"] = {"answers": bad}
            self.assertEqual(probe.probe_inputs(value), [], bad)

    def test_flow_requires_two_standard_endpoints_protocol_and_network_flow(self):
        value = event("connect")
        value["facets"].pop("http")
        self.assertEqual(probe.probe_inputs(value), ["network_flow"])
        for role in ("subject", "object"):
            for bad in ({}, {"entity_type": "ip", "endpoint": {"ip": "192.0.2.1"}},
                        {"entity_type": "endpoint", "endpoint": {"ip": None}},
                        {"entity_type": "endpoint", "endpoint": {"ip": 1}}):
                malformed = copy.deepcopy(value)
                malformed[role] = bad
                self.assertEqual(probe.probe_inputs(malformed), [])
        for field, bad in (("layer", "application"), ("type", "read")):
            malformed = copy.deepcopy(value)
            malformed["behavior"][field] = bad
            self.assertEqual(probe.probe_inputs(malformed), [])
        for bad in (None, "", {}, True):
            value["facets"]["network"]["protocol"] = bad
            self.assertEqual(probe.probe_inputs(value), [])


class AdditionalFactTests(unittest.TestCase):
    def bare_event(self, operation, layer="system", kind="appear"):
        value = event(operation)
        value["behavior"].update({"layer": layer, "type": kind})
        value["facets"] = {}
        return value

    def test_authentication_requires_explicit_action_and_actual_identity_or_auth(self):
        for operation in ("authenticate", "login", "login_failed", "login_password", "login_publickey", "logout", "su", "sudo"):
            for role in ("subject", "object", "carriers"):
                value = self.bare_event(operation)
                identity = {"entity_type": "account", "account": {"name": "alice"}}
                value[role] = [identity] if role == "carriers" else identity
                self.assertEqual(probe.probe_inputs(value), ["authentication"], (operation, role))
        for auth in ({"auth_type": "password"}, {"auth_result": "failed"},
                     {"auth_failure_reason": "denied"}, {"session_id": "0"},
                     {"session": {"start_time": "2026-10-01T00:00:00Z"}},
                     {"session": {"end_time": "2026-10-01T01:00:00Z"}},
                     {"public_key": {"algorithm": "ssh-ed25519"}},
                     {"public_key": {"fingerprint": {"algorithm": "SHA256", "value":
                         base64.b64encode(b"x" * 32).decode("ascii").rstrip("=")}}},
                     {"public_key": {"fingerprint": {"algorithm": "MD5", "value": ":".join(["ab"] * 16)}}}):
            value = self.bare_event("authenticate")
            value["facets"]["authentication"] = auth
            self.assertEqual(probe.probe_inputs(value), ["authentication"], auth)
        for identity in ({"entity_type": "account", "account": {"name": ""}},
                         {"entity_type": "account", "account": {"uid": "1"}},
                         {"entity_type": "user", "user": {"name": "alice"}},
                         {"entity_type": "endpoint", "account": {"name": "alice"}}):
            value = self.bare_event("login")
            value["subject"] = identity
            self.assertEqual(probe.probe_inputs(value), [], identity)
        for auth in ({}, {"private": "password"}, {"auth_type": True}, {"auth_result": ""},
                     {"session": {}}, {"session": {"start_time": None}}, {"session": {"private": "x"}},
                     {"session": {"start_time": "junk"}}, {"session": {"start_time": "2026-10-01T00:00:00"}},
                     {"session": {"end_time": "2026-99-99T25:00:00Z"}},
                     {"public_key": {}}, {"public_key": {"fingerprint": {"value": "abc"}}},
                     {"public_key": {"fingerprint": {"algorithm": "SHA256", "value": "abc"}}}):
            value = self.bare_event("login")
            value["facets"]["authentication"] = auth
            self.assertEqual(probe.probe_inputs(value), [], auth)
        value = self.bare_event("read")
        value["subject"] = {"entity_type": "account", "account": {"name": "alice"}}
        value["facets"]["authentication"] = {"auth_type": "password"}
        self.assertEqual(probe.probe_inputs(value), [])
        value["behavior"]["operation"] = "login"
        value["observation"]["observer"] = value.pop("subject")
        value["facets"] = {}
        self.assertEqual(probe.probe_inputs(value), [])
        for operation in ("session_open", "audit_raw", "logon", "unknown"):
            value = self.bare_event(operation)
            value["subject"] = {"entity_type": "account", "account": {"name": "alice"}}
            value["facets"]["authentication"] = {"auth_type": "password"}
            self.assertEqual(probe.probe_inputs(value), [], operation)
        value = self.bare_event("authenticate", "network", "flow")
        value["subject"] = {"entity_type": "account", "account": {"name": "alice"}}
        self.assertEqual(probe.probe_inputs(value), [])
        value["behavior"]["layer"] = "application"
        self.assertEqual(probe.probe_inputs(value), ["authentication"])
        value["behavior"].pop("type")
        self.assertEqual(probe.probe_inputs(value), ["authentication"])
        value["facets"]["authentication"] = {
            "session": {"start_time": "junk"}, "auth_result": "success"}
        self.assertEqual(probe.probe_inputs(value), ["authentication"])

    def test_existing_ssh_public_key_example_is_an_authentication_input(self):
        path = ROOT / "log-model/examples/host/ssh-public-key.expected-sdm-event.behavior.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("authentication", probe.probe_inputs(value))

    def test_process_execution_needs_execution_and_process_not_pid_or_private_name(self):
        for operation in ("execve", "execute", "spawn"):
            for role in ("subject", "object", "carriers"):
                for process_fact in ({"name": "sh"}, {"command_line": "sh -c id"}, {"file": {"path": "/bin/sh"}}):
                    value = self.bare_event(operation)
                    entity = {"entity_type": "process", "process": process_fact}
                    value[role] = [entity] if role == "carriers" else entity
                    self.assertEqual(probe.probe_inputs(value), ["process_execution"])
        for process_fact in ({"pid": 1}, {"name": ""}, {"name": True}, {"path": "/bin/sh"}, {"file": {}}):
            value = self.bare_event("execve")
            value["object"] = {"entity_type": "process", "process": process_fact}
            self.assertEqual(probe.probe_inputs(value), [], process_fact)
        value = self.bare_event("execve", "application")
        value["object"] = {"entity_type": "process", "process": {"name": "sh"}}
        self.assertEqual(probe.probe_inputs(value), [])
        value["behavior"].update({"layer": "system", "operation": "read"})
        self.assertEqual(probe.probe_inputs(value), [])
        value["behavior"]["operation"] = "execve"
        value["observation"]["observer"] = value.pop("object")
        self.assertEqual(probe.probe_inputs(value), [])

    def test_file_activity_requires_target_path_and_relevant_behavior(self):
        for layer in ("system", "application"):
            for kind in ("read", "change", "appear", "disappear"):
                value = self.bare_event("open", layer, kind)
                value["object"] = {"entity_type": "file", "file": {"path": "/tmp/x"}}
                self.assertEqual(probe.probe_inputs(value), ["file_activity"])
        for bad in (None, "", " ", True, {}, []):
            value = self.bare_event("open", kind="read")
            value["object"] = {"entity_type": "file", "file": {"path": bad}}
            self.assertEqual(probe.probe_inputs(value), [])
        for layer, kind in (("network", "read"), ("system", "flow")):
            value = self.bare_event("open", layer, kind)
            value["object"] = {"entity_type": "file", "file": {"path": "/tmp/x"}}
            self.assertEqual(probe.probe_inputs(value), [])
        value = self.bare_event("open", kind="read")
        value["subject"] = {"entity_type": "file", "file": {"path": "/tmp/x"}}
        self.assertEqual(probe.probe_inputs(value), [])

    def test_finding_requires_action_and_nonempty_registered_assertion_facts(self):
        for action in ("detect", "assess"):
            for assertion in ({"title": "Source detection"}, {"rule": "sig-1"}, {"category": "intrusion"},
                              {"confidence": 0}, {"mitre": {"technique_id": "T1059"}},
                              {"attack_direction": "W2L"},
                              {"kill_chain": [{"phase": "execution"}]},
                              {"attacker": [{"ref_id": "endpoint::192.0.2.1", "entity_type": "endpoint",
                                             "endpoint": {"ip": "192.0.2.1"}}]}):
                value = self.bare_event("unknown", "application", "read")
                value["observation"].update({"action": action, "assertion": assertion})
                self.assertEqual(probe.probe_inputs(value), ["source_finding"], assertion)
        for assertion in (None, False, [], {}, {"foo": 1}, {"title": ""}, {"title": True},
                          {"rule": {}}, {"mitre": {}}, {"mitre": {"private": "x"}},
                          {"attack_direction": "invalid-string"}, {"confidence": float("nan")},
                          {"kill_chain": []}, {"kill_chain": {"phase": "execution"}},
                          {"kill_chain": [{}]}, {"kill_chain": [{"phase": ""}]},
                          {"attacker": []}, {"attacker": [{}]}, {"confidence": True},
                          {"attacker": [{"ref_id": "private-id"}]},
                          {"attacker": [{"ref_id": "private-id", "entity_type": "private"}]}):
            value = self.bare_event("unknown")
            value["observation"].update({"action": "detect", "assertion": assertion})
            self.assertEqual(probe.probe_inputs(value), [], assertion)
        value = self.bare_event("unknown")
        value["observation"].update({"action": "observe", "assertion": {"title": "Source detection"}})
        self.assertEqual(probe.probe_inputs(value), [])
        value["meta"]["source_record"]["record_kind"] = "finding"
        value["observation"].pop("assertion")
        self.assertEqual(probe.probe_inputs(value), [])
        value["observation"].update({"action": "detect", "assertion": {"rule": "sig-1"}})
        value["behavior"].pop("type")
        self.assertEqual(probe.probe_inputs(value), ["source_finding"])
        value["observation"]["assertion"] = {"title": "Source detection", "attack_direction": "invalid-string"}
        self.assertEqual(probe.probe_inputs(value), ["source_finding"])


class BodyContractTests(unittest.TestCase):
    def body_event(self, group, direction="request"):
        value = event("http_request" if direction == "request" else "http_response")
        value["facets"]["http"] = {direction: group}
        return value

    def test_legacy_absence_and_known_empty_do_not_imply_body_available(self):
        value = event()
        self.assertEqual(probe.check_probe_extensions(value), [])
        self.assertEqual(probe.probe_inputs(value), ["http_request", "http_context"])
        for direction in ("request", "response"):
            for encoding in ("utf-8", "base64"):
                value = self.body_event({"body": "", "body_encoding": encoding}, direction)
                self.assertEqual(probe.check_probe_extensions(value), [])
                self.assertEqual(probe.probe_inputs(value), [])
            value = self.body_event({"body": " ", "body_encoding": "utf-8"}, direction)
            self.assertEqual(probe.probe_inputs(value), ["http_" + direction, "http_context", "http_" + direction + "_body"])

    def test_utf8_limit_counts_bytes_not_characters(self):
        for size, accepted in ((32767, True), (32768, True), (32769, False)):
            value = self.body_event({"body": "x" * size, "body_encoding": "utf-8"})
            self.assertEqual(not probe.check_probe_extensions(value), accepted)
            self.assertEqual("http_request_body" in probe.probe_inputs(value), accepted)
        for body, accepted in (("é" * 16384, True), ("é" * 16384 + "a", False), ("\ud800", False)):
            value = self.body_event({"body": body, "body_encoding": "utf-8"})
            self.assertEqual(not probe.check_probe_extensions(value), accepted)
            self.assertEqual("http_request_body" in probe.probe_inputs(value), accepted)

    def test_base64_limit_uses_decoded_bytes_and_strict_alphabet(self):
        for size, accepted in ((32767, True), (32768, True), (32769, False)):
            encoded = base64.b64encode(b"\xff" * size).decode("ascii")
            value = self.body_event({"body": encoded, "body_encoding": "base64"}, "response")
            self.assertEqual(not probe.check_probe_extensions(value), accepted)
            self.assertEqual("http_response_body" in probe.probe_inputs(value), accepted)
        for bad in ("$eA==", "eA==\n", "eA", "é", "===="):
            value = self.body_event({"body": bad, "body_encoding": "base64"})
            self.assertTrue(probe.check_probe_extensions(value))
            self.assertEqual(probe.probe_inputs(value), [])

    def test_body_metadata_types_and_dependencies(self):
        for direction in ("request", "response"):
            for group in ({"body": "x"}, {"body": None, "body_encoding": "utf-8"},
                          {"body": 1, "body_encoding": "utf-8"},
                          {"body": "x", "body_encoding": None},
                          {"body": "x", "body_encoding": []},
                          {"body": "x", "body_encoding": "UTF-8"},
                          {"body_encoding": "utf-8"}, {"body_truncated": False}, {"body_truncated": True}):
                value = self.body_event(group, direction)
                self.assertTrue(probe.check_probe_extensions(value), group)
                self.assertEqual(probe.probe_inputs(value), [])
            for field, bad_values in (("body_length", (None, True, -1, 1.0, "1", [])),
                                      ("body_truncated", (None, 0, 1, "false", {}))):
                for bad in bad_values:
                    group = {"body": "x", "body_encoding": "utf-8", field: bad}
                    self.assertTrue(probe.check_probe_extensions(self.body_event(group, direction)), (field, bad))
                    self.assertEqual(probe.probe_inputs(self.body_event(group, direction)), [])

    def test_length_without_body_is_valid_but_does_not_grant_inputs(self):
        self.assertEqual(probe.BODY_METADATA_CONTRACT, "http-body-metadata/2")
        for direction in ("request", "response"):
            for length in (0, 1, 32768, 1048576):
                with self.subTest(direction=direction, length=length):
                    value = self.body_event({"body_length": length}, direction)
                    before = copy.deepcopy(value)
                    self.assertEqual(probe.check_probe_extensions(value), [])
                    self.assertEqual(probe.probe_inputs(value), [])
                    self.assertEqual(value, before)
                    value["facets"]["http"][direction]["content_type"] = "application/octet-stream"
                    self.assertEqual(probe.check_probe_extensions(value), [])
                    self.assertEqual(probe.probe_inputs(value), ["http_" + direction, "http_context"])
            for bad in (None, True, False, -1, 1.0, "1", [], {}):
                value = self.body_event({"body_length": bad}, direction)
                self.assertTrue(probe.check_probe_extensions(value), (direction, bad))
                self.assertEqual(probe.probe_inputs(value), [])

    def test_length_without_body_cannot_carry_encoding_or_truncation(self):
        for direction in ("request", "response"):
            for metadata in ({"body_encoding": "utf-8"}, {"body_encoding": "base64"},
                             {"body_encoding": None}, {"body_truncated": True},
                             {"body_truncated": False}, {"body_truncated": None},
                             {"body_encoding": "utf-8", "body_truncated": False}):
                value = self.body_event({"body_length": 10, **metadata}, direction)
                self.assertTrue(probe.check_probe_extensions(value), (direction, metadata))
                self.assertEqual(probe.probe_inputs(value), [])

    def test_length_metadata_preserves_other_direction_and_correlation(self):
        value = event()
        value["facets"]["http"]["request"] = {"body_length": 1048576}
        value["facets"]["http"]["response"] = {"body": "ok", "body_encoding": "utf-8"}
        before = copy.deepcopy(value)
        self.assertEqual(probe.check_probe_extensions(value), [])
        self.assertEqual(probe.probe_inputs(value), ["http_response", "http_context", "http_response_body"])
        self.assertEqual(probe.correlation_key(value, "http"), ("tenant-a", "device::probe-a", "0", "0"))
        self.assertEqual(value, before)
        value["facets"]["http"]["request"]["body_length"] = -1
        self.assertTrue(probe.check_probe_extensions(value))
        self.assertEqual(probe.probe_inputs(value), ["http_response", "http_context", "http_response_body"])
        self.assertEqual(probe.correlation_key(value, "http"), ("tenant-a", "device::probe-a", "0", "0"))

    def test_empty_body_cannot_disguise_omitted_nonempty_body(self):
        for direction in ("request", "response"):
            value = self.body_event({"body": "", "body_encoding": "utf-8",
                                     "body_length": 0, "body_truncated": False}, direction)
            self.assertEqual(probe.check_probe_extensions(value), [])
            self.assertEqual(probe.probe_inputs(value), [])
            value["facets"]["http"][direction]["body_length"] = 10
            self.assertTrue(probe.check_probe_extensions(value))
            self.assertEqual(probe.probe_inputs(value), [])

    def test_original_length_and_truncation_constraints(self):
        for encoding, body in (("utf-8", "é"), ("base64", "w6k=")):
            for flag, length, accepted in ((None, None, True), (None, 2, True), (None, 3, True),
                                          (None, 1, False), (False, None, True), (False, 2, True),
                                          (False, 3, False), (True, None, True), (True, 2, False),
                                          (True, 3, True), (True, 1, False)):
                group = {"body": body, "body_encoding": encoding}
                if flag is not None:
                    group["body_truncated"] = flag
                if length is not None:
                    group["body_length"] = length
                self.assertEqual(not probe.check_probe_extensions(self.body_event(group)), accepted,
                                 (encoding, flag, length))
                self.assertEqual("http_request_body" in probe.probe_inputs(self.body_event(group)), accepted)

    def test_private_body_is_not_validated_or_promoted(self):
        value = event()
        value["facets"]["http"].pop("request")
        value["extensions"] = {"source_private": {"body": "x" * 32769, "body_encoding": "bad"}}
        self.assertEqual(probe.check_probe_extensions(value), [])
        self.assertEqual(probe.probe_inputs(value), [])

    def test_body_qualification_is_directional_and_independent_of_other_fields(self):
        value = event("download")
        value["behavior"].update({"layer": "application", "type": "read"})
        value["facets"]["http"] = {
            "version": None,
            "request": {"query": "", "body": "request", "body_encoding": "utf-8"},
            "response": {"status_code": 200, "body": "bad", "body_encoding": "base64"}}
        before = copy.deepcopy(value)
        self.assertTrue(probe.check_probe_extensions(value))
        self.assertEqual(probe.probe_inputs(value), ["http_context", "http_request_body"])
        self.assertEqual(value, before)
        value["facets"]["http"]["response"]["body"] = "cmVzcG9uc2U="
        self.assertEqual(probe.probe_inputs(value), ["http_context", "http_request_body", "http_response_body"])
        value["facets"]["http"]["request"]["body_length"] = 0
        self.assertEqual(probe.probe_inputs(value), ["http_context", "http_response_body"])
        value["behavior"].pop("type")
        self.assertEqual(probe.probe_inputs(value), ["http_context", "http_response_body"])


class CorrelationAndCliTests(unittest.TestCase):
    def test_all_four_scopes_partition_http_and_dns_transactions(self):
        value = event()
        value["facets"]["dns"] = {"transaction_id": "0"}
        for protocol in ("http", "dns"):
            baseline = probe.correlation_key(value, protocol)
            self.assertIsNotNone(baseline)
            for path in (("meta", "tenant_id"), ("observation", "observer", "ref_id"),
                         ("facets", "network", "session_id"), ("facets", protocol, "transaction_id")):
                changed = copy.deepcopy(value)
                node = changed
                for name in path[:-1]:
                    node = node[name]
                node[path[-1]] += "-other"
                self.assertNotEqual(probe.correlation_key(changed, protocol), baseline, path)
                for bad in (None, "", " ", 0, True, {}, []):
                    node[path[-1]] = bad
                    self.assertIsNone(probe.correlation_key(changed, protocol), (path, bad))
                node.pop(path[-1])
                self.assertIsNone(probe.correlation_key(changed, protocol), path)

    def test_no_invented_scope_or_wire_id_fallback(self):
        value = event("dns_query")
        value["facets"]["dns"] = {"question": {"name": "example.com"}, "header": {"id": 0}}
        self.assertIsNone(probe.correlation_key(value, "dns"))
        value["facets"]["dns"]["transaction_id"] = "0"
        value["facets"]["network"].pop("session_id")
        self.assertEqual(probe.check_probe_extensions(value), [])
        self.assertIsNone(probe.correlation_key(value, "dns"))
        value["facets"]["network"]["session_id"] = "0"
        value["observation"].pop("observer")
        self.assertIsNone(probe.correlation_key(value, "dns"))
        value["observation"]["observer"] = {"ref_id": "device::probe-a"}
        value["meta"].pop("tenant_id")
        value["tenant_id"] = "tenant-a"
        self.assertIsNone(probe.correlation_key(value, "dns"))
        for bad in ("tls", "HTTP", "", None, []):
            with self.assertRaises(ValueError):
                probe.correlation_key(value, bad)

    def test_invalid_optional_fields_only_disable_dependent_consumers(self):
        for protocol, name in (("http", "version"), ("http", "transaction_id"),
                               ("dns", "transaction_id"), ("network", "session_id")):
            for bad in (None, "", " ", 0, True, [], {}):
                value = event()
                value["facets"]["dns"] = {"transaction_id": "dns-0"}
                value["facets"].setdefault(protocol, {})[name] = bad
                self.assertTrue(probe.check_probe_extensions(value), (protocol, name, bad))
                self.assertEqual(probe.probe_inputs(value), ["http_request", "http_context"])
                http_available = name == "version" or protocol == "dns"
                dns_available = protocol == "http"
                self.assertEqual(probe.correlation_key(value, "http") is not None, http_available)
                self.assertEqual(probe.correlation_key(value, "dns") is not None, dns_available)
        value = event()
        value["facets"]["http"]["request"]["query"] = ""
        value["facets"]["http"]["response"] = {"content_type": None, "body": "bad", "body_encoding": "base64"}
        self.assertTrue(probe.check_probe_extensions(value))
        self.assertEqual(probe.probe_inputs(value), ["http_request", "http_context"])
        self.assertEqual(probe.correlation_key(value, "http"), ("tenant-a", "device::probe-a", "0", "0"))

    def test_correlation_requires_only_its_four_fields_not_behavior_or_http_content(self):
        value = event()
        value["facets"]["dns"] = {"transaction_id": "dns-0"}
        expected_http = ("tenant-a", "device::probe-a", "0", "0")
        expected_dns = ("tenant-a", "device::probe-a", "0", "dns-0")
        value["event_kind"] = "not-behavior"
        value["behavior"] = None
        value["facets"]["http"].update({"version": {}, "request": {"query": "", "body": 1}})
        self.assertTrue(probe.check_probe_extensions(value))
        self.assertEqual(probe.probe_inputs(value), [])
        self.assertEqual(probe.correlation_key(value, "http"), expected_http)
        self.assertEqual(probe.correlation_key(value, "dns"), expected_dns)

    def test_wrong_container_types_are_safe(self):
        for bad in (None, [], True, 0, "x"):
            self.assertTrue(probe.check_probe_extensions(bad))
            self.assertEqual(probe.probe_inputs(bad), [])
            self.assertIsNone(probe.correlation_key(bad, "http"))
            for field in ("behavior", "facets", "observation", "meta", "subject", "object"):
                value = event()
                value[field] = bad
                if field in ("behavior", "facets"):
                    self.assertEqual(probe.probe_inputs(value), [])
                else:
                    self.assertEqual(probe.probe_inputs(value), ["http_request", "http_context"])
                if field in ("facets", "observation", "meta"):
                    self.assertIsNone(probe.correlation_key(value, "http"))
        self.assertEqual(probe.check_probe_extensions({}), [])

    def test_cli_accepts_length_only_without_printing_values_or_granting_body(self):
        value = event()
        value["facets"]["http"]["request"] = {"body_length": 987654321}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "length-only.json"
            path.write_text(json.dumps(value), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(probe.main([str(path)]), 0)
            self.assertNotIn("987654321", output.getvalue())
            row = json.loads(output.getvalue())
            self.assertEqual(row["errors"], [])
            self.assertEqual(row["inputs"], [])
            self.assertIs(row["http_correlation_key_available"], True)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), value)

    def test_cli_reports_availability_without_values_or_body(self):
        value = event()
        value["facets"]["http"]["request"] = {
            "method": "GET", "headers": [{"name": "Authorization", "value": "PRIVATE-HEADER-MARKER"}],
            "body": "PRIVATE-BODY-MARKER", "body_encoding": "utf-8"}
        value["meta"]["tenant_id"] = "PRIVATE-TENANT-MARKER"
        value["facets"]["network"]["session_id"] = "PRIVATE-SESSION-MARKER"
        value["facets"]["http"]["transaction_id"] = "PRIVATE-TRANSACTION-MARKER"
        with tempfile.TemporaryDirectory() as directory:
            good = Path(directory) / "good.json"
            bad = Path(directory) / "bad.json"
            missing = Path(directory) / "missing.json"
            good.write_text(json.dumps(value), encoding="utf-8")
            value["facets"]["http"]["request"]["body_encoding"] = "PRIVATE-INVALID-MARKER"
            bad.write_text(json.dumps(value), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = probe.main([str(good), str(bad), str(missing)])
            self.assertNotEqual(result, 0)
            text = output.getvalue()
            for secret in ("PRIVATE-BODY-MARKER", "PRIVATE-TENANT-MARKER", "PRIVATE-INVALID-MARKER",
                           "PRIVATE-HEADER-MARKER", "PRIVATE-SESSION-MARKER", "PRIVATE-TRANSACTION-MARKER",
                           "device::probe-a"):
                self.assertNotIn(secret, text)
            rows = [json.loads(line) for line in text.splitlines()]
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["inputs"], ["http_request", "http_context", "http_request_body"])
            self.assertIs(rows[0]["http_correlation_key_available"], True)
            self.assertIs(rows[0]["dns_correlation_key_available"], False)
            self.assertEqual(rows[0]["errors"], [])
            self.assertTrue(rows[1]["errors"])
            self.assertTrue(rows[2]["errors"])
            self.assertEqual(rows[1]["inputs"], ["http_request", "http_context"])
            self.assertIs(rows[1]["http_correlation_key_available"], True)
            self.assertIs(rows[1]["dns_correlation_key_available"], False)
            self.assertEqual(rows[2]["inputs"], [])
            self.assertIs(rows[2]["http_correlation_key_available"], False)
            bad.write_bytes(b'{"body":"PRIVATE-BODY-MARKER", invalid}')
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertNotEqual(probe.main([str(bad)]), 0)
            self.assertNotIn("PRIVATE-BODY-MARKER", output.getvalue())
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(probe.main([str(good)]), 0)


if __name__ == "__main__":
    unittest.main()
