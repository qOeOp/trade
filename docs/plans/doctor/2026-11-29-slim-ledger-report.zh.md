# 2026-11-29 瘦身主题审计（ledger、report）

| Item | Value |
|---|---|
| Sessions | 没有指定的研究会话，这是一次整体主题审计。<br>**主题：** slim，由用户在 2026-11-29 指定（「全模块slim」），不是按信号选出来的。<br>**信号：**<br>• `doctor.py scan --days 14`：`ledger` 修复 26 次，`report` 修复 27 次。<br>• `fixed_files` 里有 `report/history.py`（11 次）、`ledger/lines.py`（10 次）、`report/graph.py`（6 次）、`report/status.py`（6 次）。<br>• 2026-11-15 以来净增行数：`ledger` +532、`tests/ledger` +776、`report` +263、`tests/report` +272。<br>**没做的：**<br>• 其他模块，由同时进行的其他审计负责。<br>• Friction 和 Find 两个主题。 |
| Audit session | Claude Code，claude-opus-5-5，worktree `silly-einstein-72aee8`。<br>本会话之后还写了这几个 issue 的修复 PR 和本记录的 PR。 |
| Checkout / ledger | 判定基于 `a7842a29f`。复核时 `origin/main` 已到 `95eb5878a`，涉及的文件里只有 `ledger/service.py` 和它的测试有变动。<br>没有碰活动账本和活动市场。删除和变异都在 `git archive` 出的临时副本上跑，Dolt 只用测试自带的临时服务。 |
| Coverage | **报告标题：** `# Partial themed audit: slim`。<br>**范围：** 视角 structure、size、value、governance、checks；对象 ledger、report、tests/ledger、tests/report。<br>**Not exercised：** nothing listed。<br>**覆盖表：**<br>• 41 行 examined。<br>• 反驳者的变异组整组跑全量测试，行状态是 failed：变异体被抓到，退出码本来就不为 0。<br>• 29 条候选副本的质量检查也是 failed。那组删除已经被推翻，最后保留的 10 条另做了检查（`tests/ledger:confirmed-ten-removed-plus-reasons`，exit 0）。<br>**Not examined，共 14 行：**<br>• v0.5 迁移的前提是否还成立：要看主机或 DoltHub，够不到。<br>• 43 个 `ledger` 函数没有任何 `tests/ledger` 测试执行，没有做变异。<br>• 存活的变异体没有拿其他测试包去跑。<br>• `report` 里约 70 条零捕获的测试只判断了 13 条。<br>• `history.py` 判定的重述（属于 authority）没有运行。<br>• graph 给 IDE 改名的那一层没有运行。<br>**不在任何审计范围内：** 真实账户上的交易，以及对发布主机的变更。 |
| Cost | 证据时间 2026-11-28T15:51Z 至 21:20Z（主机时钟，UTC），约 329 分钟。<br>6 个子代理共约 150 万 token；主会话的 token 宿主没有显示（unknown）。<br>产品造成的无效试验 0 次。 |
| Net change | 不新增机制、规则、存储字段或技能文字。<br>• #3897：产品 −25 行，测试 −95 行。其中两条写入协议测试（−27 行）要等用户授权，修复 PR 先删其余 8 条。<br>• #3898：Sharpe 从两种定义合成一种，年化收益从两处计算合成一处，删掉两条测试；产品 +1 行，测试 −10 行。<br>净增为正的只有 #3898 的产品那 +1 行：它是把两个不一致的数合成一个，不是为了删行数。 |

## Findings

| Finding | Verdict | Observed | Expected | Control | At the last audit | Refuter's probe |
|---|---|---|---|---|---|---|
| report-two_sharpes | shown | 3.6058075935880236 | 3.9579085436679855 | None | - | shown |
| report-two_annuals | indiscriminate | 17.140136790777 | 14.296880634667 | 17.140136790777 | - | indiscriminate |
| lg-onto-main-transition-only | indiscriminate | False | False | True | - | none |
| lg-onto-main-transition-only-2 | absent | False | False | True | - | none |

Shown: 1 of 4 probed. Of 0 datable ones, the last audit already had 0. Shown by a refuter's own probe too: 1.

独立反驳的结果：
- tests/ledger 的 29 条删除主张：推翻 16 条（反驳者自己写的变异体里，都有只靠这条测试才能抓到的），未决 2 条，确认 10 条。
- tests/report 的 2 条删除主张：都确认。
- 失败原因目录只留代码集合：确认。
- ISOLATION_BREACH 路径检查：确认是同一个条件，而且写了三份。合并后净增 +2 行，又涉及拒绝，所以不提议。

问题清单：
- [#3897](https://github.com/qOeOp/trade/issues/3897) — `remove`。其中两条写入协议测试属于 authority。
- [#3898](https://github.com/qOeOp/trade/issues/3898) — `remove`，其中包含一处重述（统一为一种 Sharpe 定义）。

## Removal list

| Mechanism | Risk it guards | Covered by | Sessions show | Proposal |
|---|---|---|---|---|
| `ledger/problems.py` `REASONS` 的含义文字 | 失败原因代码拼错 | 改成代码集合后照样抛 `KeyError` | 除了自身测试，没有读者 | 改成 frozenset（#3897） |
| tests/ledger 8 条测试 | 见 #3897 | 反驳者的每个变异体都被别的测试抓到 | — | 删除（#3897） |
| tests/ledger 2 条写入协议测试 | 写入协议（属于记录安全） | 同上 | — | 等用户授权（#3897） |
| `single()` 的对数收益 Sharpe | 无 | 头部的 `sharpe_365` | 没有读者；与头部数值不一致 | 合成一种（#3898） |
| `annual_return_interval` 自带的年化收益点值 | 无 | 头部的 `annual_return` | 没有读者 | 删除（#3898） |
| tests/report 2 条测试 | 见 #3898 | 反驳者的变异体都被别的测试抓到 | — | 删除（#3898） |
| v0.5 → `main` 一次性迁移（`ledger/publish.py`、`ledger/replica.py`） | 还没迁移的主机 | 无 | 前提没能检查 | 按设计保留到 0.6，与 #3843 一致 |

## Decisions

- #3897：删除 `test_a_write_is_one_commit_and_a_retry_returns_the_original` 和 `test_a_trial_inside_the_callers_write_lands_with_it` 需要用户授权。
