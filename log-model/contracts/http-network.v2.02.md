# HTTP 事务、正文证据与网络封装模型 2.02

## 状态与权威

- 本次选择正文对象化，不覆盖 2.0 的字符串 body：新增行为信封 `meta.schema_version="2.02"` 候选版本。版本按字符串精确匹配，不能转为数值或视为 `2.1`。
- 2.0 仍是现网/默认发布契约。2.02 已落本地标准、机器契约、校验、样例、页面与候选 metadata；不代表生产、来源适配或消费者已切换。
- 协议字段权威：`schemas/http-network.v2.02.schema.json`；完整逻辑 Schema：`../docs/main/08-sdm-event-behavior.v2.02.schema.json`；Kafka Schema：`../docs/main/08-sdm-event-behavior-kafka.v2.02.schema.json`。
- 完整 2.02 Schema 从保留的 07/2.0 与本协议契约生成；非 HTTP/新增网络部分继续服从 object-fields、行为、观察与关联键既有语义。16 个 facet 域不变，不新增物理表或 Doris 列。

## 领域边界

HTTP 事务承载一份请求及其对应响应的实际观察。请求和响应复用 HTTP 消息及正文子模型，但不混用方向。允许只有请求、只有响应、只有正文元信息；绝不因目标形状补造事实，也不要求等待请求响应合并后才入库。HTTP 上下文不改变原来的文件、认证等主行为。

事务键继续为租户、实际观察者、网络会话和事务标识四元组，并受来源生命周期约束。HTTP/1 长连接和 HTTP/2 多路复用不能只靠五元组配对；跨探针不自动合并。一次观察只有一个 response 槽位；来源记录多个 1xx/最终响应时，应保留为各自独立事件并共享可靠事务键，不用最后一个覆盖前面的响应。

网络封装属于独立网络事实。内层通信主体/客体仍在 subject/object，外层端点只进封装层，不反写主体、客体或观察者。没有 HTTP 的 GRE 等封装同样能使用网络模型。

## HTTP 消息与正文

`facets.http.request` 保留 method/host/path/query/user_agent/referer/forwarded_for；`response` 保留 status_code。两侧共享 headers、content_type、content_length、body。事务级 version/transaction_id/duration 沿用原位置，duration 单位仍须由来源契约明确。

headers 接受非空原始字符串或有序非空 name/value 数组；重复头和顺序保留，空首部值合法，不接受对象字典。Content-Type 分方向。content_length 是有效 HTTP Content-Length **声明值**；重复值冲突、非法数字等不取第一个伪装唯一事实，原样保留 headers，不写声明标量。声明值可以与实测量冲突，不强制配平或覆盖。

### 正文对象字段目录（请求、响应分别适用）

| 路径后缀 | 类型 | 含义 |
|---|---|---|
| `body.content` | string | 已采集、留存的正文片段，不是完整 HTTP 报文 |
| `body.encoding` | utf-8/base64 | content 的表示编码，不是 HTTP Content-Encoding；与 content 成对 |
| `body.representation` | content_encoded/content_decoded/parser_output | 正文所在处理阶段；内容、所有计数与完整性共用此阶段，缺失沿用 content_encoded |
| `body.original_bytes` | nonnegative integer | 来源确认的同一表示阶段完整正文总字节数 |
| `body.observed_bytes` | nonnegative integer | 来源实际观察的去重正文字节数，不一定完整 |
| `body.captured_bytes` | nonnegative integer | 来源实际采集的正文字节数；有 content 时等于解码后字节数 |
| `body.completeness` | complete/partial/unknown | 已采集正文相对于完整正文的覆盖情况，不是留存或检测结论 |
| `body.local_truncated` | boolean | 来源明确报告的本地截断；false 不证明上游完整 |
| `body.flush_reason` | nonempty string | 来源输出/刷出正文的原因，不设跨产品枚举；Suricata 本地实现包含 response_stream_close / idle_timeout / capacity_eviction / shutdown |

