# suricata_flow 标准目标映射

目标：`runtime_observed.expected-sdm-event.behavior.json`。`mapping_id=suricata.suricata_flow.behavior.v2`。
此为来源适配要求，不证明 warp-rule 已落地；JSON 中 wpl 列沿用原映射名，新增项标注 raw JSON path，不虚构已实现 WPL 字段。
JSON 的 expected_path / expected_value / sdm_path 与本版目标同步；2026-10-23 主 validator 与映射目标一致性检查通过，未运行外仓解析。

| 原 WPL 字段或 raw JSON path | 标准目标路径 | 状态 |
|---|---|---|
| `src_ip` | `subject.endpoint.ip` | mapped |
| `src_port` | `subject.endpoint.port` | mapped |
| `dest_ip` | `object.endpoint.ip` | mapped |
| `dest_port` | `object.endpoint.port` | mapped |
| `proto` | `facets.network.protocol` | mapped |
| `flow.state` | `extensions.source_private.flow_state` | source_private |
| `flow.reason` | `extensions.source_private.flow_reason` | source_private |
| `flow.pkts_toserver` | `extensions.source_private.pkts_toserver` | source_private |
| `flow.bytes_toserver` | `extensions.source_private.bytes_toserver` | source_private |
| `flow_id` | `facets.network.session_id` | mapped |
| `app_proto` | `extensions.source_private.app_proto` | source_private |
| `flow.exception_policy` | `None` | dropped |

raw `flow_id` → `facets.network.session_id="82092209814118"`。原 `proto` 归一为 udp；subject/object 均为有 IP 的 endpoint。

无 HTTP/DNS 事务编号或应用协议事实，因此不授予 HTTP/DNS 输入，也不能构造 HTTP/DNS 关联键。state=new、reason=timeout、app_proto=failed 不是成功连接或失败执行证据，仍保留私有。字节/包计数保持原映射，不扩大本次迁移。

保留 `outcome=observed`；协议状态不是检测断言或执行成功证据。详见 README 的作用域与正文安全约束。
