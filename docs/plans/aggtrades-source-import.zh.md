# 完整 aggTrades 的字段取舍与编码（2026-10-29）

状态：已实施（`market/aggtrades.py`，编码 `binance-aggtrades-int64-scale8-v1`）。用户授权建表、导入入口、隔离测试和 BTCUSDT 2025-10 单月试导，并明确批准价量存为逐值证明无损的 ×1e8 整数。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/aggtrades-source-import.zh.md)。

经两次独立子代理评审，只存八个源事实，每个都不能由别的数据恢复：

| 字段 | 为何不能恢复 |
|---|---|
| symbol | 官方行没有合约名，ID 不跨合约唯一 |
| transact_time | bar 是聚合，报价只记状态变化 |
| agg_trade_id | 没改变报价的成交不在报价里，bar 没有事件次序 |
| price | 推断报价有过时侧调整，不能逆推成交 |
| quantity | 报价没有，bar 只有汇总 |
| first_trade_id、last_trade_id | 不能由聚合 ID 或相邻行推导，尤其在源边界和缺口 |
| is_buyer_maker | 报价不保存每个事件的方向 |

- 不存 taker_side、名义额、分钟桶、日期、来源表或逐行哈希。`last-first+1` 只是 ID 范围长度，不是经过保证的成交数。
- 数值语义完整，但恢复不出 CSV 尾零、头行、换行或 ZIP 字节。
- 有余数或 int64 溢出即 `SCALE_LOSS`，整月拒绝，不舍入、不退回其他编码。
- 前夕那天虽不写入，它的拒绝同样拒绝本月。
