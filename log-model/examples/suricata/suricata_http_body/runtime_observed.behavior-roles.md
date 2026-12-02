# suricata_http_body 行为角色与事实裁决

`mapping_id=suricata.suricata_http_body.behavior.v4`。本版是标准目标，不代表外仓规则已上线。

| 角色 | 判定与来源 |
|---|---|
| subject | endpoint `203.0.113.154`，来自原 src_ip / src_port |
| object | endpoint `198.51.100.130`，来自原 dest_ip / dest_port；不因与观察者同 IP 合并身份 |
| carriers | 空；协议与会话不是实体载体 |
| observer | 保留原 platform/context 映射中的 device 身份，不使用接入器 instance_id 代替 |
| observation | action=record；原 source_record evidence_refs 保留；无检测 assertion |

行为仍是 `network / flow / http_request / observed`。
raw `http.http_request_body_printable` / `http.http_request_body_encoding` → `facets.http.request.body` / `body_encoding`；原 WPL 名 `http_req_body` / `http_req_body_encoding` 保留于 mapping。raw `tx_id=0` → `facets.http.transaction_id="0"`。方向由 request 字段组表达，删除重复私有 body_direction。

raw 无 flow_id，不能由文件名、端点、五元组、时间窗或采集器补造 session_id；tenant_id 也为空，因此不可关联。未报告 body_length / body_truncated，完整性未知，不能把已收正文长度冒充未截断长度。缺 method/URL/header/status/version，均不补造。

request/response 字段组区分 HTTP 方向；不新增方向列或将方向混入四元关联键。
