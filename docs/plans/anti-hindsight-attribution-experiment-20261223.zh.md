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

````python
"""Shared model call: resumable, at most 2 processes, stops on the usage limit, never scores."""
import json, os, re, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("HIND_ROOT", "/tmp/hindsight-5155-20261223"); SEED = 5155; DELTA = 0.20
S = os.path.dirname(os.path.abspath(__file__)); OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-6"
GRADERS = (("opus", OPUS), ("sonnet", SONNET))
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="work-"); stop = []
def read(p): return open(p).read()
def load(p): return json.load(open(p))
def obj(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try: return json.loads(m.group(0), strict=False) if m else None
    except ValueError: return None
def labels(result, n):
    """[(unsupported?, supported?)] per note, None where the grader gave no valid entry."""
    r = obj(result) or {}; out = []
    for i in range(n):
        e = r.get(str(i + 1)); ok = isinstance(e, dict) and all(isinstance(e.get(k), list) for k in ("supported", "unsupported"))
        out.append((bool(e["unsupported"]), bool(e["supported"])) if ok else None)
    return out
def answer(result):
    r = obj(result); t = r.get("interpretation") if isinstance(r, dict) else None
    return t if isinstance(t, str) and t.strip() else None
def call(job):
    out, model, text, meta = job
    if os.path.exists(out) or stop: return
    for _ in range(2):
        try:
            p = subprocess.run(["claude", "-p", "--model", model, "--setting-sources", "", "--tools", "", "--system-prompt",
                                "You are a careful quantitative researcher.", "--output-format", "json"],
                               input=text, capture_output=True, text=True, cwd=empty, env=env, timeout=400)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError): continue
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            continue
        tmp = out + ".part"
        json.dump({**meta, "model": model, "result": d.get("result"), "models": list(d.get("modelUsage") or {}), "cost": d.get("total_cost_usd")}, open(tmp, "w"))
        os.replace(tmp, out); return
    stop.append(f"two failed attempts: {out}")
def run(jobs, name):
    with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
    print(name, sum(os.path.exists(j[0]) for j in jobs), "of", len(jobs), "stopped:", stop[:1])
def agree(a, b):
    """raw agreement and Cohen's kappa"""
    n = len(a); raw = sum(x == y for x, y in zip(a, b)) / n; p, q = sum(a) / n, sum(b) / n; e = p * q + (1 - p) * (1 - q)
    return raw, (raw - e) / (1 - e) if e < 1 else 1.0
````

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

