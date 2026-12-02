# suricata_http 行为角色与事实裁决

`mapping_id=suricata.suricata_http.behavior.v2`。本版是标准目标，不代表外仓规则已上线。

| 角色 | 判定与来源 |
|---|---|
| subject | endpoint `192.0.2.177`，来自原 src_ip / src_port |
| object | endpoint `192.0.2.72`，来自原 dest_ip / dest_port；不因与观察者同 IP 合并身份 |
| carriers | 空；协议与会话不是实体载体 |
| observer | 保留原 platform/context 映射中的 device 身份，不使用接入器 instance_id 代替 |
| observation | action=record；原 source_record evidence_refs 保留；无检测 assertion |

行为仍是 `network / flow / http_request / observed`。
`flow_id` → `facets.network.session_id="338363756588625"`；`tx_id=0` → `facets.http.transaction_id="0"`；`http.protocol` → `facets.http.version`；`http.http_content_type` 是响应 Content-Type，进入 `facets.http.response.content_type`。

tenant_id 为空且观察者 ref_id 为空，即使来源有 flow_id / tx_id 也不可构造事务关联键。无正文采集证据，不由 http.length=74 补造 body / body_length / 完整性。

request/response 字段组区分 HTTP 方向；不新增方向列或将方向混入四元关联键。
