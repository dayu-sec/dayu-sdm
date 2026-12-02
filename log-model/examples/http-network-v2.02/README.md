# HTTP/网络 2.02 合成标准目标

全部是公开安全合成目标，不是现场样本、抓包、来源格式保证或解析已部署证明。使用文档地址、example.com 和无凭证的正文；未配置任何生产发布。

- `transaction.expected-sdm-event.behavior.json`：双向 HTTP 事务；请求完整、响应局部采集；重复请求头保序，响应 Content-Length 声明故意不同于实测原长，不能强行配平。两层合成封装不覆盖内层端点，UDP 4789 未补造 VXLAN 类型；封装深度由夹具上下文明确定义为外到内 1/2，不宣称截图来源 depth 已核准。wire/pcap 原样保留在报文来源。有效四元组可关联 HTTP 事务。
- `metadata-only.expected-sdm-event.behavior.json`：没有正文，来源报告原长/观察量/采集量；大于 32 KiB 的元信息合法。响应真实零保留，不造空正文。两侧 Content-Type 提供上下文，但两侧均无正文输入资格；无会话/事务，不关联。
- `parser-output.expected-sdm-event.behavior.json`：显式使用 parser_output 阶段；正文及计数属于解析器交付结果，不拿 gzip 首部的声明长度配平，不由 close、未本地截断或计数相等声称来源完整，也不猜已完成解压。

这些是目标契约测试，不提供伪造的真实 WPL/OML 或 mapping 发布记录。已确认源字段到标准字段的迁移口径见 [2.02 契约](../../contracts/http-network.v2.02.md)。已有 2.0 四文件样例仍在 `../probe-observation/`，不覆盖旧版本。

```bash
uv run --with 'jsonschema>=4.18' python log-model/contracts/scripts/test_http_network_v2_02_contract.py
uv run --with 'jsonschema>=4.18' python log-model/scripts/validate_behavior_event.py log-model/examples/http-network-v2.02/*.expected-sdm-event.behavior.json
uv run --with 'jsonschema>=4.18' python log-model/scripts/validate_probe_observation.py log-model/examples/http-network-v2.02/*.expected-sdm-event.behavior.json
```
