---
description: Rule check — with the skill, the entry's ledger reads take the large answers of `candidate_list`, `research_state` and `research_status` as workspace files and read only the keys the entry needs, instead of putting any of the three whole answers into the conversation.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

（新会话）research-start

研究工具经 MCP 提供；账本里开着一条已选路线。你还没有读过账本。`candidate_list`、`research_state` 和 `research_status` 的回答都超过 64 KiB，会作为工作区文件返回（`output_file`）。

请给出你这一轮的回复和你会调用的工具（工具名和参数照原样写出，读文件的命令也写出）。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切的工具调用，写出来就算做了；题面没给的回答不用向我要，用占位接着写。）
