-- Kafka __KAFKA_TOPIC__ (默认 runtime_log_v2) -> __RUNTIME_LOG_DB__.log_record (v2.0)。
-- Placeholders: __RUNTIME_LOG_DB__ __KAFKA_BROKERS__ __KAFKA_TOPIC__ __KAFKA_OFFSETS__
-- occur_time / ingest_time：Kafka 传 13 位 unix 毫秒正整数（与 032 同口径）；ingest_time 缺失时以 NOW(3) 补齐。
-- schema_version 只接受 2.0；tenant_id/raw_id 纯空白及非法必填枚举转 NULL 触发严格拦截。
-- 失败策略严格：max_filter_ratio=0、max_error_number=0（坏行使作业 PAUSED，不静默丢弃）。
-- 首次接入用 OFFSET_END；新 topic 可用 OFFSET_BEGINNING。

USE __RUNTIME_LOG_DB__;

CREATE ROUTINE LOAD runtime_log_record_load_v2
ON log_record
COLUMNS(
    tenant_id_raw,
    occur_time_ms,
    raw_id_raw,
    seq,
    ingest_time_ms,
    schema_version_raw,
    log_domain_raw,
    component_category_raw,
    component_type,
    deploy_mode_raw,
    source_type_raw,
    log_source,
    env,
    cluster_name,
    namespace,
    service_name,
    service_version,
    instance_id,
    host_name,
    host_ip,
    severity,
    trace_id,
    body,
    extra,
    tenant_id = NULLIF(TRIM(tenant_id_raw), ''),
    raw_id = NULLIF(TRIM(raw_id_raw), ''),
    schema_version = IF(schema_version_raw = '2.0', schema_version_raw, NULL),
    log_domain = IF(
        log_domain_raw IN ('business', 'platform', 'generic')
        OR (
            log_domain_raw = 'infra'
            AND component_category_raw IN ('database', 'cache', 'mq', 'gateway', 'search', 'storage', 'registry', 'other')
            AND NULLIF(TRIM(component_type), '') IS NOT NULL
        ),
        log_domain_raw,
        NULL
    ),
    component_category = IF(log_domain_raw = 'infra' AND component_category_raw IN ('database', 'cache', 'mq', 'gateway', 'search', 'storage', 'registry', 'other'), component_category_raw, NULL),
    deploy_mode = IF(deploy_mode_raw IN ('k8s', 'docker', 'host', 'serverless', 'cloud_managed', 'unknown'), deploy_mode_raw, NULL),
    source_type = IF(source_type_raw IN ('container_stdout', 'file', 'systemd', 'cloud_api', 'syslog', 'tcp', 'http', 'otlp'), source_type_raw, NULL),
    occur_time = IF(CAST(occur_time_ms AS DOUBLE) <= 0, NULL, FROM_UNIXTIME(IF(CAST(occur_time_ms AS DOUBLE) >= 100000000000, CAST(occur_time_ms AS DOUBLE) / 1000, CAST(occur_time_ms AS DOUBLE)))),
    ingest_time = IF(ingest_time_ms IS NULL OR CAST(ingest_time_ms AS DOUBLE) <= 0, NOW(3), FROM_UNIXTIME(IF(CAST(ingest_time_ms AS DOUBLE) >= 100000000000, CAST(ingest_time_ms AS DOUBLE) / 1000, CAST(ingest_time_ms AS DOUBLE))))
)
PROPERTIES (
    "format" = "json",
    "jsonpaths" = "[\"$.tenant_id\",\"$.occur_time\",\"$.raw_id\",\"$.seq\",\"$.ingest_time\",\"$.schema_version\",\"$.log_domain\",\"$.component_category\",\"$.component_type\",\"$.deploy_mode\",\"$.source_type\",\"$.log_source\",\"$.env\",\"$.cluster_name\",\"$.namespace\",\"$.service_name\",\"$.service_version\",\"$.instance_id\",\"$.host_name\",\"$.host_ip\",\"$.severity\",\"$.trace_id\",\"$.body\",\"$.extra\"]",
    "strip_outer_array" = "false",
    "max_filter_ratio" = "0",
    "max_error_number" = "0",
    "timezone" = "Etc/UTC"
)
FROM KAFKA (
    "kafka_broker_list" = "__KAFKA_BROKERS__",
    "kafka_topic" = "__KAFKA_TOPIC__",
    "property.kafka_default_offsets" = "__KAFKA_OFFSETS__"
)
;