正文对象至少有一个有效字段，不写空对象。除 content/encoding 成对外，其余元信息均可独立存在；**仅元信息不授予正文扫描资格**。captured_bytes 可描述来源采集量，即使平台按授权策略不留存正文；不留存不能写成空串或默认 0。

### 字节与完整性约束

- 所有计数必须针对同一方向、同一事务、同一 `representation` 阶段和统计范围；不含首部和重复重传字节。不得把不同阶段的长度拼进同一个 body 对象，不能跨阶段直接相减或比较完整性。
- `content_encoded`：移除 HTTP transfer framing 后、Content-Encoding 解码前的实体正文；`content_decoded`：来源明确确认完成 Content-Encoding 解码的正文；`parser_output`：来源解析器交付的正文，可能包含解压、上游限额或异常透传，不保证完全解压。`representation` 缺失时保持此前候选口径 `content_encoded`，新适配必须显式报告。不得根据 gzip 头、计数相等或内容外观猜处理阶段。
- Suricata 8.0.6 Lua streaming 使用 `parser_output`；普通 gzip 回放得到解压后字节，但异常解压可透传，因此不笼统标为 `content_decoded`。该阶段的 original_bytes 仍须独立完整性证据，不拿声明长度或 libhtp message length 直接代填。
- utf-8 只适用于该阶段字节可无损表达为 UTF-8 的正文；二进制、压缩数据使用严格规范 base64。encoding 只控制内容表示，不改变 representation；不做字符数计数、Unicode 归一化或擅自变更来源处理阶段。
- 已知同口径值满足 original_bytes ≥ observed_bytes ≥ captured_bytes；缺任何一项都不补值。有 content 时 captured_bytes（若提供）必须等于实际解码长度，另两项也不能小于该长度。
- complete 是来源的明确完整性证据，不能由 local_truncated=false、计数相等、HTTP 200 或 flush_reason 猜得。标记 complete 时所有已知计数应相等，且 local_truncated 不能为 true。
- partial 或 local_truncated=true，且同时知道原长和采集量时，原长须严格大于采集量。partial 也可表示上游丢失、流未结束等，不能反推为本地截断。
- 未知省略，真实零保留；布尔值不是整数。unknown 可显式报告但不能制造完整性。任何采集/观察计数都不能冒充原长，Content-Length 也不能直接代入 original_bytes。
- content 解码后最多 32768 字节，超限拒绝，不静默截断。**请求与响应都是 32768**：Suricata 侧 libhtp 的 parser 上限（100 KiB）不等于本契约上限，采集端必须先把正文截到 32768 再输出，否则事件不合规。该上限不限制元信息计数。敏感正文、首部、query 按授权留存、字段级访问控制和展示遮罩；base64 不是脱敏。脱敏/重编码副本不能冒充原始正文或改变原始计数口径。

### 未知、空值与适配层责任

可选标量无值时省略，不输出空串或字符串 `"null"`。适配层须在组装对象前处理缺失值，不能为迁就实现而放宽标准。正文 content 的已确认零长度表示及首部数组成员的空 value 是明确允许的独立情况，不能与未知混同。2.0 的历史落库表现不改变 2.02 的严格结构校验。

## 网络封装与报文来源

| 标准路径 | 类型 | 含义 |
|---|---|---|
| `facets.network.encapsulation` | nonempty array | 已知封装层序列；顺序已知时由外向内；允许只报告部分层 |
| `facets.network.encapsulation[].depth` | integer ≥ 1 | 标准深度：最外层为 1，向内递增；已知深度唯一且按升序；未知不猜 |
| `facets.network.encapsulation[].type` | nonempty string | 来源确认的 vxlan/gre/geneve 等封装类型，不由端口猜测 |
| `facets.network.encapsulation[].protocol` | nonempty string | 本层外层传输协议，如 udp；与封装类型及内层协议分开 |
| `facets.network.encapsulation[].source.ip` | IPv4/IPv6 string | 本封装层外层源 IP |
| `facets.network.encapsulation[].source.port` | integer 0..65535 | 本封装层外层源端口，真实 0 保留 |
| `facets.network.encapsulation[].destination.ip` | IPv4/IPv6 string | 本封装层外层目的 IP |
| `facets.network.encapsulation[].destination.port` | integer 0..65535 | 本封装层外层目的端口 |
| `facets.network.capture.packet_source` | nonempty string | 报文采集来源，例如原样的 wire/pcap；不是隧道类型或观察者身份 |

