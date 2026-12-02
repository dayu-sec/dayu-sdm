# suricata_http 标准目标映射

目标：`runtime_observed.expected-sdm-event.behavior.json`。`mapping_id=suricata.suricata_http.behavior.v2`。
此为来源适配要求，不证明 warp-rule 已落地；JSON 中 wpl 列沿用原映射名，新增项标注 raw JSON path，不虚构已实现 WPL 字段。
JSON 的 expected_path / expected_value / sdm_path 与本版目标同步；2026-10-23 主 validator 与映射目标一致性检查通过，未运行外仓解析。

| 原 WPL 字段或 raw JSON path | 标准目标路径 | 状态 |
|---|---|---|
| `timestamp` | `meta.occur_time` | mapped |
| `src_ip` | `subject.endpoint.ip` | mapped |
| `src_port` | `subject.endpoint.port` | mapped |
| `dest_ip` | `object.endpoint.ip` | mapped |
| `dest_port` | `object.endpoint.port` | mapped |
| `proto` | `facets.network.protocol` | mapped |
| `http.hostname` | `facets.http.request.host` | mapped |
| `http.url` | `facets.http.request.path` | mapped |
| `http.http_method` | `facets.http.request.method` | mapped |
| `http.http_user_agent` | `facets.http.request.user_agent` | mapped |
| `http.status` | `facets.http.response.status_code` | mapped |
| `http.protocol` | `facets.http.version` | mapped |
| `http.http_content_type` | `facets.http.response.content_type` | mapped |
| `http.length` | `extensions.source_private.http_length` | source_private |
| `flow_id` | `facets.network.session_id` | mapped |
| `in_iface` | `extensions.source_private.in_iface` | source_private |
| `pkt_src` | `extensions.source_private.pkt_src` | source_private |
| `tx_id` | `facets.http.transaction_id` | mapped |

`flow_id` → `facets.network.session_id="338363756588625"`；`tx_id=0` → `facets.http.transaction_id="0"`；`http.protocol` → `facets.http.version`；`http.http_content_type` 是响应 Content-Type，进入 `facets.http.response.content_type`。

tenant_id 为空且观察者 ref_id 为空，即使来源有 flow_id / tx_id 也不可构造事务关联键。无正文采集证据，不由 http.length=74 补造 body / body_length / 完整性。

保留 `outcome=observed`；协议状态不是检测断言或执行成功证据。详见 README 的作用域与正文安全约束。
