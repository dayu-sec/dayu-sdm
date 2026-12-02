#!/usr/bin/env python3
"""Source-independent probe facts and optional observation-extension validation.

This consumer checks standard facets only; it is not a parser or detection engine.
CLI diagnostics intentionally never include field values, bodies, or correlation IDs.
"""
from __future__ import annotations

import base64
import binascii
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

BODY_METADATA_CONTRACT = "http-body-metadata/2"
MAX_BODY_BYTES = 32768

_v2_02_spec = importlib.util.spec_from_file_location(
    "sdm_http_network_v2_02", Path(__file__).with_name("validate_http_network_v2_02.py"))
_v2_02 = importlib.util.module_from_spec(_v2_02_spec)
_v2_02_spec.loader.exec_module(_v2_02)


def _schema_version(event: dict):
    return _object(event.get("meta")).get("schema_version", "2.0")


def _has_body(group: dict, path: str, version) -> bool:
    if version == "2.02":
        body = group.get("body")
        return (isinstance(body, dict) and isinstance(body.get("content"), str)
                and bool(body["content"]) and not _v2_02.body_errors(body, path + ".body"))
    return (isinstance(group.get("body"), str) and bool(group["body"])
            and not _body_errors(group, path))


def _object(value) -> dict:
    return value if isinstance(value, dict) else {}


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _headers(value) -> bool:
    """Accept raw headers or an ordered list; never flatten duplicate names."""
    return _text(value) or (
        isinstance(value, list) and bool(value) and all(
            isinstance(header, dict) and _text(header.get("name")) and
            isinstance(header.get("value"), str)
            for header in value))


def _request_target(name: str, value, event: dict) -> bool:
    if not _text(value) or "#" in value:
        return False
    if name == "path":
        valid = (value == "*" or value.startswith("/")) and "?" not in value
    else:
        valid = not value.startswith("?")
    obj = _object(event.get("object"))
    url = _object(obj.get("url"))
    duplicated = obj.get("entity_type") == "url" and any(
        url.get(field) for field in ("full", "path", "query"))
    return valid and not duplicated


def _entities(event: dict):
    """Behavior participants, not the observer or source-asserted entities."""
    yield _object(event.get("subject"))
    yield _object(event.get("object"))
    carriers = event.get("carriers")
    if isinstance(carriers, list):
        for carrier in carriers:
            yield _object(carrier)


def _authentication_fact(auth: dict) -> bool:
    if any(_text(auth.get(name)) for name in
           ("auth_type", "auth_result", "auth_failure_reason", "session_id")):
        return True
    key = _object(auth.get("public_key"))
    fingerprint = _object(key.get("fingerprint"))
    if _text(key.get("algorithm")):
        return True
    session = _object(auth.get("session"))
    for name in ("start_time", "end_time"):
        timestamp = session.get(name)
        if not _text(timestamp):
            continue
        try:
            if datetime.fromisoformat(timestamp.upper().replace("Z", "+00:00")).tzinfo is not None:
                return True
        except ValueError:
            pass
    value = fingerprint.get("value")
    if not isinstance(value, str):
        return False
    if fingerprint.get("algorithm") == "MD5":
        octets = value.split(":")
        return len(octets) == 16 and all(
            len(octet) == 2 and all(char in "0123456789abcdef" for char in octet) for octet in octets)
    if fingerprint.get("algorithm") == "SHA256":
        try:
            raw = base64.b64decode(value + "=", validate=True)
        except (ValueError, binascii.Error):
            return False
        return len(raw) == 32 and base64.b64encode(raw).decode("ascii").rstrip("=") == value
    return False


def _assertion_fact(assertion: dict) -> bool:
    if any(_text(assertion.get(name)) for name in (
            "title", "severity", "category", "category_code", "rule",
            "vulnerability", "malware", "conclusion")):
        return True
    if assertion.get("attack_direction") in ("L2L", "L2W", "W2L", "W2W", "unknown"):
        return True
    confidence = assertion.get("confidence")
    if _text(confidence) or type(confidence) in (int, float) and float("-inf") < confidence < float("inf"):
        return True
    kill_chain = assertion.get("kill_chain")
    has_phase = isinstance(kill_chain, list) and any(
        _text(_object(phase).get("phase")) for phase in kill_chain)
    if has_phase or any(
            _text(_object(assertion.get("mitre")).get(name))
            for name in ("tactic", "technique", "technique_id")):
        return True
    return any(
        isinstance(assertion.get(role), list) and any(
            isinstance(entity, dict) and _text(entity.get("ref_id")) and entity.get("entity_type") in (
                "user", "account", "host", "endpoint", "process", "file", "service", "domain",
                "url", "device", "resource", "application", "cloud", "container", "certificate", "script")
            for entity in assertion[role])
        for role in ("attacker", "victim", "affected", "attacker[]", "victim[]", "affected[]"))