数组成员及端点对象都不能为空。协议、深度、端点均允许局部未知，不强制一个完整五元组。多个已知层的已知 depth 必须唯一且递增，允许缺层；来源顺序未知时不从数组位置推断层级，深度保持未知。

截图来源字段按下列语义迁移，不用 HTTP body 承载封装：

- tunnel.src_ip/src_port → 本层 source.ip/port；tunnel.dest_ip/dest_port → destination.ip/port。
- tunnel.proto → 本层 protocol；若来源词表证明 UDP 为 udp 可归一，不据此补 type=vxlan。
- tunnel.depth → depth **须先核对来源深度原点、所指层和计数方向**；无法确认时保留原始数值于 raw_log 并列为适配待办，不伪装已确认的标准深度。
- tunnel.pkt_src → network.capture.packet_source；复合来源值原样保留，不拆成未经证明的接口或文件路径。
- collector 仍按身份归 meta.data_source.instance_id 或 observation.observer，不进入正文。flow_start 仍归 network.session.start_time，按已确认单位转换。外层 date 不默认代填事实时间；原始微秒时间留原文，现有事件标量仍为 DATETIME(3)。采集 filename 不冒充操作目标文件。

已确认语义且本版本已登记的事实，不再以 source_private 的第二份副本代替标准字段。原始日志继续在 raw_log.raw_msg，不能因行为事件不存 log 字符串就丢掉原始证据。未知/未核准语义不为凑模型而猜填，也不在转换中静默删除。

### 已接入的来源字段（Suricata + Lua）

| 标准路径 | 来源 |
|---|---|
| `request.method/host/path/query` | 请求行 + host + `url()` 拆分 |
| `request.user_agent/referer/content_type` | `tx:request_header()` |
| `request.content_length` / `response.content_length` | 请求/响应声明的 Content-Length（仅纯数字） |
| `response.content_type` | `tx:response_header()` |
| `response.status_code` | 响应行 |
| `http.version` | 请求/响应行的版本 |
| `request.headers` / `response.headers` | 从 *_headers_raw() 取得原始首部，base64 运输后无损解码；只映射完整且 UTF-8 可表达的首部块，保留重复与顺序 |
| `request.forwarded_for[]` | X-Forwarded-For 按原顺序拆分并校验地址；整链非法则不伪造有效子链，原始值留首部证据 |
| `network.session.start_time` | flow 首包时间；最后观察时间进入事件时间，不冒充 session.end_time |
| `network.traffic.request_bytes/request_packets/response_bytes/response_packets` | flow:stats()，截至事件观察时间的流级累计网络计数，不是单事务正文大小 |
| `body.*` | Lua streaming 聚合（content/encoding/representation/observed/captured/local_truncated/flush_reason），representation=parser_output |

本地采集首部每侧上限 64 KiB，超限明确标记并保留受控前缀，不把前缀当完整标准 headers；非 UTF-8 首部保留 base64 证据，不影响正文输出。Suricata 8.0.6 raw API 在同一缓冲追加 chunked trailers，适配器按首部终止符分离，trailers 只保留来源证据，不并入普通首部。

尚未接入不等于引擎完全没有数据：原生 EVE 已有 packet_source，隧道告警含部分外层信息；但当前 streaming 回调不提供 packet/root 上下文，完整三合一需扩展接口或可靠关联，不从端口猜封装。original_bytes / completeness=complete 需补阶段一致的长度、解析进度及丢失/截断证据；session.end_time 需会话结束证据，http.duration 需事务级起止。HTTP/2 正文不在 8.0.6 现有 HTTP streaming 支持范围内。

