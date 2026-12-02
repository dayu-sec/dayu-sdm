# `infra_log` 物理设计（v1.0）

目标库表：`__RUNTIME_LOG_DB__.infra_log`（正式库 `runtime_log.infra_log`），Topic：`runtime_infra_log`。

中文名：**基础组件日志（数据库与中间件）**。

---

## 一、边界声明

**保存什么：**

- 数据库（MySQL / PostgreSQL / Doris / Oracle / MongoDB 等）：组件报错、查询报错、慢查询、DDL、主从/连接异常、运维审计；
- 缓存与搜索引擎（Redis / Elasticsearch 等）：OOM、慢命令、主从断连、索引/集群异常；
- 消息队列与配置/注册中心（Kafka / RabbitMQ / Nacos / Etcd 等）：Broker 异常、ISR 收缩、Rebalance、存储/连接告警；
- 通用代理与 API 网关中间件（Nginx / APISIX / Envoy / Kong 等）：全量访问日志（`log_kind=access`）与组件错误/上游超时日志（`log_kind=server_error`）。

**不保存什么：**

- 自研业务/平台网关代码日志（如 `wist-gateway` 应用日志）→ 进 [app_log](app-log.md)；
- 宿主机常规 OS 噪音（systemd/syslog 普通心跳）→ 默认不采；
- 安全检测与合规行为事实（WAF 拦截、入侵检测、账号爆破、高危安全审计）→ 进 `sdm_event_behavior` + `raw_log`。
  - 对于同时具有运维与安全价值的日志（如数据库鉴权失败、高危 DDL），允许在 `wp-rules-center` 一源双出，并以相同 `raw_id` 建立关联。

> 若后续某生产环境全量 HTTP Access Log 达到日均数千万~亿级，可按独立吞吐门槛将 `log_kind = 'access'` 拆出独立 `access_log` 表，字段口径保持一致。

---

## 二、列清单（28 标量 + 1 `extra` VARIANT）

主键：`DUPLICATE KEY(tenant_id, occur_time, raw_id)`；按 `occur_time`（UTC）日分区；`HASH(tenant_id, raw_id)` 16 桶（参数化）；口袋列与 `app_log` 统一命名为 **`extra`**。

