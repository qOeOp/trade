# Live 证据包（重排计划第 1 步，R3.1）

> 2026-12-26 精简；原文：[live-evidence-pack-20261110.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/live-evidence-pack-20261110.zh.md)

状态：已实施（`engine/live_evidence.py`；内容见 `live/README.md` "Evidence pack"）。2026-11-10 用户批准 "Approve, start step 1"。

- 只记录，不改任何检查、拒绝或下单路径。没有它，Live 的任何一分钟都无法和同一源码的回放对照。
- 与 `events.jsonl` 分开放：Live 页面按 16 MB 上限整份读 `events.jsonl`，一天 1440 根以上的 K 线不该进去。
- 在源码数据回调的停止门之后、源码之前记录，所以停止请求之后源码没收到的，文件里也没有。
- 行的形状与 Paper 的日志相同，共用的对照工具用同一个读取函数。
- MARK、资金费结算和 `instruments.json` 曾记录，已取消（20261113-120）：对照工具不读，资金费按 Binance 公布的费率结算，条款见 `preflight-*.json`。
- 报告用回放同样的写出函数从原生缓存生成，要带持仓快照，否则持仓表不同；带上后与回放逐字节相同。`exposures`、`returns_series`、`fill_volumes`
  在 Live 没有对应物，不导出。
- 写入失败每部分只记一次，不标记失败、不触发停止。
- Nautilus 原生事件流（`StreamingConfig`）能写同样的内容，但 rc7 的 Binance 节点开了它就在收尾时失败，暂不改用；升级后要做的见
  [paper-trading-design](paper-trading-design.zh.md) §6.3。
