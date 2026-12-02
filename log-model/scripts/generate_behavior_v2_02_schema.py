#!/usr/bin/env python3
"""从保留的 2.0 信封与 2.02 协议契约生成独立候选 Schema，不覆盖 07。"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "log-model/docs/main/07-sdm-event-behavior.schema.json"
PROTOCOL = ROOT / "log-model/contracts/schemas/http-network.v2.02.schema.json"
OUTPUT = ROOT / "log-model/docs/main/08-sdm-event-behavior.v2.02.schema.json"
KAFKA_OUTPUT = ROOT / "log-model/docs/main/08-sdm-event-behavior-kafka.v2.02.schema.json"


def protocol_fields(protocol: dict) -> list[dict]:
    """同一份机器契约生成页面/metadata 字段，禁止把 2.0 Text body 与 2.02 JSON 混用。"""
    rows = []

    def resolve(node):
        if "$ref" in node:
            return {**protocol["$defs"][node["$ref"].split("/")[-1]],
                    **{k: v for k, v in node.items() if k != "$ref"}}
        return node

    def walk(node, path, label):
        node = resolve(node)
        kind = node.get("type")
        base = node.get("x-sdm-base") or {
            "object": "JSON", "array": "JSON", "integer": "Bigint",
            "number": "JSON", "boolean": "Boolean",
        }.get(kind, "String")
        title = node.get("title", path.rsplit(".", 1)[-1])
        rows.append({"path": path, "cname": label + title, "base": base,
                     "description": node.get("description", title)})
        props = {}
        for parent in node.get("allOf", []):
            props.update(resolve(parent).get("properties", {}))
        props.update(node.get("properties", {}))
        for name, child in props.items():
            child_label = label + {"request": "请求", "response": "响应"}.get(name, "")
            walk(child, path + "." + name, child_label)
        if kind == "array" and node.get("items"):
            item = resolve(node["items"])
            for name, child in item.get("properties", {}).items():
                walk(child, path + "[]." + name, label)

    walk(protocol["properties"]["http"], "facets.http", "HTTP ")
    network = protocol["$defs"]["network_with_encapsulation"]
    for name, node in network["properties"].items():
        walk(node, "facets.network." + name, "网络")
    return rows


def build() -> dict:
    schema = copy.deepcopy(json.loads(BASE.read_text(encoding="utf-8")))
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    schema["$id"] = "https://sdm2.local/schemas/sdm-event-behavior.v2.02.schema.json"
    schema["title"] = "SDM 行为信封 2.02（HTTP 正文对象化与网络封装）"
    schema["description"] = (
        "2.02 候选契约：请求/响应共享正文对象，网络封装为标准事实。"
        "保留 07/2.0；未完成消费者、metadata、映射和发布评审前不得切流。"
        "非协议部分继承 2.0；结构约束与跨字段语义校验均须通过。")
    version = schema["properties"]["meta"]["properties"]["schema_version"]
    version.update(const="2.02", description="逻辑契约版本字符串 2.02；不等同于 2.0 或 2.1")
    schema["$defs"].update(protocol["$defs"])
    facets = schema["properties"]["facets"]
    facets["description"] = protocol["description"] + "非 HTTP 域的既有字段语义不变。"
    facets["properties"]["http"] = {"$ref": "#/$defs/http_transaction"}
    facets["properties"]["network"] = {"$ref": "#/$defs/network_with_encapsulation"}
    schema["x-sdm-protocol-fields"] = protocol_fields(protocol)
    schema["x-sdm-release"] = {"status": "candidate", "previous_version": "2.0",
                               "consumer_review_required": True, "production_enabled": False}
    return schema


def build_kafka(schema: dict) -> dict:
    schema = copy.deepcopy(schema)
    schema["$id"] = "https://sdm2.local/schemas/sdm-event-behavior-kafka.v2.02.schema.json"
    schema["title"] += " Kafka 消息"
    meta = schema["properties"]["meta"]
    for name in ("occur_time", "ingest_time", "parse_time"):
        meta["properties"][name] = {
            "type": "integer" if name in meta["required"] else ["integer", "null"],
            "minimum": 0, "description": "Kafka unix 毫秒 UTC；逻辑契约为 date-time。"}
    schema["x-sdm2-contract"] = {
        "status": "candidate-2.02", "logical_schema": OUTPUT.name,
        "target_table": "sdm_event_behavior", "message_shape": "single_object",
        "strip_outer_array": False, "time_encoding": "unix_ms"}
    return schema


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    logical = build()
    for path, schema in ((OUTPUT, logical), (KAFKA_OUTPUT, build_kafka(logical))):
        text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"stale schema: {path.name}; rerun generator")
        else:
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
