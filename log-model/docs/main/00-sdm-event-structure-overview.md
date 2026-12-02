# SDM2.0 事件结构概览

> 本文是行为信封 **2.0** 的快速入门。权威字段以 [逻辑契约字段目录](../../../docs/SDM事件模型逻辑契约字段目录.md) 与 [07 Schema](07-sdm-event-behavior.schema.json) 为准；闭合枚举见 [06](06-sdm-event-enum-catalog.md)。
> 物理表 `sdm_event_behavior`（DDL 031）。旧五层 `sdm_event` 已冻结。
>
> 新增 [2.02 HTTP/网络候选模型](../../contracts/http-network.v2.02.md)（[08 Schema](08-sdm-event-behavior.v2.02.schema.json)）：请求/响应共用正文对象，标准化采集统计、完整性和多层网络封装。保留 2.0 默认发布；新版本须独立 mapping_id、消费者及 metadata 切换评审，不能混用两版 body 类型。

## 一句话

一条行为事件 = **某主体，经载体，对客体做了一次行为，发生在某切面里，被某观察者记录。**

```
sdm_event_behavior
├── meta                 身份证：租户、event_id、时间、mapping_id、来源
├── event_kind           当前唯一值 behavior（state 暂缓）
├── behavior             层 / 类型 / 动作 / 结果 / 消息
├── subject / object     谁对谁；识别不了写 null
├── carriers[]           载体；没有则 []
├── facets               行为怎么发生的细节
├── observation          谁观察、怎么认定（assertion 不改写事实）
└── extensions           source_private / profiles / enrichments
```

原文在独立 `raw_log`，经 `event_id` 1:1 回查。Kafka 与 07 同树，仅三个时间为 unix 毫秒。

## 一、meta — 身份证

| 类别 | 字段 |
|---|---|
| 身份 | tenant_id、event_id、schema_version=`2.0`、mapping_id |
| 时间 | occur_time、ingest_time、parse_time |
| 来源 | data_source.*、source_record.log_id / log_type / record_kind / log_level |

`event_id` 是标准化事件唯一标识，与 `raw_log` 1:1。`log_id` 是来源日志身份。

`log_type` 是来源子类型，可以保留 `suricata_http` 等产品命名空间，但不是通用检测的准入条件。不同探针的同种 HTTP、DNS、网络流事实映射到相同 `behavior` / `facets`；厂商差异止于来源解析映射，标准模型不随产品复制。

## 二、行为句式 — 谁通过什么对谁

| 角色 | 含义 |
|---|---|
| subject | 行为主体（发起者或执行者），可为 null |
| object | 主要客体（直接作用对象），单对象，可为 null |
| carriers[] | 实际承载行为的实体（进程、脚本、代理） |
| observation.observer | 只观察 / 记录 / 判断，不参与行为 |

每个角色是 16 值 `entity_type` + 对应 typed object。同一实体用 `ref_id` 去重。禁止通用 `related`。`geo` 挂 host/endpoint/resource，无值省略；禁止空 `{}`。

## 三、facets — 行为维度

契约登记的 domain（network / http / dns / ics / file / process / authentication / email 等）。切面叶子不是闭合枚举；全量路径见字段目录 2.8。

探针消费者输入包括 `http_request`、`http_response`、`dns_query`、`dns_response`、`network_flow`，以及可重叠的 `http_context`、`http_request_body`、`http_response_body`、`authentication`、`process_execution`、`file_activity`、`source_finding`（字段目录 §2.8）。全局不强制 network/flow，原协议输入保留其自身 network/flow 行为语义。`application/read` 文件读取带实际标准 HTTP 字段时可同时具备 file_activity 与 http_context，不能为消费 HTTP 而改写主行为。只有五元组的加密流量不能冒充 HTTP；来源断言标题只支持 source_finding，不替代协议或主机事实。

HTTP 请求/响应可同条，正文按方向、编码、截断和原始字节长度表达，每方向上限 32768 个解码后字节，未采集不补造。headers 支持非空原始字符串或非空有序 `{name: 非空 string, value: string}` 数组，保留重复头与顺序。

协议事务关联限定租户、真实观察者、网络会话、事务标识四个作用域（§2.9）。接入器身份不代替观察者；缺键只表示不可关联，不抹掉已有协议事实，也不把不同探针的观察自动去重。键资格只依赖四项自身有效，不受坏 query/body/version 等无关字段影响。

可执行检查：`python3 log-model/scripts/validate_probe_observation.py <事件.json>`。严格 `check_probe_extensions` 仍完整报错，消费者 `probe_inputs` 按有效字段独立授予资格；空 query 或坏正文不会抹掉其它有效 HTTP 上下文。CLI 在 errors 非空时仍输出 inputs 和关联可用布尔值并退出非零，不输出正文、首部、query 或关联键值，不执行检测、不修改事件；完整信封仍用 `validate_behavior_event.py` 校验。

## 四、observation — 观察与断言

| 格子 | 内容 |
|---|---|
| observer | 设备、引擎、人或 AI |
| action | 观察者做了什么（detect / assess / block 等） |
| assertion | 判断：title、severity、category、mitre、attacker[] / victim[] 是来源主张，不是 subject/object 的第二份 |

`observation.assertion` 不等于平台 `sdm_alert`。

## 关键设计点

1. **事实与判断分离**：客观行为在 subject / object / carriers / facets；判断只在 observation.assertion。
2. **subject/object 是 agency 角色**，不自动等于 attacker/victim。
3. **原文分离**：`raw_log` 存原文，行为表不存 `raw_msg`。
4. **逻辑信封权威**：032 标量是检索锚点，不替代 typed object。
5. **装不下的才进 extensions**：私有扩展 + 资产画像 + 富化。
