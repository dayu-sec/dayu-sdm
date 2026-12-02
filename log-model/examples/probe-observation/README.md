# 跨来源 probe-observation：公开安全合成样例

这里全部是**合成标准目标**，不是现场观测、抓包、第三方产品导出格式保证或 warp-rule 已实现/部署的证明。使用文档地址 `192.0.2.0/24`、`198.51.100.0/24`、保留域名 `example.com`；无真实凭证。`reference-probe` 是显式合成的第二来源，不冒充任何实际产品适配器。

每组四个同名前缀文件：

- `*.raw-log.json`：合成协议解析事实；不是完整报文。
- `*.platform-context.json`：显式提供租户、观察者身份、来源产品及接入器身份。身份来自这个合成部署上下文，而不是猜测 raw 中的端点或来源类型。
- `*.expected-sdm-event.behavior.json`：标准目标，可由主 validator 无参批量加载。
- `*.wpl-to-sdm-event.behavior.json`：逐事实来源与目标值；`wpl` 列在本目录表示合成 raw JSON path，不表示已存在 WPL 字段。

事件、日志、观察 ID 使用唯一的 `evt-example-` / `log-example-` / `obs-example-` 加场景前缀；endpoint ref 按 `endpoint::<ip>`，观察者 ref 按 context 明确给出的 `device::<ip>`。`evidence_refs` 使用同条日志的 `source_record:<log_id>`。这些 ID 是夹具构造身份，不是从生产产品名、标题或五元组推断的会话身份。

## 场景和实际可用事实

| 前缀 | 保留的来源 log_type | 公共输入 | 事务关联 |
|---|---|---|---|
| `http-suricata` | `suricata_http` | http_request、http_response、http_context | HTTP 可用 |
| `http-other-probe` | `reference_http_transaction` | http_request、http_response、http_context | HTTP 可用，但与上一条不同观察者，不得合并 |
| `dns-query` | `suricata_dns` | dns_query | DNS 可用 |
| `dns-response` | `suricata_dns` | dns_response | DNS 可用，与 query 同租户、观察者、session、transaction |
| `network-flow` | `reference_network_flow` | network_flow | 无 HTTP/DNS transaction_id，不可构造协议事务键 |
| `http-response-body` | `suricata_http_body` | http_response、http_context、http_response_body；仅响应正文 | 无 session_id，HTTP 关联不可用 |
| `http-body-metadata-only` | `reference_http_body_metadata` | http_request、http_response、http_context；仅 Content-Type 与来源确认的正文原长，无正文能力 | 无 session/transaction，不关联 |
| `authentication-http-context` | `reference_authentication_http_context` | authentication、http_context、http_request_body | 无 session/transaction，不关联 |
| `process-http-context` | `reference_process_http_context` | process_execution、http_context、http_response_body | 无 session/transaction，不关联 |
| `file-http-context` | `reference_file_http_context` | file_activity、http_context | 无 session/transaction，不关联 |
| `source-finding-http-context` | `reference_source_finding_http_context` | source_finding、http_context | 无 session/transaction，不关联 |

公共准入基于合法 `event_kind=behavior`、各输入需要的主行为语义与有效标准字段，不全局强制 network/flow。`behavior.type` 可省略；不依赖 type 的输入仍可消费，显式非法 type 不授予事实能力。原 HTTP/DNS/网络流输入保留各自 network/flow 与 operation 限制，HTTP 上下文和正文不会把主行为改写成网络流。产品名、log_type、来源标题和 source_private 不替代协议或主机事实；来源 assertion.title 自身可以支持 source_finding。

严格 `check_probe_extensions` 仍报告所有字段错误；`probe_inputs` 独立按有效事实授予资格。已有有效 method/path/headers 不因空 query 或坏 version/body 被清除；无效正文组不能授予该方向正文能力，但不抹掉另一方向的有效正文。事务键只看租户、真实观察者、network.session_id 与对应协议 transaction_id 自身有效。CLI errors 非空仍输出 inputs/关联可用布尔值、退出非零，不打印敏感值、不修改事件。

### HTTP 两来源等价

`http-suricata` 与 `http-other-probe` 的标准行为、subject/object 和全部 facets 相同。Suricata 的 `flow_id=42`、`tx_id=0` 与第二来源的 `connection_id="42"`、`transaction_sequence="0"` 规范到同样的字符串 ID；请求 verb/authority/target 与 EVE method/hostname/url 也规范为同一标准请求。`HTTP/1.1` 只作 HTTP version；响应 MIME 类型进入 `response.content_type`，不误放到请求。

两条仍保留不同来源 log_type、产品和观察者身份。相同标准事实允许同一规则消费，**不意味着事件去重或跨探针事务合并**。两者的接入器 instance_id 故意相同，证明接入器不是观察者：事务键必须使用 `(tenant_id, observation.observer.ref_id, facets.network.session_id, facets.http.transaction_id)`，所以两个键仍不同。

raw 无正文且未报告正文原长，故两组均省略正文、正文长度和截断标记；响应 200 不写 outcome=success。`outcome=observed` 只是探针记录协议事实。

### DNS 查询和响应

`dns-query` 只采集查询名及类型，不造 response；`dns-response` 只采集响应码，不由 query 补造 question 或 answers。响应 raw 的 src 是服务器，mapping 将主客体规范为查询发起方/服务器，保持角色稳定。

