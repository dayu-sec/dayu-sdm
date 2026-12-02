-- Kafka __KAFKA_INFRA_LOG_TOPIC__ (默认 runtime_infra_log) -> __RUNTIME_LOG_DB__.infra_log (v1.0)。
-- Placeholders: __RUNTIME_LOG_DB__ __KAFKA_BROKERS__ __KAFKA_INFRA_LOG_TOPIC__ __KAFKA_OFFSETS__
-- occur_time / ingest_time：Kafka 传 13 位 unix 毫秒正整数（与 032 同口径）；ingest_time 缺失时以 NOW(3) 补齐。
-- schema_version 只接受 1.0；tenant_id/raw_id 纯空白及非法必填枚举转 NULL 触发严格拦截。
-- 失败策略严格：max_filter_ratio=0、max_error_number=0（坏行使作业 PAUSED，不静默丢弃）。
-- 首次接入用 OFFSET_END；回放历史用 OFFSET_BEGINNING。

USE __RUNTIME_LOG_DB__;

CREATE ROUTINE LOAD runtime_infra_log_load_v1
ON infra_log
COLUMNS(
    tenant_id_raw,
    occur_time_ms,
    raw_id_raw,
    ingest_time_ms,
    schema_version_raw,
    component_category_raw,
    component_type,
    component_role,
    deploy_mode_raw,
    source_type_raw,
    env,
    cluster_name,
    namespace,
    service_name,
    instance_id,
    host_name,
    host_ip,
    log_kind_raw,
    severity,
    error_type,
    status_code,
    operation,
    target_resource,
    duration_ms,
    client_ip,
    actor,
    trace_id,
    body,
    extra,
    tenant_id = NULLIF(TRIM(tenant_id_raw), ''),
    raw_id = NULLIF(TRIM(raw_id_raw), ''),
    schema_version = IF(schema_version_raw = '1.0', schema_version_raw, NULL),
    component_category = IF(component_category_raw IN ('database', 'cache', 'mq', 'gateway', 'search', 'storage', 'registry', 'other'), component_category_raw, NULL),
    deploy_mode = IF(deploy_mode_raw IN ('k8s', 'docker', 'host', 'cloud_managed', 'unknown'), deploy_mode_raw, NULL),
    source_type = IF(source_type_raw IN ('container_stdout', 'file', 'cloud_api', 'syslog', 'tcp', 'otlp'), source_type_raw, NULL),
    log_kind = IF(log_kind_raw IN ('server_error', 'query_error', 'access', 'slow', 'runtime', 'ddl', 'audit', 'other'), log_kind_raw, NULL),
    occur_time = IF(CAST(occur_time_ms AS DOUBLE) <= 0, NULL, FROM_UNIXTIME(IF(CAST(occur_time_ms AS DOUBLE) >= 100000000000, CAST(occur_time_ms AS DOUBLE) / 1000, CAST(occur_time_ms AS DOUBLE)))),
    ingest_time = IF(ingest_time_ms IS NULL OR CAST(ingest_time_ms AS DOUBLE) <= 0, NOW(3), FROM_UNIXTIME(IF(CAST(ingest_time_ms AS DOUBLE) >= 100000000000, CAST(ingest_time_ms AS DOUBLE) / 1000, CAST(ingest_time_ms AS DOUBLE))))
)
PROPERTIES (
    "format" = "json",
    "jsonpaths" = "[\"$.tenant_id\",\"$.occur_time\",\"$.raw_id\",\"$.ingest_time\",\"$.schema_version\",\"$.component_category\",\"$.component_type\",\"$.component_role\",\"$.deploy_mode\",\"$.source_type\",\"$.env\",\"$.cluster_name\",\"$.namespace\",\"$.service_name\",\"$.instance_id\",\"$.host_name\",\"$.host_ip\",\"$.log_kind\",\"$.severity\",\"$.error_type\",\"$.status_code\",\"$.operation\",\"$.target_resource\",\"$.duration_ms\",\"$.client_ip\",\"$.actor\",\"$.trace_id\",\"$.body\",\"$.extra\"]",
    "strip_outer_array" = "false",
    "max_filter_ratio" = "0",
    "max_error_number" = "0",
    "timezone" = "Etc/UTC"
)
FROM KAFKA (
    "kafka_broker_list" = "__KAFKA_BROKERS__",
    "kafka_topic" = "__KAFKA_INFRA_LOG_TOPIC__",
    "property.kafka_default_offsets" = "__KAFKA_OFFSETS__"
)
;
