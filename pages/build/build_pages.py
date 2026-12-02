#!/usr/bin/env python3
"""Build the Dayu-SDM GitHub Pages set.

Generates from authoritative sources under log-model/ and alert-model/:
  - pages/index.html          (landing, from templates/index.html)
  - pages/log-standard.html   (log standard, from templates/log-standard.html)
  - pages/alert-standard.html (from templates/alert-standard.html)

Re-run after the source catalogs, examples, or the review page change:
  python3 pages/build/build_pages.py
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]

DELIV = ROOT / "log-model"
RUNTIME_LOG = ROOT / "log-record"
ALERT_TEMPLATE = Path(__file__).resolve().parent / "templates" / "alert-standard.html"
RUNTIME_TEMPLATE = Path(__file__).resolve().parent / "templates" / "runtime-standard.html"
BUILD = ROOT / "pages"
TEMPLATES = Path(__file__).resolve().parent / "templates"

DOC_MAIN = DELIV / "docs" / "main"
BEHAVIOR_DDL = DELIV / "schema" / "031_sdm_event_behavior.sql"
RAW_LOG_SQL = DELIV / "schema" / "006_raw_log.sql"
CHANGES_FILE = Path(__file__).resolve().parent / "changes.json"
EXAMPLES = DELIV / "examples"

# ─────────────────────────── markdown table parsing ───────────────────────────

def split_row(line: str) -> list[str]:
    parts = line.strip().strip("|").split("|")
    return [p.strip() for p in parts]


def is_sep_row(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) and any(cells)


def strip_ticks(s: str) -> str:
    return s.replace("`", "").strip()


def parse_numbered_table(text: str, ncols: int, merge_into: int) -> list[list[str]]:
    """Parse markdown rows like `| 1 | a | b |`. Extra cells merged into column `merge_into`."""
    rows = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = split_row(line)
        if not cells or is_sep_row(cells):
            continue
        if not cells[0].isdigit():
            continue
        if len(cells) > ncols:
            extra = cells[ncols - 1:merge_into + 1] if merge_into >= ncols else []
            # merge overflow into the designated column
            keep = cells[:ncols]
            over = cells[ncols:]
            keep[merge_into] = " | ".join([keep[merge_into]] + over)
            cells = keep
        if len(cells) != ncols:
            continue
        rows.append(cells)
    return rows


def sections(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    parts = re.split(r"^## ", text, flags=re.M)
    for part in parts[1:]:
        title, _, body = part.partition("\n")
        out[title.strip()] = body
    return out


# ─────────────────────────── source parsers ───────────────────────────

def parse_physical() -> list[dict]:
    """Physical columns from schema/031_sdm_event_behavior.sql (production table)."""
    text = BEHAVIOR_DDL.read_text(encoding="utf-8")
    col_re = re.compile(
        r"^\s*`(?P<name>[^`]+)`\s+(?P<type>[A-Z][A-Z0-9]*(?:\([^)]+\))?)"
        r"(?:\s+NOT NULL)?(?:\s+NULL)?(?:\s+DEFAULT\s+(?:'[^']*'|\S+))?"
        r"\s+COMMENT\s+'(?P<comment>(?:\\'|[^'])*)'",
        re.M,
    )
    path_by_column = {
        "subject_detail": "subject.<type>",
        "object_detail": "object.<type>",
        "carriers": "carriers[]",
        "facets": "facets",
        "observation_detail": "observation",
        "extensions": "extensions",
    }
    samples = {
        "tenant_id": "tenant01",
        "occur_time": "2026-08-04 10:15:30.123",
        "event_id": "evt-20260804-000001",
        "ingest_time": "2026-08-04 10:15:31.025",
        "parse_time": "2026-08-04 10:15:31.118",
        "schema_version": "2.0",
        "mapping_id": "qax.skyeye.flow_webattack.behavior.v1",
        "vendor": "qax",
        "product": "skyeye",
        "data_source_category": "web_attack",
        "collector_instance_id": "skyeye-sensor-01",
        "log_id": "log-20260804-000001",
        "log_type": "flow_webattack",
        "log_name": "Web 攻击日志",
        "log_level": "high",
        "record_kind": "finding",
        "behavior_layer": "network",
        "behavior_type": "read",
        "behavior_operation": "http_request",
        "behavior_outcome": "denied",
        "behavior_message": "检测到 SQL 注入攻击并已阻断",
        "subject_ref_id": "endpoint::198.51.100.23",
        "subject_entity_type": "endpoint",
        "object_ref_id": "endpoint::203.0.113.58",
        "object_entity_type": "endpoint",
        "observer_ref_id": "—",
        "observer_entity_type": "application",
        "observation_action": "detect",
        "assertion_title": "SQL 注入攻击",
        "assertion_rule": "WEB-SQLI-001",
        "assertion_conclusion": "block",
        "assertion_severity": "高危",
        "subject_detail": '{"endpoint":{"ip":"198.51.100.23"}}',
        "object_detail": '{"endpoint":{"ip":"203.0.113.58"}}',
        "carriers": "[]",
        "carrier_role": "—",
        "facets": '{"network":{"protocol":"tcp"}}',
        "observation_detail": '{"action":"detect"}',
        "extensions": '{"source_private":{}}',
    }
    out = []
    for name, typ, comment in col_re.findall(text):
        if name in path_by_column:
            path = path_by_column[name]
        else:
            m = re.match(r"([A-Za-z_][A-Za-z0-9_.\[\]]*)", comment)
            path = m.group(1) if m else name
        out.append(dict(
            n=len(out) + 1, name=name, type=typ, path=path,
            sample=samples.get(name, "—"), desc=comment.strip(),
        ))
    return out


def parse_logical() -> tuple[list[dict], dict[str, int]]:
    """Flatten the M1 behavior-contract schema (07) into logical field rows.

    Rows are (layer, path, type, cardinality, required, sample, meaning); the
    layer is the top-level segment (meta / behavior / subject / ...)."""
    schema = json.loads((DOC_MAIN / "07-sdm-event-behavior.schema.json").read_text(encoding="utf-8"))
    out: list[dict] = []

    def resolve(node: dict) -> dict:
        while "$ref" in node:
            name = node["$ref"].split("/")[-1]
            merged = dict(schema["$defs"][name])
            merged.update({k: v for k, v in node.items() if k != "$ref"})
            node = merged
        return node

    def type_label(node: dict) -> str:
        if "enum" in node:
            vals = node["enum"]
            return "enum(" + "、".join(map(str, vals[:3])) + ("…" if len(vals) > 3 else "") + ")"
        if "const" in node:
            return f"const({node['const']})"
        t = node.get("type")
        if isinstance(t, list):
            return "/".join("null" if x is None else str(x) for x in t)
        if t == "object":
            return "object" if node.get("properties") else "开放对象"
        return str(t or "any")


    def _sample_of(node: dict) -> str:
        if "const" in node:
            return str(node["const"])
        if "enum" in node:
            vals = [v for v in node["enum"] if v is not None]
            return str(vals[0]) if vals else "—"
        if node.get("type") == ["string", "null"] or node.get("type") == "string":
            return "文本"
        return "—"

    # required marking: re-walk with parent-required context
    def walk2(props: dict, required: list, prefix: str, layer: str,
              parent_rows: frozenset[str] = frozenset()) -> None:
        """Expand an object node into leaf rows.

        Objects whose schema properties are the complete field set emit leaves
        only. Nodes listed in ``parent_rows`` keep their own row first: their
        properties carry constraint-only entries (e.g. observation.assertion,
        whose full field table lives in object-fields.v1.json)."""
        for key, raw in props.items():
            node = resolve(raw)
            path = f"{prefix}{key}"
            is_req = key in required
            if node.get("type") == "array":
                item = resolve(node.get("items", {}))
                if item.get("properties"):
                    walk2(item["properties"], item.get("required", []), f"{path}[].", layer)
                else:
                    append_row(node, path + "[]", "多值", layer, is_req)
                continue
            if node.get("properties"):
                if path in parent_rows:
                    append_row(node, path, "单值", layer, is_req)
                walk2(node["properties"], node.get("required", []), path + ".", layer)
                continue
            append_row(node, path, "单值", layer, is_req)

    def append_row(node: dict, path: str, card: str, layer: str, is_req: bool) -> None:
        out.append(dict(
            n=len(out) + 1, layer=layer, path=path,
            type=type_label(node), card=card, req="Y" if is_req else "N",
            sample=_sample_of(node), meaning=(node.get("description") or "—").strip(),
        ))


    def emit_role_slot(raw_node: dict, prefix: str, layer: str, extra_keys: tuple[str, ...] = ()) -> None:
        node = resolve(raw_node)
        props = node.get("properties", {})
        keys = ("ref_id", "entity_type") + extra_keys
        identity = {k: props[k] for k in keys if k in props}
        req = [k for k in node.get("required", []) if k in identity]
        walk2(identity, req, prefix, layer)
        n_types = {"subject": 16, "object": 16, "carriers": 8, "observation": 9}[layer]
        append_row(
            {"type": "object",
             "description": f"与 entity_type 同名的属性对象，{n_types} 选 1；内部字段见「对象类型」视图（object-fields.v1）"},
            f"{prefix}<type>", "单值", layer, False,
        )

    walk2(schema["properties"]["meta"]["properties"],
          schema["properties"]["meta"].get("required", []), "meta.", "meta")
    append_row(schema["properties"]["event_kind"], "event_kind", "单值", "event_kind", True)
    walk2(schema["properties"]["behavior"]["properties"],
          schema["properties"]["behavior"].get("required", []), "behavior.", "behavior")
    emit_role_slot(schema["properties"]["subject"], "subject.", "subject")
    emit_role_slot(schema["properties"]["object"], "object.", "object")
    emit_role_slot(schema["properties"]["carriers"]["items"], "carriers[].", "carriers",
                   extra_keys=("carrier_role",))
    for dom, dom_node in schema["properties"]["facets"]["properties"].items():
        out.append(dict(n=len(out) + 1, layer="facets", path=f"facets.{dom}",
                        type="开放对象", card="单值", req="N",
                        sample="—", meaning=(dom_node.get("description") or "领域行为上下文；字段经注册表治理（M2）").strip()))
    obs = schema["properties"]["observation"]
    obs_props = {k: v for k, v in obs["properties"].items() if k != "observer"}
    walk2(obs_props, [k for k in obs.get("required", []) if k != "observer"],
          "observation.", "observation",
          parent_rows=frozenset({"observation.assertion"}))
    emit_role_slot(obs["properties"]["observer"], "observation.observer.", "observation")
    walk2(schema["properties"]["extensions"]["properties"],
          schema["properties"]["extensions"].get("required", []), "extensions.", "extensions")

    counts: dict[str, int] = {}
    for row in out:
        counts[row["layer"]] = counts.get(row["layer"], 0) + 1
    return out, counts


OBJECT_FIELDS = DELIV / "contracts" / "hybrid-event" / "object-fields.v1.json"
PROFILE_REGISTRY = DELIV / "contracts" / "hybrid-event" / "profile-registry.v1.json"


def object_types() -> list[dict]:
    """16 entity_type cards from the registered object-fields contract (M2)."""
    data = json.loads(OBJECT_FIELDS.read_text(encoding="utf-8"))
    types = {t["type"]: t for t in data["entity_types"]}

    def expand(fields, prefix="", ancestors=()):
        rows = []
        for field in fields:
            path = prefix + field["name"]
            rows.append(dict(name=path, meaning=field["meaning"]))
            for child in field.get("nested", []):
                rows.append(dict(name=path + "." + child, meaning=field["meaning"]))
            nested_type = field.get("nested_type")
            if nested_type:
                if nested_type in ancestors:
                    raise ValueError(f"Recursive object definition: {path}")
                rows.extend(expand(types[nested_type]["fields"], path + ".", ancestors + (nested_type,)))
        return rows

    out = []
    for t in data["entity_types"]:
        roles = ["subject", "object"]
        if t["carrier"]:
            roles.append("carriers[]")
        if t["observer"]:
            roles.append("observer")
        out.append(dict(
            type=t["type"], title=t["title"], roles=roles,
            fields=t["fields"],
            displayFields=expand(t["fields"], ancestors=(t["type"],)),
            notes=t["notes"],
        ))
    return out


def assertion_fields() -> dict:
    data = json.loads(OBJECT_FIELDS.read_text(encoding="utf-8"))
    a = data["assertion"]
    return dict(
        path=a["path_prefix"],
        required_when=a["required_when"],
        invariant=a["invariant"],
        fields=[dict(name=f["name"], meaning=f["meaning"], **{"from": f["from"]})
                for f in a["fields"]],
    )


def extension_objects() -> list[dict]:
    buckets = [
        dict(id="source_private", title="来源私有",
             path="extensions.source_private",
             note="来源私有稳定字段；不得双写标准路径，不得放诊断信息。",
             paths=[]),
        dict(id="profiles", title="画像",
             path="extensions.profiles",
             note="画像或平台上下文。已登记 profile 仅 endpoint_asset。",
             paths=[]),
        dict(id="enrichments", title="富化",
             path="extensions.enrichments",
             note="平台富化结果；装不下标准路径时才进这里。",
             paths=[]),
    ]
    prof = json.loads(PROFILE_REGISTRY.read_text(encoding="utf-8"))["profiles"]["endpoint_asset"]
    meanings = {
        "subject_ref.ref_id": "关联事件内 host 的 ref_id，必须可解析",
        "asset.type": "资产类型",
        "asset.category": "资产类别",
        "asset.criticality": "资产关键性",
        "agent.id": "Agent ID",
        "agent.fingerprint_id": "Agent 指纹",
        "agent.version": "Agent 版本",
        "agent.install_time": "安装时间",
        "agent.status": "Agent 状态",
        "ownership.organization.id": "组织编号",
        "ownership.organization.name": "组织名称",
        "ownership.group.id": "分组编号",
        "ownership.group.name": "分组名称",
        "ownership.owner.id": "责任人编号",
        "ownership.owner.name": "责任人名称",
        "lifecycle.first_seen_time": "首次见到",
        "lifecycle.last_seen_time": "最近见到",
        "lifecycle.status": "生命周期状态",
        "lifecycle.status_time": "状态变更时间",
    }
    paths = []
    prefix = "extensions.profiles.endpoint_asset."
    for p in prof["logical_paths"]:
        suffix = p[len(prefix):] if p.startswith(prefix) else p
        paths.append(dict(path=p, meaning=meanings.get(suffix, suffix)))
    buckets.append(dict(
        id="endpoint_asset",
        title="终端资产画像",
        path=prof["logical_path"],
        note="相对 host 的增量快照，不计入信封字段；subject_ref 必须指向同一 host。",
        paths=paths,
    ))
    return buckets





BEHAVIOR_SCHEMA = DOC_MAIN / "07-sdm-event-behavior.schema.json"
CONTRACT_CATALOG = ROOT / "docs" / "SDM事件模型逻辑契约字段目录.md"

FACET_THEMES = [
    (("network",), "network", "连接与流量",
     "protocol、direction、session_id、packet_metadata、connection_result；NAT 进 nat.*。地址属于主体/客体。"),
    (("http", "dns", "tls"), "http · dns · tls", "Web、解析与握手",
     "HTTP 请求/响应、DNS question/answers、TLS 握手细节。"),
    (("email",), "email", "邮件",
     "from、subject、recipients[]、cc[]、attachments[]；收发身份在 subject/object。"),
    (("process", "file"), "process · file", "进程与文件操作",
     "ancestry[]、injection.*；文件身份在 file 对象，facet 只放本次操作上下文。"),
    (("authentication", "authorization"), "authentication · authorization", "认证与授权",
     "auth_type/auth_result/session_id；approvers[]。认证结果不是 behavior.outcome。"),
    (("registry",), "registry", "注册表",
     "key.path、value.name、value.type（06 闭合）。"),
    (("application", "container"), "application · container", "应用与容器",
     "application.name；kubernetes pod/namespace/cluster/container。容器身份是 entity_type=container。"),
    (("database",), "database", "数据库操作",
     "name、type、user.name、statement；服务实体可在 object.service。"),
    (("peripheral",), "peripheral", "外设接入",
     "device；USB/网卡等。也可用 entity_type=device。"),
    (("cloud",), "cloud", "云控制面",
     "云账号、区域与 API 动作等；叶子随样例补登记。"),
    (("ics",), "ics", "工业控制",
     "function_code、function_name、address；协议名走 network.application_protocol。"),
]



def facet_stats() -> dict:
    """Group the contract catalog's典型 facet paths (§2.8) into page theme
    groups; domains present in the schema but without登记 paths surface as
    reserved (M2 注册表登记后启用)."""
    schema = json.loads(BEHAVIOR_SCHEMA.read_text(encoding="utf-8"))
    registered = list(schema["properties"]["facets"]["properties"])

    leaves: dict[str, list[str]] = {}
    for domain in facet_domains():
        for field in domain["paths"]:
            dom = domain["domain"]
            leaf = field["path"].split(".")[-1].replace("[]", "")
            if leaf not in leaves.setdefault(dom, []):
                leaves[dom].append(leaf)

    groups = []
    for domains, name, title, note in FACET_THEMES:
        group_leaves: list[str] = []
        for d in domains:
            for leaf in leaves.get(d, []):
                if leaf not in group_leaves:
                    group_leaves.append(leaf)
        groups.append(dict(
            name=name, title=title, note=note,
            count=sum(len(leaves.get(d, [])) for d in domains),
            fields=group_leaves[:6],
        ))
    themed = {d for domains, *_ in FACET_THEMES for d in domains}
    reserved = [dict(name=d, title=FACET_RESERVED.get(d, (d, "候选域；字段经注册表登记后启用"))[0],
                     note=FACET_RESERVED.get(d, (d, "候选域；字段经注册表登记后启用"))[1])
                for d in registered if d not in leaves and d not in themed]
    return dict(total=len(registered), active=len(leaves),
                groups=groups, reserved=reserved)

FACET_RESERVED = {
    "database": ("数据库操作", "查询语句、库表与行数等数据库操作细节；启用前经映射评审。"),
    "tls": ("TLS 与证书", "协议版本、密码套件、证书与指纹（如 JA3）等握手细节。"),
    "file": ("文件行为", "文件操作细节；文件实体与身份经 subject / object 的 file 对象表达。"),
    "peripheral": ("外设接入", "USB、网卡等接入外设；来自 related 迁移字典 facets.peripheral.device。"),
    "cloud": ("云控制面", "云账号、区域与 API 动作等云上操作细节。"),
}

FACET_TITLES = {
    "network": "连接与流量",
    "http": "HTTP",
    "dns": "DNS",
    "tls": "TLS 与证书",
    "email": "邮件",
    "process": "进程与注入",
    "file": "文件操作",
    "authentication": "认证",
    "authorization": "授权",
    "registry": "注册表",
    "application": "应用",
    "container": "容器",
    "database": "数据库",
    "peripheral": "外设",
    "cloud": "云控制面",
    "ics": "工业控制",
}

_FACET_ROW = re.compile(
    r"^\|\s*(?P<dom>[a-z]+)\s*\|\s*(?P<paths>[^|]+)\s*\|\s*(?P<desc>.+?)\s*\|$"
)


def protocol_model_v2_02() -> dict:
    schema = json.loads((DOC_MAIN / "08-sdm-event-behavior.v2.02.schema.json").read_text(encoding="utf-8"))
    return dict(version=schema["properties"]["meta"]["properties"]["schema_version"]["const"],
                status=schema["x-sdm-release"]["status"], fields=schema["x-sdm-protocol-fields"])


def facet_domains(catalog_text: str | None = None) -> list[dict]:
    schema = json.loads(BEHAVIOR_SCHEMA.read_text(encoding="utf-8"))
    registered = list(schema["properties"]["facets"]["properties"])
    by_dom: dict[str, list[dict]] = {d: [] for d in registered}
    text = catalog_text if catalog_text is not None else CONTRACT_CATALOG.read_text(encoding="utf-8")
    section = text.split("### 2.8 `facets`", 1)[1]
    section = re.split(r"^### ", section, maxsplit=1, flags=re.M)[0]
    for line in section.splitlines():
        m = _FACET_ROW.match(line)
        if not m:
            continue
        dom = m.group("dom")
        if dom not in by_dom:
            continue
        tokens = re.findall(r"`([^`]+)`", m.group("paths"))
        if not tokens or not tokens[0].startswith(f"facets.{dom}"):
            raise ValueError(f"Invalid facet paths: {line}")
        base = tokens[0].rsplit(".", 1)[0]
        for token in tokens:
            path = token if token.startswith("facets.") else base + "." + token.lstrip(".")
            if path != f"facets.{dom}" and not path.startswith(f"facets.{dom}."):
                raise ValueError(f"Facet domain mismatch: {line}")
            if path not in {p["path"] for p in by_dom[dom]}:
                by_dom[dom].append(dict(path=path, meaning=m.group("desc"),
                                        pattern="*" in path or "/" in path))
    out = []
    for dom in registered:
        out.append(dict(
            domain=dom,
            title=FACET_TITLES.get(dom, dom),
            paths=by_dom[dom],
        ))
    return out





def parse_enums() -> tuple[list[dict], list[dict], list[list[str]]]:
    text = (DOC_MAIN / "06-sdm-event-enum-catalog.md").read_text(encoding="utf-8")
    sec = sections(text)
    simple: list[dict] = []
    event_dict: list[dict] = []
    non_enums: list[list[str]] = []
    for title, body in sec.items():
        lines = body.splitlines()
        intro = next((l for l in lines if l.strip()), "")
        if title == "事件类型与操作":
            rows = parse_numbered_table(body, ncols=6, merge_into=4)
            for n, typ, meaning, ops, op_meaning, status in rows:
                event_dict.append(dict(
                    n=int(n), type=strip_ticks(typ), meaning=meaning.strip(),
                    ops=ops.strip(), opMeaning=op_meaning.strip(), status=status.strip(),
                ))
            continue
        if title == "非枚举字段":
            for line in body.splitlines():
                if line.startswith("|"):
                    cells = split_row(line)
                    if is_sep_row(cells):
                        continue
                    if len(cells) >= 2:
                        path = strip_ticks(cells[0])
                        if path in ("逻辑路径", "路径"):
                            continue
                        non_enums.append([path, cells[1].strip(), cells[2].strip() if len(cells) > 2 else ""])
            continue
        if title == "写入规则" or title.startswith("已退役"):
            continue
        m = re.search(r"逻辑路径：(.+?)。(.*)", intro)
        path = strip_ticks(m.group(1)) if m else ""
        note = (m.group(2) if m else intro).strip()
        closed = "闭合枚举" in intro
        values: list[list[str]] = []
        for line in body.splitlines():
            if line.startswith("|"):
                cells = split_row(line)
                if is_sep_row(cells):
                    continue
                head = cells[0].strip()
                if head == "枚举值":
                    continue
                if head == "废弃值":  # 废弃值迁移映射表不是枚举值，到此为止
                    break
                if len(cells) >= 2:
                    values.append([strip_ticks(cells[0]), cells[1].strip()])
        if values:
            simple.append(dict(title=title, path=path, closed=closed, note=note, values=values))
    return simple, event_dict, non_enums


def rel_from_pages(p: Path) -> str:
    """Repo file path as referenced from HTML under pages/."""
    return "../" + p.relative_to(ROOT).as_posix()


def parse_coverage() -> dict:
    vendors = []
    for vdir in sorted(EXAMPLES.iterdir()):
        if not vdir.is_dir():
            continue
        types = [d for d in sorted(vdir.iterdir()) if d.is_dir()]
        if not types:
            continue
        vendors.append(dict(
            name=vdir.name,
            types=[dict(
                name=t.name,
                href=rel_from_pages(t),
            ) for t in types],
        ))
    n_types = sum(len(v["types"]) for v in vendors)
    return dict(vendors=vendors, nVendors=len(vendors), nTypes=n_types)


# ─────────────────────────── showcase examples ───────────────────────────

SHOWCASE = [
    dict(
        dir="examples/topas_waf/topas_waf_attack", prefix="runtime_observed",
        title="天融信 WAF · SQL 注入检测", tag="behavior+detect", tagClass="cyan",
        column="检出告警（behavior + detect）",
        steps=[
            ("1 定性", "event_kind / record_kind", "behavior / finding", "全部事件先判 event_kind=behavior；record_kind 降为 meta.source_record 兼容路由值"),
            ("2 身份", "meta.event_id / log_id / occur_time", "evt-dee1e370… / log-dee1e370… / 2026-01-23T11:00:00Z", "来源无独立 ID，log_id 与 event_id 同源；设备时间已转 UTC"),
            ("3 定型", "behavior.layer / type / operation", "network / read / http_request", "层次决定实体域：网络层 → 实体是 endpoint/domain；read 由取与移判据判定"),
            ("4 结果", "behavior.outcome", "denied", "WAF 是策略判定点 → 处置结果 denied；不与 success/failed 混用"),
            ("5 主体/客体", "subject / object", "客户端 endpoint → 受保护服务器", "subject=行为发起者，object=直接作用客体；不自动等于攻击者/受害者"),
            ("6 观察", "observation", "action=detect · assertion.title/severity · observer", "断言与 observer、evidence_refs 绑定，不反写事实层主体客体"),
            ("7 扩展", "extensions.source_private", "保留设备未映射字段", "装不下的原样保留，不丢数据"),
            ("8 自查", "迁移清单 §四/§六", "行为信封已重生成", "runtime_observed.expected-sdm-event.behavior.json 对齐 07 Schema；物理落 sdm_event_behavior"),
        ],
    ),
    dict(
        dir="examples/sxf_probe/flow_dns", prefix="runtime_observed",
        title="深信服探针 · DNS 查询", tag="behavior", tagClass="green",
        column="网络流量（behavior）",
        steps=[
            ("1 定性", "event_kind / record_kind", "behavior / activity", "纯行为记录，无检测判定；observation 可省或 action=record"),
            ("2 身份", "meta.event_id / log_id / occur_time", "evt-f2ebaf11… / log-f2ebaf11… / 2025-05-22T12:30:11Z", "来源无独立 ID，log_id 与 event_id 同源；探针时间已转 UTC"),
            ("3 定型", "behavior.layer / type / operation", "network / flow / dns_query", "层次决定实体域：网络层 → 实体是 endpoint；查询名进 facets.dns.question，应答为空"),
            ("4 结果", "behavior.outcome", "observed", "qr=0 是请求、ancnt=0；rcode=0 不是执行成功"),
            ("5 主体/客体", "subject / object", "192.0.2.199:52040 → 192.0.2.123:53", "观测方向：客户端 → DNS 服务器；查询名不升第二类型"),
            ("6 观察", "observation", "action=record · observer=device", "样例无观察者 IP，不发明 device.ip；产品名留 data_source"),
            ("7 扩展", "extensions.source_private", "DNS 标志与未确认数字字典", "src/dst 不复写；丢弃 Questions FieldStorage 垃圾串"),
            ("8 自查", "迁移清单 §四/§六", "行为信封已重生成", "runtime_observed.expected-sdm-event.behavior.json 对齐 07 Schema；物理落 sdm_event_behavior"),
        ],
    ),
    dict(
        dir="examples/tianqing/edr_process_event", prefix="process_creation",
        title="天擎 · 进程创建", tag="behavior", tagClass="green",
        column="终端审计（behavior）",
        steps=[
            ("1 定性", "event_kind / record_kind", "behavior / activity", "终端审计行为记录；同一 EDR 的告警日志走 detect 观察"),
            ("2 身份", "meta.event_id / log_id / occur_time", "evt-2555c859… / log-tianqing-process-creation-0001 / 2024-12-18T02:42:17.220Z", "来源有稳定 ID → log_id 用来源测试值，不改写成 event_id；毫秒时间已转 UTC"),
            ("3 定型", "behavior.layer / type / operation", "system / appear / spawn", "层次决定实体域：系统层 → 实体是 process/file；新进程出现 → appear；祖父进 facets.process.ancestry[]"),
            ("4 结果", "behavior.outcome", "observed", "行为无成败语义 → observed（事实记录）"),
            ("5 主体/客体", "subject / object / carriers[]", "svchost.exe → WmiPrvSE.exe；carriers=[]", "subject=创建者进程，object=新进程；父进程不重复进载体；execution_host 未决，终端进 profiles"),
            ("6 观察", "observation", "action=record", "EDR 只记录，无断言；assertion 不设置"),
            ("7 扩展", "extensions.source_private", "SID/完整性等未登记字段", "原样保留；不复写标准字段"),
            ("8 自查", "迁移清单 §四/§六", "行为信封已重生成", "process_creation.expected-sdm-event.behavior.json 对齐 07 Schema；物理落 sdm_event_behavior"),
        ],
    ),
]

SHOWCASE_FOOTNOTE = (
    "例外样例：<a href='../log-model/examples/tianqing/edr_powershell_cmd_exec/' "
    "style='color:var(--acc)'>天擎 PowerShell 执行</a>——受控字典暂无脚本执行类型，暂用 generic_event；"
    "登记组合落地前不改判。三张展示卡均为行为信封，物理表为 sdm_event_behavior。"
)

STAGE_FILES = [
    ("raw", "raw-log.json", "raw-log"),
    ("wpl", "wpl-output.json", "wpl-output"),
    ("ctx", "platform-context.json", "platform-context"),
    ("event", "expected-sdm-event.json", "expected-sdm-event"),
]


def parse_showcase() -> list[dict]:
    out = []
    for cfg in SHOWCASE:
        exdir = DELIV / cfg["dir"]
        files = {}
        for key, suffix, _label in STAGE_FILES:
            p = exdir / f"{cfg['prefix']}.{suffix}"
            files[f"{key}Url"] = rel_from_pages(p)
            files[key] = p.read_text(encoding="utf-8")
        behavior = exdir / f"{cfg['prefix']}.expected-sdm-event.behavior.json"
        if behavior.exists():
            files["eventUrl"] = rel_from_pages(behavior)
            files["event"] = behavior.read_text(encoding="utf-8")
        out.append(dict(
            title=cfg["title"], tag=cfg["tag"], tagClass=cfg["tagClass"],
            column=cfg["column"], steps=cfg["steps"],
            href=rel_from_pages(exdir / "README.md"),
            files=files,
        ))
    return out


# ─────────────────────────── page assembly ───────────────────────────

def extract_base_css() -> str:
    html = ALERT_TEMPLATE.read_text(encoding="utf-8")
    m = re.search(r"<style>\n(.*?)</style>", html, flags=re.S)
    if not m:
        sys.exit("cannot extract base CSS from pages/build/templates/alert-standard.html")
    return m.group(1).rstrip() + "\n"




def build_log_page(base_css: str, data: dict, changes_html: str) -> str:
    tpl = (TEMPLATES / "log-standard.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    out = (tpl
           .replace("/*__BASE_CSS__*/", base_css)
           .replace("/*__DATA__*/", payload)
           .replace("__BUILD_DATE__", str(datetime.date.today()))
           .replace("<!--__CHANGES__-->", changes_html))
    return out


def build_landing(base_css: str, stats: dict, rt_data: dict) -> str:
    tpl = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    out = (tpl
           .replace("/*__BASE_CSS__*/", base_css)
           .replace("__STAT_PHYSICAL__", str(stats["physical"]))
           .replace("__STAT_LOGICAL__", str(stats["logical"]))
           .replace("__STAT_VENDORS__", str(stats["vendors"]))
           .replace("__STAT_TYPES__", str(stats["types"]) + "+")
           .replace("__STAT_RT_APP__", str(len(rt_data["app"]["cols"])))
           .replace("__STAT_RT_INFRA__", str(len(rt_data["infra"]["cols"])))
           .replace("__STAT_RT_SHARED__", str(rt_data["sharedCols"]))
           .replace("__BUILD_DATE__", str(datetime.date.today())))
    return out


def render_changes(domain: str) -> str:
    data = json.loads(CHANGES_FILE.read_text(encoding="utf-8"))
    entries = sorted(data["entries"], key=lambda e: e["date"], reverse=True)
    entries = [e for e in entries if e["domain"] == domain]

    def item_html(e: dict) -> str:
        links = " · ".join(
            f'<a href="../{href}" style="color:var(--acc)">{label}</a>'
            for href, label in e.get("links", [])
        )
        return (
            '<div class="card reveal chg-item" style="margin-bottom:14px">'
            + f'<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px">'
            + f'<span class="tag cyan" style="margin:0">{e["date"]}</span>'
            + f'<span class="tag gray" style="margin:0">{e["type"]}</span></div>'
            + f'<h3 style="margin:0 0 6px">{e["title"]}</h3>'
            + f'<p style="margin:0 0 6px;color:var(--t2);font-size:14px">{e["desc"]}</p>'
            + f'<p style="margin:0 0 6px;color:var(--t3);font-size:13px"><b style="color:var(--t2)">影响：</b>{e["impact"]}</p>'
            + (f'<p style="margin:0;font-size:13px">{links}</p>' if links else "")
            + "</div>"
        )

    # group by version label, latest group first (by newest entry date)
    groups: dict[str, list] = {}
    for e in entries:
        groups.setdefault(e.get("version", "未版本化"), []).append(e)
    ordered = sorted(groups.items(), key=lambda kv: max(x["date"] for x in kv[1]), reverse=True)

    parts = []
    for version, items in ordered:
        count = len(items)
        parts.append(
            '<div class="card reveal" style="margin:26px 0 14px;padding:10px 16px;background:var(--acc-dim,#eef);border:1px solid var(--acc-line,#ccd)">'
            + f'<b style="color:var(--acc)">{version}</b>'
            + f'<span style="margin-left:10px;color:var(--t3);font-size:13px">{count} 项修订</span></div>'
        )
        parts.extend(item_html(e) for e in items)
    return "\n".join(parts) or '<div class="card reveal"><p>该域暂无修订记录。</p></div>'


def build_alert_page(changes_html: str) -> str:
    return ALERT_TEMPLATE.read_text(encoding="utf-8").replace("<!--__CHANGES__-->", changes_html)


def parse_runtime_table(schema_path: Path, ddl_path: Path, doc_path: Path) -> dict:
    """Parse runtime_log table definition from JSON Schema, Doris DDL, and doc samples."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    ddl_text = ddl_path.read_text(encoding="utf-8")
    doc_text = doc_path.read_text(encoding="utf-8")
    req_set = set(schema.get("required", []))

    col_re = re.compile(
        r"^\s*`(?P<name>[^`]+)`\s+(?P<type>[A-Z][A-Z0-9]*(?:\([^)]+\))?)"
        r"(?:\s+NOT NULL|\s+NULL)?(?:\s+DEFAULT\s+(?:'[^']*'|\S+))?"
        r"\s+COMMENT\s+'(?P<comment>(?:\\'|[^'])*)'",
        re.M,
    )
    inv_cols = set(re.findall(r"INDEX\s+`[^`]+`\s+\(`([^`]+)`\)\s+USING\s+INVERTED", ddl_text))
    ngram_cols = set(re.findall(r"INDEX\s+`[^`]+`\s+\(`([^`]+)`\)\s+USING\s+NGRAM_BF", ddl_text))
    bf_m = re.search(r'"bloom_filter_columns"\s*=\s*"([^"]+)"', ddl_text)
    bf_cols = {c.strip() for c in bf_m.group(1).split(",")} if bf_m else set()
    key_m = re.search(r"DUPLICATE KEY\(([^)]+)\)", ddl_text)
    key_cols = set(re.findall(r"`([^`]+)`", key_m.group(1))) if key_m else set()

    cols = []
    for name, typ, comment in col_re.findall(ddl_text):
        idx_parts = []
        if name in key_cols:
            idx_parts.append("Key")
        if name in inv_cols:
            idx_parts.append("倒排")
        if name in ngram_cols:
            idx_parts.append("NGRAM_BF")
        if name in bf_cols:
            idx_parts.append("Bloom")
        cols.append(dict(
            n=len(cols) + 1,
            name=name,
            type=typ,
            required=(name in req_set),
            index=" + ".join(idx_parts) if idx_parts else "—",
            desc=comment.strip(),
        ))

    samples = [json.loads(b) for b in re.findall(r"```json\n(.*?)\n```", doc_text, re.S)]
    return dict(cols=cols, ddl=ddl_text.strip(), samples=samples, schema=schema)


