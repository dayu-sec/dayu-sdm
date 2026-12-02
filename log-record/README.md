# log-record（运行日志标准 · 预览版）

DAYU-SDM 面向应用排障与基础软件组件可观测的运行日志域（目标库 `runtime_log`），与安全行为域（`sdm_event_behavior` + `raw_log`）严格分域、互不污染。

## 与安全行为域的分工

| 表 | 中文名 | 核心定位 | 主键模型 |
|---|---|---|---|
| `runtime_log.app_log`（v2.0） | **应用日志** | 容器化 + 非容器化业务/平台应用日志、统一收集的通用日志 | `DUPLICATE KEY(tenant_id, occur_time, raw_id)` |
| `runtime_log.infra_log`（v1.0） | **基础组件日志** | 数据库、缓存、MQ、网关（含 Nginx 全量访问与错误）、搜索、存储、注册中心 | `DUPLICATE KEY(tenant_id, occur_time, raw_id)` |
| `sdm2_log.sdm_event_behavior` | **结构化行为日志** | 安全、审计与网络/主机行为事实（配套 `raw_log` 1:1 原文） | `UNIQUE KEY(tenant_id, occur_time, event_id)` |

## 目录

| 路径 | 用途 |
|---|---|
| [docs/app-log.md](docs/app-log.md) | `app_log` v2.0 物理设计、`instance_id` 跨部署构成规范与脱敏样例 |
| [docs/infra-log.md](docs/infra-log.md) | `infra_log` v1.0 物理设计、边界声明、各组件口径与脱敏样例 |
| [docs/v2-enums.md](docs/v2-enums.md) | `app_log` 与 `infra_log` 共享底座与专有枚举闭集 |
| [contracts/app-log.schema.json](contracts/app-log.schema.json) | `app_log` v2.0 Kafka 写入 JSON Schema（Draft 2020-12） |
| [contracts/infra-log.schema.json](contracts/infra-log.schema.json) | `infra_log` v1.0 Kafka 写入 JSON Schema（Draft 2020-12） |
| [schema/000_create_database.sql](schema/000_create_database.sql) | 建库 SQL（占位符 `__RUNTIME_LOG_DB__`） |
| [schema/020_app_log.sql](schema/020_app_log.sql) | `app_log` Doris 建表 DDL |
| [schema/021_routine_load_app_log.sql](schema/021_routine_load_app_log.sql) | `app_log` Routine Load 模板 |
| [schema/030_infra_log.sql](schema/030_infra_log.sql) | `infra_log` Doris 建表 DDL |
| [schema/031_routine_load_infra_log.sql](schema/031_routine_load_infra_log.sql) | `infra_log` Routine Load 模板 |
| [schema/kafka/topics.yaml](schema/kafka/topics.yaml) | Kafka Topic 配置（`runtime_app_log` / `runtime_infra_log`） |

在线标准页：[pages/runtime-standard.html](../pages/runtime-standard.html)。
