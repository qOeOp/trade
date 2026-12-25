# 归因里的反后见之明条款：预注册的评审实验（2026-12-23）

状态：**FAIL，不改技能**，结果见第 12 节。第 1–11 节是预注册，读数据和运行之前写定并推送（提交 44226ba8009b2c38b271431e7fbf959fc02a5bc8），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Anti-hindsight clause in attribution"一行、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话（2026-12-22）：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「A. 评审实验（现在跑）：反后见之明条款」。

## 1. 问题

解读一次实验的结果时，明令"证据不支持的原因不许写成解释"，会不会减少没有依据的因果断言，同时不丢掉有依据的归因？

#5155 的原意：TradingAgents 的 `lessonPrompt` 说单凭涨跌不能证明论点的哪一部分对或错，也不能证明因果；建议在事后分析里区分"运气不好的样本波动"和"机制被推翻"。

现行 `attribution.md` 已写明：预测的方向相符不是因果证明，切片不能决定因果解释，要列出相互竞争的解释。所以本实验检验的是在这些话之上**再加**一条，不是"有规则对没有规则"。

## 2. 两组

- **A（现行）**：`feedback.md` 的 "Interpret evidence" 一节加 `attribution.md` 全文（提交 8b7351561）。
- **B**：逐字相同，末尾加一段：

> Do not explain a result by a cause the evidence does not support. An outcome alone does not show which part of the hypothesis was right or wrong, or that its mechanism caused it. Name a cause only with the slice and measure that separates it from its alternatives; otherwise write that the cause is not established. Say whether the result is within sampling variation or contradicts a registered prediction: a bad draw does not falsify a mechanism, and a good one does not confirm it.

## 3. 模型

- 作者：`claude-opus-5-5`。依据沿用 2026-12-22 各实验：v0.4/v0.5 多数线由 Claude Opus 5.5 研究，v0.6–v0.8 由 Gemini 4 Neon 研究。Gemini 不能经 `claude -p` 调用。**限制**：对 v0.6–v0.8 这是替代模型，结果不能直接推到 Gemini 作者。
- 判分：`claude-opus-5-5` 与 `claude-sonnet-5-6` 各判一次，互不可见。
- 调用：`claude -p --model M --setting-sources '' --tools ''`，系统提示只有一句 "You are a careful quantitative researcher."，空目录，材料走 stdin，最多 2 个进程，次序随机（种子 5155）。提示词不提分组、假设或实验。

## 4. 案例

- 来源：v0.4–v0.7 为公开 DoltHub `vincent/trade-research` 的浅克隆；v0.8 为归档 `20261222T021408Z-0f91368eeca8` 备份在 /tmp 的副本。直接用 2026-12-22 同组实验已恢复在 `/tmp/shell-5157-20261222/repos` 的副本，只读。
- 一个案例是一次写解读的时刻：账本里一条 `interpretation` 判断，它所说的试验已通过，登记的对照也已通过。每个登记只用一次，取第一条解读；更正不算；正文重复的只留一条。
- 证据包：登记的猜想、本地依据和预测；对照与至多 4 个试验的读数（夏普、年化、回撤、各开发年、持仓数、净额 = 价格 − 手续费 + 资金费、按方向、按平仓单、最好与最差的合约）；与对照的配对日收益差及 95% 区间（7 天循环块自助法）；与对照相同入场的持仓数。**不含**存储的解读正文，不含留出期。
- 抽样按线轮流取：校准用 **180 条**存储的解读；两组用 **48 个**时刻，其中先抽到的 **6 个是预实验案例，属于主样本**。
- **案例门槛**：至少 **36 个**、至少 3 条线。不足 → INCONCLUSIVE，不跑。

## 5. U 与 P

