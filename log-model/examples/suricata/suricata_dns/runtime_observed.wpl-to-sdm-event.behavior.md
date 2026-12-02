# suricata_dns 标准目标映射

目标：`runtime_observed.expected-sdm-event.behavior.json`。`mapping_id=suricata.suricata_dns.behavior.v2`。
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
| `dns.queries[0].rrname` | `facets.dns.question.name` | mapped |
| `dns.queries[0].rrtype` | `facets.dns.question.type` | mapped |
| `dns.type` | `extensions.source_private.dns_type` | source_private |
| `dns.id` | `extensions.source_private.dns_id` | source_private |
| `dns.rcode` | `extensions.source_private.dns_rcode` | source_private |
| `dns.opcode` | `extensions.source_private.dns_opcode` | source_private |
| `flow_id` | `facets.network.session_id` | mapped |
| `in_iface` | `extensions.source_private.in_iface` | source_private |
| `pkt_src` | `extensions.source_private.pkt_src` | source_private |
| `dns.tx_id` | `facets.dns.transaction_id` | mapped |

raw `flow_id` → `facets.network.session_id="623206237463403"`；raw `dns.tx_id=0` → `facets.dns.transaction_id="0"`。`dns.id=15959` 是 wire ID，仍留私有，不可当 transaction_id。

tenant_id 为空且观察者 ref_id 为空，事务关联不可用。raw dns.type=request，rcode=NOERROR 不代表观测到了响应，仍保留私有，不写 response.code，不授予 DNS response。

保留 `outcome=observed`；协议状态不是检测断言或执行成功证据。详见 README 的作用域与正文安全约束。
