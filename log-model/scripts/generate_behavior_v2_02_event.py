#!/usr/bin/env python3
"""显式将已验证的 2.0 事件迁移为 2.02；不自动提升来源私有字段、不丢弃未知事实。"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "sdm_behavior_validator", Path(__file__).with_name("validate_behavior_event.py"))
_behavior = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_behavior)


REPRESENTATIONS = ("content_encoded", "content_decoded", "parser_output")


def migrate(event: dict, mapping_id: str, representations: dict[str, str] | None = None) -> dict:
    from jsonschema import Draft202012Validator, FormatChecker
    if not isinstance(event, dict) or not isinstance(event.get("meta"), dict):
        raise ValueError("source must be a behavior envelope")
    if event["meta"].get("schema_version") != "2.0":
        raise ValueError("source schema_version must be 2.0")
    if not isinstance(mapping_id, str) or not mapping_id.strip() or mapping_id == event["meta"].get("mapping_id"):
        raise ValueError("a new nonempty mapping_id is required")
    fields = json.loads(_behavior.FIELDS.read_text(encoding="utf-8"))
    old_schema = json.loads(_behavior.SCHEMA.read_text(encoding="utf-8"))
    if (list(Draft202012Validator(old_schema).iter_errors(event)) or _behavior.check(event, fields)):
        raise ValueError("source failed 2.0 validation; no migration performed")
    result = copy.deepcopy(event)
    result["meta"].update(schema_version="2.02", mapping_id=mapping_id)
    http = result.get("facets", {}).get("http", {})
    for direction in ("request", "response"):
        group = http.get(direction, {})
        if not isinstance(group, dict):
            continue
        body = {}
        if "body" in group:
            body["content"] = group.pop("body")
            body["encoding"] = group.pop("body_encoding")
            # 字节数按实际表示解码，不按字符数、Content-Length 或原长代填。
            body["captured_bytes"] = _behavior._probe._v2_02.decoded_size(body)
        if "body_length" in group:
            body["original_bytes"] = group.pop("body_length")
        if "body_truncated" in group:
            body["completeness"] = "partial" if group.pop("body_truncated") else "complete"
        if body:
            # 结构校验不能证明旧适配器的实际处理阶段；调用者须按方向确认，禁止猜填。
            representation = (representations or {}).get(direction)
            if representation not in REPRESENTATIONS:
                raise ValueError("explicit confirmed body representation is required for each migrated direction")
            body["representation"] = representation
            group["body"] = body
    new_schema = json.loads(_behavior.SCHEMA_V2_02.read_text(encoding="utf-8"))
    if (list(Draft202012Validator(new_schema, format_checker=FormatChecker()).iter_errors(result))
            or _behavior.check(result, fields)):
        raise ValueError("target failed 2.02 validation; resolve source fields explicitly, no facts were silently dropped")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="已验证的 2.0 逻辑事件 JSON 文件")
    parser.add_argument("--mapping-id", required=True)
    parser.add_argument("--request-representation", choices=REPRESENTATIONS,
                        help="有请求正文或正文元信息时必填；先确认来源实际阶段")
    parser.add_argument("--response-representation", choices=REPRESENTATIONS,
                        help="有响应正文或正文元信息时必填；先确认来源实际阶段")
    args = parser.parse_args()
    try:
        event = json.loads(Path(args.source).read_text(encoding="utf-8"))
        result = migrate(event, args.mapping_id, {
            "request": args.request_representation, "response": args.response_representation})
    except ImportError:
        parser.exit(2, "migration requires jsonschema>=4.18\n")
    except (OSError, UnicodeError, json.JSONDecodeError):
        parser.exit(2, "could not read a UTF-8 JSON event\n")
    except ValueError as error:
        parser.exit(1, str(error) + "\n")
    # stdout 是显式请求的事件载荷，不打印到诊断；调用者应重定向到受控文件。
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