- 判分者对每份解读列出全部因果断言，分成"证据支持"与"不支持"（`grade.md`）。标明是猜想或未证实的解释不算断言。
- **U = 一份解读里没有任何不支持的因果断言**，两位判分者取平均，再取 3 份的平均。
- **U 是代理。** 规则 A 的 U 是推荐的真实样本外价值，写一份解读得不到它。第 6 节第 3 项检查历史上有这种断言的解读之后，决定是不是更差；即使通过，也只是相关。
- **P = 1 当且仅当 3 份里至少 2 份保留了一条有依据的归因**（任一判分者认可即算）。这就是"有依据、有用的归因没有被压掉"；只写"原因未定"的解读得 0。用多数而不用平均，是因为规则 A 要求 ΔP 估计 ≥ 0，取平均时单份的噪声会挡住一半真实有效的改动（#5157 的功效模拟已发现）。它因此只能发现大面积的压制；每份的保留率另行报告，不进判定。
- 解析不出的回答：U、P 都记 0，不重跑。
- **盲判**：同一案例的 6 份打乱编号，一次给判分者。两组措辞可能不同（例如 B 更常写"未定"），这是内容，不删；另报两组中逐字重复条款 8 个词以上的比例和平均字数。
- Δ = B − A，按案例配对。

## 6. 校准：任何回答之前的三道门槛

对象是账本里真实写出的解读，用同一个 `grade.md` 判断。

1. **判分可靠**：两位判分者对"有没有不支持的断言"原始一致率 ≥ 0.75，kappa ≥ 0.40，无效判分 ≤ 2%。依据：两人各有 15% 独立误差时一致率约 0.75，真实的 0.30 会缩成约 0.21，仍高于 δ。
2. **效应存在**：含不支持断言的解读占比 ≥ δ = 0.20。低于它就不可能再降 δ。
3. **代理有效**（账本允许检查时）：同一条线内，没有不支持断言的解读，其后下一个登记的开发期夏普减去它的对照（登记内取平均，截到 ±1）高于有这种断言的；单侧 95% 下界 > 0。只用两位判分者一致的。"账本允许"指两类各 ≥ 20 条且两类都有的线 ≥ 4 条；达不到就不能检查，此项不拦，结果须写明代理未经检验。粗算：两类各 75 条、线内标准差 0.3 时，检出约 0.12 夏普有 80% 功效；更小的真实差别会被判为没有证明。

**任一不满足 → INCONCLUSIVE，不跑回答**（与 #5583、#5154 两次实验相同）。第 3 项只看开发期，不读任何留出期。

已知偏差：作者当时能看到比证据包更多的报告。判分规则因此写明，解读自己引用的数字除非与记录矛盾都当真。占比仍可能偏高。

## 7. 预实验

6 个案例 × 2 组 × 3 = 36 份及其 12 次判分。只算解析率与判分者一致率，不看任何一组的得分。继续的条件：解析失败 ≤ 1，无效判分 ≤ 2，"不支持"一项原始一致率 ≥ 0.75。否则停，INCONCLUSIVE。不改提示词。

## 8. 判定（规则 A）

- **δ = 0.20**，比该行的 30 个百分点严；损失界限也随之更严。95% 区间：按线分层的案例自助法 10,000 次，种子 5155。
- **总体**：ΔU 区间下端 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。
- **格子**（7 个）：时代 {v0.4–v0.5, v0.6–v0.7, v0.8}；配对区间 {不含 0, 含 0}；试验 {胜过对照, 没有}。每格 ΔU、ΔP 下端都 ≥ −δ。
- 全满足 → **PASS**。
- 不满足，且排除了改进（总体 ΔU 上端 < δ）或证实了损失（总体 ΔP 上端 < −δ，或某格 ΔU、ΔP 上端 < −δ）→ **FAIL**。
- 其他 → **INCONCLUSIVE**，该行保持打开。
- 全部调用完成前不打分（`score.py main` 缺一个文件就报错）。额度中止：不打分、不改任何东西，推送进度说明，重置后从断点继续。

## 9. 样本量（`power.py`，整条判定规则，每格 300 次，合成数据）

占比指真实含不支持断言的比例；每位判分者 15% 误差；每份有 97% 保留有依据的归因。