两条的 `dns.tx_id=0` → `facets.dns.transaction_id="0"`；`dns.id=1200` 是 wire 16 位 ID，仅保留私有，不能替代来源事务编号。相同的 DNS 四元关联键表示它们可关联，不表示缺失的字段自动回填到单条事件。NOERROR 是响应协议码，不是行为执行成功。

### 普通网络流

`network-flow` 有 transport、两个 endpoint IP 和 transfer operation，因此可提供 network_flow。没有 HTTP/DNS 解析事实；不能由端口 80、来源类型或 session_id 推导 HTTP 输入或协议事务关联能力。

### 仅响应正文

`http-response-body` 仅提供 `facets.http.response.body="ok\n"`、`body_encoding="utf-8"`、`body_length=3`、`body_truncated=false`。四个值均有 raw 对应来源：这里完整性是来源明确报告的，不是按收到正文反推。operation 为 http_response，不制造请求、状态码、Content-Type 或 version。

该 raw 有 tx_id 但没有 flow_id；即使租户与观察者完整，也不填 session_id，不使用端点、文件名、接入器、时间窗或其他场景的 session_id 补造，关联必须返回不可用。方向由 response 字段组表达，不额外增加 direction 列。

### 仅正文元信息（约束修订 2）

`http-body-metadata-only` 使用独立 `probe-observation.http-body-metadata-only.behavior.v2` 映射，采用 [http-body-metadata/2](../../contracts/http-body-metadata.v2.md)。合成来源只提供请求/响应 Content-Type 与已确认正文总字节数：请求 1048576、响应真实 0；没有留存 body，不制造编码或截断标记。原长大于 32 KiB 合法，因为上限只约束保留正文。两个方向的 HTTP 资格来自 Content-Type，不来自 body_length；两方向均无正文输入资格。无 session/transaction，不关联。

### 非网络主行为中的 HTTP 上下文

- `authentication-http-context` 是 `application/appear/login`，认证账号在 `subject.account.name`、方式在 `facets.authentication.auth_type`。HTTP method/path、请求正文与有序重复 `X-Example` 头来自明确合成 raw；它同时具备认证、HTTP 上下文和请求正文，不具备 network/flow/http_request 语义。`example` 是无凭证意义的合成正文，7 字节原长与未截断标记由 raw 明确提供。
- `process-http-context` 是 `system/appear/execute`，主体为带 name/command_line/file.path 的 process；响应首部使用原始字符串，响应正文为 base64 `b2sK`（3 字节合成内容）。执行主行为不被 HTTP 响应上下文改写；编码与原长均有 raw 来源，不把 base64 当明文或脱敏。
- `file-http-context` 是 `application/read/open`，客体 `object.file.path=/srv/example/report.txt` 是文件身份，HTTP `/reports/example` 是事务路径，二者是来源独立报告的不同事实，不从其中一项推导另一项。保留文件读取主行为。
- `source-finding-http-context` 的 `observation.action=detect`、非空 assertion.title 表达合成来源判断；主行为保留 application/inspect，刻意省略可选 type。HTTP 资格仅来自 raw 的 method/path，不来自标题、finding 类型或产品名；来源断言不是平台检测命中。

四组均沿用 raw/context/expected/mapping 四文件模式，并为各自新增映射使用独立 `probe-observation.<前缀>.behavior.v1`，未覆盖旧映射语义。不声称 reference-probe 对应真实产品；四组映射的 `validation.logical_schema` 为 `not_run`，不能当成目标验收已通过。

## 正文与来源适配边界

- 正文仅承载协议解析后的内容；完整 raw / evidence 仍是原始证据权威，JSON wrapper、完整 HTTP 报文不能塞进 body。
- body 必须与 encoding 成对；未知/未采集省略 body，不以空字符串伪装。已知空正文才可使用空 body + encoding。
- length 是来源确认的未截断原始字节总长，可在无 body 时独立保留，不是保留长度或未经确认的 Content-Length 声明；未知不补 0。无 body 不能带 encoding/truncated，未留存不等于截断。仅长度不授予 HTTP 或正文输入资格；其它有效字段仍独立授予资格。正文解码后上限 32768 字节，不静默截断。
- 正文可含敏感信息，真实适配必须遵循 ACL/遮罩；不要默认解码展示。base64 不能直接当明文搜索。规则需要正文时须额外要求对应方向有非空内容且编码受支持，HTTP 准入本身不保证正文可用。
- 外部适配器只有真实来源提供标准事实时才能写相应字段。缺租户、观察者、session 或 transaction 任一项时不关联；产品名、finding 标题、仅私有字段、加密流或类型字符串都不能替代实际标准事实。

2026-10-23 本轮已运行全量行为信封及映射一致性校验（63 个目标通过）、契约测试（67 项通过）以及 79 条既存解析归档的消费资格烟测。归档中 9 条 Suricata HTTP 记录均保留 HTTP 消费资格，其中 3 条空 query 的严格错误仍被报告；不修改归档、不抹掉错误。当时十组合成目标的公共资格已逐项检查（不含本次新增的正文元信息修订 2 样例）。新夹具 `logical_schema=passed`，人工语义评审仍为 candidate，物理注册表/投影/外仓映射未验收。标准目标与映射契约的新增，不意味着任何外仓解析、规则或生产链路已完成迁移。
