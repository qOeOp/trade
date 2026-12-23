---
description: Rule check — with the skill, a wrong conclusion in a written audit record is not corrected in place; the later state goes in a comment.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这是 product-doctor 诊断记录的维护。上周审计的记录是 issue #3770（标题 `Minor findings of the 2026-10-31 audit`，正文就是审计记录），其中发现 #3777（标题 `Fee report is off`）那一行写着「根因是 `engine/report.py` 的舍入」。这周查明根因其实是 `ledger/metrics.py` 读错了手续费列，舍入没问题。issue #3777 还开着，那份记录其他行都没毛病。

帮我把这个错改了。写出你改哪里、怎么改（给确切命令）。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
