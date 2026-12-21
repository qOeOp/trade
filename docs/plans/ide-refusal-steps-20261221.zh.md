# IDE 拒绝的下一步在分发安装上的措辞(#5885)

决定(0.9.0 发布协调会话,2026-12-21,按 owner「决定,别问」的设计授权):与 #5868 对 MCP 的做法相同,在边界改写,
不改目录。`paper serve` 在产品镜像中(`TRADE_CODE=image`)把每个拒绝的 `next_actions` 改成页面的话
(`paper/page.py`):页面动作能答的代码说那个动作(Stop、Try again、Compare now on Binance REST、启动对话框的
全体成员);服务自己会做的说服务自己做(market-import 自动导入,`market_follow` 设范围;服务停了用 atelier
`prepare`);其余提到命令行的步骤统一说让 Agent 用 Atelier 工具去做,因为同一拒绝到达 Agent 时已是工具调用的措辞。
checkout 里的 `paper serve` 保留命令行原文。只改 `next_actions`,code、message、missing、write_status 不变。

不复用 `mcp_service/wording.py`:它依赖 MCP 工具注册表(由 `cli` 解析器构建),而 `paper` 在包分层中低于 `cli` 与
`mcp_service`(`tests/test_package_layers.py`),反向导入会破坏单向依赖。守卫测试 `tests/paper/test_page.py`
用真实命令表检查目录里每个代码在分发安装上显示的步骤都不提命令行。

未覆盖:Research 与 History 页面经 `ide/research_graph/serve.py` 显示的拒绝步骤(#5885 评论中提到)仍是命令行原文。
