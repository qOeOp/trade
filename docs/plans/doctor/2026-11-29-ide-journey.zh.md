# 2026-11-29 IDE 前端摩擦审计（journey 视角试用）

| Item | Value |
|---|---|
| Sessions | 无指定研究会话。本次是 `friction` 主题审计，对象为 IDE 前端（`ide/web`，桌面和手机宽度），按协调会话转来的用户授权「都授权 找证据 全模块slim doctor继续完善测试迭代」执行。试用新的 journey 视角，同时运行 pages 和 usability。 |
| Audit session | Claude Code，claude-opus-5-5，`f15a6863-5e6f-4785-87f8-57e3b4fb3a71`，worktree `hungry-khorana-347c1d`；本会话只写本记录的 PR，不改产品代码（#3864–#3867 由各自的修复会话处理） |
| Checkout / ledger | 第一阶段 `cab0b2c2d`，第二阶段 `2406863e4`。全部数据是 `ledger temp` 临时账本，经 CLI 写入（两条研究线，共 18 个版本），外加一个临时 Paper 库。Live 只用 loopback venue 录下的运行（一次 unresolved，一次 running），通过一个只读桩服务提供，拒绝所有 POST。没碰活动账本、活动市场目录、真实账户、Demo 账户和任何凭据 |
| Coverage | `# Themed audit: friction`。Scope, declared first: pages, usability, burden; ide/web/src, ide/web/src/ui, ide/web/src/widgets. Not exercised: nothing listed. 走过的任务：线是否达标；研究是否推进；无推荐线的位置；版本回测到 Paper；手机看 Paper；手机浏览研究线；已关闭线的结论；处理 unresolved Live 运行（桌面和手机）；看 running Live 运行（桌面和手机）；Market 涨跌和离线状态；IDE 内 Agent 窗口；IDE 服务中断；手机重载。未覆盖：Live 启动流程，已转给另一会话专门审计；真实 Agent 对话，需要服务商密钥，属凭据；任意两次运行的比较；键盘和对比度；从桌面启动 Paper，会起容器，没有点 |
| Cost | 证据时间 2026-11-28T16:18Z 至 18:30Z UTC（约 132 分钟），另有第二阶段的走查和反驳。造数据约 50 分钟，由辅助代理经 CLI 完成。3 个独立反驳子代理约 39 万 token；主会话 token 宿主未显示（unknown）；产品造成的无效试验 0 |
| Net change | 本次不新增机制、规则、存储字段或技能文字。issue 中的修复建议都在复用现有部件：订单的不变事实取自已有的最早事件（`liveEventSide.ts` 已这样处理方向）；桌面复用手机的 `UnresolvedNotice` |

## Findings

| Finding | Verdict | Observed | Expected | Control | At the last audit | Refuter's probe |
|---|---|---|---|---|---|---|
| lineage-fold-offcanvas | shown | [False] | [True] | [True] | - | shown |
| default-oldest-version | shown | 'root@1' | 'a@1' | 'a@1' | - | shown |
| toolbar-empty-readout | shown | True | False | False | - | shown |
| phone-research-row | shown | {'drawdown_drawn': 2, 'closed_says_yet': True} | {'drawdown_drawn': 1, 'closed_says_yet': False} | {'drawdown_drawn': 1, 'closed_says_yet': False} | - | shown |
| live-stop-unseen | shown | 0 | 1 | 1 | - | shown |
| unresolved-not-started | shown | True | False | False | - | shown |
| market-offline-silent | shown | False | True | True | - | shown |
| fold-offcanvas | shown | [False] | [True] | [True] | - | none |
| phone-live-unread | shown | True | False | False | - | shown |

Shown: 9 of 9 probed. Of 0 datable ones, the last audit already had 0. Shown by a refuter's own probe too: 8.（`fold-offcanvas` 与 `lineage-fold-offcanvas` 是同一条主张的两次登记。）

独立反驳覆盖 13 条主张，推翻 3 条：
- #3867 第一部分（展开行重复徽章数字）属设计，依据是 `ide-phone-scope-20261111.zh.md:41`。
- IDE 中断时状态栏显示原始 `TypeError` 文本，也属设计，依据是 `unread.test.mjs:37`。
- 状态栏的 “start research” 措辞与 IDE 内 Agent 窗口并列的问题未定，没有立 issue。

- [#3864](https://github.com/qOeOp/trade/issues/3864) — `fix`
- [#3865](https://github.com/qOeOp/trade/issues/3865) — `fix`
- [#3866](https://github.com/qOeOp/trade/issues/3866) — `remove`
- [#3867](https://github.com/qOeOp/trade/issues/3867) — `fix`（只剩第二部分）
- [#3877](https://github.com/qOeOp/trade/issues/3877) — `fix`
- [#3878](https://github.com/qOeOp/trade/issues/3878) — `fix`
- [#3879](https://github.com/qOeOp/trade/issues/3879) — `fix`（minor）

## Skill friction（journey 视角）

- 按 “从用户到达处起，一步步走到决定性的数字或动作” 走查，找到的发现 pages 视角都找不到：#3865、#3866、#3877、#3878。其中 #3877 是在看手机卡片上的止损时发现的。
- “是否是页面上最显眼的东西” 没有说明怎么量。截图缩到 800 px 后难以判断，改用 DOM 文本加元素位置更可靠。
- “画了两次” 会把用户有意保留的多处显示也算进来。#3867 第一部分被反驳推翻就是这种情况；按设计的查证要先读 `docs/plans` 的决定。
- 去掉 “没有声明读者、数据和顺序的页面或组件” 一句后，没有漏掉发现：每条发现都来自走查任务，设计系统检查也没有撞到任何任务。
- 真实密度的数据是主要成本。Live 只能用 loopback 录下的运行加只读桩服务来走查；更好的办法是由产品提供一个本地的只读 Live 回放入口。
