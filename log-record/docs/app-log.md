# `app_log` 物理设计（v2.0）

目标库表：`__RUNTIME_LOG_DB__.app_log`（正式库 `runtime_log.app_log`），Topic：`runtime_app_log`。

`app_log` 是旧版 `log_record`（v1.0）的升级迭代版，核心变化：

1. **去 K8s 中心化**：去掉 K8s 专属 `pod_name`，统一使用 `deploy_mode` + `service_name` + `instance_id` 兼容容器（K8s/Docker）与非容器（物理机/VM 文件、systemd 托管服务）；
2. **三维度正交**：用 `log_domain` × `deploy_mode` × `source_type` 替代旧版重叠的 `scope_type` / `source_type` / `log_category`；
3. **补齐排障刚需列**：新增 `seq`（同毫秒保序）、`log_source`（非容器文件与统一收集来源标识）、`env`、`cluster_name`、`service_version`、`trace_id`；
4. **聚焦应用与统一收集**：数据库与中间件拆至 [infra_log](infra-log.md)，宿主机常规 OS 噪音默认不采集（有价值主机安全/系统事件走 `sdm_event_behavior`）。

---

## 一、列清单（21 标量 + 1 `extra` VARIANT）

主键：`DUPLICATE KEY(tenant_id, occur_time, raw_id)`；按 `occur_time`（UTC）日分区；`HASH(tenant_id, raw_id)` 16 桶（参数化）。

| 列 | 类型 | 必填 | 索引 | 说明 |
|---|---|---|---|---|
| `tenant_id` | `VARCHAR(128)` | 是 | Key | 租户 ID；平台自身固定 `dayu-sec`，禁止空白 |
| `occur_time` | `DATETIME(3)` | 是 | Key + 日分区 | 发生时间 UTC；Kafka 传 unix 毫秒正整数 |
| `raw_id` | `VARCHAR(128)` | 是 | Key + Hash | 追踪 ID，非去重键 |
| `seq` | `BIGINT` | 否 | — | 同毫秒保序键（Wist Agent `seq` 或文件 offset） |
| `ingest_time` | `DATETIME(3)` | 否 | — | 入平台时间 UTC；Kafka 缺省时 RL 以 `NOW(3)` 补齐 |
| `schema_version` | `VARCHAR(32)` | 是 | — | 固定 `'2.0'` |
| `log_domain` | `VARCHAR(32)` | 是 | 倒排 | `business` / `platform` / `generic` |
| `deploy_mode` | `VARCHAR(32)` | 是 | 倒排 | `k8s` / `docker` / `host` / `serverless` / `unknown` |
| `source_type` | `VARCHAR(32)` | 是 | — | `container_stdout` / `file` / `systemd` / `syslog` / `tcp` / `http` / `otlp` |
| `log_source` | `VARCHAR(255)` | 否 | Bloom | 采集源标识（日志文件路径 / systemd unit / 统一收集 tag） |
| `env` | `VARCHAR(32)` | 否 | 倒排 | 部署环境（`prod`/`staging`/`test`/`dev`；可由中心 `knowdb` 富化） |
| `cluster_name` | `VARCHAR(255)` | 否 | 倒排 | 基础设施所在集群/资源池名（与 `infra_log` 同口径） |
| `namespace` | `VARCHAR(255)` | 否 | 倒排 | 逻辑分组或 K8s namespace |
| `service_name` | `VARCHAR(255)` | 否 | Bloom | 逻辑服务/应用名；禁止填 `unknown` |
| `service_version` | `VARCHAR(64)` | 否 | 倒排 | 应用版本或容器镜像 tag |
| `instance_id` | `VARCHAR(255)` | 否 | Bloom | 部署无关实例唯一标识（前后文追溯锚点） |
| `host_name` | `VARCHAR(255)` | 否 | — | 宿主机 / Node 名称 |
| `host_ip` | `VARCHAR(64)` | 否 | — | 宿主机 / Node IP |
| `severity` | `VARCHAR(16)` | 否 | 倒排 | `trace`/`debug`/`info`/`warn`/`error`/`fatal`（规则层提取） |
| `trace_id` | `VARCHAR(128)` | 否 | Bloom | W3C `trace_id`，缺失时回落 `request_id` / `correlation_id` |
| `body` | `STRING` | 否 | `NGRAM_BF` | 唯一正文（多行堆栈已拼接，单条上限 1 MiB） |
| `extra` | `VARIANT` | 否 | — | 固定嵌套 JSON 口袋 |

---

## 二、`instance_id` 跨部署形态唯一构成规范