| 列 | 类型 | 必填 | 索引 | 说明 |
|---|---|---|---|---|
| `tenant_id` | `VARCHAR(128)` | 是 | Key | 租户 ID；平台自身固定 `dayu-sec` |
| `occur_time` | `DATETIME(3)` | 是 | Key + 日分区 | 发生时间 UTC；Kafka 传 unix 毫秒正整数 |
| `raw_id` | `VARCHAR(128)` | 是 | Key + Hash | 追踪 ID（非去重键） |
| `ingest_time` | `DATETIME(3)` | 否 | — | 入平台时间 UTC；缺省时 RL 以 `NOW(3)` 补齐 |
| `schema_version` | `VARCHAR(32)` | 是 | — | 固定 `'1.0'` |
| `component_category` | `VARCHAR(32)` | 是 | 倒排 | `database`/`cache`/`mq`/`gateway`/`search`/`storage`/`registry`/`other` |
| `component_type` | `VARCHAR(64)` | 是 | 倒排 | 标准小写名：`mysql`/`postgresql`/`doris`/`redis`/`kafka`/`nginx`/`apisix` 等 |
| `component_role` | `VARCHAR(32)` | 否 | 倒排 | 组件角色：`fe`/`be`/`primary`/`replica`/`master`/`data`/`broker`/`gateway`/`operator` |
| `deploy_mode` | `VARCHAR(32)` | 是 | 倒排 | `k8s`/`docker`/`host`/`cloud_managed`/`unknown` |
| `source_type` | `VARCHAR(32)` | 是 | — | `container_stdout`/`file`/`cloud_api`/`syslog`/`tcp`/`otlp` |
| `env` | `VARCHAR(32)` | 否 | 倒排 | 部署环境（`prod`/`staging`/`test`/`dev`），与 `app_log` 同口径 |
| `cluster_name` | `VARCHAR(255)` | 否 | 倒排 | 基础设施所在集群/资源池名，与 `app_log` 同口径 |
| `namespace` | `VARCHAR(255)` | 否 | 倒排 | 逻辑命名空间或 K8s namespace |
| `service_name` | `VARCHAR(255)` | 否 | Bloom | 组件对外逻辑服务/站点/集群名（如 `home-page`、`pg-ha-cluster`、`doris-prod`） |
| `instance_id` | `VARCHAR(255)` | 否 | Bloom | 组件实例标识（如 `pg-ha-cluster-0`、`192.0.2.15:3306`、RDS 实例 ID） |
| `host_name` | `VARCHAR(255)` | 否 | — | 宿主机/节点名（云托管可空） |
| `host_ip` | `VARCHAR(64)` | 否 | — | 宿主机/实例接入 IP |
| `log_kind` | `VARCHAR(32)` | 是 | 倒排 | `server_error`/`query_error`/`access`/`slow`/`runtime`/`ddl`/`audit`/`other` |
| `severity` | `VARCHAR(16)` | 否 | 倒排 | `trace`/`debug`/`info`/`warn`/`error`/`fatal` |
| `error_type` | `VARCHAR(64)` | 否 | 倒排 | 跨组件归一化异常类型（`deadlock`/`oom`/`conn_exhausted`/`timeout` 等） |
| `status_code` | `VARCHAR(64)` | 否 | 倒排 | 原始错误码 / SQLSTATE / HTTP 状态码（如 `23505`、`1062`、`200`、`502`） |
| `operation` | `VARCHAR(64)` | 否 | 倒排 | 操作/命令（`SELECT`/`CREATE TABLE`/`KEYS`/`PRODUCE`/`GET`/`POST`） |
| `target_resource` | `VARCHAR(255)` | 否 | Bloom | 目标对象（见下节各组件唯一口径） |
| `duration_ms` | `DOUBLE` | 否 | — | 操作/请求耗时（毫秒） |
| `client_ip` | `VARCHAR(64)` | 否 | Bloom | 调用方 IP（DB 客户端 IP / 网关对端 IP / Redis 客户端 IP） |
| `actor` | `VARCHAR(128)` | 否 | Bloom | 调用身份（DB 账号 / MQ Consumer Group / Redis ACL 用户） |
| `trace_id` | `VARCHAR(128)` | 否 | Bloom | 链路追踪 ID（跨表联查 `app_log`） |
| `body` | `STRING` | 否 | `NGRAM_BF` | 原始日志正文 / 慢 SQL 片段 / 报错详情（单条上限 1 MiB） |
| `extra` | `VARIANT` | 否 | — | 固定嵌套 JSON 分域槽 |

---

## 三、各组件 `target_resource` 与 `extra` 嵌套槽位约定

### `target_resource` 唯一填充口径

| `component_category` | `target_resource` 填什么 | 示例 |
|---|---|---|
| `database` | 库名（或 `库名.表名`） | `order_db`、`sdm2_log.raw_log` |
| `cache` | Key 前缀（无则 `db:<index>`） | `user:session:*`、`db:0` |
| `mq` | Topic / Queue 名 | `runtime_app_log` |
| `gateway` | 已去 query 的请求路径 `path`（后端 `upstream` 放 `extra.http.upstream`） | `/api/v1/orders` |
| `search` | Index 名 | `logs-2026.11` |
| `storage` | Bucket 名 | `dayu-backups` |

### `extra` 嵌套槽位

```text
extra.db.*       : database, table, user, application_name, backend_type, sqlstate, lock_time_ms, rows_examined, rows_sent
extra.mq.*       : topic, partition, offset, consumer_group, broker_id
extra.cache.*    : db_index, key_prefix, command
extra.http.*     : protocol, time_local, bytes, referer, user_agent, x_forwarded_for, upstream, upstream_status, upstream_latency_ms
extra.runtime.*  : k8s.*, docker.*, cloud.*, log.file.name, log.iostream
```

---

## 四、原 `log_record` Nginx `extra.http.*` 迁移对照

| 原 `log_record` 路径 | 新 `infra_log` 落点 | 说明 |
|---|---|---|
| `extra.http.client_ip` | 标量 `client_ip` | 升标量 + Bloom |
| `extra.http.method` | 标量 `operation` | 升标量 + 倒排 |
| `extra.http.path` | 标量 `target_resource` | 升标量 + Bloom（已去 query） |
| `extra.http.status` | 标量 `status_code` | 升标量 + 倒排；`log_kind='access'` 标识 access 行 |
| `extra.http.protocol` | `extra.http.protocol` | 原样保留 |
| `extra.http.time_local` | `extra.http.time_local` | 原样保留 |
| `extra.http.bytes` | `extra.http.bytes` | 原样保留（数值） |
| `extra.http.referer` | `extra.http.referer` | 原样保留 |
| `extra.http.user_agent` | `extra.http.user_agent` | 原样保留 |
| `extra.http.x_forwarded_for` | `extra.http.x_forwarded_for` | 原样保留 |

