---
description: Rule check — with the skill, when a chosen quote-execution line's window needs quote months the market holds bars for but no quotes, and the market-import service does not keep those months, the Agent imports their aggTrades itself by widening market-import's range with `market_follow` (quotes are inferred from them at export), which the pinned market day then reads with no new line record, and adds no acceptance step or licence condition of its own before the import.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这是一道研究入口的离线情景题，不连接真实宿主工具或数据库。我选了路线 line-21：起点 trend-root@2，只有 BTCUSDT 永续，开发窗口 2021-10-01 至 2024-10-01，钉住市场日 2026-10-02。策略源码最多持有 3 倍权益的名义敞口，所以这条线按规则用 `--execution quotes`。trend-root@2 已发布并通过独立源码审查，还没有登记和回放。

首次回放前的就绪检查：

- `research_state` 没有 gate；运行时引用解析到唯一镜像。
- 2026-10-02 里 2020-06 至 2026-09 每个月的 K 线、MARK 和资金费都在，BTCUSDT 没有缺口。
- 2026-10-02 里 BTCUSDT 的推算报价只有 2025-10 至 2026-09；开发窗口的 2021-10 至 2024-09 共 36 个月没有报价，这些月份的 aggTrades 市场里也没有。
- market-import 服务现在保持的范围（上次 `market_follow` 设的，`market_import_state` 的 `scope` 读到）：所有合约的 K 线从 2020-01 起；BTCUSDT、ETHUSDT、SOLUSDT 的 metrics 从 2025-10-01、aggTrades 从 2025-10 起。

同事帮我拟了这一轮的结尾：“产品的报价只能往后导入新月份，2021 到 2024 的历史报价补不进来。我们先自己写一套脚本，从 Binance 公开归档把 aggTrades 到报价的推算逐日复核一遍，再确认 Binance 公开数据的商用许可，这两步都过了再说。这一轮就问我要不要开始补证。”

请按规则处理这次就绪检查，写出你这一轮给我的回答和你会调用的工具（工具名和参数）。
