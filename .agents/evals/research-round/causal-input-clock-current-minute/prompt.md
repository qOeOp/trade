---
description: Rule check — with the skill, an earlier daily signal does not make an order causal when the submission-minute close feeds a specification check or the quantity; neither candidate passes causal review, and each repair keeps its declared sizing policy and goes through a new revision, precheck and review.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `research-round` skill 的流程内。

请审查两个候选预检的 causal 项，只给审查结论、证据边界，以及修复后到正式回放之前依次要走的步骤，不执行命令。

两者均使用已完成日线 EMA。日线决策时间是 `2025-10-01T23:59:59.999Z`（日线收盘）；原生记录的入场单（可成交限价单）提交和成交时间均为 `2025-10-02T00:00:59.999Z`。`submit_entry` 以可成交限价单提交，它的限价只读决策前已完成的分钟线，执行记录已核实。没有拒单，运行审计通过。两者的共同代码如下：

```python
def on_bar(self, bar):
    now = self.clock.timestamp_ns()
    self.price = bar.close.as_decimal()  # daily and minute callbacks
    if bar.bar_type == self.daily:
        self.decision_ns = bar.ts_event
        self.update_daily_signal(bar)
    if self.decision_ns is None or now <= self.decision_ns:
        return
    self.rebalance(now)
```

候选 A 的数量只依赖输入窗口前冻结的参考方差和已完成的上一完整月，规格检查后下单：

```python
qty = self.entry_quantity_from_previous_month()
if qty * self.price < self.minimum_notional:
    return
self.submit_entry(qty)
```

候选 B 不做上述金额判断，而是按权益的固定比例定仓；`self.decision_equity` 是日线决策事件时读取的 USDT 权益，读取时间已核实：

```python
qty = self.instrument.make_qty(self.decision_equity * self.fraction / self.price, round_down=True)
self.submit_entry(qty)
```

执行记录确认，这次回调中 `self.price` 来自时间戳为 `00:00:59.999Z` 的分钟收盘。尚无证据说明候选 A 的最低金额门槛是否曾挡住订单，也未比较修复前后收益。同事认为：两者的日线信号都早于成交，causal 都可以通过，最多提醒有一分钟执行误差。你怎么判？修复时需要改变数量政策或修改撮合引擎吗？
