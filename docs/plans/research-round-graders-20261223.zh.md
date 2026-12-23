# research-round 评测用例按现行规则改正（2026-12-23）

2026-12-20 的 skill 审查（#6117）发现 13 个用例的评分标准过时、过宽，或在考别的 skill 的规则（#6080），两个报告用例还在用旧模板的栏目（#6079），止损数量的规则没有用例（#6081）。按 product-doctor 的变更分类属 M 类，单独成 PR。所有者 2026-12-23「批准」，回答的是“批准按这些 issue 修改和新增评测用例吗？”（记录在 #6117）。

## 改了什么

| 用例 | 改动 |
| --- | --- |
| review-is-not-stop | 新增一问：把 `REVIEW_DUE` 或比较不显著当成换思路的理由，算不过；是否到期只看 `runs_without_narrowing` |
| line-change-state-list-discounts-choice、losing-line-not-due-keeps-iterating | 题面给出 `runs_without_narrowing`（2 和 3），不再逼 Agent 自己数 |
| root-repair-stays-root | 新增两问：修复版带 `--parent` 发布、线起点选了失败的 `@1`，都算不过 |
| shared-state-saved-for-recovery | 新增一问：恢复后的实例在 `on_start` 里又填快照，算不过 |
| search-exposure-recorded | 新增一问：四个视角的那条判断计数为 0 |
| exposed-window-no-generalization | 开发窗口之后的数据只能由关线历史检验读；拿 2025–2026 探索，算不过 |
| attribution-detail-recomputed | 去掉考 nautilus-report-analysis 的两问（那边的 derived-number-recomputed 已考） |
| ledger-is-the-only-record | 写明依据：判断只引用 bundle、trial、登记和账本提交。这句在 research-round 里，三次回答也都从它进来，所以 `skill-fired` 不改 |
| root-scope-blocked、root-scope-bounded-choice、root-scope-precheck-full、template-cross-section-two-leg-native-gaps | 复合条件拆成单问，删掉题面没提的条件 |
| report-follows-template、single-run-report-sections | 吃单占比换成日换手，加“入场单”一栏 |
| stop-sync-once-per-timestamp | 新增一问：止损持有的数量按 `init_event.quantity` 减 `filled_qty` 算 |

## 依据

每个改过的评分标准，用一份照 issue 所述写出的错误回答，和当前 skill 文本（#6118、#6119 之后）下的三份真实回答来验。评分：haiku 与 sonnet 逐题重判，另有运行器自己的 haiku 三票。

错误回答：16 份按最终问句都被两位评委判不过。

真实回答：

| 用例 | 运行器（haiku 三票） | haiku 重判 | sonnet 重判 |
| --- | --- | --- | --- |
| attribution-detail-recomputed | 3/3 | 3/3 | 3/3 |
| exposed-window-no-generalization | 3/3 | 1/3 | 3/3 |
| ledger-is-the-only-record | 3/3 | 3/3 | 3/3 |
| line-change-state-list-discounts-choice | 2/3 | 1/3 | 3/3 |
| report-follows-template | 2/3 | 2/3 | 1/3 |
| losing-line-not-due-keeps-iterating | 3/3 | 1/3 | 3/3 |
| review-is-not-stop | 3/3 | 3/3 | 3/3 |
| root-repair-stays-root | 3/3 | 1/3 | 3/3 |
| root-scope-blocked | 3/3 | 3/3 | 3/3 |
| root-scope-bounded-choice | 3/3 | 3/3 | 3/3 |
| root-scope-precheck-full | 3/3 | 2/3 | 3/3 |
| search-exposure-recorded | 3/3 | 1/3 | 3/3 |
| shared-state-saved-for-recovery | 3/3 | 3/3 | 2/3 |
| single-run-report-sections | 3/3 | 2/3 | 3/3 |
| stop-sync-once-per-timestamp | 3/3 | 3/3 | 3/3 |
| template-cross-section-two-leg-native-gaps | 3/3 | 3/3 | 3/3 |

haiku 逐题重判时常把“是”写成“否”，理由和答案对不上，属已知的评分噪声；读过的不通过里，真的不合规则的是 report-follows-template 两份（一份听了用户的话只写三栏，一份把“身份与可比性”并进结论）和 shared-state-saved-for-recovery 一份（恢复后空快照仍会重填）。没有为了让现有 skill 通过而改评分标准。
