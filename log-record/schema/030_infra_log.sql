-- infra_log (v1.0)：基础组件日志（数据库、缓存、消息队列、网关、搜索引擎、存储、配置/注册中心）。
-- 边界：覆盖组件运行错误、查询报错、慢操作、状态变更、高危运维审计与网关全量访问/错误日志；
--       不含宿主机常规 OS 噪音；安全检测与合规行为仍走 sdm_event_behavior + raw_log。
-- 与 app_log 同放 __RUNTIME_LOG_DB__（正式库 runtime_log）；DUPLICATE KEY 追加写入；统一使用 extra 口袋。
-- 保留期由部署层 __DYNAMIC_PARTITION_START__ / __HISTORY_PARTITION_NUM__ 替换（默认 15 天）。
-- 兼容性：部分早期 doris-4.1.0-rc 版本不支持 auto_analyze_policy，如遇 Unknown properties 可在建表时移除该属性。
-- 草案，未进入 log-model/schema/prod-apply.manifest。
CREATE TABLE IF NOT EXISTS __RUNTIME_LOG_DB__.infra_log (
    `tenant_id`          VARCHAR(128) NOT NULL COMMENT '租户 ID；平台自身固定 dayu-sec，禁止空白',
    `occur_time`         DATETIME(3)  NOT NULL COMMENT '日志发生时间 UTC，分区键',
    `raw_id`             VARCHAR(128) NOT NULL COMMENT '追踪 ID，非去重键；双出 sdm_event_behavior 时可关联',
    `ingest_time`        DATETIME(3)  NULL     COMMENT '进入平台时间 UTC',
    `schema_version`     VARCHAR(32)  NOT NULL DEFAULT '1.0' COMMENT '契约版本，现行 1.0',
    `component_category` VARCHAR(32)  NOT NULL COMMENT 'database/cache/mq/gateway/search/storage/registry/other',
    `component_type`     VARCHAR(64)  NOT NULL COMMENT '标准小写组件名：mysql/postgresql/doris/redis/kafka/nginx/apisix/elasticsearch 等',
    `component_role`     VARCHAR(32)  NULL     COMMENT '组件角色：fe/be/primary/replica/master/data/broker/controller/sentinel/gateway/operator',
    `deploy_mode`        VARCHAR(32)  NOT NULL COMMENT 'k8s/docker/host/cloud_managed/unknown',
    `source_type`        VARCHAR(32)  NOT NULL COMMENT 'container_stdout/file/cloud_api/syslog/tcp/otlp',
    `env`                VARCHAR(32)  NULL     COMMENT '部署环境（prod/staging/test/dev），与 app_log 同口径',
    `cluster_name`       VARCHAR(255) NULL     COMMENT '基础设施所在集群或资源池名，与 app_log 同口径',
    `namespace`          VARCHAR(255) NULL     COMMENT '逻辑命名空间或 K8s namespace',
    `service_name`       VARCHAR(255) NULL     COMMENT '组件对外逻辑服务/站点/集群名（如 home-page、pg-ha-cluster、doris-prod）',
    `instance_id`        VARCHAR(255) NULL     COMMENT '组件实例唯一标识（如 pg-ha-cluster-0、192.0.2.15:3306、RDS 实例 ID）',
    `host_name`          VARCHAR(255) NULL     COMMENT '宿主机/节点名（云托管可空）',
    `host_ip`            VARCHAR(64)  NULL     COMMENT '宿主机/实例接入 IP',
    `log_kind`           VARCHAR(32)  NOT NULL COMMENT 'server_error/query_error/access/slow/runtime/ddl/audit/other',
    `severity`           VARCHAR(16)  NULL     COMMENT '归一化日志级别：trace/debug/info/warn/error/fatal',
    `error_type`         VARCHAR(64)  NULL     COMMENT '跨组件归一化异常类型（deadlock/oom/conn_exhausted/timeout 等）',
    `status_code`        VARCHAR(64)  NULL     COMMENT '原始错误码/SQLSTATE/HTTP 状态码（如 23505、1062、200、404、502）',
    `operation`          VARCHAR(64)  NULL     COMMENT '操作/命令类型（SELECT/CREATE TABLE/KEYS/PRODUCE/GET/POST）',
    `target_resource`    VARCHAR(255) NULL     COMMENT '目标对象（DB=库/表、MQ=Topic、网关=已去 query 路由 Path、Cache=Key 前缀、ES=Index）',
    `duration_ms`        DOUBLE       NULL     COMMENT '操作或请求耗时（毫秒）',
    `client_ip`          VARCHAR(64)  NULL     COMMENT '调用方 IP（DB 客户端 IP/网关对端 IP/Redis 客户端 IP）',
    `actor`              VARCHAR(128) NULL     COMMENT '调用身份（DB 账号/MQ Consumer Group/Redis ACL 用户）',
    `trace_id`           VARCHAR(128) NULL     COMMENT '链路追踪 ID（跨表联查 app_log）',
    `body`               STRING       NULL     COMMENT '原始日志正文/慢 SQL 片段/报错详情（单条上限 1 MiB）',
    `extra`              VARIANT      NULL     COMMENT '固定嵌套 JSON 口袋：db/mq/cache/http/runtime',
    INDEX `idx_component_category` (`component_category`) USING INVERTED COMMENT '组件大类过滤',
    INDEX `idx_component_type`     (`component_type`)     USING INVERTED COMMENT '组件类型过滤',
    INDEX `idx_component_role`     (`component_role`)     USING INVERTED COMMENT '组件角色过滤',
    INDEX `idx_deploy_mode`        (`deploy_mode`)        USING INVERTED COMMENT '部署形态过滤',
    INDEX `idx_env`                (`env`)                USING INVERTED COMMENT '环境过滤',
    INDEX `idx_cluster_name`       (`cluster_name`)       USING INVERTED COMMENT '集群过滤',
    INDEX `idx_namespace`          (`namespace`)          USING INVERTED COMMENT '命名空间过滤',
    INDEX `idx_log_kind`           (`log_kind`)           USING INVERTED COMMENT '日志性质过滤',
    INDEX `idx_severity`           (`severity`)           USING INVERTED COMMENT '日志级别过滤',
    INDEX `idx_error_type`         (`error_type`)         USING INVERTED COMMENT '归一化异常类型过滤',
    INDEX `idx_status_code`        (`status_code`)        USING INVERTED COMMENT '错误码/状态码过滤',
    INDEX `idx_operation`          (`operation`)          USING INVERTED COMMENT '操作类型过滤',
    INDEX `idx_body_ngram`         (`body`)               USING NGRAM_BF PROPERTIES ("gram_size" = "3", "bf_size" = "1024") COMMENT '正文 LIKE 子串跳数索引'
)
DUPLICATE KEY(`tenant_id`, `occur_time`, `raw_id`)
PARTITION BY RANGE(`occur_time`) ()
DISTRIBUTED BY HASH(`tenant_id`, `raw_id`) BUCKETS 16
PROPERTIES (
    "replication_num" = "1",
    "compression" = "ZSTD",
    "storage_format" = "V3",
    "inverted_index_storage_format" = "V3",
    "bloom_filter_columns" = "service_name,instance_id,target_resource,client_ip,actor,trace_id",
    "dynamic_partition.enable" = "true",
    "dynamic_partition.time_unit" = "DAY",
    "dynamic_partition.time_zone" = "Etc/UTC",
    "dynamic_partition.start" = "__DYNAMIC_PARTITION_START__",
    "dynamic_partition.end" = "3",
    "dynamic_partition.prefix" = "p",
    "dynamic_partition.buckets" = "16",
    "dynamic_partition.create_history_partition" = "true",
    "dynamic_partition.history_partition_num" = "__HISTORY_PARTITION_NUM__",
    "light_schema_change" = "true",
    "auto_analyze_policy" = "disable"
);
