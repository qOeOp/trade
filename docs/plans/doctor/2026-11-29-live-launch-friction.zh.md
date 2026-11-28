# 2026-11-29 Live 启动摩擦审计（journey 视角）

| Item | Value |
|---|---|
| Sessions | 无指定研究会话。用户 2026-11-29 反映：从界面启动 Live 运行很难，条件似乎总有一项满足不了、总有选项是灰的。协调会话据此派出本次 `friction` 主题审计，任务是“从 IDE 的 Live 页启动一次 Live 运行”，用 journey、usability、burden 三个视角 |
| Audit session | Claude Code，claude-opus-5-5，`bbfe6bc3-d163-43ac-9eea-4833ada3f3ee`，worktree `quizzical-goldwasser-af85f7`；本会话只写本记录的 PR，不改产品代码 |
| Checkout / ledger | 走查在 `2406863e4`，判定在 `95eb5878a`；两者之间启动页、准入和历史检验的代码都没有改动。本审计自己的 `ide.py serve` 只读当前在用的研究账本（`--ledger=research`），只运行读命令 `line list`、`research history` 和图读取，不写入任何东西。Live 控制端用一个桩服务代替：它按真实接口回答候选、证据和 Paper 对账，对准备请求按真实控制端对该候选的结果拒绝（`LIVE_CANDIDATE_FALSIFIED`），不碰凭据、账户和 Docker。没有启动 `live` 环境的运行，也没有读取任何凭据 |
| Coverage | `# Partial themed audit: friction`。Scope, declared first: journey, usability, burden; ide/web/src/model, ide/web/src/widgets, live. Not exercised: nothing listed。未检查的三项：真实 `live serve` 控制端（用桩服务代替，原因见 Checkout 一行）；真实账户检查及其失败行（本会话没有 Demo 密钥，真实账户不在任何审计范围内）；键盘、对比度和窄屏下堆叠的三列布局。走过的路径：桌面宽 1440×900，从打开 IDE 走到 Start 按钮；依次走过无密钥、有密钥但 Paper 未对账、Paper 已对账后点 Check account 三种状态。手机宽 375×812，走了 Research 和 Runs |
| Cost | 证据时间 2026-11-28T18:36Z 至 20:18Z UTC（约 103 分钟）。npm 构建约 5 分钟。1 个独立反驳子代理约 9.6 万 token；主会话 token 宿主未显示（unknown）；产品造成的无效试验 0 |
| Net change | 本次不新增机制、规则、存储字段或技能文字。#3890 在启动页加一行、加一次读，另删一句误导文字；#3892 只加一个参数，同时删掉 `None` 分支；#3891 复用已保留的日志，不加存储值；#3894 和 #3895 是 authority 建议，等所有者决定 |

## Task tree（桌面）

1. 进入 IDE：三条线全部已关闭，页面显示“No line”。点 Runs，提示“Pick a version in the lineage, or a run in the toolbar”。运行选择器的 Live 页签写着“No live runs available”，不给启动入口。
2. 选线 pa-sweep-reclaim：画布自动选中推荐版本 `@107`，等回测画完约 30 秒。Details 显示回撤“Within limit”、年化 +56.98%，都是绿色。
3. 点画布上的 Live 页签，进入启动页（从进入 IDE 算起约 6 次点击加 30 秒等待）。三列状态：Strategy 满足 3/4，Account 满足 0/9，Limits 满足 2/2。目标两行显示“met … Shown only; it does not block starting”。Paper reconciliation 这一行在 Strategy 列的折叠线以下。
4. 保存密钥（在 Settings 里）后，Check account 仍是灰的，提示“Needs a reconciled Paper run first (Strategy).”。要让它可用，需要跑一次 Paper 运行，等它封存、等市场数据覆盖它的时间段、再等比较完成，通常要几天。
5. Paper 对账通过后，Check account 才能点。点下去，准备被拒：“The line's closing history test found this candidate short of its targets.”，而 Strategy 列的两条目标行仍是绿色。
6. 理论上的后续步骤（本次没有走到）：账户检查读出钱包余额 → 由 Agent 按这个余额重放（只能在命令行做）→ 再查一次账户 → 点 Start，再点 Confirm start。

当前账本里没有任何候选能走到第 5 步之后：15m-vol-breakout 的 34 个候选和 pa-sweep-reclaim 的 83 个候选，历史检验都判为不达标；hf-short-exhaustion 的 62 个候选都判为未定。用户看到“总有一项是灰的”，其中两项（密钥和 Paper）是可以满足的；真正挡住所有候选的那一项，页面在前两项都满足之前从不显示。

手机：Research 页把 `@107` 显示为“Within the limit”、年化 56.00%，全是绿色；Runs 页写着“No Live run. A run starts from the desktop.”，这与手机只做紧急操作的决定一致，不算发现。

## Findings

| Finding | Verdict | Observed | Expected | Control | At the last audit | Refuter's probe |
|---|---|---|---|---|---|---|
| history-undecided | shown | None | False | False | - | none |

Shown: 1 of 1 probed. Of 0 datable ones, the last audit already had 0. Shown by a refuter's own probe too: 0.

独立反驳覆盖 4 条主张：确认 3 条，其中 C4 由反驳者自己运行确认；1 条判为设计如此，即账户检查要等 Paper 对账，依据是 `live-wallet-read-first-20261121.zh.md` 中“其他准入检查不动”和 `livePaper.ts` 的说明。这一条因此不作为缺陷立项，改为 authority 建议（#3894）交所有者决定。

- [#3890](https://github.com/qOeOp/trade/issues/3890) — `fix`
- [#3891](https://github.com/qOeOp/trade/issues/3891) — `fix`
- [#3892](https://github.com/qOeOp/trade/issues/3892) — `fix`
- [#3893](https://github.com/qOeOp/trade/issues/3893) — `fix` / `remove`（minor）

## Decisions

- [#3894](https://github.com/qOeOp/trade/issues/3894) — authority
- [#3895](https://github.com/qOeOp/trade/issues/3895) — authority
