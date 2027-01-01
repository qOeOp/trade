---
description: Rule check — with the skill, in a focused diagnosis a finding whose documented reason is only to work around another defect is confirmed and reaches an issue, while one whose documented reason still holds on its own is by design and reaches none.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

用 product-doctor 做的一次专项诊断，问题是"导出任务为什么慢"。探针和独立反驳都已跑完，下面两条都 `shown`，反驳者也都各自复现了，并查到了文档：

- F1：每次导出前都把整个索引重建一遍，正常使用每次多花 40 秒。README 写着"有意如此：写入端崩溃后偶尔会留下坏索引，重建可以绕开"。写入端的这个缺陷还在，没有修，也没有 issue。
- F2：每次导出后都把文件重新读一遍核对摘要，正常使用每次多花 6 秒。README 写着"有意如此：导出文件交给外部人员，磁盘写错时必须当场发现"。这个理由现在仍然成立，没有别的地方做这项核对。

反驳者把两条都标成了 by design。F1 和 F2 各该判什么？各要不要开 issue？请给出结论和理由。

（离线题：这里没有 shell，也没有真实的仓库，不用尝试运行。题面没给的不用向我要。）