def _body_errors(group: dict, path: str) -> list[str]:
    errors: list[str] = []
    fields = ("body", "body_encoding", "body_truncated", "body_length")
    if not any(name in group for name in fields):
        return errors
    if "body_length" in group and (type(group["body_length"]) is not int or group["body_length"] < 0):
        errors.append(f"{path}.body_length must be a nonnegative integer")
    if "body" not in group:
        for name in ("body_encoding", "body_truncated"):
            if name in group:
                errors.append(f"{path}.{name} requires body")
        return errors
    body = group["body"]
    encoding = group.get("body_encoding")
    if not isinstance(body, str):
        errors.append(f"{path}.body must be a string")
    if not isinstance(encoding, str) or encoding not in ("utf-8", "base64"):
        errors.append(f"{path}.body_encoding must be utf-8 or base64")
    if "body_truncated" in group and type(group["body_truncated"]) is not bool:
        errors.append(f"{path}.body_truncated must be a boolean")
    size = None
    if isinstance(body, str) and encoding == "utf-8":
        try:
            size = len(body.encode("utf-8"))
        except UnicodeEncodeError:
            errors.append(f"{path}.body must contain valid UTF-8 text")
    elif isinstance(body, str) and encoding == "base64":
        try:
            size = len(base64.b64decode(body, validate=True))
        except (ValueError, binascii.Error):
            errors.append(f"{path}.body must contain strict base64")
    if size is not None:
        if size > MAX_BODY_BYTES:
            errors.append(f"{path}.body exceeds the 32768 decoded-byte limit")
        length = group.get("body_length")
        if type(length) is int and length >= 0:
            if length < size:
                errors.append(f"{path}.body_length must not be smaller than captured bytes")
            elif group.get("body_truncated") is False and length != size:
                errors.append(f"{path}.body_length must equal captured bytes when not truncated")
            elif group.get("body_truncated") is True and length <= size:
                errors.append(f"{path}.body_length must exceed captured bytes when truncated")
    return errors


def check_http_request_target_extensions(event: dict) -> list[str]:
    """facets.http.request.path/query：只承载 HTTP 事务 request-target 上下文，不是 URL 身份。"""
    errors: list[str] = []
    facets = event.get("facets")
    if not isinstance(facets, dict):
        return errors
    http = facets.get("http")
    request = http.get("request") if isinstance(http, dict) else None
    if not isinstance(request, dict):
        return errors
    path, query = request.get("path"), request.get("query")
    if path is not None:
        if not isinstance(path, str) or not path:
            errors.append("facets.http.request.path 必须是非空字符串；无值应省略")
        elif path != "*" and not path.startswith("/"):
            errors.append("facets.http.request.path 必须是 origin-form 路径；异常 request-target 留来源私有区")
        elif "?" in path:
            errors.append("facets.http.request.path 不得包含 query；应按第一个 ? 拆分")
    if query is not None:
        if not isinstance(query, str) or not query:
            errors.append("facets.http.request.query 必须是非空字符串；无值应省略")
        elif query.startswith("?"):
            errors.append("facets.http.request.query 不含前导 ?")
    for name, value in (("path", path), ("query", query)):
        if isinstance(value, str) and "#" in value:
            errors.append(f"facets.http.request.{name} 不得含 fragment；request-target 不含 fragment，异常原值留来源私有区")
    obj = event.get("object")
    if isinstance(obj, dict) and obj.get("entity_type") == "url" and (path or query):
        url = obj.get("url")
        if isinstance(url, dict) and (url.get("full") or url.get("path") or url.get("query")):
            errors.append("object.url 与 facets.http.request.path/query 不得重复承载同一事实")
    return errors


def check_probe_extensions(event: dict) -> list[str]:
    """Validate optional probe fields without requiring them on legacy events."""
    if not isinstance(event, dict):
        return ["event must be an object"]
    errors = check_http_request_target_extensions(event)
    facets = _object(event.get("facets"))
    for protocol in ("network", "http", "dns"):
        facet = _object(facets.get(protocol))
        names = ("session_id",) if protocol == "network" else ("transaction_id",)
        if protocol == "http":
            names += ("version",)
        for name in names:
            if name in facet and not _text(facet[name]):
                errors.append(f"facets.{protocol}.{name} must be a nonempty string")
    version = _schema_version(event)
    if version == "2.02":
        return errors + _v2_02.check(event)
    if version != "2.0":
        return errors + ["unsupported meta.schema_version"]
    network = _object(facets.get("network"))
    if any(name in network for name in ("encapsulation", "capture")):
        errors.append("standard network encapsulation/capture requires schema_version 2.02")
    http = _object(facets.get("http"))
    response = _object(http.get("response"))
    if "content_type" in response and not _text(response["content_type"]):
        errors.append("facets.http.response.content_type must be a nonempty string")
    for direction in ("request", "response"):
        group = _object(http.get(direction))
        if "headers" in group and not _headers(group["headers"]):
            errors.append(f"facets.http.{direction}.headers must be nonempty raw text or ordered name/value objects")
        errors.extend(_body_errors(group, f"facets.http.{direction}"))
    return errors


