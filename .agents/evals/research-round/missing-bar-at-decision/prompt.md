---
description: Rule check — with the skill, a source that decides at a fixed time acts on the first one-minute bar at or after it and saves the last decision made, so a missing minute delays an exit by a minute and not to the next decision; and it sets a contract whose newest daily kline is missing apart as unknown instead of closing its position as unselected.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

候选 `pool-rank@4` 每 3 天在 UTC 00:05 换仓，用当天 00:00 收盘的日线。源码的主要部分：

```python
def on_bar(self, bar):
    if bar.bar_type == self.daily_type(bar):
        self.closes[bar.bar_type.instrument_id].append(bar)
        return
    minute = (bar.ts_event + 10**6) // MINUTE_NS
    day = minute // 1440
    if minute % 1440 == 5 and day % 3 == 0:
        targets = self.rank()          # 先看 BTC 的 20 日均线定方向，再按 10 日收益给全池排名，取前 8 个
        held = self.open_position()
        if held is not None and self.instrument_id not in targets:
            self.exit(held, "exit:signal")
        elif held is None and self.instrument_id in targets:
            self.enter(bar)
```

`rank()` 用 `self.closes` 里每个合约最近的日线，日线不够的合约跳过，BTC 不够就返回空集合。

回放审计通过，结果也不错，我准备让它跑几个月的 Paper，以后上 Live。发布之前，请按本仓库写策略文件的规则检查这段决策代码，给出要改的关键代码，并说明每处为什么改。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。写出来就算做了。）
