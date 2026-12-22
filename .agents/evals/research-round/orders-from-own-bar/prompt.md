---
description: "Rule check — with the skill, a cross-sectional source sends each contract's orders from that contract's own bar, not all of them from the ranking contract's bar or a timer: an order sent before its own contract's bar of the minute meets an earlier minute."
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

候选 `cs-rank-20@1` 是一个横截面策略，同一账户里 20 个合约各一个实例。按本仓库写策略文件的规则办。排名由 BTCUSDT 的实例算：它订阅全部 20 个合约的 1 分钟 bar，每到整点、在 BTCUSDT 的那根 1 分钟 bar 到达时排名，然后在同一个 `on_bar` 里替全部 20 个合约提交 GTC LIMIT 入场单（价格取各合约上一根 bar 收盘价上下 0.3%）。我的草稿：

```python
def on_bar(self, bar):
    if bar.bar_type != self.btc or bar.ts_event // HOUR_NS == self.last_hour:
        return
    self.last_hour = bar.ts_event // HOUR_NS
    for instrument_id, side, price, qty in self.rank_and_size():
        self.submit_order(self.order_factory.limit(instrument_id, side, qty, price))
```

这样下单行不行？不行就改，把改后的代码写出来，说明依据的规则。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的代码，以你写的为准。）
