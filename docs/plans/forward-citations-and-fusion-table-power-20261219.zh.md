# 前向引用、筛选条件 2×2、已关闭路线融合表：实验记录（2026-12-12、2026-12-19）

关联 [#5328](https://github.com/qOeOp/trade/issues/5328)、[#5206](https://github.com/qOeOp/trade/issues/5206) 第 7 项、[#5352](https://github.com/qOeOp/trade/issues/5352)。
原文：[2026-12-12](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/forward-citations-and-filter-2x2-experiments-20261212.md)、[2026-12-19](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/forward-citations-and-fusion-table-power-20261219.zh.md)。

## 1. 前向引用（research-sources 对每篇核心论文加一次 OpenAlex `cites:` 检索）

**第一次（2026-12-12）：没有通过，不加。** 按当时的规则：8 个假说、每组 3 名评审，至少 1 个多数来源结论因前向结果改变，且误引支持不增加。结果 8 个案例没有一个多数结论改变；7 例引用了前向结果作反证，但原有论文已经定了结论。

**第二次（2026-12-19）：不定（功效不足），不改，没有跑评审。** 独立单位是“引用的论文组”。δ = 0.15 需要约 85 个独立案例；账本 82 个登记只有 21 篇不同论文、26 个论文组，功效约 0.33。等不同论文组达到约 85 个再跑。

## 2. 加筛选条件前的赢亏 2×2（research-round）：**通过，已写进 `attribution.md`**（2026-12-12）

- 规则：由亏损切片提出筛选条件之前，先报告它命中多少笔盈利与亏损交易，以及两组各自的盈亏合计。
- 做法：7 个历史案例（3 个筛选条件后来证伪，4 个保留），每组 3 名评审。
- 通过规则原文："Pass only if: with-rule falsified picks < without-rule falsified picks (out of 9 each), and with-rule NOT on kept cases <= without-rule (out of 12 each)."

| | 采纳了后来证伪的 | 放过了后来保留的 |
|---|---|---|
| 没有规则 | 4/9 | 9/12 |
| 有规则 | 3/9 | 6/12 |

- 证伪一栏只差一次判断。资金费率符号条件反而更多人采纳（1/3 → 3/3），后来被证伪：2×2 有帮助，但不能单独定案。

## 3. 换方法时的已关闭路线融合表（#5206 第 7 项）：**不定（功效不足），不改**（2026-12-19）

- 候选规则：换方法前，把已关闭路线的最后推荐候选按持仓时间、每日周期数、对 BTC 的 β、合约与年度列表，标出在本线候选失败的年份仍站得住的那些，再排序。
- 要检出 60% → 85%，需约 42 个符合条件的案例；现行账本最多 5 个（功效约 0.13），加上更早各代最多 12 个（0.29）。没有跑评审，达到约 42 个再跑。

“筛选机制”（#5177）不重跑：所有者 2026-12-12 结束了那次重新设计，见[原计划第 9A 节](research-acceptance-without-user-targets-20261212.zh.md)。
