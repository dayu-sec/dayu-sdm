# `app_log`（v2.0）与 `infra_log`（v1.0）枚举闭集

权威闭集以 [app-log.schema.json](../contracts/app-log.schema.json) 和 [infra-log.schema.json](../contracts/infra-log.schema.json) 为准。

---

## 一、两表共享公共底座枚举

### `deploy_mode`（部署形态）

| 值 | 适用表 | 含义 |
|---|---|---|
| `k8s` | `app_log` / `infra_log` | Kubernetes 容器工作负载 |
| `docker` | `app_log` / `infra_log` | 独立 Docker / Docker Compose 容器 |
| `host` | `app_log` / `infra_log` | 物理机或虚拟机上的非容器进程 |
| `serverless` | `app_log` | 无服务器函数 / 托管无状态实例 |
| `cloud_managed` | `infra_log` | 云托管数据库/中间件（如云 RDS、云 Redis、云 CKafka） |
| `unknown` | `app_log` / `infra_log` | 暂无法识别部署形态 |

### `source_type`（采集通道，与 `deploy_mode` 正交）

| 值 | 适用表 | 含义 |
|---|---|---|
| `container_stdout` | `app_log` / `infra_log` | 容器 stdout/stderr（含 CRI / Docker JSON-file） |
| `file` | `app_log` / `infra_log` | 日志文件尾部采集（含 PG csvlog、MySQL slow、应用文件） |
| `systemd` | `app_log` | 托管在 systemd 下的非容器应用 journald 日志（白名单 unit） |
| `cloud_api` | `infra_log` | 云厂商 API / 托管日志流拉取 |
| `syslog` | `app_log` / `infra_log` | Syslog 协议接入 |
| `tcp` | `app_log` / `infra_log` | TCP 行/JSON 帧接入 |
| `http` | `app_log` | HTTP 推送接入 |
| `otlp` | `app_log` / `infra_log` | OpenTelemetry OTLP 接入 |

### `severity`（归一化日志级别，可空）

闭集：`trace` / `debug` / `info` / `warn` / `error` / `fatal`（全部小写；无法可靠识别时置 `null`，禁止用 `stdout=info`/`stderr=error` 猜测）。

---

## 二、`app_log`（v2.0）专有枚举

### `schema_version`

- 现行唯一值：`2.0`

### `log_domain`（归属域）

| 值 | 含义 | 典型来源 |
|---|---|---|
| `business` | 租户/业务应用日志 | 业务微服务、前端 BFF、批处理任务（容器或非容器） |
| `platform` | 安全平台自身应用日志 | wparse、wp-monitor、wist-gateway、sec-portal 等自研服务 |
| `generic` | 统一收集的通用/未细分日志 | 尚未配置专项规则的遗留脚本、三方文件、通用 TCP/Syslog |

---

## 三、`infra_log`（v1.0）专有枚举

### `schema_version`

- 现行唯一值：`1.0`

### `component_category`（基础组件大类）

| 值 | 含义 | 典型 `component_type` |
|---|---|---|
| `database` | 关系型/分析型/文档数据库 | `mysql`、`postgresql`、`doris`、`oracle`、`mongodb`、`clickhouse` |
| `cache` | 内存缓存 | `redis`、`memcached`、`valkey` |
| `mq` | 消息队列 | `kafka`、`rabbitmq`、`rocketmq`、`pulsar` |
| `gateway` | 反向代理与 API 网关中间件 | `nginx`、`apisix`、`envoy`、`kong`、`haproxy` |
| `search` | 搜索引擎 | `elasticsearch`、`opensearch` |
| `storage` | 对象/分布式存储 | `minio`、`ceph`、`hdfs` |
| `registry` | 配置与服务注册中心 | `nacos`、`etcd`、`zookeeper`、`apollo` |
| `other` | 其他基础软件组件 | — |

### `log_kind`（日志性质）

| 值 | 含义 | 典型场景 |
|---|---|---|
| `server_error` | 组件自身故障 | OOM、死锁、磁盘满、主从断连、Nginx worker/upstream 报错 |
| `query_error` | 调用方查询/操作失败 | SQL 语法错、唯一约束冲突（`23505`/`1062`）、Doris AuditLogger 失败、鉴权失败 |
| `access` | 网关/代理访问日志 | Nginx / APISIX 全量访问行（2xx/3xx/4xx/5xx 统一落此项，用 `status_code` 过滤） |
| `slow` | 慢查询 / 慢命令 / 慢请求 | MySQL slow log、PG `duration:`、Redis slowlog |
| `runtime` | 常规状态变更与运行警告 | 主从切换、Kafka Rebalance/ISR 变化、Checkpoint、配置重载 |
| `ddl` | 数据结构变更 | `CREATE`/`ALTER`/`DROP`/`TRUNCATE`/`GRANT` |
| `audit` | 运维与配置审计 | 非安全检测类的组件运维操作记录 |
| `other` | 其他暂未归类组件日志 | — |

### `error_type`（推荐标准小写值，开放扩展）

用于跨组件统一告警与统计，推荐优先使用下列标准值：

`deadlock` / `oom` / `conn_exhausted` / `auth_failed` / `constraint_violation` / `syntax_error` / `timeout` / `repl_lag` / `isr_shrink` / `disk_full` / `upstream_error` / `rate_limited` / `rebalance` / `corrupted`
