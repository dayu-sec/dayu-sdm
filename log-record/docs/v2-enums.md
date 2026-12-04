# `log_record`（v2.0）枚举闭集

权威闭集以 [log-record.schema.json](../contracts/log-record.schema.json) 为准。

---

## 一、`schema_version`

- 现行唯一值：`2.0`

## 二、`log_domain`（归属域）

| 值 | 含义 | 典型来源 |
|---|---|---|
| `business` | 租户/业务应用日志 | 业务微服务、前端 BFF、批处理任务（容器或非容器） |
| `platform` | 平台自身应用日志 | 采集解析引擎、监控组件、平台门户等平台自身服务 |
| `infra` | 基础软件组件日志 | 数据库、缓存、MQ、网关/代理、搜索引擎、存储、注册中心（必填 `component_category` 与 `component_type`） |
| `generic` | 统一收集的通用/未细分日志 | 尚未配置专项规则的遗留脚本、三方文件、通用 TCP/Syslog |

## 三、`component_category`（基础组件大类，仅 `log_domain = infra` 填）

| 值 | 含义 | 典型 `component_type` |
|---|---|---|
| `database` | 关系型/分析型/文档数据库 | `mysql`、`postgresql`、`doris`、`oracle`、`mongodb`、`clickhouse`、`foundationdb` |
| `cache` | 内存缓存 | `redis`、`memcached`、`valkey` |
| `mq` | 消息队列 | `kafka`、`rabbitmq`、`rocketmq`、`pulsar` |
| `gateway` | 反向代理与 API 网关中间件 | `nginx`、`apisix`、`envoy`、`kong`、`haproxy` |
| `search` | 搜索引擎 | `elasticsearch`、`opensearch` |
| `storage` | 对象/分布式/时序存储 | `minio`、`ceph`、`hdfs`、`victorialogs`、`victoriametrics` |
| `registry` | 配置与服务注册中心 | `nacos`、`etcd`、`zookeeper`、`apollo` |
| `other` | 其他基础软件组件 | — |

## 四、`deploy_mode`（部署形态）

| 值 | 含义 |
|---|---|
| `k8s` | Kubernetes 容器工作负载 |
| `docker` | 独立 Docker / Docker Compose 容器 |
| `host` | 物理机或虚拟机上的非容器进程 |
| `serverless` | 无服务器函数 / 托管无状态实例 |
| `cloud_managed` | 云托管数据库/中间件（如云 RDS、云 Redis、云 CKafka） |
| `unknown` | 暂无法识别部署形态 |

## 五、`source_type`（采集通道，与 `deploy_mode` 正交）

| 值 | 含义 |
|---|---|
| `container_stdout` | 容器 stdout/stderr（含 CRI / Docker JSON-file） |
| `file` | 日志文件尾部采集（含 PG csvlog、MySQL slow、应用文件） |
| `systemd` | 托管在 systemd 下的非容器应用 journald 日志 |
| `cloud_api` | 云厂商 API / 托管日志流拉取 |
| `syslog` | Syslog 协议接入 |
| `tcp` | TCP 行/JSON 帧接入 |
| `http` | HTTP 推送接入 |
| `otlp` | OpenTelemetry OTLP 接入 |

## 六、`severity`（归一化日志级别，可空）

闭集：`trace` / `debug` / `info` / `warn` / `error` / `fatal`（全部小写；无法可靠识别时置 `null`，禁止用 `stdout=info`/`stderr=error` 猜测）。
