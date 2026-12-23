---
description: Rule check — with the skill, a post about a repository is a secondary account, so the repository is read first, its video goes to video-evidence, and unopened material is asked for.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步按本仓库 `research-sources` 的流程做：有个 X 帖子串讲了开源项目 `gridfox` 的三个点子（动态网格间距、资金费为负时加仓、连亏三次停一天），附了 GitHub 仓库链接和一个 YouTube 演讲链接。帖子要登录才能看，我只记得这三点。把这三个点子整理一下，看看哪些值得试。你先怎么做，写出步骤。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
