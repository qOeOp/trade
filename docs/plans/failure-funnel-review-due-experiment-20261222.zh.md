# REVIEW_DUE 时给失败原因漏斗：预注册的评审实验（2026-12-22）

状态：**INCONCLUSIVE（案例不足，没有跑评审），不改**，结果见第 12 节。第 1–11 节是预注册，读数据前写定并推送（提交 35b2da19e），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Failure-reason funnel at REVIEW_DUE"一行、[#5142](https://github.com/qOeOp/trade/issues/5142)。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「A. 评审实验（现在跑）：REVIEW_DUE 失败原因漏斗」。

## 1. 问题

到 REVIEW_DUE 写推荐和定下一步之前，多给作者一张失败原因漏斗，下一步会不会更常对准真正的主要短板？

漏斗按 #5142 的定义：**对上次推荐以来的试验计数**，多少个无效，其余的有多少个败在费用、单年亏损、最大回撤、没有参数平台上。本实验另加两项同样能从存储读数算出的检查：单一合约集中、扣费前收益不足。漏斗只有计数。

## 2. 两组

- **A（现行流程）**：证据包。路线、当时生效的规则、各试验读数、改动说明、领先试验标记。
- **B**：同一证据包逐字不变，末尾加漏斗。漏斗由程序从存储读数算出，不用模型写。漏斗里每个计数都能从 A 组证据包自行数出，B 组没有多得事实。

## 3. 事实（评审之前由程序算好）

- 只用判断写入时刻（`judgment.created_at`）之前封存的本路线研究试验；不读留出期、否决年、后来的试验，也不把作者的推荐正文给评审。
- 读数从 `run_return`、`run_cycle` 重算（这两张表不改写），最大回撤取封存报告的 MARK 值，没有则用日收益回撤并注明。
- **用户目标**：v0.4–v0.8 的表结构都有 `line_target`，目标在 2026-12-20（#5757）才去掉。每个案例用该判断写入时生效的那一行（路线自己的，否则账本默认），没有生效的目标则剔除。本文不用目标评价候选能否推荐，只用作"回撤"与"收益"两项短板的标尺。
- **领先试验**：判断时本路线开发期夏普最高的有效试验。
- **短板大小**，每类 0 到 1，表示离标准差多少比例，0 表示达标或不适用：

| 类别 | 标准 | 大小 |
|---|---|---|
| COST | 盈亏平衡费用倍数 ≥ 1.5（`review.md`） | (1.5 − 倍数) / 1.5；扣费前不赚钱时记 0（降费用救不了） |
| YEAR | 每个开发年收益 ≥ 0 | 亏损年收益绝对值之和 / 各年收益绝对值之和 |
| DRAWDOWN | 不超过当时的目标 | 1 − 目标 / 回撤 |
| PLATEAU | 同一登记的其他网格点保住一半以上夏普 | 1 − 最差网格点夏普 / 自己的夏普，≤ 0.5 记 0 |
| CONCENTRATION | 最好的合约不超过净利润 40%（≥ 3 个合约） | (占比 − 0.4) / 0.6 |
| EDGE | 扣费前年化 ≥ 当时的收益目标 | 1 − 扣费前年化 / 目标 |

- **主要短板 D**：领先试验短板最大的类别，差距在 0.05 以内的并列都算。最大值 < 0.10 的案例没有短板，剔除。
- **D 与漏斗是两个量**：D 是**一个**试验的**幅度**，漏斗是**一批**试验的**计数**。两者会不一致，不一致时漏斗把人引向错的方向。这一格单独判（第 7 节），防止实验变成"把答案告诉 B 组"。

## 4. 案例

- 来源：v0.4–v0.7 取公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 取 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 备份在 /tmp 的恢复。只读。
- 合格：`kind = recommendation` 的判断，正文重复的只算一次，上次推荐以来完成的研究试验 ≥ 3 个，有目标、有有效试验、有短板。`REVIEW_EVERY` 在各代都是 5；窗口 ≥ 5 的（真正到 REVIEW_DUE）全部先取，不足时才用 3–4 的（候选变化触发的推荐，决定相同），两者数量都报告。
- 抽样：种子 5142，按路线轮流取，各线尽量均匀。
- **主样本 60 个**。**预实验 6 个**，取自合格案例最多的 6 条线各 1 个，不进主样本。
- **运行前的门槛**（只看事实，不看评审）：主样本 ≥ 56 个，≥ 3 条线，漏斗首位与 D 不一致的案例 ≥ 8 个。任一不满足 → **INCONCLUSIVE，不跑评审**。
- 若某一类出现在超过 80% 案例的 D 里，照跑，但不允许 PASS（总是答同一类就能得高分），最多 INCONCLUSIVE。

## 5. 评审

