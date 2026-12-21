# IDE 拒绝的下一步在分发安装上的措辞(#5885)

决定(0.9.0 发布协调会话,2026-12-21,按 owner「决定,别问」的设计授权):与 #5868 对 MCP 的做法相同,在边界改写,
不改目录。在产品镜像中(`TRADE_CODE=image`),拒绝离开去往页面的两个出口都把 `next_actions` 改成页面的话:
`paper serve` 的 `Failure.refused`(Paper、对比)和 IDE 网关 `ide/research_graph/product.py` 的 `ProductError`
(Research、History)。改写只有一份,在 `shared/page_steps.py`(仅标准库,`ide` 可导入的 `shared` 模块之一;是否在镜像中由 `shared/code_place.py` 判断,`runtime/pairing.py` 也用它):
页面动作能答的代码说那个动作(Stop、Try again、Compare now on Binance REST、启动对话框的全体成员、页面列出的
研究线);服务自己会做的说服务自己做(market-import 自动导入,`market_follow` 设范围;服务停了用 atelier
`prepare`);其余提到命令行的步骤统一说让 Agent 用 Atelier 工具去做,因为同一拒绝到达 Agent 时已是工具调用的措辞。
checkout 保留命令行原文。只改 `next_actions`,code、message、missing、write_status 不变。

不复用 `mcp_service/wording.py`:它依赖 MCP 工具注册表(由 `cli` 解析器构建),而 `paper` 低于 `cli` 与
`mcp_service`,`ide` 只能导入列出的 `shared` 模块(`tests/test_package_layers.py`)。守卫测试
`tests/research_graph/test_page_steps.py` 用真实命令表检查目录里每个代码经两个出口在分发安装上显示的步骤都不提命令行。

不在范围:Live 页面经远程执行主机转发的拒绝(分发安装不运行 Live)。