离线回放已覆盖 GET 空正文、HEAD、204、304、OPTIONS *、无响应与 keep-alive，不等于全部异常 HTTP/1 事务均有结束通知；原生 HTTP 兜底未获授权前不得停用。

## 从 2.0 显式迁移

| 2.0 | 2.02 | 规则 |
|---|---|---|
| request/response.body 字符串 | body.content | 内容原样迁移 |
| body_encoding | body.encoding | 原样迁移，必须有效 |
| body_length | body.original_bytes | 沿用已经确认的原长含义 |
| body_truncated=true/false | body.completeness=partial/complete | 沿用旧契约的明确完整性含义；缺失不补完整 |
| 实际 body 解码字节数 | body.captured_bytes | 可确定性派生；不派生 observed_bytes |
| 来源实际确认的旧正文阶段 | body.representation | 调用者须按方向显式指定；旧事件通过结构校验不证明其实际阶段，迁移器不根据首部或内容猜测 |

来源旧事件须通过 2.0 校验；指定全新 mapping_id 后才输出 2.02。迁移器不提升私有区 tunnel 或采集字段，因为这些仍需来源语义证据；未知 HTTP 属性若不符合新闭合结构则**拒绝输出**而不是删除。元信息零值、请求/响应方向和原文回查关系均保留。2.02 专有采集信息不能无损降级为旧字段，禁止静默反向转换。

本地工具（安装 jsonschema>=4.18，或使用 uv run --with 'jsonschema>=4.18' python）：

```bash
python3 log-model/scripts/generate_behavior_v2_02_schema.py --check
# 下例仅适用于两侧已确认都是解码前实体的来源；阶段不同须分别按实际证据选择。
python3 log-model/scripts/generate_behavior_v2_02_event.py source-v2.json --mapping-id new.immutable.v2.02 \
  --request-representation content_encoded --response-representation content_encoded > target-v2.02.json
python3 log-model/scripts/validate_behavior_event.py target-v2.02.json
python3 log-model/scripts/validate_probe_observation.py target-v2.02.json
```

2.02 校验使用 Draft 2020-12 + FormatChecker 和跨字段检查；没有 jsonschema 时明确失败，不允许退回不支持 unevaluatedProperties 的简化校验器。错误不得回显正文、首部、query 或关联键值。

## metadata 与发布门禁

默认 metadata 生成仍是 2.0。显式 `--upsert-behavior --behavior-version 2.02` 生成**替换目录的候选备份**：body 为 JSON、body.content 为 Text、字节数为 Bigint、完整性为 String、local_truncated 为 Boolean，封装层为 JSON 与各叶子。小数 duration 使用 JSON 保持数值（当前基线没有 Double 基础类型），不伪装整数。DAM 仍是 031 的 39 列，子字段绑定 VARIANT shape，不新建物理列。

此 metadata 服务没有同一逻辑路径的双版本并行绑定；两份候选备份不能混合导入。现有查询消费者按 Text 读取 body 时，必须先升级支持版本分派和对象内容路径，再评审切换 2.02 目录。生成候选不等于已批准导入。

发布前须逐项确认：

- [ ] 消费者按 schema_version 分派，并支持正文对象及仅元信息事件。
- [ ] 来源提供方向、字节阶段、完整性、封装深度与事务标识的实际证据，所有新增映射使用新 mapping_id。
- [ ] 查询/告警规则明确正文编码、截断和可见性要求，不把未留存/不完整当检测安全。
- [ ] 评审 Kafka/装载、metadata 目录切换及回滚；旧 2.0 数据仍能读取，原文不丢失。
- [ ] 明确授权留存和敏感数据治理；只在单独授权后导入 metadata 或执行生产发布。