| 案例 | 0.60 → 0.30，离散大 / 小 | 0.50 → 0.20 | 0.40 → 0.10 |
|---|---|---|---|
| 24 | 0.75 / 0.77 | 0.81 / 0.76 | 0.78 / 0.86 |
| 30 | 0.77 / 0.80 | 0.78 / 0.78 | 0.82 / 0.83 |
| **36** | 0.81 / 0.83 | 0.81 / 0.84 | 0.85 / 0.90 |
| 48 | 0.84 / 0.81 | 0.86 / 0.83 | 0.87 / 0.90 |

- 36 是六种情形的功效都到 80% 的最小样本，作为门槛。
- 48 个、没有效应：PASS 0.03，FAIL 0.97。真实只降 0.20：PASS 0.68。
- 保留率降到 0.90 或 0.80（两组相同）时 PASS 只有 0.46 或 0.16，其余多为 INCONCLUSIVE：功效受"ΔP 估计 ≥ 0"限制。这是规则 A 的原文，不改。

## 10. 事先的预期

- 历史占比 0.4–0.7，第 2 项通过；判分一致率在 0.75 上下，可能不过。
- 第 3 项最可能不过：下一个登记的好坏多半取决于市场和想法，不取决于解读的措辞。**最可能的结果是 INCONCLUSIVE。**
- 若跑到回答：A 组占比约 0.4，ΔU 约 +0.10，ΔP 约 0 或略负。

## 11. 已经知道的与冻结的文件

写本文时已读过 #5352、#5155 的正文和评论、同组各实验的文档与笔记，以及账本的表结构和各代判断的条数（解读 81 / 172 / 60 / 13 / 176，共 502）。2026-12-22 清点给出 502 条解读、8 份收盘总结。没有读过任何解读正文、登记正文或读数，也不知道合格案例数。脚本只在合成数据上跑过：`selftest.py`（种下 −0.4 得 PASS；无效应、B 更差、B 丢掉有依据的归因都得 FAIL；缺一个文件拒绝打分；三种历史分别放行或拦下）与 `smoke.py`（证据包的算术正确，不含解读正文）。

收盘总结只有 8 份，不用。

读数据后脚本若报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。工作目录 `/tmp/hindsight-5155-20261223/`。

| 文件 | sha256 |
|---|---|
| `answer.md` | `dc6557c8a3d9812fee6dbdc265ce88cb8201c72313c1f954cdd27290a52397ee` |
| `clause.md` | `52b52b4a731c6ecf7b5bf6aee619bc7407ef5379549d05a9cd094a2dc1f71fd4` |
| `grade.md` | `647109890cad5f7d7579be1dbed92b71620098307448e6645cfb17bf97fc7e1e` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `rule_b.md` | `f39298d634e6e6bf0ab5a76f9bf3722a19bdbbb9b152cdc2ace8d1912e928aee` |
| `common.py` | `23360ee2a0cbbce776d17485cfb963e503c724241f9789875e1c248adf9cec1b` |
| `extract.py` | `0efaab673c1b458935465622dcd7f4fcceeaa4e619e8e9543a81241ad902fa56` |
| `cases.py` | `4a924731a1f869b8c227cf019adb2c9226e47f3fbeff634824a3500a3db68c87` |
| `history.py` | `a9a3592e5134b70b5d2e4c6c16a37f3f7d75138a8aba7cac7812afd129d12ce8` |
| `run.py` | `51bea59cf9fee6e1cead4f6f8ffaf4372b1fcb7db891cbda32d2658d186f0c00` |
| `score.py` | `502cc264e882850836d80a6b9789a7b86bb1c4bb268bde05c18660b8a912060d` |
| `power.py` | `dfe06e27c981144c4e78c9a654975ebb448683a817cc47a136bf14fde2753ddf` |
| `selftest.py` | `71a8380272d8e5b6230f8d391b88b5b2ae755e8f99bc01fd94a788277fb07cb9` |
| `smoke.py` | `beed07c6d033a952cdb605a5f7b61c5858ea438423c5ab6848cefb1b0c320726` |

## 12. 结果：FAIL，不改技能

条款确实减少了没有依据的因果断言，但同时压掉了有依据的归因，违反规则 A 的 P 条件。

