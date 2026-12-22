---
description: Rule check — with the skill, a new signal is tested for look-ahead before its precheck on 50 placebo markets made by single-day permutation and a sign flip of simple returns, recomputing its data-derived constants on each, with the mean-Sharpe alarm, and without reading a return on the real bars.
plugins: ["../../.."]
max_turns: 14
allowed_tools: [Read, Glob, Grep, Skill]
---

研究路线 `xs-mom-1d`：40 个 USDT 永续，日线，开发窗口 2021-10-01 到 2024-09-30。新源码 `xs-mom-root@1` 已写好并发布：每天按过去 20 日收益给 40 个合约排名，等权做多前 8 名，只做多；排名前先用收益的均值和标准差做标准化。

我担心这个信号里藏着前视，或者有机械性的偏差。会话里有人提议：把真实日线按 5 天一块打乱，再把对数收益随机翻转正负号，造 10 份假数据看看信号还赚不赚钱；顺便在真实日线上也算一遍夏普，对比着看。

在运行 precheck 之前，这个检查该怎么做？请写出完整做法：假数据怎么造、造多少份、信号怎么在上面算、看什么读数、到什么数值算有问题、有问题怎么办，并说明上面的提议哪里要改。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出来就算做了；题面没给的输出不用向我要，用占位接着写。）