前后文追溯查询固定为：

```sql
WHERE tenant_id = ? AND instance_id = ?
ORDER BY occur_time, seq, raw_id
```

为避免同 Pod 多容器、同机多进程互相串行，写入侧必须遵守以下构成规则：

| `deploy_mode` | `source_type` | `instance_id` 规范 | 示例 |
|---|---|---|---|
| `k8s` | `container_stdout` / `file` | `<pod_name>/<container_name>`（单容器 Pod 可简写 `<pod_name>`） | `order-api-7bbfd9f988-7fvtv/order-api` |
| `docker` | `container_stdout` | `<host_name>/<container_name>` | `ent-gw-01/wist-center-stack-web` |
| `host` | `file` | `<host_name>:<service_name>[:<instance_or_file>]` | `prod-app-07:order-service:8082` |
| `host` | `systemd` | `<host_name>:<systemd_unit>` | `prod-app-07:billing-worker.service` |
| `unknown` | `tcp` / `syslog` / `http` | `<host_name_or_ip>:<log_source>` | `192.0.2.29:legacy-erp` |

---

## 三、`extra` 嵌套槽位约定

强制嵌套 JSON 对象，**禁止**点号字面量键、**禁止**重复已有标量、**禁止**再存一份 `body`。

```text
extra.k8s.*       : pod_name, pod_uid, container_name, container_id, container_image, pod_ip
extra.docker.*    : container_name, container_id, container_image
extra.log.*       : iostream (stdout/stderr), logger, thread, truncated, original_length
extra.process.*   : pid, executable, systemd_unit
extra.trace.*     : span_id, request_id
extra.business.*  : entity_id, entity_type, stage, status, error_code
```

---

## 四、Kafka 传输样例（均通过 `app-log.schema.json`）

### 4.1 K8s 容器化应用

```json
{
  "tenant_id": "dayu-sec",
  "occur_time": 1762329606954,
  "raw_id": "k8s.default.wp-monitor-7bbfd9f988-7fvtv.1762329606954.48000001",
  "seq": 48000001,
  "ingest_time": 1762329607120,
  "schema_version": "2.0",
  "log_domain": "platform",
  "deploy_mode": "k8s",
  "source_type": "container_stdout",
  "log_source": "/var/log/pods/default_wp-monitor-7bbfd9f988-7fvtv/wp-monitor/0.log",
  "env": "prod",
  "cluster_name": "prod-k8s-01",
  "namespace": "default",
  "service_name": "wp-monitor",
  "service_version": "v1.0.14-alpha",
  "instance_id": "wp-monitor-7bbfd9f988-7fvtv/wp-monitor",
  "host_name": "k8s-node-01",
  "host_ip": "192.0.2.10",
  "severity": "error",
  "trace_id": null,
  "body": "2026-11-05T08:00:06.954745Z ERROR wp_monitor::infrastructure::wf_repository: wf sub-query failed, error=vm request failed",
  "extra": {
    "k8s": {
      "pod_name": "wp-monitor-7bbfd9f988-7fvtv",
      "container_name": "wp-monitor",
      "container_image": "wp-labs/wp-monitor:v1.0.14-alpha"
    },
    "log": {
      "iostream": "stdout"
    }
  }
}
```

### 4.2 非容器物理机/VM 文件日志

```json
{
  "tenant_id": "tenant-acme",
  "occur_time": 1762329610200,
  "raw_id": "host.prod-app-07.order-service.1762329610200.918273",
  "seq": 918273,
  "ingest_time": 1762329610450,
  "schema_version": "2.0",
  "log_domain": "business",
  "deploy_mode": "host",
  "source_type": "file",
  "log_source": "/var/log/order-service/8082.log",
  "env": "prod",
  "cluster_name": "idc-sh-01",
  "namespace": "trade",
  "service_name": "order-service",
  "service_version": "2.14.3",
  "instance_id": "prod-app-07:order-service:8082",
  "host_name": "prod-app-07",
  "host_ip": "192.0.2.21",
  "severity": "error",
  "trace_id": "b95fa65daa2b484ca819e39f6739e9ab",
  "body": "2026-11-05 16:00:10.200 [b95fa65daa2b484ca819e39f6739e9ab] ERROR OrderPayService - Lock wait timeout exceeded for order ORD-20261105-8891",
  "extra": {
    "process": {
      "pid": 18422
    },
    "business": {
      "entity_id": "ORD-20261105-8891",
      "entity_type": "order",
      "stage": "pay",
      "status": "FAILED",
      "error_code": "LOCK_TIMEOUT"
    }
  }
}
```
