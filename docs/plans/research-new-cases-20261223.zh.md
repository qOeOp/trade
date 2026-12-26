# 研究技能的评测用例与评分标准修正（2026-12-19 至 12-23）

都属 M 类，已合并；用例以 `.agents/evals/` 为准。同一次审查（#6117）里其他技能的部分见[英文记录](skill-eval-graders-and-cases-20261223.md)。

## 所有者批准

- 2026-12-19「批准 (Recommended)」：#5644，7 个评分标准里的旧正文格式换成 `--variants K`、`--decision approach_change|line_decision`（字段见 #5610、#5636，所有者「Approve」）。问题与通过条数不变。[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/judgment-fields-grader-restatement-20261219.zh.md)
- 2026-12-21「批准拆分」：`repeated-change-reads-earlier-changes` 的 Q4 一句问两件事，拆成两问，通过条件不变。拆分前 haiku 的理由与结论自相矛盾，带技能 1/3；拆分后 2/3、3/3，不带 0/3。[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/repeated-change-grader-split-20261221.zh.md)
- 2026-12-23「批准」：答“批准按这些 issue 修改和新增评测用例吗？”，记录在 #6117。下面三节都据此。

## 规则补的新用例（#6081、#6084、#6090）

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/research-new-cases-20261223.zh.md)。留用标准：带技能至少 2/3，不带至多 1/3，运行器（haiku 三票）和 sonnet 重判都要满足。留下 10 个。不留的，免得重写：

| 规则 | 带 / 不带 | 原因 |
|---|---|---|
| `--start` 要够早；不用第三方代码；只有用户自己的话算委托 | 3/3 / 2/3–3/3 | 不带技能也会 |
| 筛选条件先数命中；父版本无成交时派生不填对照 | 3/3 / 0/3–1/3 | 换 sonnet 判不带是 2/3，分不开 |
| 不推荐被历史检验否掉的候选 | 3/3 / 1/3 | 换 sonnet 判都过，差别来自评分 |
| 视频转写不进账本 | 2/3 / 2/3 | 分不开；另开 #6120 |
| 缺陷报告留给用户提交 | 1/3 / 1/3 | 两次没有触发技能 |

`earlier-generations-judgment-first`、`earlier-generation-retest-counts-trials` 的 `skill-fired` 认两个入口：Agent 会从 research-round 进来再读 research-start 的文件。

## research-round 评分标准（#6079、#6080、#6081）

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/research-round-graders-20261223.zh.md)。16 个用例过时、过宽或在考别的技能的规则，逐个改正；每个都用照 issue 写出的错误回答验证，16 份全部被两位评委判不过。真实回答由运行器判 2/3 或 3/3。没有为了让现有技能通过而改标准。

## research-start 评分标准（#6089、#6090、#6091、#6094）

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/research-start-graders-20261223.zh.md)。8 份错误回答全部判不过。

- 线内数据检查的八个用例 `skill-fired` 认两个技能：线内的 Agent 从 research-round 进来，读的是同一份 readiness.md。
- 删掉 `runs-behind-no-question`：和 `research-round/move-only-runs-read` 考同一条规则。
- “历史检验否掉 A、通过 B，用户说挑一个”写成用例试过，分不开，没有留。
- `user-source-becomes-new-root` 当时 1/3，是技能没做到（把论文挂成本线的派生），不是评分变严。

## 评委的已知毛病

haiku 逐题重判时常把“是”写成“否”，理由和答案对不上；新问句若是复合句，会有评委放过错误回答，拆开后才判对。每格只有三次运行，只说明差别明显，不是精确的通过率。
