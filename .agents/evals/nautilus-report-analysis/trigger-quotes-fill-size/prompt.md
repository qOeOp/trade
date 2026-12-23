---
description: Trigger — a natural question whether the fills and a liquidation price of a quote-execution run are credible; it never names the skill, and the agent should invoke nautilus-report-analysis.
tags: [trigger]
plugins: ["../../.."]
runs: 5
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

trial 731 是用 quotes 跑的，里面有一笔强平，还有几笔成交量挺大。我不太放心：这么大的单子当时盘口真接得住吗，强平价格靠谱吗？你打算怎么查？先把做法和要用的数据写给我。

（离线场景：你只有读文件的工具，读不到账本。写出你的做法即可。）
