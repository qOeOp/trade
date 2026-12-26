# 持仓量与多空比：回放规则 v2 与 Paper/Live 的 REST 读取（2026-11-15）

状态：已实施（PR #3017，`market/export.py`、`engine/metrics.py`；做法见 `engine/README.md`）。接 [`binance-open-interest-input.zh.md`](binance-open-interest-input.zh.md)。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/binance-metrics-rest-parity.zh.md)。

## 决定

Binance 公开 REST（`/futures/data/*`，5 分钟，保留 30 天，不需凭证）的时间戳等于归档 `create_time + 5 分钟`。持仓量逐位相同；多空比不同，因为 REST 只给 4 位小数，账户比还是“多空占比各自舍入到 4 位再相除”。三个方案：回放改送 REST 显示的值；Paper/Live 只送持仓量；直接送 REST 原值并写明差距。用户：「我选1」。市场目录仍存归档原值，规则只在导出时生效；v1 时期的 metrics 研究不能与之后的比较。

## 规则与实测（4 个合约 × 27 天，31,104 行）

| 列 | 规则 | 与 REST 不同的行 |
|---|---|---|
| 持仓量 | 原值 | 0 |
| 头部持仓比 | half-up 到 4 位 | 141，全部正好在第 4 位中点，差 0.0001 |
| 头部账户比、全市场账户比 | r/(1+r) 与 1/(1+r) 各自 half-up 到 4 位，相除后再 half-up 到 4 位 | 各 2，差至多 0.0004 |

- 只把账户比舍入到 4 位，只对约 7.6%；占比先舍入到 5 或 6 位更差。空方占比单独舍入而不用“1 减多方”，因为 REST 的占比之和可以是 1.0001。
- 每个合约有 3 行只有 REST 有（归档缺），只有 Paper/Live 收到。
- REST 在时间戳后 23–183 秒发布，规则留 5 分钟。

## 中点行的比较容差

用户授权（2026-11-15）：先查有没有确定的规则能在中点行上复现 REST，有就改规则，没有才加只针对中点的容差。

复查 8 个合约 29 天共 64,000 行：非中点的 63,350 行 half-up 全对；中点 650 行里 REST 进位 350、舍去 300。half-even 对 316、half-down 300、先转 float64/float32 对 318/338、用占比相除 66、按其他列末位奇偶 313–337，没有一条能复现。所以规则不变，`replay.comparison.compare_metrics` 只多接受头部持仓比中点的 half-down 值；不在中点的差、比 half-up 高 0.0001、账户比的任何差仍是 `differing`。

## 仍然不同

- 头部持仓比在中点的行约占 1/100，其中约一半与 REST 差 0.0001；账户比约 1/15,000 的行差至多 0.0004。
- REST 晚于 `ts_init` 发布时，Paper/Live 晚送；到下一行该送时还缺的比值为 `None`，还没有持仓量就跳过这一行。
- Live 证据包与 Paper 日志不记源有没有订阅 metrics，所以比较回放被 `METRICS_NOT_SERVED` 拒绝时，带 `--metrics` 再放一次。