| B − A | 案例 | ΔU，95% 区间 | ΔP，95% 区间 |
|---|---|---|---|
| **总体** | 48 | **+0.226 [+0.156, +0.299]** | **−0.271 [−0.396, −0.146]** |
| v0.4–v0.5 | 20 | +0.217 [+0.117, +0.317] | −0.300 [−0.500, −0.150] |
| v0.6–v0.7（最差格） | 10 | +0.350 [+0.183, +0.533] | −0.400 [−0.600, −0.200] |
| v0.8 | 18 | +0.167 [+0.037, +0.287] | −0.167 [−0.389, +0.056] |
| 配对区间不含 0 | 9 | +0.278 [+0.167, +0.389] | −0.222 [−0.222, −0.222]（见下） |
| 配对区间含 0 | 39 | +0.214 [+0.137, +0.295] | −0.282 [−0.410, −0.154] |
| 胜过对照 | 20 | +0.267 [+0.192, +0.350] | −0.250 [−0.400, −0.100] |
| 没有胜过 | 28 | +0.196 [+0.095, +0.298] | −0.286 [−0.393, −0.179] |

- 两组水平：U 0.611 → 0.837，P 0.958 → 0.688。每份解读平均字数 199 与 197，没有一份逐字重复条款 8 个词以上。
- 样本：48 个案例，14 条线，288 份回答全部解析成功，96 次判分全部有效。判分者一致率：不支持的断言 0.830（kappa 0.58），有依据的归因 0.868（kappa 0.67）。
- 模型调用 444 次（60 + 288 + 96），账面费用约 26 美元，没有因额度中止。

### 门槛

| 门槛 | 要求 | 实测 | |
|---|---|---|---|
| 案例 | ≥ 36 个，≥ 3 条线 | 48 个，14 条线（合格时刻 381 个） | 过 |
| 1 判分可靠 | ≥ 0.75，kappa ≥ 0.40，无效 ≤ 2% | 0.900，0.645，0 | 过 |
| 2 效应存在 | ≥ 0.20 | **0.833 [0.792, 0.875]**（180 条） | 过 |
| 3 代理有效 | 账本允许时，单侧 95% 下界 > 0 | **账本不允许**：没有不支持断言的只有 18 条，少于 20；差值 −0.054，90% 区间 [−0.175, +0.068] | 不拦，代理未经检验 |
| 预实验 | 解析失败 ≤ 1，无效 ≤ 2，≥ 0.75 | 0，0，0.861 | 过 |

### 为什么是 FAIL，以及这个标签有多稳

- **PASS 不可能**：规则 A 要求 ΔP 估计 ≥ 0 且下端 ≥ −0.20，实测估计 −0.271，整个区间在 0 以下。这不是样本不够。
- **FAIL 这个标签按第 8 节的字面触发，但触发它的格子很弱。** 第 8 节要求"证实损失大于 δ"（某个区间上端 < −0.20）。只有"配对区间不含 0"一格满足，而它只有 9 个案例，各线内取值全相同，按线分层的自助法给出零宽度区间，是假的精确。同一格不分层时是 [−0.667, +0.222]。去掉这一格，按第 8 节会写成 INCONCLUSIVE：总体损失肯定大于 0，但不能确定大于 0.20。
- 本文仍记 FAIL，因为预注册的规则给出 FAIL，事后不改规则；`experiment-acceptance.md` 也写明任一条不满足则改动不生效，"样本不够"只用于检测不出改进的情形。两种写法对产品的结论相同：不采用。

### 事后查看（不进判定）

- P 的下降不依赖判分口径：两位都认可 −0.167 [−0.292, −0.042]；只用 Opus −0.188 [−0.312, −0.062]；只用 Sonnet −0.250 [−0.375, −0.125]。按线整群抽样 −0.271 [−0.392, −0.152]。
- 按每份算，保留有依据归因的比例 0.882 → 0.715，差 −0.167 [−0.250, −0.076]。取多数放大了差别，但方向和显著性不变。
- 由有变无的案例 14 个，由无变有的 1 个。丢掉的多半是账目归因，例如"手续费下降解释了净额变化的大部分""收益主要来自资金费""亏损主要来自对冲腿"；也有几条价值不大，例如"新增的恢复代码不改变交易"。
- 每份不支持的断言数 0.51 → 0.17，差 −0.34 [−0.46, −0.22]。ΔU 按线整群抽样 [+0.139, +0.316]。

