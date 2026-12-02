# suricata_flow 行为角色与事实裁决

`mapping_id=suricata.suricata_flow.behavior.v2`。本版是标准目标，不代表外仓规则已上线。

| 角色 | 判定与来源 |
|---|---|
| subject | endpoint `192.0.2.128`，来自原 src_ip / src_port |
| object | endpoint `203.0.113.28`，来自原 dest_ip / dest_port；不因与观察者同 IP 合并身份 |
| carriers | 空；协议与会话不是实体载体 |
| observer | 保留原 platform/context 映射中的 device 身份，不使用接入器 instance_id 代替 |
| observation | action=record；原 source_record evidence_refs 保留；无检测 assertion |

行为仍是 `network / flow / connect / observed`。
raw `flow_id` → `facets.network.session_id="82092209814118"`。原 `proto` 归一为 udp；subject/object 均为有 IP 的 endpoint。

无 HTTP/DNS 事务编号或应用协议事实，因此不授予 HTTP/DNS 输入，也不能构造 HTTP/DNS 关联键。state=new、reason=timeout、app_proto=failed 不是成功连接或失败执行证据，仍保留私有。字节/包计数保持原映射，不扩大本次迁移。

request/response 字段组区分 HTTP 方向；不新增方向列或将方向混入四元关联键。
