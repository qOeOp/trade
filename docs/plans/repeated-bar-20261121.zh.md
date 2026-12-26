# 重复或修订的收盘 K 线不再交给源码（2026-11-21）

> 2026-12-26 精简；原文：[repeated-bar-20261121.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/repeated-bar-20261121.zh.md)

状态：已实施（0.5.0：`engine/paper_source.py` 的 `_repeated` 与 `engine/live_connection.py` 丢掉重复 K 线并记 `bar_repeated`，见 CHANGELOG 0.5.0，2026-12-14 核对）。

来源：[0.5.0 重判](https://github.com/qOeOp/trade/blob/74073c2c176f541117345b86e1c69727d074479c/docs/plans/rejudge-0.5-20261121.zh.md) C-067；审计 [T-15](https://github.com/qOeOp/trade/blob/74073c2c176f541117345b86e1c69727d074479c/docs/plans/doctor/2026-11-14-pre-production-audit.zh.md)（回环 `s10_dup_live`）；doctor 20261121-40。

## 问题

Live 与 Paper 收到一根外部 K 线，其 `ts_event` 不晚于同类型上一根时（交易所再推一次已收盘的 K 线，内容修订与否），照样交给源码。rc7 的 `validate_data_sequence` 只挡更早的时间戳，相等的放行。回环实测：同一根 K 线源码决策两次，仓位与止损都翻倍。回放永远不会重复同一根 K 线。

## 决定

2026-11-21，用户委托：「需要我定的部份最后也是一样由你决定按推荐做」。按推荐做：

- Live（`engine.live_connection.bar`）与 Paper（`engine.paper._repeated`）在源码收到之前丢掉这类外部 K 线，各记一行 `bar_repeated`（类型、上一根与收到的时间戳）。证据包与 Paper 的 `bar` 行照旧记下收到的每一根。
- 不关入场，也不算缺根：重复不是缺失。

## 没有覆盖的部分

重复的 1 分钟外部 K 线仍会进入原生聚合器与 Sandbox 撮合；那一层由 Nautilus 管，本次不改。
