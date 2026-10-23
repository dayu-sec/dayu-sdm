# Suricata 行为信封 mapping 草案

状态：`m3_behavior_candidate`。未改冻结契约，未写入 `behavior-cutover-allowlist`。

样本：ENT-RDD-OPS-01 `eve.json`（2026-09-06）。采集是 fluent-bit JSON 包一层，夹具用内层 EVE。WPL 未写。

不复活二代 metadata `log_type=suricata` 整包。

| log_type | mapping_id | 对标 | observation | outcome | 夹具 |
|---|---|---|---|---|---|
| `suricata_alert` | `suricata.suricata_alert.behavior.v1` | topas_ips_attack | detect | observed | `examples/suricata/suricata_alert/` |
| `suricata_dns` | `suricata.suricata_dns.behavior.v1` | sxf_probe.flow_dns | record | observed | `examples/suricata/suricata_dns/` |
| `suricata_http` | `suricata.suricata_http.behavior.v1` | sxf_probe.flow_web | record | observed | `examples/suricata/suricata_http/` |
| `suricata_flow` | `suricata.suricata_flow.behavior.v1` | 会话汇总 | record | observed | `examples/suricata/suricata_flow/` |
| `suricata_fileinfo` | `suricata.suricata_fileinfo.behavior.v1` | 协议文件元数据 | record | observed | `examples/suricata/suricata_fileinfo/` |
| `suricata_anomaly` | `suricata.suricata_anomaly.behavior.v1` | 协议解析异常 | record | observed | `examples/suricata/suricata_anomaly/` |
| `suricata_tls` | `suricata.suricata_tls.behavior.v1` | facets.tls | record | observed | `examples/suricata/suricata_tls/` |
| `suricata_http_body` | `suricata.suricata_http_body.behavior.v3` | suricata_http（同一事务的报文体，v3 起含响应方向） | record | observed | `examples/suricata/suricata_http_body/` |

> `suricata_http_body`（2026-10-09 建，2026-10-22 升 v3）：来源**不是 EVE**，是靶机 `http-body-data`(dir)
> 的 `-ts.data` / `-tc.data` 经 `cloud-sec/collect/suricata/http_body_shipper.py` 转出的行
> （全量报文体，不受 ET 规则命中与否影响）。
> **请求体与响应体共用同一 log_type**，用 `source_private.body_direction`（`request`=`-ts` /
> `response`=`-tc`）区分，`behavior.operation` 随之为 `http_request` / `http_response`；
> 一次事务最多两条 body 事件，与 `suricata_http` 按 `(flow_id, tx_id)` **+ 方向** join。
> 正文放 `extensions.source_private.http_request_body` / `…http_response_body`（完整原始报文不进 facet），
> 响应体另带 `…_length`（原始字节数）与 `…_truncated`（采集侧 32 KiB 截断标记）；v2 历史记录无方向，按请求体处理。

不进行为信封：

| EVE | 原因 |
|---|---|
| `stats` | 引擎计数，无主体/客体；`state` 模型暂缓。夹具仅 raw+README：`examples/suricata/suricata_stats/` |
| `ssh` | 近窗 1 条，`pending_sample` |

约束：`alert.action=allowed` 不得写成 `assertion.conclusion=allow`。`anomaly.event` 不是 IDS signature，不得 `detect`。`flow_id` 不作跨事件关联键。不复活二代整包 `log_type=suricata`。