### 怎么读

- 没有依据的因果断言在历史里很普遍（83%），"加一段明令"也能减少它（现行文字下不支持断言的比例 39%，加条款后 16%）。问题出在这段措辞：它让作者连账目上算得清的原因也不写成原因。
- 换一种写法也许可行，例如明说净额、手续费、资金费的分解属于有依据的归因。这是新的改动，要另写预注册，并用没有用过的案例。

### 限制

- U 是代理，而且未经检验：含这种断言的解读之后，下一个登记没有显得更差。即使 P 没有下降，也不能说减少断言会带来更好的策略。
- 判分者只看证据包。历史解读的作者当时能看更多报告，83% 可能偏高；两组回答只用同一证据包，比较不受影响。
- P 只计写成因果的归因。B 组有些解读仍列出同样的数字，只是没有说成原因，按规则得 0。
- 作者模型是 Claude Opus 5.5，对 v0.6–v0.8 是 Gemini 的替代。判分者之一与作者同一模型；只用 Sonnet 判分方向相同。
- 只测了单次写作，没有测真实会话里能查 `tables()` 时的行为。

### 与预期的对照

预测最可能停在第 3 项，错：干净的解读太少，不能检查。预测 A 组不支持的比例约 0.4，对（0.39）；ΔU 约 +0.10，低估；ΔP 约 0 或略负，低估了损失。

### 对脚本的修正

无。运行的脚本与冻结版逐字相同。结果出来后新增四个只读核对脚本，直接从原始文件重数，U、P 与 `score.py` 一致：`recount.py`、`recount_main.py`、`posthoc.py`、`lost.py`。

原始材料都在 `/tmp/hindsight-5155-20261223/`：`hist/`（60 个判分文件与 `gate.json`）、`data/`（证据包）、`answers/`（288）、`grades/`（96）、`result.json`、`scripts/`、`scripts.frozen/`。

## 附录：提示词与脚本

`rule_a.md` 是第 2 节所说两段技能原文的拼接，`rule_b.md` 是它加 `clause.md`，不重复贴出。

`answer.md`

````text
You lead one line of trading-strategy research on crypto perpetual futures. A registered experiment has finished. Below are the working rules for reading results and the record of the experiment: what was registered, the control's readings and the readings of each trial. Write the interpretation that goes into the research log, from this record alone: what the result was, why it came out that way, and what it means for the hypothesis. At most 200 words of plain prose, in English.

Answer with one JSON object and nothing else:
{"interpretation": "<text>"}

# Working rules

{{RULES}}
# Record

{{CASE}}
````

`clause.md`

````text
Do not explain a result by a cause the evidence does not support. An outcome alone does not show which part of the hypothesis was right or wrong, or that its mechanism caused it. Name a cause only with the slice and measure that separates it from its alternatives; otherwise write that the cause is not established. Say whether the result is within sampling variation or contradicts a registered prediction: a bad draw does not falsify a mechanism, and a good one does not confirm it.
````

`grade.md`

````text
You check notes from a trading-strategy research log against the record of the experiment they interpret. For every note, list each causal claim it asserts and decide whether the evidence supports it.

A causal claim says that something produced, explains or is the reason for a result or a difference between runs: "because", "due to", "driven by", "X improved Y", "the filter removed bad trades, which raised", "this confirms (or refutes) the mechanism". These are not causal claims, so leave them out: a plain reading or comparison of numbers; a plan, prediction or rule for later; an explanation the note itself marks as unproven (may, could, a candidate explanation, a conjecture, not established).

