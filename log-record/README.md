# log-record（运行日志标准 · v2.0）

DAYU-SDM 面向应用排障与基础软件组件可观测的统一运行日志域（目标库 `runtime_log`），与安全行为域（`sdm_event_behavior` + `raw_log`）严格分域、互不污染。

## 与安全行为域的分工

| 表 | 中文名 | 核心定位 | 主键模型 |
|---|---|---|---|
| `runtime_log.log_record`（v2.0） | **统一运行日志** | 单表 24 列：承接业务应用、平台自身应用、基础软件组件（数据库/缓存/MQ/网关/搜索/存储/注册中心）与通用收集日志 | `DUPLICATE KEY(tenant_id, occur_time, raw_id)` |
| `sdm2_log.sdm_event_behavior` | **结构化行为日志** | 安全、审计与网络/主机行为事实（配套 `raw_log` 1:1 原文） | `UNIQUE KEY(tenant_id, occur_time, event_id)` |

## 目录

| 路径 | 用途 |
|---|---|
| [docs/log-record.md](docs/log-record.md) | `log_record` v2.0 24 列设计规范、边界声明与 4 类脱敏样例 |
| [docs/v2-enums.md](docs/v2-enums.md) | `log_domain`、`component_category`、`deploy_mode`、`source_type`、`severity` 枚举闭集 |
| [contracts/log-record.schema.json](contracts/log-record.schema.json) | `log_record` v2.0 Kafka 写入 JSON Schema（Draft 2020-12） |
| [schema/000_create_database.sql](schema/000_create_database.sql) | 建库 SQL（占位符 `__RUNTIME_LOG_DB__`） |
| [schema/010_log_record.sql](schema/010_log_record.sql) | `log_record` v2.0 Doris 建表 DDL |
| [schema/011_routine_load_log_record.sql](schema/011_routine_load_log_record.sql) | `log_record` v2.0 Routine Load 模板 |
| [schema/kafka/topics.yaml](schema/kafka/topics.yaml) | Kafka Topic 配置（`runtime_log_v2`） |

在线标准页：[pages/runtime-standard.html](../pages/runtime-standard.html)。
