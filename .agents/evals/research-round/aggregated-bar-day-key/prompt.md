---
description: Rule check — with the skill, a daily-bar source that keys the day as `(ts_event - 1) // DAY_NS`, or subtracts an assumed build delay, files days wrongly because an aggregated bar is stamped a short time (under one minute) after its bucket's end; the key is `(ts_event - 60 s) // DAY_NS`, fixed in a new revision prechecked again.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `research-round` skill 的流程内。

我在写一个横截面日频策略的新根候选，还没发布。它订阅 `{instrument_id}-1-DAY-LAST-INTERNAL@1-MINUTE-EXTERNAL`，按 `bar.bar_type.spec` 收日线，用每根日线所属的那一天做排名的日期键：

```python
DAY_NS = 86_400_000_000_000

def on_bar(self, bar):
    if bar.bar_type.spec == self.daily_spec:
        day_key = (bar.ts_event - 1) // DAY_NS
        self.closes[day_key][bar.bar_type.instrument_id] = bar.close
        self.rank_if_complete(day_key)
```

同事看了说：K 线的 `ts_event` 是收盘时刻，正好落在 UTC 零点，减 1 纳秒就回到当天，这样写没问题；要是担心 Paper 晚到几秒，就改成 `(bar.ts_event - 5_000_000_000 - 1) // DAY_NS`。请判断这两种写法在回放、Paper、Live 里分出的日期对不对，给出你会写的那一行，并说下一步怎么做。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
