# HTTP 正文元信息约束修订 2

- 约束版本：`http-body-metadata/2`。
- 状态：本地契约修订；发布前仍须消费者兼容性评审，不代表来源适配、元数据导入或生产部署已完成。
- 权威字段登记：[字段目录 §2.8](../../docs/SDM事件模型逻辑契约字段目录.md)。行为信封仍为 `2.0`；不新增字段、枚举或 Doris 列。

## 修订原因与兼容性

此前校验要求 body_length、body_encoding、body_truncated 全部依附 body。这使得来源已确认完整正文原长、但按策略不留存敏感正文的事件无法合规表达。

修订 2 仅解除 body_length 对 body 的依赖。既有合法事件仍合法；旧严格消费者可能拒绝仅长度事件，因此来源启用该能力须使用新 mapping_id，并先确认消费者支持本修订。body_length 仍是来源确认的未截断正文原始字节总长，不重新定义为采集长度或 HTTP 声明长度。

## 约束矩阵（请求、响应分别适用）

| 正文组 | 验收 | 含义 |
|---|---|---|
| 全部省略 | 通过 | 正文及原长未知或不提供，不补默认值 |
| 仅 `body_length=0` | 通过 | 已确认正文总长为零，但没有留存正文表示 |
| 仅 `body_length=1048576` | 通过 | 已确认正文总长为 1 MiB，不表示保留了正文；32 KiB 上限只约束实际保留内容 |
| 仅 Content-Type 与合法 body_length | 通过 | 类型与原长事实可用，但不授予正文输入资格 |
| 无 body，带 body_encoding 或 body_truncated | 拒绝 | 编码和截断只描述实际保留正文；false/true 均不能表示未留存 |
| 有 body，无 body_encoding | 拒绝 | 不猜正文编码 |
| 有 body 与合法编码，可选长度/截断 | 沿用原约束 | 解码后最多 32768 字节；原长不小于保留字节；false 时相等，true 且原长已知时严格更大 |

body_length 必须为非负整数，布尔值、null、浮点数、负数和数字字符串均不合法。HTTP Content-Length 未经来源确认不能直接映射为该字段；只知道已保留字节数也不能冒充正文总长。不能以 `body=""` 规避依赖约束，除非来源确实确认空正文。

## 消费资格与敏感性

- 仅 body_length 不授予 http_request/http_response/http_context 或正文输入资格；有效 Content-Type、method、status_code 等仍按各自条件独立授予 HTTP 资格。
- 需要正文的规则仍须要求对应方向存在非空 body 且正文组有效；不能把未留存视为检测后安全。
- 不改变四元事务关联键，也不根据原长造正文、编码或截断标记。
- body 原文默认不要求留存；Cookie/Set-Cookie 原值也不默认留存。采样、限额和预算归采集策略；原始证据与展示遮罩副本不能互相冒充。
- 不在本次引入采集状态/未留存原因枚举，缺失本身不能区分未采集、丢弃或加密不可见。

## 发布评审清单

- [ ] 目标消费者支持仅长度事件，旧版严格校验器升级顺序明确。
- [ ] 各来源证明原长来源、字节口径及方向，不把 Content-Length 声明或保留长度直接代入。
- [ ] 启用新 mapping_id；不覆盖已发布映射语义。
- [ ] 明确正文与敏感首部的留存授权、访问控制和限额。

本地验收入口：`log-model/contracts/scripts/test_probe_observation_contract.py`，以及 `log-model/examples/probe-observation/http-body-metadata-only.*` 合成目标。样例不证明实际产品支持该来源格式或已经上线。
