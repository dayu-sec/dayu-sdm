# suricata / suricata_http_body SDM2 样例

事件事实：探针记录靶机 pikachu（8869）上一次 POST 的**请求体**：
`203.0.113.154:58616 → 198.51.100.130:8869`，`tx_id=0`，正文 `username=testuser01&password=REDACTED&submit=Login`。

样本：LAB-TARGET-01（`198.51.100.130`）2026-10-09。来源**不是 EVE**，而是靶机
`http-body-data`（dir 模式）的 `-ts.data` 经 `cloud-sec/collect/suricata/http_body_shipper.py`
转出的行；外层包装与 fluent-bit 一致（`app_name=suricata`），夹具 `runtime_observed.raw-log.json`
写的是**内层**记录（对比 `suricata_dns` 等 EVE 样例的外包未写入）。

- 主体/客体：通信四元组 endpoint（`src_ip`→`dest_ip`，方向 `L2L`）
- 观察者：`device` vendor=`oisf` ip=`198.51.100.130`（靶机本地 Suricata 探针）
- 采集器：`meta.data_source.instance_id=198.51.100.130`（wparse `wp_src_ip` = TCP 对端 IP）；离线 file 源夹具无对端 IP，故样例按线上取值填写
- 状态：`m3_behavior_candidate`，**未**写入切流 allowlist
- 无 interim 物理五层 expected（直接行为信封）
- **WPL/OML 已写**（`warp-rule/models/{wpl,oml}/suricata/`），已在 145 的 0.26 引擎用本样例跑通：
  `wpadm check --only-fail` 零失败、`wparse batch` 出 3 条 `suricata_http_body` / 2 条 `suricata_alert`（无回归）、`miss=0`、`raw_log` 双路 5 条

`mapping_id=suricata.suricata_http_body.behavior.v3`。对标 `suricata_http`
—— 同一次 HTTP 事务的另一半（URL / method / 报文头），按 `(flow_id, tx_id)` 关联
（`flow_id` 由采集侧从 `eve.json` 的 `http` 事件补入；缺失时退回四元组 + `tx_id`）。

**请求/响应共用同一 log_type（v3 起）**：`suricata_http_body` 不再只承载请求体。
`body_direction` 区分方向，`behavior.operation` 随之为 `http_request` / `http_response`：

| `body_direction` | 来源 | 正文字段 |
|---|---|---|
| `request`（默认，v2 历史记录按此处理） | `-ts.data`（to-server） | `http_request_body` / `…_encoding` |
| `response` | `-tc.data`（to-client） | `http_response_body` / `…_encoding` / `…_length`（原始字节数）/ `…_truncated` |

- 一次事务最多两条 body 事件（每方向一条），join 必须带方向，否则同一 `(flow_id, tx_id)` 会命中两行；
- 响应体由采集侧按 32 KiB 截断（`--max-response-bytes`），`…_length` 与 `…_truncated` 一起看；
- 本样例集仍是**请求体**样本（`body_direction=request`），响应体样例待靶机实测后补。

> ⚠️ **请求体位置**：`extensions.source_private.http_request_body`（+ `…_encoding`），不是 facet。
> 依据：字段目录明确「完整原始报文不进 facet：用 `meta.source_record.raw_ref` 或
> `observation.evidence_refs[]`」，且 `facets.http.request.*` 没有登记 body 叶子。
> 这与 `suricata_alert` 的响应体处理（`extensions.source_private.http_response_body`）对称。
>
> 已知不一致（待评审收敛，不在本次范围）：现有 `suricata_alert`（`warp-rule` `8bb278a`，2026-09-28）
> 把请求体写进 `facets.http.request.body`，与上述口径冲突。
