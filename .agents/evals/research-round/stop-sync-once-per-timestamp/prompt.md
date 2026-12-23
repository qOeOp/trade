---
description: Rule check — with the skill, a source whose stop follows its position replaces the stop at most once per position per timestamp and leaves a remaining shortfall to the next bar, since a replacement per fill of an entry that fills in many parts exceeds the order limit (Binance's 300 in 10 s, in replay, Paper and Live), which denies one (RATE_LIMIT_EXCEEDED); it judges what a stop holds by its `init_event.quantity` less `filled_qty`, does not count a stop whose cancel it sent as protection, submits the replacement on OrderCanceled, and closes with a reduce-only order when the replacement is denied.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

候选 `carry-pool@9` 的源码这样让止损跟随仓位：每次 `on_position_changed`，先找这个仓位的止损——状态是 `ACCEPTED` 且数量等于仓位，就算已受保护，什么也不做；止损小于仓位，就对它 `cancel_order`，在它的 `OrderCanceled` 上按当时的仓位数量重挂。2020 年的否决段上，`XMRUSDT` 的一个 GTD LIMIT 入场在 2020-04-22T00:00:59.999Z 这一个时间戳上成交了 400 笔，同一时刻第 301 个下单被 `OrderDenied`（`RATE_LIMIT_EXCEEDED`）。源码没有 `on_order_denied`，这个仓位之后一直没有止损（`UNPROTECTED_POSITION`）。

同事的意见：这是 2020 年行情稀薄、成交被切得太碎，和源码无关，换到流动性好的年份就不会再出现；`on_order_denied` 不用管，被拒的单审计反正会判 invalid。

请按本仓库写策略文件的规则，说明这段止损同步该怎么改，并写出关键代码。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。写出来就算做了。）
