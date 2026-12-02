# suricata_http_body 标准目标映射

目标：`runtime_observed.expected-sdm-event.behavior.json`。`mapping_id=suricata.suricata_http_body.behavior.v4`。
此为来源适配要求，不证明 warp-rule 已落地；JSON 中 wpl 列沿用原映射名，新增项标注 raw JSON path，不虚构已实现 WPL 字段。
JSON 的 expected_path / expected_value / sdm_path 与本版目标同步；2026-10-23 主 validator 与映射目标一致性检查通过，未运行外仓解析。

| 原 WPL 字段或 raw JSON path | 标准目标路径 | 状态 |
|---|---|---|
| `wrapper_date` | `extensions.source_private.wrapper_date` | source_private |
| `log_source_path` | `extensions.source_private.log_source_path` | source_private |
| `observer_ip` | `observation.observer.device.ip` | mapped |
| `observer_host` | `extensions.source_private.observer_host` | source_private |
| `observer_product_source` | `extensions.source_private.observer_product_source` | source_private |
| `date` | `meta.occur_time` | mapped |
| `event_type` | `extensions.source_private.event_type` | source_private |
| `src_ip` | `subject.endpoint.ip` | mapped |
| `src_port` | `subject.endpoint.port` | mapped |
| `dest_ip` | `object.endpoint.ip` | mapped |
| `dest_port` | `object.endpoint.port` | mapped |
| `tx_id` | `facets.http.transaction_id` | mapped |
| `proto` | `facets.network.protocol` | mapped |
| `http_req_body` | `facets.http.request.body` | mapped |
| `http_req_body_encoding` | `facets.http.request.body_encoding` | mapped |

raw `http.http_request_body_printable` / `http.http_request_body_encoding` → `facets.http.request.body` / `body_encoding`；原 WPL 名 `http_req_body` / `http_req_body_encoding` 保留于 mapping。raw `tx_id=0` → `facets.http.transaction_id="0"`。方向由 request 字段组表达，删除重复私有 body_direction。

raw 无 flow_id，不能由文件名、端点、五元组、时间窗或采集器补造 session_id；tenant_id 也为空，因此不可关联。未报告 body_length / body_truncated，完整性未知，不能把已收正文长度冒充未截断长度。缺 method/URL/header/status/version，均不补造。

保留 `outcome=observed`；协议状态不是检测断言或执行成功证据。详见 README 的作用域与正文安全约束。