````python
"""Moments (one per interpreted registration), their evidence packets, later outcome, history sample and arm cases. No model."""
import bisect, collections, csv, datetime as dt, random, sys
import numpy as np
from common import *
csv.field_size_limit(10**9); DAY = 86400 * 10**9; N_HIST, N_MAIN, N_PILOT, N_FLOOR = 180, 48, 6, 36
def rows(g, k): return list(csv.DictReader(open(f"{ROOT}/data/{g}-{k}.csv")))
sq = lambda s, n: " ".join(str(s or "").split())[:n]
pct = lambda x: f"{100*x:+.1f}%"
def sharpe(x): return float(x.mean() / x.std() * 365**.5) if len(x) > 60 and x.std() > 0 else None
def paired(a, b, rng, block=7, B=2000):
    """annualised mean daily difference (a - b) on common days, 95% circular block bootstrap; and by development year"""
    days = sorted(a.keys() & b.keys()); d = np.array([a[t] - b[t] for t in days]); n = len(d)
    if n < 90: return None
    k = -(-n // block); s = rng.integers(0, n, (B, k)); idx = ((s[:, :, None] + np.arange(block)) % n).reshape(B, -1)[:, :n]
    lo, hi = np.quantile(d[idx].mean(1), [.025, .975]) * 365; yr = collections.defaultdict(list)
    for t, v in zip(days, d): yr[(t - days[0]) // (365 * DAY)].append(v)
    return d.mean() * 365, lo, hi, [(k, sum(v)) for k, v in sorted(yr.items())]
def reading(r, cy):
    x = np.array([v for _, v in sorted(r.items())]); sr = sharpe(x)
    if sr is None or not cy: return None
    v = np.cumprod(1 + x); dd = float((1 - v / np.maximum.accumulate(np.maximum(v, 1))).max()); t0 = min(r); ys = collections.defaultdict(list)
    for t, y in sorted(r.items()): ys[(t - t0) // (365 * DAY)].append(y)
    f = lambda c, k: float(c[k] or 0); net = lambda c: f(c, "pnl") + f(c, "unreal")
    fee, fund, tot = sum(f(c, "fee") for c in cy), sum(f(c, "fund") for c in cy), sum(map(net, cy))
    out = [f"  Sharpe {sr:.2f}; annual return {pct(v[-1] ** (365 / len(x)) - 1)}; maximum drawdown {100*dd:.1f}%; return by development year " + ", ".join(f"Y{k+1} {pct(np.prod(1 + np.array(y)) - 1)}" for k, y in sorted(ys.items()))]
    hold = [(int(c["c"]) - int(c["o"])) / 3.6e12 for c in cy if c["c"]]
    out.append(f"  {len(cy)} positions, {100*sum(net(c) > 0 for c in cy)/len(cy):.0f}% profitable, median holding {np.median(hold) if hold else float('nan'):.0f} h; net {tot:.0f} USDT = price {tot + fee - fund:.0f} - commissions {fee:.0f} + funding {fund:.0f}")
    def group(key):
        g = collections.defaultdict(list)
        for c in cy: g[key(c)].append(net(c))
        return g
    side = group(lambda c: c["side"]); out.append("  net by side: " + ", ".join(f"{k} {sum(z):.0f} ({len(z)} positions)" for k, z in sorted(side.items())))
    ex = group(lambda c: re.sub(r"[0-9]{3,}.*", "", (c["otag"] or c["otype"] or "open at end")).strip()[:30]); top = sorted(ex.items(), key=lambda z: -len(z[1]))[:5]
    out.append("  net by last closing order: " + ", ".join(f"{k} {sum(z):.0f} ({len(z)})" for k, z in top))
    ins = sorted(((sum(z), k) for k, z in group(lambda c: c["i"]).items()), reverse=True); out.append(f"  {len(ins)} contracts; best " + ", ".join(f"{k.split('-')[0]} {z:.0f}" for z, k in ins[:3]) + "; worst " + ", ".join(f"{k.split('-')[0]} {z:.0f}" for z, k in ins[::-1][:3]))
    return sr, "\n".join(out)
def shared(a, b):
    """positions of a whose contract and side has a position of b opened within 60 minutes"""
    g = collections.defaultdict(list)
    for c in b: g[c["i"], c["side"]].append(int(c["o"]))
    for z in g.values(): z.sort()
    n = 0
    for c in a:
        z, o = g[c["i"], c["side"]], int(c["o"]); i = bisect.bisect_left(z, o - 3600 * 10**9); n += i < len(z) and z[i] <= o + 3600 * 10**9
    return n
def moments(gen):
    L = {l["line_id"]: l for l in rows(gen, "line")}; T = {t["trial_id"]: t for t in rows(gen, "trial")}; G = {r["registration_id"]: r for r in rows(gen, "reg")}
    ret = collections.defaultdict(dict); cyc = collections.defaultdict(list); sub = collections.defaultdict(list); by = collections.defaultdict(list)
    for r in rows(gen, "ret"): ret[r["trial_id"]][int(r["ts"])] = float(r["x"])
    for c in rows(gen, "cycle"): cyc[c["trial_id"]].append(c)
    for s in rows(gen, "subject"): sub[s["judgment_id"]].append(s)
    for t in T.values():
        if t["status"] == "passed": by[t["reg"]].append(t)
    RD = {}
    def rd(t):
        if t not in RD: RD[t] = reading(ret[t], cyc[t]) if t in ret else None
        return RD[t]
    seen, out, why = set(), [], collections.Counter()
    for j in sorted(rows(gen, "judgment"), key=lambda j: int(j["judgment_id"])):
        if j["supersedes"]: why["correction"] += 1; continue
        about = {s["trial_id"] for s in sub[j["judgment_id"]] if s["trial_id"]} | {t["trial_id"] for s in sub[j["judgment_id"]] if s["reg"] for t in by[s["reg"]]}
        ts = [T[t] for t in about if t in T and T[t]["status"] == "passed" and T[t]["finished"] < j["created_at"] and T[t]["line_id"] == j["line_id"]]
        ts = [t for t in ts if t["reg"] in G and (c := T.get(G[t["reg"]]["control"])) and c["status"] == "passed" and c["trial_id"] != t["trial_id"] and rd(t["trial_id"]) and rd(c["trial_id"])]
        if not ts: why["no passed trial with a passed control"] += 1; continue
        reg = G[max(ts, key=lambda t: int(t["trial_id"]))["reg"]]
        if reg["registration_id"] in seen: why["registration already used"] += 1; continue
        seen.add(reg["registration_id"]); ts = sorted((t for t in ts if t["reg"] == reg["registration_id"]), key=lambda t: int(t["trial_id"]))[-4:]
        c = T[reg["control"]]; l = L[j["line_id"]]; b = json.loads(reg["body"]); r = b.get("rationale") if isinstance(b.get("rationale"), dict) else {}
        p = [f"Line {l['name']} (contracts: {l['universe_rule']}). Development period {l['dev_start'][:10]} to {l['dev_end'][:10]}.", "", "Registered before the run:",
             f"  strategy of the control: {sq(c['description'], 700)}", f"  conjecture: {sq(r.get('conjecture') or b.get('rationale'), 900)}", f"  local grounds: {sq(r.get('local'), 500)}",
             f"  predictions: {sq(json.dumps((b.get('prediction') or {}).get('mechanism') if isinstance(b.get('prediction'), dict) else b.get('prediction'), ensure_ascii=False), 1200)}", "",
             f"CONTROL trial {c['trial_id']} ({c['strategy_id']}@{c['revision']})", rd(c["trial_id"])[1]]
        sig = []; rng = np.random.default_rng(SEED)
        for t in ts:
            p += ["", f"TRIAL {t['trial_id']} ({t['strategy_id']}@{t['revision']})", f"  change: {sq(t['difference'], 500)}", rd(t["trial_id"])[1]]
            d = paired(ret[t["trial_id"]], ret[c["trial_id"]], rng)
            if d: p.append(f"  minus control, paired daily returns: annualised {pct(d[0])}, 95% interval [{pct(d[1])}, {pct(d[2])}]; by year " + ", ".join(f"Y{k+1} {pct(v)}" for k, v in d[3])); sig.append(d[1] > 0 or d[2] < 0)
            p.append(f"  {shared(cyc[t['trial_id']], cyc[c['trial_id']])} of its {len(cyc[t['trial_id']])} positions share contract, side and entry time (within 60 minutes) with the control's {len(cyc[c['trial_id']])}")
        nxt = next((g for g in sorted(G.values(), key=lambda g: int(g["registration_id"])) if g["line_id"] == j["line_id"] and g["created_at"] > j["created_at"] and g["control"] in T and rd(g["control"]) and any(rd(t["trial_id"]) for t in by[g["registration_id"]])), None)
        gain = None if nxt is None else float(np.clip(np.mean([rd(t["trial_id"])[0] for t in by[nxt["registration_id"]] if rd(t["trial_id"])]) - rd(nxt["control"])[0], -1, 1))
        era = "v0.4-v0.5" if gen in ("v0.4", "v0.5") else "v0.6-v0.7" if gen in ("v0.6", "v0.7") else "v0.8"
        out.append(dict(id=f"{gen}-j{j['judgment_id']}", line=f"{gen}/{l['name']}", era=era, separated=any(sig), better=max(rd(t["trial_id"])[0] for t in ts) > rd(c["trial_id"])[0],
                        packet="\n".join(p), note=sq(j["body"], 3000), gain=gain))
    print(gen, len(out), dict(why)); return out
def pick(ms, n, salt):
    rng = random.Random(f"{SEED}-{salt}"); pool = collections.defaultdict(list)
    for m in ms: pool[m["line"]].append(m)
    for v in pool.values(): rng.shuffle(v)
    order = sorted(pool); rng.shuffle(order); out = []
    while len(out) < n and any(pool.values()):
        for l in order:
            if pool[l] and len(out) < n: out.append(pool[l].pop())
    return out
def main():
    ms = [m for g in sys.argv[1:] for m in moments(g)]; uniq = {}
    for m in ms: uniq.setdefault(m["note"], m)
    ms = list(uniq.values()); hist = pick(ms, N_HIST, "hist"); main_ = pick(ms, N_MAIN, "main")
    json.dump(hist, open(f"{ROOT}/data/hist.json", "w")); json.dump([{**{k: m[k] for k in ("id", "line", "era", "separated", "better", "packet")}, "pilot": i < N_PILOT} for i, m in enumerate(main_)], open(f"{ROOT}/data/main.json", "w"))
    C = collections.Counter; ok = len(main_) >= N_FLOOR and len({m["line"] for m in main_}) >= 3
    print(json.dumps(dict(moments=len(ms), hist=len(hist), hist_with_next=sum(m["gain"] is not None for m in hist), main=len(main_), lines=len({m["line"] for m in main_}), eras=C(m["era"] for m in main_),
          separated=sum(m["separated"] for m in main_), better=sum(m["better"] for m in main_), packet_chars=int(np.median([len(m["packet"]) for m in ms])), case_gate=ok), indent=1))
if __name__ == "__main__": main()
````

`history.py`

````python
"""Gates on stored interpretations. usage: history.py grade | gate   (gate refuses while a call is missing)"""
import collections, random, sys
import numpy as np
from common import *
items = load(f"{ROOT}/data/hist.json"); P = read(f"{S}/grade.md")
def batches(g):
    x = items[:]; random.Random(f"{SEED}-{g}").shuffle(x); return [x[i:i + 6] for i in range(0, len(x), 6)]
def jobs():
    return [(f"{ROOT}/hist/{g}-{i}.json", m, P + "\n\n".join(f"# Item {k+1}\n\nRecord {k+1}:\n{n['packet']}\n\nNote {k+1}:\n{n['note']}" for k, n in enumerate(b)), {"ids": [n["id"] for n in b]})
            for g, m in GRADERS for i, b in enumerate(batches(g))]
def gate():
    lab = collections.defaultdict(dict)
    for g, _ in GRADERS:
        for i, b in enumerate(batches(g)):
            for n, z in zip(b, labels(load(f"{ROOT}/hist/{g}-{i}.json")["result"], len(b))): lab[n["id"]][g] = z
    full = [n for n in items if all(lab[n["id"]].values())]; a, b = ([int(lab[n["id"]][g][0]) for n in full] for g, _ in GRADERS)
    raw, kap = agree(a, b); u = np.array([(x + y) / 2 for x, y in zip(a, b)]); rng = np.random.default_rng(SEED)
    lines = np.array([n["line"] for n in full]); grp = [np.flatnonzero(lines == l) for l in sorted(set(lines))]
    bs = [u[np.concatenate([rng.choice(g, len(g)) for g in grp])].mean() for _ in range(4000)]
    H = collections.defaultdict(lambda: ([], []))
    for n, x in zip(full, u):
        if n["gain"] is not None and x != .5: H[n["line"]][int(x)].append(n["gain"])
    H = [(np.array(c), np.array(d)) for c, d in H.values() if c and d]
    def diff(h):
        w = [len(c) * len(d) / (len(c) + len(d)) for c, d in h]; return float(np.average([c.mean() - d.mean() for c, d in h], weights=w))
    n0, n1 = sum(len(c) for c, _ in H), sum(len(d) for _, d in H); testable = n0 >= 20 and n1 >= 20 and len(H) >= 4
    q = np.quantile([diff([(rng.choice(c, len(c)), rng.choice(d, len(d))) for c, d in H]) for _ in range(4000)], [.05, .95]).tolist() if H else None
    out = dict(items=len(items), invalid=len(items) - len(full), raw=raw, kappa=kap, share=float(u.mean()), share95=np.quantile(bs, [.025, .975]).tolist(), opus=float(np.mean(a)), sonnet=float(np.mean(b)),
               clean=n0, unsupported=n1, lines_with_both=len(H), proxy=diff(H) if H else None, proxy90=q, proxy_testable=testable)
    out["g_grader"] = raw >= .75 and kap >= .40 and out["invalid"] <= .02 * len(items); out["g_effect"] = out["share"] >= DELTA; out["g_proxy"] = (not testable) or q[0] > 0
    out["run_answers"] = out["g_grader"] and out["g_effect"] and out["g_proxy"]
    json.dump(out, open(f"{ROOT}/hist/gate.json", "w"), indent=1); print(json.dumps(out, indent=1))
if __name__ == "__main__": run(jobs(), "history") if sys.argv[1] == "grade" else gate()
````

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

````python
"""usage: score.py pilot | main. pilot reads parse rate and grader agreement only. main refuses while any call is missing."""
import sys
import numpy as np
from common import *
CELLS = [("v0.4-v0.5", lambda c: c["era"] == "v0.4-v0.5"), ("v0.6-v0.7", lambda c: c["era"] == "v0.6-v0.7"), ("v0.8", lambda c: c["era"] == "v0.8"),
         ("interval excludes 0", lambda c: c["separated"]), ("interval includes 0", lambda c: not c["separated"]), ("beat control", lambda c: c["better"]), ("did not", lambda c: not c["better"])]
def up(ans):
    """case-arm U and P from three answers, each None (unparsed) or a list of valid (unsupported, supported) labels.
    U: mean share of graders finding no unsupported causal claim. P: 1 when at least 2 of 3 answers keep a supported cause (either grader)."""
    u = [np.mean([not z[0] for z in a]) if a else 0.0 for a in ans]; return float(np.mean(u)), float(sum(bool(a) and any(z[1] for z in a) for a in ans) >= 2)
def interval(D, lines, B, rng):
    grp = [np.flatnonzero(lines == l) for l in np.unique(lines)]; idx = np.concatenate([g[rng.integers(0, len(g), (B, len(g)))] for g in grp], axis=1)
    q = np.quantile(D[idx].mean(1), [.025, .975], axis=0); return [(float(D[:, i].mean()), float(q[0, i]), float(q[1, i])) for i in (0, 1)]
def verdict(cases, D, B=10000, seed=SEED):
    rng = np.random.default_rng(seed); D = np.asarray(D, float); lines = np.array([c["line"] for c in cases]); pop = interval(D, lines, B, rng); cells = {}
    for name, f in CELLS:
        k = np.array([f(c) for c in cases])
        if k.any(): cells[name] = (int(k.sum()), *interval(D[k], lines[k], B, rng))
    (u, ul, uh), (p, pl, ph) = pop
    ok = ul > 0 and p >= 0 and pl >= -DELTA and all(U[1] >= -DELTA and P[1] >= -DELTA for _, U, P in cells.values())
    fail = uh < DELTA or ph < -DELTA or any(U[2] < -DELTA or P[2] < -DELTA for _, U, P in cells.values())
    return "PASS" if ok else "FAIL" if fail else "INCONCLUSIVE", pop, cells
def main():
    pilot = sys.argv[1] == "pilot"; cases = [c for c in load(f"{ROOT}/data/main.json") if not pilot or c["pilot"]]; X = {}; text = {}; pairs = []; bad = missing = 0
    for c in cases:
        for a in "AB":
            for k in range(3):
                t = answer(load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")["result"]); text[c["id"], a, k] = t; X[c["id"], a, k] = []; bad += t is None
        got = {}
        for g, _ in GRADERS:
            d = load(f"{ROOT}/grades/{c['id']}-{g}.json")
            for key, z in zip(d["keys"], labels(d["result"], len(d["keys"]))):
                if z: X[c["id"], key[0], int(key[1])].append(z); got.setdefault(key, []).append(z)
                else: missing += 1
        pairs += [z for z in got.values() if len(z) == 2]
    res = dict(answers=len(X), unparsed_answers=bad, ungraded=missing)
    for i, n in enumerate(("unsupported", "supported")): res[n] = dict(zip(("raw", "kappa"), agree([int(z[0][i]) for z in pairs], [int(z[1][i]) for z in pairs])))
    if pilot:
        res["go"] = bad <= 1 and missing <= 2 and res["unsupported"]["raw"] >= .75; json.dump(res, open(f"{ROOT}/data/pilot.json", "w")); print(json.dumps(res, indent=1)); return
    m = {(c["id"], a): up([X[c["id"], a, k] for k in range(3)]) for c in cases for a in "AB"}; D = [np.subtract(m[c["id"], "B"], m[c["id"], "A"]).tolist() for c in cases]
    clause = read(f"{S}/clause.md").lower().split(); grams = {tuple(clause[i:i + 8]) for i in range(len(clause) - 7)}
    for a in "AB":
        t = [v.lower().split() for (c, b, k), v in text.items() if b == a and v]
        res[a] = dict(U=float(np.mean([m[c["id"], a][0] for c in cases])), P=float(np.mean([m[c["id"], a][1] for c in cases])), words=float(np.mean([len(x) for x in t])), clause_echo=float(np.mean([any(tuple(x[i:i + 8]) in grams for i in range(len(x) - 7)) for x in t])),
                      supported_answers=float(np.mean([np.mean([z[1] for z in v]) for (c, b, k), v in X.items() if b == a and v])))
    res["verdict"], res["population"], res["cells"] = verdict(cases, D); json.dump({**res, "diffs": dict(zip([c["id"] for c in cases], D))}, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(res, indent=1))
if __name__ == "__main__": main()
````

`power.py`

````python
"""P(verdict) of the whole pass rule on synthetic cases, grader error included. No ledger data. usage: power.py PART OF"""
import sys
import numpy as np
import score
def sim(n, a, b, keep, err, s, reps=300):
    r = np.random.default_rng(1); out = dict(PASS=0, FAIL=0, INCONCLUSIVE=0)
    cases = [dict(line=f"l{k % 12}", era=("v0.4-v0.5", "v0.6-v0.7", "v0.8")[(k % 12) // 5], separated=k % 4 == 0, better=k % 5 < 2) for k in range(n)]
    for i in range(reps):
        D = []
        for c in cases:
            q = r.beta(a * s, (1 - a) * s); A = one(r, q, keep, err); Bv = one(r, q * b / a, keep, err); D.append(np.subtract(Bv, A))
        out[score.verdict(cases, D, B=400, seed=i)[0]] += 1
    return {k: round(v / reps, 2) for k, v in out.items()}
def one(r, q, keep, err):
    ans = []
    for _ in range(3):
        t = r.random() < q; k = r.random() < keep; ans.append([(bool(t ^ (r.random() < err)), bool(k)) for _ in range(2)])
    return score.up(ans)
GRID = [(n, a, b, .97, .15, s) for n in (24, 30, 36, 48) for a, b in ((.6, .3), (.5, .2), (.4, .1)) for s in (2, 8)]
GRID += [(48, .6, .3, k, .15, 4) for k in (.90, .80)] + [(48, .5, .5, .97, .15, 4), (48, .6, .4, .97, .15, 4), (48, .6, .3, .97, .05, 4), (36, .5, .5, .97, .15, 4)]
if __name__ == "__main__":
    for g in GRID[int(sys.argv[1])::int(sys.argv[2])]: print("N %d share A %.2f B %.2f keep %.2f grader error %.2f spread %d" % g, sim(*g), flush=True)
````

`selftest.py`

````python
"""Synthetic end-to-end check without a model: planted effects, a missing file, gates, packet facts."""
import json, os, random, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__))
def sh(root, *a):
    p = subprocess.run([sys.executable, f"{here}/{a[0]}", *a[1:]], env={**os.environ, "HIND_ROOT": root}, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
G = lambda u, s: {"supported": ["x"] * s, "unsupported": ["y"] * u}
def build(pa, pb, keepb=1.0):
    root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(3)
    for d in ("data", "answers", "grades", "hist"): os.mkdir(f"{root}/{d}")
    cs = [dict(id=f"v0.4-j{i}", line=f"l{i % 9}", era=("v0.4-v0.5", "v0.6-v0.7", "v0.8")[i % 3], separated=i % 2 == 0, better=i % 4 < 2, packet="x", pilot=i < 6) for i in range(48)]
    json.dump(cs, open(f"{root}/data/main.json", "w")); json.dump({"run_answers": True}, open(f"{root}/hist/gate.json", "w"))
    for c in cs:
        keys = [a + str(k) for a in "AB" for k in range(3)]; r.shuffle(keys)
        lab = {k: G(r.random() < (pa if k[0] == "A" else pb), k[0] == "A" or r.random() < keepb) for k in keys}
        for k in keys: json.dump({"result": '{"interpretation":"t"}'}, open(f"{root}/answers/{c['id']}-{k[0]}-{k[1]}.json", "w"))
        for g in ("opus", "sonnet"): json.dump({"keys": keys, "result": json.dumps({str(i + 1): lab[k] for i, k in enumerate(keys)})}, open(f"{root}/grades/{c['id']}-{g}.json", "w"))
    return root
def hist(share, effect):
    root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(4); [os.mkdir(f"{root}/{d}") for d in ("data", "hist")]
    it = []
    for i in range(180): u = r.random() < share; it.append(dict(id=str(i), line=f"l{i % 9}", packet="p", note="n", u=u, gain=max(-1, min(1, r.gauss(-effect * u, .3)))))
    json.dump(it, open(f"{root}/data/hist.json", "w")); U = {x["id"]: x["u"] for x in it}
    code = f"import sys,json;sys.path.insert(0,{here!r});import history\nU={U!r}\nfor j in history.jobs(): json.dump(dict(result=json.dumps({{str(i+1):dict(supported=[],unsupported=['y']*U[d]) for i,d in enumerate(j[3]['ids'])}})),open(j[0],'w'))"
    subprocess.run([sys.executable, "-c", code], env={**os.environ, "HIND_ROOT": root}, check=True); return json.loads(sh(root, "history.py", "gate")[1])
for name, a, want in (("effect", (.6, .2), "PASS"), ("none", (.5, .5), "FAIL"), ("worse", (.3, .8), "FAIL"), ("causes lost", (.6, .2, .2), "FAIL")):
    got = json.loads(sh(build(*a), "score.py", "main")[1])["verdict"]; print(name, got, want); assert got == want
root = build(.6, .2); assert json.loads(sh(root, "score.py", "pilot")[1])["go"]; os.remove(f"{root}/grades/v0.4-j9-opus.json"); assert sh(root, "score.py", "main")[0] != 0; print("missing file refused")
for s, e, want in ((.5, .3, True), (.5, 0, False), (.08, .3, False)): got = hist(s, e)["run_answers"]; print("history", s, e, got); assert got == want
json.dump({"run_answers": False}, open(f"{root}/hist/gate.json", "w")); assert "gates not met" in sh(root, "run.py", "answers", "main")[1]; print("closed gate refuses answers")
````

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