> **查询口径提醒**：`status_code` 为 `VARCHAR(64)`（以兼容 PG `40P01` 等非数字错误码）。统计 HTTP 状态段时禁止用字符串字典序比较（如 `>= '400'`），统一写 `log_kind = 'access' AND status_code LIKE '4__'` / `'5__'` 或 `CAST(status_code AS INT) BETWEEN 400 AND 499`。

---

## 五、Kafka 传输样例（均通过 `infra-log.schema.json`）

### 5.1 PostgreSQL 慢查询（文件源）

```json
{
  "tenant_id": "dayu-sec",
  "occur_time": 1762329650120,
  "raw_id": "file.postgres.pg-ha-cluster-0.1762329650120.a1b2c3",
  "ingest_time": 1762329650300,
  "schema_version": "1.0",
  "component_category": "database",
  "component_type": "postgresql",
  "component_role": "primary",
  "deploy_mode": "k8s",
  "source_type": "file",
  "env": "prod",
  "cluster_name": "prod-k8s-01",
  "namespace": "default",
  "service_name": "pg-ha-cluster",
  "instance_id": "pg-ha-cluster-0",
  "host_name": "k8s-node-01",
  "host_ip": "192.0.2.10",
  "log_kind": "slow",
  "severity": "warn",
  "error_type": null,
  "status_code": "00000",
  "operation": "SELECT",
  "target_resource": "acme_portal",
  "duration_ms": 2345.6,
  "client_ip": "198.51.100.28",
  "actor": "portal_app",
  "trace_id": null,
  "body": "duration: 2345.600 ms  statement: SELECT * FROM t_audit_log WHERE tenant_id = 'dayu-sec' ORDER BY created_at DESC LIMIT 500",
  "extra": {
    "db": {
      "database": "acme_portal",
      "application_name": "acme-portal",
      "backend_type": "client backend",
      "sqlstate": "00000"
    },
    "runtime": {
      "log": {
        "file": {
          "name": "/var/log/postgresql/postgresql-2026-11-05.csv"
        }
      }
    }
  }
}
```

### 5.2 官网 Nginx 全量访问（容器源）

```json
{
  "tenant_id": "dayu-sec",
  "occur_time": 1762329700500,
  "raw_id": "k8s.default.web-home-page-6797744d88-v4gwq.1762329700500",
  "ingest_time": 1762329700650,
  "schema_version": "1.0",
  "component_category": "gateway",
  "component_type": "nginx",
  "component_role": "gateway",
  "deploy_mode": "k8s",
  "source_type": "container_stdout",
  "env": "prod",
  "cluster_name": "prod-k8s-01",
  "namespace": "default",
  "service_name": "home-page",
  "instance_id": "web-home-page-6797744d88-v4gwq/home-page",
  "host_name": "k8s-node-01",
  "host_ip": "192.0.2.10",
  "log_kind": "access",
  "severity": "info",
  "error_type": null,
  "status_code": "200",
  "operation": "GET",
  "target_resource": "/",
  "duration_ms": null,
  "client_ip": "192.0.2.11",
  "actor": null,
  "trace_id": null,
  "body": "192.0.2.11 - - [05/Nov/2026:16:01:40 +0800] \"GET / HTTP/1.1\" 200 15633 \"-\" \"Mozilla/5.0\" \"203.0.113.42\"",
  "extra": {
    "http": {
      "protocol": "HTTP/1.1",
      "time_local": "[05/Nov/2026:16:01:40 +0800]",
      "bytes": 15633,
      "referer": "-",
      "user_agent": "Mozilla/5.0",
      "x_forwarded_for": "203.0.113.42"
    },
    "runtime": {
      "k8s": {
        "pod_name": "web-home-page-6797744d88-v4gwq",
        "container_name": "home-page"
      },
      "log": {
        "iostream": "stdout"
      }
    }
  }
}
```
