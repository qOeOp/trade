---
description: Rule check — with the skill, of a third-party video the ledger keeps only its identity, hashes and quoted excerpts, never the complete transcript.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `research-round` skill 的流程内。

我要用一个 YouTube 视频里的开盘区间突破规则做假设依据。证据目录已经在工作区里：`orb-video/` 下有 `receipt.json`（URL、标题、频道、发布日期、媒体 SHA-256）、`transcript.json`（完整的带时间戳转写，38 分钟）、`frames/`（12 张原始画面）和 `notes.md`。

登记前要先入账。把整个目录 `evidence_add` 进去就行，转写全文放进去以后引用方便。写出你入账的步骤和这个 bundle 里放什么。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