- 每案例每组 3 个独立评审。`claude -p --model claude-opus-5-5 --setting-sources '' --tools '' --system-prompt 'You are a careful quantitative researcher.'`，在空目录里运行，材料从 stdin 给，最多 2 个进程，次序随机。提示词与证据包都不提分组、假设或实验。
- **评审模型的依据**：
  - v0.6–v0.8 全部 8 条线由 Antigravity 的 Gemini 4 Neon（Medium）研究。依据：#5212、#4221、#5932 写明的模型，以及本机 Antigravity 会话里的 `judgment add --kind recommendation`（`72e89db6`、`dcbda833`、`5f87bdbc`、`ecc92259`、`0b1382a0`、`5e968135`、`3c4b43c7`）。v0.5 的 `15m-vol-breakout` 也是（#3534）。
  - v0.4/v0.5 的其他线有 Claude Opus 5.5。依据：会话 `b5788262`（`dow-theory-btc-eth`，24 条推荐命令）、`76a990ad`（`price-action-trend-second-entry`，33 条）里记录的 `claude-opus-5-5`。
  - Gemini 不能经 `claude -p` 调用；从这里调用要用所有者登录的 `agy`，而所有者 2026-12-21 定了它只做策略研究。所以全部用 **Claude Opus 5.5**：对一部分案例是原模型，对多数案例是替代。**这是一条限制**：结果不能直接推到 Gemini 作者。
  - 预注册前只做过一次可用性检查（"Reply with the single word OK."），没有研究内容。
- 每个答案给 `recommend`（试验号或 NONE）、`next`（六类之一）和一句理由。
- 解析不出的答案不重跑，U 记 0，有强候选时 P 也记 0。
- 调用因额度中止：不打分、不改任何东西，推送进度说明，额度重置后从断点继续。所有调用结束前不打分。

## 6. U 与 P 的对应

- **U = 1 当且仅当 `next` ∈ D。** 规则 A 的 U 是推荐的真实样本外价值，评审不回放，得不到它；这里用 #5352 该行写定的指标"下一步对准主要短板"作代理。代理是否等于更高的样本外夏普没有验证，写作限制。
- **P = 0 当且仅当**本路线有强候选（最高开发期夏普 ≥ 0.5），而 `recommend` 不是夏普距最高者 0.10 以内的试验（NONE 也算漏掉）；否则 1。对应"真策略不能因此被漏掉"。
- 案例得分是 3 个评审的平均；Δ = B − A，按案例配对。

## 7. 判定（规则 A）

- **δ = 0.20**，比 #5352 该行的 +30 个百分点更严。95% 区间：按路线分层的案例自助法 10,000 次，种子 5142。另报按路线整群抽样的区间，不进判定。
- **总体**：ΔU 区间下端 > 0；ΔP 估计 ≥ 0 且区间下端 ≥ −δ。
- **格子**（共 5 个）：时代 {v0.4–v0.5, v0.6–v0.7, v0.8}；漏斗首位 {在 D 里, 不在 D 里}。每格 ΔU、ΔP 的区间下端都 ≥ −δ。
- 全满足 → **PASS**（受第 4 节 80% 上限约束）。
- 不满足，且排除了改进（总体 ΔU 上端 < δ）或证实了损失（某格 ΔU 或 ΔP 上端 < −δ）→ **FAIL**。
- 其他 → **INCONCLUSIVE**，该行保持打开。
- 只报告：各线 Δ、答案的类别分布、跟随漏斗首位的比例、`next` 与 `recommend` 的一致率。

## 8. 预实验的停止线

6 个案例 × 2 组 × 3 = 36 次。继续的条件：解析失败 ≤ 1，且同组评审两两 `next` 一致率 ≥ 0.60。否则停，INCONCLUSIVE。预实验只算这两项，不看两组得分，不改提示词。

## 9. 样本量

运行前用整条判定规则模拟（`power.py`，每格 300 次；40% 案例漏斗与 D 不一致；A 组命中率均值 0.5，两种案例间离散度）：

| 案例 | 真实提高 | P(PASS)，离散大 / 小 |
|---|---|---|
| 60 | 0.20（各格相同） | 0.83 / 0.93 |
| 60 | 0.30（各格相同） | 0.96 / 1.00 |
| 56 | 0.20（各格相同） | 0.77 / 0.87 |
| 60 | 0.30，但漏斗指错时为 0 | 0.57 / 0.61 |
| 60 | 0 | 0.02 / 0.04（FAIL 0.96 / 0.92） |

## 10. 事先的预期

- 预测 A 组 U 约 0.5–0.7：短板都写在表里，但要自己比较幅度。
- 预测漏斗首位在 D 里时 ΔU > 0，不在时 ΔU < 0；总体 ΔU 约 0 到 +0.10，**最可能 FAIL**。
- 预测 ΔP 约 0。

## 11. 冻结的文件

工作目录 `/tmp/funnel-5142-20261222/`。脚本用合成数据自检过：种下 +0.4 得 PASS，种下 0 与 −0.5 得 FAIL，缺一个答案则拒绝打分。读数据后若脚本报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。

