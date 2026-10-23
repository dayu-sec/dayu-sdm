# suricata_http_body 行为信封映射

样例：`runtime_observed.expected-sdm-event.behavior.json`
`mapping_id=suricata.suricata_http_body.behavior.v1`
对标：`suricata_http.behavior.v2`（同一次请求的另一半，按 `(五元组, tx_id)` join）

来源不是 EVE：靶机 `http-body-data`(dir) 的 `-ts.data` → `cloud-sec/collect/suricata/http_body_shipper.py`
转出的行（外包层同 fluent-bit，内层 `event_type=http_body`）。下表 `来源` 为内层键。

| 来源 | 值 | SDM 路径 | 状态 |
|---|---|---|---|
| `src_ip` / `src_port` | `203.0.113.154 / 58616` | `subject.endpoint.{ip,port}` | mapped |
| `dest_ip` / `dest_port` | `198.51.100.130 / 8869` | `object.endpoint.{ip,port}` | mapped |
| `date`（外包） | `2026-10-09 03:11:03` | `extensions.source_private.wrapper_date` | source_private |
| `timestamp` | `2026-10-09T03:10:48.368227+0000` | `meta.occur_time`（→ `…368Z`，毫秒） | mapped |
| `proto` | `TCP` | `facets.network.protocol` | mapped |
| `http.http_request_body_printable` | `username=testuser01&password=REDACTED&submit=Login` | `extensions.source_private.http_request_body` | source_private |
| `http.http_request_body_encoding` | `utf-8` | `extensions.source_private.http_request_body_encoding` | source_private |
| `tx_id` | `0` | `extensions.source_private.tx_id` | source_private（join 键） |
| `event_type` | `http_body` | `extensions.source_private.event_type` | source_private（选路判据） |
| `host_ip` / `host_name` / `app_name` | `198.51.100.130 / lab-target-01 / suricata` | `observation.observer.device.ip` + `source_private.{observer_host,observer_product_source}` | mapped / source_private |
| `filename`（外包） | `/opt/suricata/logs/http/…-0-ts.data` | `extensions.source_private.log_source_path` | source_private |

派生：`facets.network.direction` 由 `access_direct(sip,dip)` 得出（样例为 `L2L`）；
`observation.observer` = `device{oisf, 198.51.100.130}`；`behavior` 为常量
`network / flow / http_request / observed`（与 `suricata_http` 同动作，无检测断言）。

请求体**不进 facet**：字段目录规定「完整原始报文不进 facet」，`facets.http.request.*` 也未登记 body 叶子。

校验：`logical_schema=passed`；`semantic_review=candidate`；其余 `not_run`。
已在 145 的 0.26 引擎用本样例跑通（`wpadm check` 零失败、`wparse batch` 3 条事件、`miss=0`、`raw_log` 双路一致）。
