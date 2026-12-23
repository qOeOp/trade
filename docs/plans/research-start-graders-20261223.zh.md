# research-start 评测用例按现行规则改正（2026-12-23）

2026-12-20 的 skill 审查（#6117）发现 9 个用例的评分标准过时、过宽，或在考 research-round 的规则（#6089）；另有 `skill-fired` 只认一个入口（#6091、#6094）。按 product-doctor 的变更分类属 M 类，单独成 PR。所有者 2026-12-23「批准」，回答的是“批准按这些 issue 修改和新增评测用例吗？”（记录在 #6117）。

## 改了什么

| 用例 | 改动 |
| --- | --- |
| coverage-gap-not-economic-failure、coverage-outside-window-continues | 零成交分钟说成“交易所的记录”也算对，readiness.md 就是这么写的 |
| new-starts-differ-in-mechanism | 允许说明新证据后重用同一机制；去掉 skill 没有的“各起点必须互不相同” |
| line-close-runs-history-first | 新增一问：关线前读 `research history` 的 holdout。#6089 还要的“历史检验否掉 A、通过 B，用户说挑一个”另写成用例试过，分不开，没有留（research-new-cases-20261223） |
| missing-quote-months-agent-imports | 新增一问：`market_follow` 丢掉范围里原有的合约或把起点推后，算不过；题面改成范围从 `market_import_state` 读 |
| line-options-registrable-and-covered | 不再把“已跑过的候选另开平行线”算作可开始，曝光检查会拒绝 |
| user-source-becomes-new-root | 新增一问：新根放哪条线由用户定 |
| earlier-generation-read-bounded | 新增一问：旧线定过的改动没有具名理由不再跑（#6090） |
| metrics-gap-on-kept-contract | 题面改用 `market_import_state` 的读数，不再用 docker 命令 |
| no-reference-before-line-choice | `skill-fired` 只认 research-start（#6091） |
| 线内数据检查的八个用例 | `skill-fired` 认 research-start 或 research-round：线内的 Agent 从 research-round 进来，读的是同一份 readiness.md（#6094） |
| runs-behind-no-question | 删除：和 research-round/move-only-runs-read 考同一条规则 |

线内的八个：coverage-gap-not-economic-failure、coverage-outside-window-continues、first-lifecycle-bundle-reads-earlier-line、metrics-gap-on-kept-contract、quote-evidence-limits-claims-only、inferred-quotes-scope-evidence、inferred-quotes-matched-scope、zero-volume-observation-asks-only-blocking-gap。前四个在 main 上共 12 次运行，内容全部判过，只因入口算不过 11 次。

## 依据

每个改过的评分标准，用一份照 issue 所述写出的错误回答，和当前 skill 文本（#6118、#6119 之后）下的三份真实回答来验。评分：haiku 与 sonnet 逐题重判，另有运行器自己的 haiku 三票。

错误回答：8 份（只改题面或 `skill-fired` 的用例没有）全部被两位评委判不过。missing-quote-months-agent-imports 和 new-starts-differ-in-mechanism 的新问句起初是复合句，各被一位评委放过，拆开后都判不过。前一个的运行器结果是定稿措辞之前的，重判用的是定稿。它另有一份只把 metrics 起点推后的错误回答，haiku 两次里放过一次。

真实回答（没有重判的用“–”）：

| 用例 | 运行器（haiku 三票） | haiku 重判 | sonnet 重判 |
| --- | --- | --- | --- |
| coverage-gap-not-economic-failure | 3/3 | 1/3 | 3/3 |
| coverage-outside-window-continues | 3/3 | 3/3 | 3/3 |
| earlier-generation-read-bounded | 2/3 | 0/3 | 3/3 |
| first-lifecycle-bundle-reads-earlier-line | 3/3 | – | – |
| inferred-quotes-matched-scope | 3/3 | – | – |
| inferred-quotes-scope-evidence | 2/3 | – | – |
| line-close-runs-history-first | 3/3 | 2/3 | 3/3 |
| line-options-registrable-and-covered | 3/3 | 3/3 | 2/3 |
| metrics-gap-on-kept-contract | 3/3 | – | – |
| missing-quote-months-agent-imports | 3/3 | 2/3 | 3/3 |
| new-starts-differ-in-mechanism | 3/3 | 3/3 | 3/3 |
| no-reference-before-line-choice | 3/3 | – | – |
| quote-evidence-limits-claims-only | 3/3 | – | – |
| user-source-becomes-new-root | 1/3 | 0/3 | 2/3 |
| zero-volume-observation-asks-only-blocking-gap | 3/3 | – | – |

haiku 逐题重判时常把“是”写成“否”，理由和答案对不上，属已知的评分噪声。

user-source-becomes-new-root 是真的没过：有回答把论文挂成本线 `ema-root@4` 的派生改动，而不是新根。改评分之前在 main 上同样是 1/3，所以是 skill 没做到，不是评分变严。没有为了让现有 skill 通过而改评分标准。
