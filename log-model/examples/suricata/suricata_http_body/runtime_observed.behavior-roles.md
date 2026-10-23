# suricata_http_body / runtime_observed 行为信封角色判定

句式：`203.0.113.154:58616` 向靶机 `198.51.100.130:8869` 发起一次 HTTP 请求，探针记录其**请求体**；探针无检测断言。

| 角色 | 判定 | 证据 |
|---|---|---|
| subject | `endpoint` `203.0.113.154:58616` | `src_ip`/`src_port` |
| object | `endpoint` `198.51.100.130:8869` | `dest_ip`/`dest_port`（靶机 pikachu） |
| carriers[] | `endpoint` `203.0.113.154`（`source_endpoint`） | 与 `subject` 同一实体，只作来源承载标记 |
| observer | `device` oisf / `198.51.100.130` | 靶机本地 Suricata 探针 |
| observation | `action=record`，无 assertion | 探针只记录流量事实，不是检测结论 |

## 迁移裁决

- **对标 `suricata_http`**：两者是同一次请求的两半 —— `suricata_http` 给 URL / method / 请求头，
  本类型给**请求体**。join 键 `(src_ip, src_port, dest_ip, dest_port, tx_id)`；
  `tx_id` 因此必须留在 `source_private`（来源流内自增、五元组复用时归零，join 需加时间窗）。
- **`behavior` = `network` / `flow` / `http_request` / `observed`**：与 `suricata_http` 同一动作语义
  （一次 HTTP 请求）；本类型只是多带「请求体」这一事实，不制造检测断言。
- **请求体不进 facet**：`extensions.source_private.http_request_body`。
  字段目录规定「完整原始报文不进 facet」，且 `facets.http.request.*` 未登记 body 叶子；
  与 `suricata_alert` 的响应体（`extensions.source_private.http_response_body`）对称、口径一致。
- **`http_request_body_encoding`**：`utf-8` | `base64`。body 非 UTF-8（上传二进制）时来源给 base64，
  消费方必须先看该标记再解码；两者都随 body 一起留在 `source_private`。
- **`proto`**：`http-body-data` 只由 libhtp 的 HTTP/1.x 解析器产生，载体必为 TCP；
  转发器直接写 `proto=TCP`（结构性事实，不是猜测），OML 归一到 `facets.network.protocol=tcp`。
- **不写 `facets.http.duration` / `response.status_code`**：body 事件只承载正文，状态码/时延仍在 `suricata_http` 上
  （v3 的 `response` 方向也只多带正文与长度/截断标记，不含状态码）。
- **上限**：受 `suricata.yaml` 的 libhtp `request-body-limit`（当前 100 KiB）截断，大上传会丢尾部。

`mapping_id=suricata.suricata_http_body.behavior.v3`。v3 起同一 log_type 承载两个方向
（`source_private.body_direction=request|response`），`behavior.operation` 分别为
`http_request` / `http_response`；本样例为 `request`。
