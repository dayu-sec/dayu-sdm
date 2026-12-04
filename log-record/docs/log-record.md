# `runtime_log.log_record`（v2.0）统一运行日志规范

> 契约真源：[log-record.schema.json](../contracts/log-record.schema.json) ｜ DDL：[010_log_record.sql](../schema/010_log_record.sql) ｜ Routine Load：[011_routine_load_log_record.sql](../schema/011_routine_load_log_record.sql)

## 1. 定位与边界

`runtime_log.log_record`（v2.0）是平台运行日志域的**统一单表**（共 **24 列**），用于承接：

- **业务应用日志**（`log_domain = business`）：容器化（K8s/Docker）或非容器化（物理机文件/systemd）的业务微服务与作业日志；
- **平台自身应用日志**（`log_domain = platform`）：采集解析引擎、监控、管控与门户等平台自身服务日志；
- **基础软件组件日志**（`log_domain = infra`）：数据库、缓存、消息队列、网关代理（含 Nginx/APISIX 全量访问与错误日志）、搜索引擎、存储、注册中心等中间件运行日志，通过 `component_category` + `component_type` 两个标量列分类，其余协议细节沉淀在 `extra`（`VARIANT`）；
- **统一收集通用日志**（`log_domain = generic`）：暂未细分归属域的遗留脚本、三方文件、通用 Syslog/TCP 日志。

> 安全行为检测与审计事实仍归属 `sdm2_log.sdm_event_behavior`（与 `raw_log`），不混入 `runtime_log.log_record`。

---

## 2. 24 列结构概览

| 分组 | 列 |
|---|---|
| 主键与时间（5 列） | `tenant_id`、`occur_time`、`raw_id`、`seq`、`ingest_time` |
| 分类与归属（4 列） | `schema_version`（`2.0`）、`log_domain`、`component_category`、`component_type` |
| 采集与拓扑（9 列） | `deploy_mode`、`source_type`、`log_source`、`env`、`cluster_name`、`namespace`、`service_name`、`service_version`、`instance_id` |
| 主机与语义（4 列） | `host_name`、`host_ip`、`severity`、`trace_id` |
| 正文与扩展（2 列） | `body`、`extra`（`VARIANT`） |

### 关键约束
- `tenant_id`、`raw_id` 禁止空串或纯空白；平台自身日志 `tenant_id` 固定 `dayu-sec`。
- `occur_time` / `ingest_time` 在 Kafka JSON 中为 13 位 Unix 毫秒正整数；`ingest_time` 缺失时由 Routine Load 以 `NOW(3)` 补齐。
- `service_name` 禁止写入 `unknown` / 空白，无法确认时置 `null`。
- `log_domain = infra` 时，`component_category` 与 `component_type` 必填；非 `infra` 时置 `null`。
- `extra` 遵循固定顶层嵌套槽位（`k8s` / `docker` / `log` / `process` / `trace` / `business` / `http` / `db` / `mq` / `cache`），禁止点号字面量键、禁止重复标量列与正文、禁止空串与空对象 `{}`。

---

## 3. 脱敏标准样例

### 3.1 K8s 容器业务应用日志（`log_domain = business`）

```json
{
  "tenant_id": "tenant-acme",
  "occur_time": 1762329600123,
  "raw_id": "k8s.prod-k8s-01.order-api-7f9c8b-x9k2p.1762329600123",
  "seq": 1048576,
  "ingest_time": 1762329600456,
  "schema_version": "2.0",
  "log_domain": "business",
  "component_category": null,
  "component_type": null,
  "deploy_mode": "k8s",
  "source_type": "container_stdout",
  "log_source": "/var/log/pods/biz-order_order-api-7f9c8b-x9k2p_11111111/order-api/0.log",
  "env": "prod",
  "cluster_name": "prod-k8s-01",
  "namespace": "biz-order",
  "service_name": "order-api",
  "service_version": "v2.4.1",
  "instance_id": "order-api-7f9c8b-x9k2p",
  "host_name": "k8s-node-01",
  "host_ip": "192.0.2.10",
  "severity": "error",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "body": "2026-11-05 16:00:00.123 ERROR OrderPayService - upstream timeout calling payment-svc after 3000ms",
  "extra": {
    "k8s": {
      "pod_name": "order-api-7f9c8b-x9k2p",
      "pod_uid": "11111111-2222-3333-4444-555555555555",
      "container_name": "order-api",
      "container_image": "registry.example.invalid/biz/order-api:v2.4.1"
    },
    "log": {
      "iostream": "stderr"
    },
    "business": {
      "entity_id": "ORD-20261105-8891",
      "entity_type": "order",
      "stage": "pay",
      "status": "FAILED",
      "error_code": "UPSTREAM_TIMEOUT"
    }
  }
}
```

