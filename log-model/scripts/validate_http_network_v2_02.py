#!/usr/bin/env python3
"""2.02 HTTP/网络标准事实的结构与跨字段校验；错误不回显正文、首部或地址。"""
from __future__ import annotations

import base64
import binascii
import json
import math
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "log-model/contracts/schemas/http-network.v2.02.schema.json"
MAX_BODY_BYTES = 32768


@lru_cache(maxsize=1)
def validator():
    # 2.02 使用 unevaluatedProperties，不能由旧版简化 Schema 校验器假装通过。
    from jsonschema import Draft202012Validator, FormatChecker
    return Draft202012Validator(json.loads(CONTRACT.read_text(encoding="utf-8")),
                               format_checker=FormatChecker())


def structural_errors(value, definition: str | None = None, path="facets") -> list[str]:
    try:
        check = validator()
    except ImportError:
        return ["2.02 validation requires jsonschema>=4.18; validation unavailable"]
    if definition:
        check = check.evolve(schema={"$ref": "#/$defs/" + definition,
                                     "$defs": check.schema["$defs"]})
    # 只打印 Schema 关键字与固定槽位路径，不输出源值或未知字段名。
    def safe_segment(part):
        if isinstance(part, int):
            return "[]"
        known = {"http", "network", "request", "response", "body", "content", "encoding",
                 "headers", "name", "value", "representation", "original_bytes", "observed_bytes", "captured_bytes",
                 "completeness", "local_truncated", "flush_reason", "encapsulation", "depth", "type",
                 "protocol", "source", "destination", "ip", "port", "capture", "packet_source",
                 "version", "transaction_id", "duration", "content_type", "content_length",
                 "method", "host", "path", "query", "user_agent", "referer", "forwarded_for"}
        return str(part) if part in known else "<field>"
    return [f"{path}{''.join('.' + safe_segment(p) for p in error.absolute_path)}: invalid {error.validator}"
            for error in check.iter_errors(value)]


def decoded_size(body: dict) -> int | None:
    content, encoding = body.get("content"), body.get("encoding")
    if not isinstance(content, str):
        return None
    try:
        if encoding == "utf-8":
            return len(content.encode("utf-8"))
        if encoding == "base64":
            raw = base64.b64decode(content, validate=True)
            # canonical base64；拒绝多余 padding / 非规范表示。
            if base64.b64encode(raw).decode("ascii") == content:
                return len(raw)
    except (ValueError, binascii.Error, UnicodeEncodeError):
        pass
    return None


def body_errors(body, path="body") -> list[str]:
    errors = structural_errors(body, "http_body", path)
    if not isinstance(body, dict):
        return errors
    size = decoded_size(body)
    if "content" in body:
        if size is None:
            errors.append(f"{path}.content: invalid encoded content")
        elif size > MAX_BODY_BYTES:
            errors.append(f"{path}.content: exceeds 32768 decoded bytes")
    for name in ("original_bytes", "observed_bytes", "captured_bytes"):
        if name in body and type(body[name]) is not int:
            errors.append(f"{path}.{name}: must be an integer, not a boolean or float")
    counts = {name: value for name in ("original_bytes", "observed_bytes", "captured_bytes")
              if type(value := body.get(name)) is int and value >= 0}
    if size is not None:
        if "captured_bytes" in counts and counts["captured_bytes"] != size:
            errors.append(f"{path}.captured_bytes: must equal decoded content bytes")
        counts.setdefault("captured_bytes", size)
    for larger, smaller in (("original_bytes", "observed_bytes"),
                            ("observed_bytes", "captured_bytes"),
                            ("original_bytes", "captured_bytes")):
        if larger in counts and smaller in counts and counts[larger] < counts[smaller]:
            errors.append(f"{path}: {larger} must not be smaller than {smaller}")
    completeness = body.get("completeness")
    if completeness == "complete":
        if body.get("local_truncated") is True:
            errors.append(f"{path}: local truncation contradicts complete")
        if len(set(counts.values())) > 1:
            errors.append(f"{path}: complete requires equal known byte counts")
    if completeness == "partial" or body.get("local_truncated") is True:
        if counts.get("original_bytes") == 0:
            errors.append(f"{path}: confirmed empty original cannot be partially captured")
        if "original_bytes" in counts and "captured_bytes" in counts and counts["original_bytes"] <= counts["captured_bytes"]:
            errors.append(f"{path}: partial capture requires original_bytes greater than captured bytes")
    return errors


def check(event: dict) -> list[str]:
    facets = event.get("facets", {})
    if not isinstance(facets, dict):
        return ["facets: must be an object"]
    # 本模块只验 HTTP 和网络新增事实，不改变其它 facet 的兼容边界。
    scope = {name: facets[name] for name in ("http", "network") if name in facets}
    errors = structural_errors(scope)
    http = facets.get("http")
    if isinstance(http, dict):
        if "duration" in http and (type(http["duration"]) not in (int, float)
                                   or (type(http["duration"]) is float and not math.isfinite(http["duration"]))
                                   or http["duration"] < 0):
            errors.append("facets.http.duration: must be a finite nonnegative number")
        for direction in ("request", "response"):
            group = http.get(direction)
            if isinstance(group, dict):
                for name in ("status_code", "content_length"):
                    if name in group and type(group[name]) is not int:
                        errors.append(f"facets.http.{direction}.{name}: must be an integer")
                if "body" in group:
                    errors.extend(body_errors(group["body"], f"facets.http.{direction}.body"))
    network = facets.get("network")
    layers = network.get("encapsulation") if isinstance(network, dict) else None
    if isinstance(layers, list):
        for layer in layers:
            if not isinstance(layer, dict):
                continue
            if "depth" in layer and type(layer["depth"]) is not int:
                errors.append("facets.network.encapsulation[].depth: must be an integer")
            for name in ("source", "destination"):
                endpoint = layer.get(name)
                if isinstance(endpoint, dict) and "port" in endpoint and type(endpoint["port"]) is not int:
                    errors.append(f"facets.network.encapsulation[].{name}.port: must be an integer")
        depths = [layer["depth"] for layer in layers if isinstance(layer, dict)
                  and type(layer.get("depth")) is int and layer["depth"] >= 1]
        if depths != sorted(set(depths)):
            errors.append("facets.network.encapsulation: known depths must be unique and increase outside-in")
    return list(dict.fromkeys(errors))
