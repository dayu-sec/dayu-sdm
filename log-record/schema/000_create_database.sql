-- 运行日志域目标库由部署层替换 __RUNTIME_LOG_DB__。
-- 试点：__RUNTIME_LOG_DB__ = sdm2_log；正式拆库后改为 runtime_log。
CREATE DATABASE IF NOT EXISTS __RUNTIME_LOG_DB__;