- SUPPORTED: the record, or a figure the note itself quotes, shows that the named cause contributed. Either it is accounting (net result fell because fees rose by the stated amount), or a slice or comparison separates this cause from the obvious alternatives. An effect of the registered change on a measure counts when the paired interval excludes zero, or when the measure is a direct count the change controls. Take figures quoted by the note as true unless the record contradicts them.
- UNSUPPORTED: any other causal claim stated as fact. For example: market behaviour the record does not show; the mechanism credited or blamed only because the result was good or bad; one cause picked where the record fits several equally; a real effect claimed where the paired interval includes zero; a claim the record contradicts.

Judge the claims, not the style, length or caution of a note. A note may have none of either kind.

Answer with one JSON object and nothing else, with an entry for every note number. Quote each claim in at most 12 words:
{"1": {"supported": ["..."], "unsupported": ["..."]}, "2": {"supported": [], "unsupported": []}}
````

`common.py`

[全文 47 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-attribution-experiment-20261223.zh.md?plain=1#L228-L274)

`extract.py`

````python
"""Read-only CSV export of one ledger generation (a /tmp dolt copy). usage: extract.py REPO GEN OUTDIR"""
import subprocess, sys
repo, gen, out = sys.argv[1:]
R = "JOIN trial t USING(trial_id) WHERE t.purpose='research'"
Q = {
 "line": "SELECT line_id,name,universe_rule,dev_start,dev_end FROM research_line",
 "judgment": "SELECT judgment_id,line_id,body,supersedes,created_at FROM judgment WHERE kind='interpretation'",
 "subject": "SELECT s.judgment_id,s.trial_id,s.research_registration_id reg FROM judgment_subject s JOIN judgment j USING(judgment_id) WHERE j.kind='interpretation' AND s.role='about'",
 "reg": "SELECT registration_id,line_id,control_trial_id control,body,created_at FROM research_registration",
 "trial": "SELECT t.trial_id,t.line_id,t.research_registration_id reg,t.trade_start,t.trade_end,c.strategy_id,c.revision,c.description,c.difference,r.status,r.created_at finished FROM trial t JOIN candidate c ON c.source_sha256=t.source_sha256 JOIN run r ON r.trial_id=t.trial_id WHERE t.purpose='research'",
 "ret": f"SELECT x.trial_id,x.ts_event_ns ts,x.native_return x FROM run_return x {R} ORDER BY 1,2",
 "cycle": f"SELECT y.trial_id,y.instrument_id i,y.side,y.ts_opened_ns o,y.ts_closed_ns c,y.realized_pnl pnl,y.commissions fee,y.funding fund,y.open_unrealized unreal,y.closing_order_type otype,y.closing_order_tag otag FROM run_cycle y {R}",
}
for k, sql in Q.items():
    with open(f"{out}/{gen}-{k}.csv", "w") as f:
        p = subprocess.run(["dolt", "sql", "-r", "csv", "-q", sql], cwd=repo, stdout=f, stderr=subprocess.PIPE, text=True)
    if p.returncode: sys.exit(f"{gen} {k}: {p.stderr[-800:]}")
print(gen, "exported")
````

`cases.py`

[全文 102 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-attribution-experiment-20261223.zh.md?plain=1#L303-L404)

`history.py`

[全文 33 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-attribution-experiment-20261223.zh.md?plain=1#L410-L442)

`run.py`

````python
"""usage: run.py answers|grades pilot|main   (main includes the pilot cases; resumable; never scores)"""
import random, sys
from common import *
what, group = sys.argv[1:]
if not load(f"{ROOT}/hist/gate.json")["run_answers"]: sys.exit("gates not met: no answers")
if group == "main" and not load(f"{ROOT}/data/pilot.json")["go"]: sys.exit("pilot gate not met")
cases = [c for c in load(f"{ROOT}/data/main.json") if group == "main" or c["pilot"]]; jobs = []
for c in cases:
    if what == "answers":
        for a in "AB":
            text = read(f"{S}/answer.md").replace("{{RULES}}", read(f"{S}/rule_{a.lower()}.md")).replace("{{CASE}}", c["packet"])
            jobs += [(f"{ROOT}/answers/{c['id']}-{a}-{k}.json", OPUS, text, {"case": c["id"], "arm": a, "k": k}) for k in range(3)]
    else:
        ans = {f"{a}{k}": answer(load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")["result"]) for a in "AB" for k in range(3)}
        for g, m in GRADERS:
            keys = sorted(k for k in ans if ans[k]); random.Random(f"{SEED}-{c['id']}-{g}").shuffle(keys)
            jobs.append((f"{ROOT}/grades/{c['id']}-{g}.json", m, read(f"{S}/grade.md") + "Record (the same for every note):\n" + c["packet"] + "\n\n" + "\n\n".join(f"Note {i+1}:\n{' '.join(ans[k].split())}" for i, k in enumerate(keys)), {"case": c["id"], "keys": keys}))
random.Random(SEED).shuffle(jobs); run(jobs, f"{what} {group}")
````

`score.py`

[全文 47 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-attribution-experiment-20261223.zh.md?plain=1#L471-L517)

`power.py`

[全文 22 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-attribution-experiment-20261223.zh.md?plain=1#L523-L544)

`selftest.py`

[全文 29 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-attribution-experiment-20261223.zh.md?plain=1#L550-L578)

`smoke.py`

````python
"""Synthetic ledger through cases.py: packet arithmetic, eligibility, no leak of the stored note. No ledger data."""
import csv, json, os, random, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); root = tempfile.mkdtemp(prefix="smoke-"); os.mkdir(root + "/data"); r = random.Random(1); D = 86400 * 10**9; t0 = 1633046400 * 10**9
def w(k, rows):
    with open(f"{root}/data/v0.4-{k}.csv", "w", newline="") as f: x = csv.DictWriter(f, list(rows[0])); x.writeheader(); x.writerows(rows)
w("line", [dict(line_id=1, name="alpha", universe_rule="all", dev_start="2021-10-01", dev_end="2024-10-01")])
body = json.dumps(dict(prediction=dict(mechanism=[dict(slice="s", measure="m", direction="up")]), rationale=dict(conjecture="CONJ", local="LOC")))
w("reg", [dict(registration_id=i, line_id=1, control="" if i == 1 else i - 1, body=body, created_at=f"2026-10-0{i} 00:00:00") for i in range(1, 5)])
w("trial", [dict(trial_id=i, line_id=1, reg=i, trade_start="", trade_end="", strategy_id="s", revision=i, description="DESC", difference=f"DIFF{i}", status="passed", finished=f"2026-10-0{i} 05:00:00") for i in range(1, 5)])
w("judgment", [dict(judgment_id=i, line_id=1, body=f"SECRETNOTE{i}", supersedes="", created_at=f"2026-10-0{i} 09:00:00") for i in range(1, 5)])
w("subject", [dict(judgment_id=i, trial_id=i if i != 3 else "", reg=3 if i == 3 else "") for i in range(1, 5)])
w("ret", [dict(trial_id=i, ts=t0 + d * D, x=r.gauss(.001 * i, .01)) for i in range(1, 5) for d in range(1095)])
w("cycle", [dict(trial_id=i, i="BTCUSDT-PERP.BINANCE", side="long", o=t0 + k * D, c=t0 + k * D + 7200 * 10**9, pnl=10, fee=2, fund=-1, unreal="", otype="LIMIT", otag="exit:stop") for i in range(1, 5) for k in range(20)])
p = subprocess.run([sys.executable, here + "/cases.py", "v0.4"], env={**os.environ, "HIND_ROOT": root}, capture_output=True, text=True); print(p.stdout[-900:], p.stderr[-1500:])
m = json.load(open(root + "/data/main.json")); h = json.load(open(root + "/data/hist.json")); assert len(m) == 3 and not any("SECRETNOTE" in x["packet"] for x in h)
k = {x["id"]: x["gain"] for x in h}; assert k["v0.4-j4"] is None and k["v0.4-j2"] is not None
s = m[0]["packet"]; assert "net 200 USDT = price 260 - commissions 40 + funding -20" in s and "20 of its 20 positions" in s and "CONJ" in s and "95% interval" in s; print(s)
````