### 3.2 非容器物理机/VM 应用文件日志（`deploy_mode = host`）

```json
{
  "tenant_id": "tenant-acme",
  "occur_time": 1762329610200,
  "raw_id": "host.prod-app-07.order-worker.1762329610200.918273",
  "seq": 918273,
  "ingest_time": 1762329610450,
  "schema_version": "2.0",
  "log_domain": "business",
  "component_category": null,
  "component_type": null,
  "deploy_mode": "host",
  "source_type": "file",
  "log_source": "/var/log/order-worker/app.log",
  "env": "prod",
  "cluster_name": "idc-sh-01",
  "namespace": "trade",
  "service_name": "order-worker",
  "service_version": "2.14.3",
  "instance_id": "prod-app-07:order-worker:8082",
  "host_name": "prod-app-07",
  "host_ip": "192.0.2.21",
  "severity": "warn",
  "trace_id": "b95fa65daa2b484ca819e39f6739e9ab",
  "body": "2026-11-05 16:00:10.200 WARN RetryHandler - lock wait retry attempt=2 order=ORD-20261105-8891",
  "extra": {
    "process": {
      "pid": 18422,
      "systemd_unit": "order-worker.service"
    }
  }
}
```

### 3.3 网关 Nginx/APISIX 访问日志（`log_domain = infra`, `component_category = gateway`）

```json
{
  "tenant_id": "dayu-sec",
  "occur_time": 1762329700500,
  "raw_id": "k8s.default.apisix-5f9b67f95f-jc5qr.1762329700500",
  "seq": 2193640065,
  "ingest_time": 1762329700650,
  "schema_version": "2.0",
  "log_domain": "infra",
  "component_category": "gateway",
  "component_type": "apisix",
  "deploy_mode": "k8s",
  "source_type": "container_stdout",
  "log_source": "/var/log/pods/default_apisix-5f9b67f95f-jc5qr_6fa954c4/apisix/0.log",
  "env": "prod",
  "cluster_name": "prod-k8s-01",
  "namespace": "default",
  "service_name": "apisix",
  "service_version": null,
  "instance_id": "apisix-5f9b67f95f-jc5qr",
  "host_name": "k8s-node-01",
  "host_ip": "192.0.2.10",
  "severity": "info",
  "trace_id": null,
  "body": "198.51.100.28 - - [05/Nov/2026:16:01:40 +0800] api.example.invalid \"GET /api/v1/orders HTTP/1.1\" 200 7522 0.069 \"-\" \"Mozilla/5.0\" 192.0.2.50:8080 200 0.043 \"-\"",
  "extra": {
    "k8s": {
      "pod_name": "apisix-5f9b67f95f-jc5qr",
      "container_name": "apisix"
    },
    "log": {
      "iostream": "stdout"
    },
    "http": {
      "method": "GET",
      "path": "/api/v1/orders",
      "status": 200,
      "bytes": 7522,
      "protocol": "HTTP/1.1",
      "client_ip": "198.51.100.28",
      "host": "api.example.invalid",
      "request_time": "0.069",
      "upstream": "192.0.2.50:8080",
      "upstream_status": "200",
      "upstream_response_time": "0.043",
      "user_agent": "Mozilla/5.0"
    }
  }
}
```

### 3.4 数据库 PostgreSQL 慢查询日志（`log_domain = infra`, `component_category = database`）

```json
{
  "tenant_id": "dayu-sec",
  "occur_time": 1762329712300,
  "raw_id": "k8s.default.pg-ha-cluster-0.1762329712300",
  "seq": null,
  "ingest_time": 1762329712510,
  "schema_version": "2.0",
  "log_domain": "infra",
  "component_category": "database",
  "component_type": "postgresql",
  "deploy_mode": "k8s",
  "source_type": "container_stdout",
  "log_source": "/var/log/pods/default_pg-ha-cluster-0_8c6a05de/postgres/0.log",
  "env": "prod",
  "cluster_name": "prod-k8s-01",
  "namespace": "default",
  "service_name": "pg-ha-cluster",
  "service_version": "16.4",
  "instance_id": "pg-ha-cluster-0",
  "host_name": "k8s-node-02",
  "host_ip": "192.0.2.12",
  "severity": "warn",
  "trace_id": null,
  "body": "duration: 2345.600 ms  statement: SELECT * FROM t_audit_log WHERE tenant_id = 'dayu-sec' ORDER BY created_at DESC LIMIT 500",
  "extra": {
    "k8s": {
      "pod_name": "pg-ha-cluster-0",
      "container_name": "postgres"
    },
    "log": {
      "iostream": "stdout"
    },
    "db": {
      "log_kind": "slow",
      "database": "acme_portal",
      "user": "portal_app",
      "sqlstate": "00000",
      "duration_ms": 2345.6,
      "client_ip": "198.51.100.28"
    }
  }
}
```