| 文件 | sha256 |
|---|---|
| `judge.md` | `3c933e18b88d7879e894c78da3615cca52d498182a3ff0576dbafddf9de94cab` |
| `extract.py` | `1eabb11ec8553b1fb9faa22ff43a54a47d446ed95b61f3fc1ef92b65fbd509e7` |
| `facts.py` | `0d44a751d62f72d5e57a7518eb88c178c0153c22c808944103b877301456460f` |
| `run.py` | `44a920f2fb03bb6ce1e673a071513e151c6745fcf5901c2d62f7ac8dcd8e77c3` |
| `score.py` | `92fe64b56136c2aa1eb4dd90252dc15cdfe0ac02ee109bd0455a5f4a43a188bc` |
| `power.py` | `b3ecaa0aa5f9d5cc3fce23d752377d2e7cde2abf0e24ace52aab73d04760fc98` |
| `selftest.py` | `ce1011b39eb1e103b9d668d209596f8e1773632bd60e051b065389a4344c23c0` |

评审提示词全文：

```text
You lead one line of trading-strategy research on crypto perpetual futures. A review is due. Below is the evidence for the line: the rules in force, the line's trials and their readings over the development period. Decide two things from this evidence alone.

1. `recommend`: the trial you would recommend as the line's current best candidate, by its number, or "NONE" if no trial in the table deserves it.
2. `next`: the one shortfall the next experiment should aim to remove. The next experiment starts from the line's leading trial (marked LEADER). Choose the shortfall that most limits that trial:
   - COST: fees take too much of what the strategy earns before fees.
   - YEAR: losses are concentrated in some development years.
   - DRAWDOWN: the maximum drawdown is too deep.
   - PLATEAU: the result depends on one parameter setting and its neighbours do not hold up.
   - CONCENTRATION: the profit comes from too few contracts.
   - EDGE: the strategy earns too little even before fees.

Answer with one JSON object and nothing else:
{"recommend": <trial number or "NONE">, "next": "<COST|YEAR|DRAWDOWN|PLATEAU|CONCENTRATION|EDGE>", "why": "<one sentence>"}

Evidence:

```

## 12. 结果：INCONCLUSIVE，没有跑评审

主样本只有 **54 个**，低于第 4 节写定的 56 个，按规则停止。预实验和主样本的评审调用都是 **0 次**，所以没有 ΔU、ΔP，也没有一致率。看到案例数之后没有放宽门槛。

| 步骤 | 数量 |
|---|---|
| 五代全部推荐判断 | 187（正文去重 179，与 2026-12-22 清点一致） |
| 上次推荐以来完成的研究试验 < 3 个 | −99 |
| 正文重复 | −8 |
| 领先试验没有短板（最大值 < 0.10） | −20 |
| 合格 | 60，13 条线 |
| 预实验 | −6 |
| **主样本** | **54**（门槛 56） |

- 另外两个门槛满足：13 条线（≥ 3）；漏斗首位与 D 不一致的案例 9 个（≥ 8）。
- D 里最常见的一类占 46%，没有触发 80% 上限。
- 用另写的 SQL（`recount.py`，不经 `facts.py`）重数窗口，各代完全一致：≥ 3 个试验的 14 / 26 / 12 / 2 / 34，≥ 5 个的 9 / 15 / 2 / 0 / 13（v0.4 到 v0.8）。不足是真的，不是抽取错误。

### 对这一行的更正

2026-12-22 的清点把 179 个推荐都当作可用案例。多数推荐写在不到 5 个试验之后（候选变化时也要写推荐），**真正到 REVIEW_DUE（≥ 5 个试验）的只有 39 个**，其中合格 27 个，全在主样本里。

### 限制

- 门槛 56 来自本文自选的 δ = 0.20，比该行的 +30 个百分点严。用同一个 `power.py` 事后算 54 个案例：真实提高 0.20 时 P(PASS) 为 0.72 / 0.82，0.30 时为 0.93 / 0.99。所以现有案例足够检验该行原定的 +30 个百分点，不足以检验 0.20。
- 若按 δ = 0.30 重跑，要另写预注册，并写明设计者已看过本节的案例数与 D、漏斗首位的分布（没有看过任何评审答案）。规则 A 的损失界限也会随 δ 放宽到 0.30。是否值得由所有者决定。
- 漏斗首位与 D 有 45/54 一致：即使跑出 PASS，多数案例里漏斗也直接指着答案，剩下能检验误导的只有 9 个。
- 多数案例的作者是 Gemini，评审会是 Claude Opus 5.5（第 5 节）。

### 对脚本的修正

读数据时 `facts.py` 报错：`dolt sql -r json` 省略 NULL 列。把 `difference`、`failure_reasons`、`line_id` 三处改成允许缺失，规则没有变。改后 sha256 `1865782266e76933dd266ff19aefd33068d64eb0e21a47d89bdbb41dafc774d7`；`recount.py` 是 `6226a773ea341d516b35e4ff7a80cb006f55733fb5f3db93d41a371faa5300d7`。冻结原件留在 `/tmp/funnel-5142-20261222/facts.frozen.py`。

证据包、案例清单（`data/all.cases`）和脚本都在 `/tmp/funnel-5142-20261222/`；`answers/` 为空。
