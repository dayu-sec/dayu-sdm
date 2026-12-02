# suricata_dns 行为角色与事实裁决

`mapping_id=suricata.suricata_dns.behavior.v2`。本版是标准目标，不代表外仓规则已上线。

| 角色 | 判定与来源 |
|---|---|
| subject | endpoint `192.0.2.177`，来自原 src_ip / src_port |
| object | endpoint `203.0.113.194`，来自原 dest_ip / dest_port；不因与观察者同 IP 合并身份 |
| carriers | 空；协议与会话不是实体载体 |
| observer | 保留原 platform/context 映射中的 device 身份，不使用接入器 instance_id 代替 |
| observation | action=record；原 source_record evidence_refs 保留；无检测 assertion |

行为仍是 `network / flow / dns_query / observed`。
raw `flow_id` → `facets.network.session_id="623206237463403"`；raw `dns.tx_id=0` → `facets.dns.transaction_id="0"`。`dns.id=15959` 是 wire ID，仍留私有，不可当 transaction_id。

tenant_id 为空且观察者 ref_id 为空，事务关联不可用。raw dns.type=request，rcode=NOERROR 不代表观测到了响应，仍保留私有，不写 response.code，不授予 DNS response。

request/response 字段组区分 HTTP 方向；不新增方向列或将方向混入四元关联键。