def runtime_data() -> dict:
    app = parse_runtime_table(
        RUNTIME_LOG / "contracts" / "app-log.schema.json",
        RUNTIME_LOG / "schema" / "020_app_log.sql",
        RUNTIME_LOG / "docs" / "app-log.md",
    )
    infra = parse_runtime_table(
        RUNTIME_LOG / "contracts" / "infra-log.schema.json",
        RUNTIME_LOG / "schema" / "030_infra_log.sql",
        RUNTIME_LOG / "docs" / "infra-log.md",
    )
    app_props = app["schema"]["properties"]
    infra_props = infra["schema"]["properties"]
    enums = [
        dict(field="log_domain", scope="app_log（必填）", desc="日志归属域", values=app_props["log_domain"]["enum"]),
        dict(field="deploy_mode (app_log)", scope="app_log（必填）", desc="应用部署形态", values=app_props["deploy_mode"]["enum"]),
        dict(field="deploy_mode (infra_log)", scope="infra_log（必填）", desc="组件部署形态（含云托管）", values=infra_props["deploy_mode"]["enum"]),
        dict(field="source_type (app_log)", scope="app_log（必填）", desc="应用采集通道", values=app_props["source_type"]["enum"]),
        dict(field="source_type (infra_log)", scope="infra_log（必填）", desc="组件采集通道", values=infra_props["source_type"]["enum"]),
        dict(field="component_category", scope="infra_log（必填）", desc="基础组件大类", values=infra_props["component_category"]["enum"]),
        dict(field="log_kind", scope="infra_log（必填）", desc="组件日志性质（区分组件故障与查询报错）", values=infra_props["log_kind"]["enum"]),
        dict(field="severity", scope="两表共享（可空）", desc="归一化日志级别", values=[v for v in app_props["severity"]["enum"] if v is not None]),
    ]
    shared_cols = len({c["name"] for c in app["cols"]} & {c["name"] for c in infra["cols"]})
    extra_slots = [
        dict(
            table="app_log", slot="extra.k8s.*", title="Kubernetes 容器细节",
            scene="deploy_mode = k8s",
            fields=[
                dict(key="pod_name", type="string", desc="Pod 名称（与 instance_id 区分，保留原始 Pod 名）"),
                dict(key="pod_uid", type="string", desc="Pod UID，用于区分同名重建实例"),
                dict(key="container_name", type="string", desc="容器名称"),
                dict(key="container_id", type="string", desc="64 位容器 ID"),
                dict(key="container_image", type="string", desc="完整镜像地址与 tag"),
                dict(key="pod_ip", type="string", desc="Pod IP（采集端具备时写入）"),
            ],
        ),
        dict(
            table="app_log", slot="extra.docker.*", title="Docker 容器细节",
            scene="deploy_mode = docker",
            fields=[
                dict(key="container_name", type="string", desc="Docker 容器名"),
                dict(key="container_id", type="string", desc="容器 ID"),
                dict(key="container_image", type="string", desc="镜像名称与 tag"),
            ],
        ),
        dict(
            table="app_log", slot="extra.log.*", title="日志流与截断元数据",
            scene="所有 app_log 通用",
            fields=[
                dict(key="iostream", type="string", desc="容器输出流：stdout / stderr（不用于猜测 severity）"),
                dict(key="logger", type="string", desc="应用 Logger / 类名（如 com.example.OrderService）"),
                dict(key="thread", type="string", desc="线程名或协程标识"),
                dict(key="truncated", type="boolean", desc="单条超过 1 MiB 触发截断时置 true"),
                dict(key="original_length", type="integer", desc="截断前原始字节数"),
            ],
        ),
        dict(
            table="app_log", slot="extra.process.*", title="非容器进程与 systemd 细节",
            scene="deploy_mode = host",
            fields=[
                dict(key="pid", type="integer", desc="操作系统进程 PID"),
                dict(key="executable", type="string", desc="进程可执行文件路径"),
                dict(key="systemd_unit", type="string", desc="systemd 托管服务的 unit 名（如 order-api.service）"),
            ],
        ),
        dict(
            table="app_log", slot="extra.trace.*", title="链路与请求补充",
            scene="微服务 / Web 应用",
            fields=[
                dict(key="span_id", type="string", desc="当前 Span ID"),
                dict(key="request_id", type="string", desc="应用原始请求 ID（与 W3C trace_id 区分留证）"),
            ],
        ),
        dict(
            table="app_log", slot="extra.business.*", title="业务单据语义槽",
            scene="log_domain = business（业务旅程与错误码）",
            fields=[
                dict(key="entity_id", type="string", desc="业务单据主键（订单号、工单号、审批单号等）"),
                dict(key="entity_type", type="string", desc="单据类型（如 order / ticket / approval）"),
                dict(key="stage", type="string", desc="业务履约阶段（如 created / paid / approved）"),
                dict(key="status", type="string", desc="阶段执行状态（SUCCESS / FAILED）"),
                dict(key="error_code", type="string", desc="稳定业务错误码（如 LOCK_TIMEOUT / INSUFFICIENT_STOCK）"),
            ],
        ),
        dict(
            table="infra_log", slot="extra.db.*", title="数据库细节",
            scene="component_category = database（MySQL / PostgreSQL / Doris / Oracle）",
            fields=[
                dict(key="database", type="string", desc="目标数据库名"),
                dict(key="table", type="string", desc="目标表名（可解析时填）"),
                dict(key="user", type="string", desc="数据库账号（与 actor 对齐留证）"),
                dict(key="application_name", type="string", desc="客户端声明的应用名（如 PG application_name）"),
                dict(key="backend_type", type="string", desc="数据库后台进程类型（如 client backend / autovacuum）"),
                dict(key="sqlstate", type="string", desc="标准 5 位 SQLSTATE（如 23505 / 40P01 / 00000）"),
                dict(key="lock_time_ms", type="number", desc="锁等待耗时（毫秒）"),
                dict(key="rows_examined", type="integer", desc="扫描行数（慢查询优化关键指标）"),
                dict(key="rows_sent", type="integer", desc="返回行数"),
            ],
        ),
        dict(
            table="infra_log", slot="extra.http.*", title="网关与代理 HTTP 细节",
            scene="component_category = gateway（Nginx / APISIX / Envoy）",
            fields=[
                dict(key="protocol", type="string", desc="HTTP 协议版本（如 HTTP/1.1 / HTTP/2）"),
                dict(key="time_local", type="string", desc="日志原始时间串（仅留证，排序用 occur_time）"),
                dict(key="bytes", type="integer", desc="响应体字节数"),
                dict(key="referer", type="string", desc="来源 Referer 原文"),
                dict(key="user_agent", type="string", desc="客户端 User-Agent 原文"),
                dict(key="x_forwarded_for", type="string", desc="代理链路 X-Forwarded-For 原文（仅留证）"),
                dict(key="upstream", type="string", desc="后端上游节点地址（如 198.51.100.4:8080）"),
                dict(key="upstream_status", type="string", desc="上游返回状态码"),
                dict(key="upstream_latency_ms", type="number", desc="上游响应耗时（毫秒）"),
            ],
        ),
        dict(
            table="infra_log", slot="extra.mq.*", title="消息队列细节",
            scene="component_category = mq（Kafka / RabbitMQ / RocketMQ）",
            fields=[
                dict(key="topic", type="string", desc="Topic 或 Exchange / Queue 名称"),
                dict(key="partition", type="integer", desc="分区编号"),
                dict(key="offset", type="integer", desc="消息偏移量"),
                dict(key="consumer_group", type="string", desc="消费组名"),
                dict(key="broker_id", type="string", desc="Broker 节点 ID"),
            ],
        ),
        dict(
            table="infra_log", slot="extra.cache.*", title="缓存组件细节",
            scene="component_category = cache（Redis / Memcached / Valkey）",
            fields=[
                dict(key="db_index", type="integer", desc="逻辑库编号（如 Redis DB 0..15）"),
                dict(key="key_prefix", type="string", desc="脱敏后的 Key 前缀（避免高基数完整 Key）"),
                dict(key="command", type="string", desc="完整命令名或参数摘要（如 HGETALL / KEYS）"),
            ],
        ),
        dict(
            table="infra_log", slot="extra.runtime.*", title="组件底层部署细节",
            scene="所有 infra_log 通用",
            fields=[
                dict(key="k8s.*", type="object", desc="K8s 部署时的 pod_name / pod_uid / container_name / container_image"),
                dict(key="docker.*", type="object", desc="Docker 部署时的 container_name / container_id / container_image"),
                dict(key="cloud.*", type="object", desc="云托管实例信息（region / provider / instance_arn）"),
                dict(key="log.file.name", type="string", desc="来源日志文件路径（如 /var/log/postgresql/*.csv）"),
                dict(key="log.iostream", type="string", desc="容器流：stdout / stderr"),
            ],
        ),
    ]
    return dict(
        app=dict(cols=app["cols"], ddl=app["ddl"], samples=app["samples"]),
        infra=dict(cols=infra["cols"], ddl=infra["ddl"], samples=infra["samples"]),
        sharedCols=shared_cols,
        enums=enums,
        extraSlots=extra_slots,
    )


