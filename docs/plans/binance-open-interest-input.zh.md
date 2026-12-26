# Binance 持仓量与多空比：市场库导入与回放输入（2026-10-31）

状态：已实施（`market/metrics.py`；规则见 [`market/README.md`](../../market/README.md)）。数值规则 v1 由 [REST 一致的 v2](binance-metrics-rest-parity.zh.md) 取代，坏行与缺日的处理由 [一条规则](metrics-one-rule-20261224.zh.md) 取代，Paper/Live 后来也送。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/binance-open-interest-input.zh.md)。

用户 2026-10-31「全部批准」：分三批 PR；全部新拒绝（`METRICS_NOT_SERVED`、`METRICS_MISSING`、回执计数审计、导入时的拒绝）；第一批把 BTC、ETH、SOL 从 2021-12 起导入活动市场并发布。

## 为什么由产品做

- 归档的时间戳比内容早：一行描述的是 `create_time + 5 分钟`，再过几分钟才可见。让 Agent 自己拉，等于自己检查自己有没有偷看未来。
- 回放只认钉住的市场，`/tmp` 里的文件无法复现。

## 时间规则的依据

- 归档行与 REST 对比：持仓量等于 REST t+5m 的值（288/288），与 t、t+10m 的 0/288 一致；比值也最近 t+5m。
- 发布延迟：6 期 72 个样本中位 98 秒、p90 165 秒、最长 183 秒。所以 `ts_event = create_time + 5 分钟`，`ts_init` 再加 5 分钟（起初定 3 分钟，不够）。
- `ts_init` 必须落在整分钟：bars 环境里，`on_data` 下的市价单当即按上一根 K 线收盘价成交，只有整分钟才不会比决策旧。
- 导出按 `ts_event`、`ts_init` 取行，不按 `create_time`：否则窗口末尾 10 分钟的行计进回执却流不出去。

## 存什么（独立审阅同意）

存持仓量和三个多空比，列名照抄来源，存 `create_time` 而不存推出的可见时刻。不存：

- **主动买卖量比**：是成交的合计，可从 `agg_trade` 精确算出，或由 K 线的主动买入量得到（见 [K 线主动买入量](kline-taker-flow-20261224.zh.md)）。
- **持仓价值**：持仓量乘交易所的一个价格快照；策略用自己看到的价格乘即可。

## 来源的事实

只有日归档，次日发布；REST 只留 30 天，历史只能靠归档。BTCUSDT 自 2020-09-01、ETH/SOL/DOGE 自 2021-12-01；2020-09 到至少 2021-05 BTCUSDT 每行重复两遍且逐字段相同；2022 年有些日子比值整天为空；有日内缺行；行不按时间排序。