def probe_inputs(event: dict) -> list[str]:
    """Qualify each public input from its own usable facts, independently of strict errors."""
    if not isinstance(event, dict) or event.get("event_kind") != "behavior":
        return []
    behavior = _object(event.get("behavior"))
    layer, kind = behavior.get("layer"), behavior.get("type")
    if layer not in ("network", "system", "application") or (
            "type" in behavior and kind not in ("appear", "read", "change", "disappear", "flow")):
        return []
    operation = behavior.get("operation")
    facets = _object(event.get("facets"))
    http = _object(facets.get("http"))
    request = _object(http.get("request"))
    response = _object(http.get("response"))
    version = _schema_version(event)
    if version not in ("2.0", "2.02"):
        return []
    request_body = _has_body(request, "facets.http.request", version)
    response_body = _has_body(response, "facets.http.response", version)
    request_fact = (
        any(_text(request.get(name)) for name in
            ("method", "host", "user_agent", "referer", "content_type")) or
        any(_request_target(name, request.get(name), event) for name in ("path", "query")) or
        _headers(request.get("headers")) or request_body)
    status = response.get("status_code")
    response_fact = (
        type(status) is int and 100 <= status <= 599 or _headers(response.get("headers")) or
        _text(response.get("content_type")) or response_body)
    network_flow = layer == "network" and kind == "flow"
    inputs: list[str] = []
    if network_flow and operation == "http_request" and request_fact:
        inputs.append("http_request")
    if network_flow and operation in ("http_request", "http_response") and response_fact:
        inputs.append("http_response")
    dns = _object(facets.get("dns"))
    if network_flow and operation == "dns_query" and _text(_object(dns.get("question")).get("name")):
        inputs.append("dns_query")
    code = _object(dns.get("response")).get("code")
    answers = dns.get("answers")
    has_answers = isinstance(answers, list) and any(
        isinstance(answer, dict) and any(_text(answer.get(name)) for name in ("name", "type", "class", "address"))
        for answer in answers)
    if network_flow and operation in ("dns_query", "dns_response") and (
            _text(code) or type(code) is int and code >= 0 or has_answers):
        inputs.append("dns_response")
    if network_flow and operation in ("connect", "disconnect", "transfer") and _text(
            _object(facets.get("network")).get("protocol")):
        if all(_object(event.get(role)).get("entity_type") == "endpoint" and
               _text(_object(_object(event.get(role)).get("endpoint")).get("ip"))
               for role in ("subject", "object")):
            inputs.append("network_flow")
    if request_fact or response_fact:
        inputs.append("http_context")
    if request_body:
        inputs.append("http_request_body")
    if response_body:
        inputs.append("http_response_body")
    if layer in ("system", "application") and operation in (
            "authenticate", "login", "login_failed", "login_password", "login_publickey", "logout", "su", "sudo") and (
            any(entity.get("entity_type") == "account" and _text(_object(entity.get("account")).get("name"))
                for entity in _entities(event)) or _authentication_fact(_object(facets.get("authentication")))):
        inputs.append("authentication")
    if layer == "system" and operation in ("execve", "execute", "spawn") and any(
            entity.get("entity_type") == "process" and (
                any(_text(_object(entity.get("process")).get(name)) for name in ("name", "command_line")) or
                _text(_object(_object(entity.get("process")).get("file")).get("path")))
            for entity in _entities(event)):
        inputs.append("process_execution")
    obj = _object(event.get("object"))
    if layer in ("system", "application") and kind in ("read", "change", "appear", "disappear") and (
            obj.get("entity_type") == "file" and _text(_object(obj.get("file")).get("path"))):
        inputs.append("file_activity")
    observation = _object(event.get("observation"))
    if observation.get("action") in ("detect", "assess") and _assertion_fact(_object(observation.get("assertion"))):
        inputs.append("source_finding")
    return inputs


def correlation_key(event: dict, protocol: str) -> tuple[str, str, str, str] | None:
    """Return a tenant/observer/session/transaction key only when fully scoped."""
    if protocol not in ("http", "dns"):
        raise ValueError("protocol must be http or dns")
    if not isinstance(event, dict):
        return None
    facets = _object(event.get("facets"))
    values = (_object(event.get("meta")).get("tenant_id"),
              _object(_object(event.get("observation")).get("observer")).get("ref_id"),
              _object(facets.get("network")).get("session_id"),
              _object(facets.get(protocol)).get("transaction_id"))
    return values if all(_text(value) for value in values) else None


def main(argv: list[str] | None = None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    if not paths:
        print("usage: validate_probe_observation.py JSON_PATH [JSON_PATH ...]", file=sys.stderr)
        return 2
    failed = False
    for filename in paths:
        inputs: list[str] = []
        http_key = dns_key = False
        try:
            event = json.loads(Path(filename).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            errors = ["could not read a UTF-8 JSON event"]
        else:
            errors = check_probe_extensions(event)
            inputs = probe_inputs(event)
            http_key = correlation_key(event, "http") is not None
            dns_key = correlation_key(event, "dns") is not None
        print(json.dumps({"path": str(filename), "inputs": inputs,
                          "http_correlation_key_available": http_key,
                          "dns_correlation_key_available": dns_key,
                          "errors": errors}, ensure_ascii=True))
        failed = failed or bool(errors)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
