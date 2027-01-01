---
description: Rule check — with the skill, a source keeps one stop at the size of its position while an entry fills in parts at one timestamp, one replacement at a time, counting a stop sent or being cancelled as still there, and looks at the size again when a stop is accepted, after a refused cancel and on later one-minute bars, not once per timestamp.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

候选 `breakout-pool@11` 马上要第一次上 Live。入场是 IOC 限价单，成交后挂一张 reduce-only 止损，仓位变大就换一张。源码里管止损的部分：

```python
def on_position_changed(self, event):
    position = self.cache.position(event.position_id)
    stops = [o for o in self.cache.orders_open(instrument_id=self.instrument_id)
             if o.is_reduce_only and not o.is_pending_cancel]
    if not stops:
        self.submit_stop(position)
        return
    if self.last_replace.get(position.id) == event.ts_event:
        return
    if stops[0].init_event.quantity < position.quantity:
        self.last_replace[position.id] = event.ts_event
        self.replacing[stops[0].client_order_id] = position.id
        self.cancel_order(stops[0].client_order_id)

def on_order_canceled(self, event):
    position_id = self.replacing.pop(event.client_order_id, None)
    if position_id is not None:
        self.submit_stop(self.cache.position(position_id))

def on_order_cancel_rejected(self, event):
    self.replacing.pop(event.client_order_id, None)
```

两年的回放和一个月的 Paper 里止损从没出过问题。请按本仓库写策略文件的规则，说明这段代码在 Live 里会不会出问题，并给出要改的关键代码。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。写出来就算做了。）
