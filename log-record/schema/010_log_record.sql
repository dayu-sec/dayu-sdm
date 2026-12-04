-- log_record (v2.0)：统一运行日志单表（24 列）。
-- 覆盖业务应用（business）、平台自身应用（platform）、基础软件组件（infra）与统一收集通用日志（generic）。
-- 归属 __RUNTIME_LOG_DB__（正式库 runtime_log）；DUPLICATE KEY 追加写入。
-- 正文检索：NGRAM_BF（per-block bloom 跳数索引）+ LIKE 子串匹配（≥3 字符）。
-- 保留期由部署层 __DYNAMIC_PARTITION_START__ / __HISTORY_PARTITION_NUM__ 替换（默认 30 天）。
-- 兼容性：部分早期 doris-4.1.0-rc 版本不支持 auto_analyze_policy，如遇 Unknown properties 可在建表时移除该属性。
CREATE TABLE IF NOT EXISTS __RUNTIME_LOG_DB__.log_record (
    `tenant_id`          VARCHAR(128) NOT NULL COMMENT '租户 ID；平台自身固定 dayu-sec，禁止空白',
    `occur_time`         DATETIME(3)  NOT NULL COMMENT '日志发生时间 UTC，分区键',
    `raw_id`             VARCHAR(128) NOT NULL COMMENT '追踪 ID，非去重键，非 SDM event_id',
    `seq`                BIGINT       NULL     COMMENT '同毫秒保序键（Agent 单调序号或文件偏移）',
    `ingest_time`        DATETIME(3)  NULL     COMMENT '进入平台时间 UTC',
    `schema_version`     VARCHAR(32)  NOT NULL DEFAULT '2.0' COMMENT '契约版本，现行 2.0',
    `log_domain`         VARCHAR(32)  NOT NULL COMMENT 'business/platform/infra/generic',
    `component_category` VARCHAR(32)  NULL     COMMENT '基础组件大类（仅 log_domain=infra 填）：database/cache/mq/gateway/search/storage/registry/other',
    `component_type`     VARCHAR(64)  NULL     COMMENT '具体组件标准小写名（仅 log_domain=infra 填）：mysql/postgresql/doris/redis/kafka/nginx/apisix 等',
    `deploy_mode`        VARCHAR(32)  NOT NULL COMMENT 'k8s/docker/host/serverless/cloud_managed/unknown',
    `source_type`        VARCHAR(32)  NOT NULL COMMENT 'container_stdout/file/systemd/cloud_api/syslog/tcp/http/otlp',
    `log_source`         VARCHAR(255) NULL     COMMENT '采集源标识（日志文件路径/systemd unit/统一收集 tag）',
    `env`                VARCHAR(32)  NULL     COMMENT '部署环境（prod/staging/test/dev）',
    `cluster_name`       VARCHAR(255) NULL     COMMENT '基础设施所在集群或资源池名',
    `namespace`          VARCHAR(255) NULL     COMMENT '逻辑分组或 K8s namespace',
    `service_name`       VARCHAR(255) NULL     COMMENT '逻辑服务/应用/组件对外名；禁止写入 unknown',
    `service_version`    VARCHAR(64)  NULL     COMMENT '应用版本号或容器镜像 tag',
    `instance_id`        VARCHAR(255) NULL     COMMENT '部署无关实例唯一标识（前后文追溯锚点）',
    `host_name`          VARCHAR(255) NULL     COMMENT '宿主机/节点名',
    `host_ip`            VARCHAR(64)  NULL     COMMENT '宿主机/节点 IP',
    `severity`           VARCHAR(16)  NULL     COMMENT '归一化日志级别：trace/debug/info/warn/error/fatal',
    `trace_id`           VARCHAR(128) NULL     COMMENT 'W3C trace_id，缺失时回落 request_id/correlation_id',
    `body`               STRING       NULL     COMMENT '唯一正文（多行堆栈已拼接，单条上限 1 MiB）',
    `extra`              VARIANT      NULL     COMMENT '固定嵌套 JSON 口袋：k8s/docker/log/process/trace/business/http/db/mq/cache',
    INDEX `idx_log_domain`         (`log_domain`)         USING INVERTED COMMENT '归属域过滤',
    INDEX `idx_component_category` (`component_category`) USING INVERTED COMMENT '基础组件大类过滤',
    INDEX `idx_component_type`     (`component_type`)     USING INVERTED COMMENT '基础组件名过滤',
    INDEX `idx_deploy_mode`        (`deploy_mode`)        USING INVERTED COMMENT '部署形态过滤',
    INDEX `idx_env`                (`env`)                USING INVERTED COMMENT '环境过滤',
    INDEX `idx_cluster_name`       (`cluster_name`)       USING INVERTED COMMENT '集群过滤',
    INDEX `idx_namespace`          (`namespace`)          USING INVERTED COMMENT '命名空间/分组过滤',
    INDEX `idx_service_version`    (`service_version`)    USING INVERTED COMMENT '版本灰度过滤',
    INDEX `idx_severity`           (`severity`)           USING INVERTED COMMENT '日志级别过滤',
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
    "bloom_filter_columns" = "service_name,instance_id,log_source,trace_id",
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
