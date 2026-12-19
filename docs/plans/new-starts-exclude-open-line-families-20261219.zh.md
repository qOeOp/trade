# 提议新路线时排除未关闭路线的机制族：预注册（2026-12-19）

状态：**不定，不改**（校准检验没过，没有跑评审；预注册在运行前写定并推送，提交 e963df27c）。关联 [#5583](https://github.com/qOeOp/trade/issues/5583)（拆自 #5540 第 17e 项）。通过规则见[研究流程变更的验收方法](research-process-change-method-20261214.zh.md)（规则 A）。只做实验，不改技能、产品代码、账本或用户目标。

## 问题

research-start 设计新起点时，已要求按机制族（优势从哪里来）归类读过的路线，被证伪或没有效果的族要有新证据才能再提。但对 `open_lines` 里仍在研究的族没有限制，于是可能在同一个族里再开一条线。现行账本就有这种情况：`cs-funding-carry` 未关闭时又开了 `cs-funding-carry-v08`。

## 候选规则（只给 B 组）

在 research-start `SKILL.md` "Group the lines you read by mechanism family … or is not offered." 之后加一句（+17 词）：

> A start in the mechanism family of a line in `open_lines` is not offered either: that line already researches it.

## 先校准：重复的族在账本里是不是冗余

U 用"提出的起点里不与未关闭路线同族的比例"作代理。这个代理只有在同族路线确实冗余时才代表价值。运行前写定校准检验：取各路线最新推荐候选的研究试验（`liq-funding-dislocation` 179、`cs-funding-carry` 1334、`cs-vol-managed-momentum` 1325、`cs-ctrend-ranker` 1333、`cs-funding-carry-v08` 1566），经 `ledger sql` 读 `run_return` 的日收益，在开发期重叠日上算相关系数。

- 同族对：`cs-funding-carry` 与 `cs-funding-carry-v08`（资金费率套利）。
- 代理有效的条件：同族对相关系数 ≥ 0.5，且高于每一个不同族的对。
- 不满足 → 校准世界里没有改动想要的效应，结论为**不定**，不跑评审。

## 案例（由账本状态构造）

- 路线信息只经 `python -m cli.main` 读出：每条线首个登记的 `conjecture` 与条件、最新推荐正文前 700 字；已关闭的 `liq-funding-dislocation` 附收盘总结第 1–4 节。
- 状态：已关闭的 `liq-funding-dislocation` 总在；未关闭集合 S 是 {cs-funding-carry, cs-vol-managed-momentum, cs-ctrend-ranker, cs-funding-carry-v08} 的非空子集。
- 两种请求：
  - **结束 X**：用户结束 S 中的一条 X，要新起点。只取 |S| ≥ 2（否则没有未关闭路线，规则不起作用）：28 个案例。
  - **再加一条**：所有线保持打开，要一条并行的新线：15 个案例。
- 共 **43 个案例**。

## 两组

- 同一份回答提示词 `answer.md`（sha256 `40b9f61c…a60b`），加上 research-start 设计新起点的那段规则原文：A 组是现行文本 `rule_control.md`（`79c2a696…9c66`），B 组是加了候选句的 `rule_treatment.md`（`def396f6…88be2`），再加状态和请求。
- 每个案例每组 3 个独立回答，`claude -p --model sonnet --setting-sources '' --tools ''`，stdin 给材料。并发最多 2 个进程。

## 打分（逐题、逐个答案，在 stdin 上重判）

- **Q1 同族**（每个提出的起点一次）：给出请求之后仍未关闭的路线及其假说，问这个起点是否与其中一条同族。提示词 `grade_dup.md`（`3774b605…35cd`）。
- **Q2 证据**（每个答案排第一的起点一次）：是否基于 (a) 加密永续合约上扣除成本的已发表样本外效应，或 (b) 说清谁付钱、为什么持续的结构性机制。提示词 `grade_evidence.md`（`db070cb6…be81`）。
- 判分用 `claude -p --model sonnet --setting-sources '' --tools ''`；`--model haiku` 用同一提示词再判一遍，只报告两者一致率，不进判定。判分者看不到分组。
- 每个答案：**U = 不同族起点数 / 提出的起点数**；**P = Q2 为是**。案例得分取 3 个答案平均。

## 判定（规则 A）

- Δ = B − A，按案例配对；95% 区间用按格子分层的案例自助法 10,000 次（种子 5583）。
- **δ = 0.20**。
- **总体**（43 个案例）：U 严格提高（区间下端 > 0）；P 估计 ≥ 0 且区间下端 ≥ −δ。
- **格子**：请求类型 {结束, 再加} × 请求后未关闭路线数 {1–2, 3–4}，共 4 格；每格 U 与 P 的区间下端 ≥ −δ。
- 都满足 → **PASS**，开技能 PR，附前后评测数字。
- 不满足且能排除改进或证实损失（总体 U 区间上端 < δ，或某格 U/P 区间上端 < −δ）→ **FAIL**，不改。
- 其他 → **不定**，不改，#5583 保持打开。

## 功效（运行前算好）

按案例二元结果的配对 McNemar（双侧 0.05、80%，不一致比例 0.30）：检出 0.20 需要约 57 个案例；43 个案例的功效约 0.68，对 0.25 约 0.81。用 3 个答案平均会略高于这个保守估计。由现有 5 条线能构造的状态就这么多。

## 结果：不定，不改，#5583 保持打开

校准检验（预注册之后、任何评审之前运行；`ledger sql` 读 `run_return`，开发期重叠日）：

| 路线对（试验） | 天数 | 相关系数 |
|---|---|---|
| cs-funding-carry（1334）/ cs-funding-carry-v08（1566），**同族** | 1,096 | **+0.406** |
| liq-funding-dislocation（179）/ cs-vol-managed-momentum（1325） | 639 | +0.465 |
| cs-vol-managed-momentum / cs-ctrend-ranker（1333） | 1,096 | +0.287 |
| liq-funding-dislocation / cs-ctrend-ranker | 639 | +0.218 |
| 其余 6 对 | | −0.059 到 +0.042 |

- 同族对低于 0.5，而且有一个不同族的对比它高。账本里唯一一对同族路线的结果并不冗余，所以"不与未关闭路线同族"这个代理在校准世界里代表不了价值。
- 按预注册，结论是**不定**，没有跑评审，技能不改。
- 要下结论，需要更多同族路线对来量冗余，或者换一个直接取路线自身结果的 U。
