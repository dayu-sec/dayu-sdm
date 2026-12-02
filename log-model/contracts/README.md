# SDM2.0 事件契约

现行逻辑契约是 `log-model/docs/main/07-sdm-event-behavior.schema.json`（`2.0`）。
现行物理表是 `log-model/schema/031_sdm_event_behavior.sql`。

新增 [HTTP/网络 2.02 候选契约](http-network.v2.02.md)：请求/响应共用正文对象，标准化正文采集量/完整性及多层网络封装、报文来源。机器字段见 [协议 Schema](schemas/http-network.v2.02.schema.json)，完整信封见 `log-model/docs/main/08-sdm-event-behavior.v2.02.schema.json`。保留 2.0；新版本须新 mapping_id、jsonschema>=4.18 校验和消费者/metadata 切换评审，不代表生产已启用。

| File | Purpose |
|---|---|
| `docs/main/07-sdm-event-behavior.schema.json` | 行为信封机器契约 |
| `docs/main/06-sdm-event-enum-catalog.md` | 闭合枚举 |
| `hybrid-event/object-fields.v1.json` | typed object 字段 |
| `hybrid-event/projection-registry.v1.json` | **旧** sdm_event 投影（退役，仅历史对照） |
| `hybrid-event/table-metadata.v1.json` | 旧表元数据（冻结） |
| `hybrid-event/object-registry.v1.json` | 旧五层路径清单（冻结） |
| `event_operation_dictionary.json` | 旧 `(event_type, operation)` 对照 |

[HTTP 正文元信息约束修订 2](http-body-metadata.v2.md) 允许无 body 时独立保留来源确认的 body_length；body_encoding/body_truncated 仍须依附 body。仅长度不授予 HTTP 或正文输入资格。修订单独版本化，行为信封仍为 2.0；来源启用前须评审旧消费者兼容性并使用新 mapping_id。

原文在 `schema/006_raw_log.sql`，与行为事件经 `event_id` 1:1。校验：`scripts/validate_behavior_event.py`。

探针公共输入按实际 HTTP 请求/响应、DNS 查询/应答、网络流事实定义，并可叠加 `http_context`、请求/响应正文、认证、进程执行、文件活动与来源断言，不按产品 `log_type` 分类。全局不强制 network/flow；HTTP 上下文可随 application/read 等主行为出现，不改变主行为语义。headers 为非空原始字符串或有序非空 name/value 数组，保留重复头和顺序。最小字段、正文与事务作用域见 `docs/SDM事件模型逻辑契约字段目录.md` §2.8/2.9。

严格 `check_probe_extensions` 不放宽验收；消费者 `probe_inputs` 独立按有效字段授予资格，坏 query/body/version 不抹掉其它有效事实或四元事务键。`log-model/scripts/validate_probe_observation.py` 在 errors 非空时仍输出 inputs 和关联可用布尔值、退出非零，不输出敏感值或修改事件。信封仍为 2.0，无新增根/闭集；映射语义变化使用新 mapping_id。公开安全合成标准目标见 `log-model/examples/probe-observation/`，不代表真实来源适配或规则已部署。