def build_runtime_page(base_css: str, rt_data: dict, changes_html: str) -> str:
    tpl = RUNTIME_TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(rt_data, ensure_ascii=False).replace("</", "<\\/")
    return (tpl
            .replace("/*__BASE_CSS__*/", base_css)
            .replace("/*__RUNTIME_DATA__*/{}", payload)
            .replace("__BUILD_DATE__", str(datetime.date.today()))
            .replace("<!--__CHANGES__-->", changes_html))


# ─────────────────────────── validation ───────────────────────────

HREF_RE = re.compile(r'(?:href|src)="([^"#]+?)"')


def validate_links(page: Path) -> list[str]:
    text = page.read_text(encoding="utf-8")
    missing = []
    for target in HREF_RE.findall(text):
        if target.startswith(("http://", "https://", "mailto:", "data:", "overflow:")):
            continue
        if "'" in target or "+" in target:  # JS 模板拼接片段，非静态链接
            continue
        p = (page.parent / unquote(target).split("#")[0]).resolve()
        if not p.exists():
            missing.append(target)
    return missing


def main() -> None:
    physical = parse_physical()
    logical, layer_stats = parse_logical()
    enums, event_dict, non_enums = parse_enums()
    coverage = parse_coverage()
    showcase = parse_showcase()
    ddl = BEHAVIOR_DDL.read_text(encoding="utf-8")
    raw_ddl = RAW_LOG_SQL.read_text(encoding="utf-8")
    otypes = object_types()
    facets = facet_stats()
    fdomains = facet_domains()
    assertion = assertion_fields()
    protocol_v2_02 = protocol_model_v2_02()
    ext_objs = extension_objects()
    assert len(physical) == 39, f"physical columns = {len(physical)}, expected 39"
    assert facets["total"] == 16 and facets["active"] == 16, facets
    assert len(fdomains) == 16, len(fdomains)
    assert all(d["paths"] for d in fdomains), [d["domain"] for d in fdomains if not d["paths"]]
    assert len(assertion["fields"]) == 15, len(assertion["fields"])
    assert len(ext_objs) == 4 and ext_objs[-1]["id"] == "endpoint_asset"
    assert len(ext_objs[-1]["paths"]) == 19, len(ext_objs[-1]["paths"])
    assert enums, "06 enum catalog produced no cards"
    expected_layers = {"meta", "event_kind", "behavior", "subject", "object",
                       "carriers", "facets", "observation", "extensions"}
    assert set(layer_stats) == expected_layers, layer_stats
    assert len(otypes) == 16, len(otypes)

    stats = dict(
        physical=len(physical), logical=len(logical),
        vendors=coverage["nVendors"], types=coverage["nTypes"],
        layerCounts=layer_stats, facets=facets,
        dictEntries=len(enums), objectTypes=len(otypes),
        facetDomains=len(fdomains),
        assertionFields=len(assertion["fields"]),
        extObjects=len(ext_objs),
    )
    data = dict(
        stats=stats, physical=physical, logical=logical,
        enums=enums, nonEnums=non_enums,
        coverage=dict(vendors=coverage["vendors"]),
        examples=showcase, objectTypes=otypes, assertion=assertion,
        facetDomains=fdomains, extensions=ext_objs,
        protocolModelV2_02=protocol_v2_02,
        examplesFootnote=SHOWCASE_FOOTNOTE, ddl=ddl, rawDdl=raw_ddl,
    )
    base_css = extract_base_css()
    rt_data = runtime_data()
    assert len(rt_data["app"]["cols"]) == 22, len(rt_data["app"]["cols"])
    assert len(rt_data["infra"]["cols"]) == 29, len(rt_data["infra"]["cols"])

    pages = {
        BUILD / "log-standard.html": build_log_page(base_css, data, render_changes("日志")),
        BUILD / "runtime-standard.html": build_runtime_page(base_css, rt_data, render_changes("运行日志")),
        BUILD / "index.html": build_landing(base_css, stats, rt_data),
        BUILD / "alert-standard.html": build_alert_page(render_changes("告警")),
    }
    for path, content in pages.items():
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.1f} KB)")

    # 校验：残留标记 & 相对链接可达
    problems = []
    for path in pages:
        text = path.read_text(encoding="utf-8")
        for marker in ("__BASE_CSS__", "__DATA__", "__RUNTIME_DATA__", "__BUILD_DATE__",
                       "__STAT_PHYSICAL__", "__STAT_LOGICAL__", "__STAT_VENDORS__", "__STAT_TYPES__",
                       "__STAT_RT_APP__", "__STAT_RT_INFRA__", "__STAT_RT_SHARED__",
                       "__CHANGES__"):
            if marker in text:
                problems.append(f"{path.name}: marker {marker} not replaced")
        for miss in validate_links(path):
            problems.append(f"{path.name}: broken link {miss}")
    if problems:
        print("\n".join("PROBLEM " + p for p in problems))
        sys.exit(1)

    print(f"ok: {len(physical)} behavior cols / {len(logical)} envelope fields / {len(enums)} enum cards / "
          f"{coverage['nVendors']} vendors / {coverage['nTypes']} example types; links validated")


if __name__ == "__main__":
    main()
