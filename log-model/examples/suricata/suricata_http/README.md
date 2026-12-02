# suricata_http：来源无关探针事实标准目标

本目录保留现场来源证据，`runtime_observed.raw-log.json` 不变；expected behavior 是新的**标准目标**，不是当前 warp-rule 输出快照。
`mapping_id=suricata.suricata_http.behavior.v2`，`meta.schema_version=2.0`；log_type 仍为 `suricata_http`。
标准目标变化不代表外仓 WPL/OML 已实现、部署或切流。2026-10-23 主 validator（含映射目标一致性）通过，logical_schema=passed；人工语义评审保留 candidate，外仓映射、物理注册表与投影验收未运行。

## 事实与来源

HTTP 请求及同条响应。公共输入只看 `event_kind=behavior`、`network / flow`、operation 和实际标准 facet，不看产品名、标题或私有字段。
本样例可提供：HTTP request / HTTP response。

`flow_id` → `facets.network.session_id="338363756588625"`；`tx_id=0` → `facets.http.transaction_id="0"`；`http.protocol` → `facets.http.version`；`http.http_content_type` 是响应 Content-Type，进入 `facets.http.response.content_type`。

只移除已经进入标准位置的同事实私有副本；来源类型、接口、封装、采集上下文及未标准化事实仍保留。原 mapping 的外包层/平台信息仍是原来源，不伪装成 raw 内层字段。

## 缺失与关联边界

tenant_id 为空且观察者 ref_id 为空，即使来源有 flow_id / tx_id 也不可构造事务关联键。无正文采集证据，不由 http.length=74 补造 body / body_length / 完整性。

事务键仅可在 tenant_id、observation.observer.ref_id、facets.network.session_id、协议 transaction_id 四个非空字符串俱全时构造，按观察者隔离；接入器 instance_id 不等于观察者，不能跨探针合并。数值来源 ID 按不偏移、不散列的十进制字符串规范化，包含零。

跨来源规则使用相同标准事实，不依赖来源 log_type；公开合成对照见 `../../probe-observation/`。正文是协议解析后的可选内容，不是完整报文；raw / evidence 仍为原始证据权威。正文须按编码、ACL 和遮罩处理，不直接解码展示；base64 不直接作为明文搜索输入。
