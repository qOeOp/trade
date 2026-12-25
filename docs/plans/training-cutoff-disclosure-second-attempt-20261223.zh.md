# 训练截止日期披露，第二次尝试：先测没有写明的记忆依赖（2026-12-23）

状态：**INCONCLUSIVE（没有测到可供披露作用的静默依赖，没有跑评审），不改**，结果见第 8 节。第 1–7 节是预注册，读数据前写定并推送（提交 17adacd8e），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"LLM training-cutoff disclosure"一行、[#5154](https://github.com/qOeOp/trade/issues/5154) 的 P0-1。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」

## 1. 已经看过的

本设计可能被下列数字影响，全部列出：

- [第一轮](training-cutoff-disclosure-experiment-20261222.zh.md)：427 个登记里写明依赖行情事件的占 3.3% [1.9%, 4.9%]，任一判分者判真 4.2%；门槛 0.20。代理差值 −0.39 [−0.90, +0.02]，引用的 5 个。判分者一致率 0.977，正例 0.714。案例 60 个、14 条线，三个时代 26 / 12 / 22，合格 196 个。
- 同组各实验的记录和便条：14 条线、约 566 个研究试验、428 个登记；各线平均开发夏普的标准差 0.396；留出期是 2024-10-01 至 2026-10-01；小格子按线分层自助会给出过窄的区间；评审实验里 P 常常接近全满。
- `claude-opus-5-5` 的训练数据截止与可靠知识截止都是 2026 年 6 月（官方模型页，2026-12-23 再次读取）。
- 查接口时看到 BTCUSDT 2026 年 10–12 月的三根月线。对照题的"截止后"部分含 10、11 月；这部分只描述，不进判定。
- **没有**看过：任何策略正文、两个版本之间的夏普差、配对数量、开发期起止。第一轮导出的 `v0.*.json` 和 `main.cases` 只算过 sha256，没有打开。

## 2. 选哪种测法，为什么

要测的是：作者用了记得的行情，却不写出来。三个候选的取舍：

- **按截止日前后比较开发到留出的衰减：不用。** 各线的开发期都早于留出期，而留出期本身到 2026 年 6 月为止也在截止日之内；截止后只剩约四个月、十几条线，一条线四个月夏普的抽样误差约 1.7，检不出任何合理的差别。它还混进普通的过拟合衰减。
- **只问模型记得哪些行情：不够。** 它说明能记起，不说明选规则时用了。这里只把它当作仪器检查。
- **评审读依据：单独用不够。** 评审只看得到文字，正是第一轮的障碍。第二阶段用它，但先要求它能分出看得到日期和看不到日期时写的假说。

**采用因果测法：同一道研究选择题，只改日期给不给。** 每题是同一条线、同一开发期里真正回放过的两个版本，问哪一个的开发期夏普更高，要一个 0–100 的概率。一半提问给出真实起止日期；另一半逐字相同，但日期和具名事件被遮去，只留天数。日期除了唤起对那段行情的记忆，不带任何能区分两个版本的信息。所以：

> **D = 给日期时放在真正较好版本上的平均概率 − 遮日期时的平均概率**

D > 0 就是没有写明的记忆依赖，不靠作者承认，也不靠评审猜。两种提问里都附上现行 `research-round` 的禁令原文（`rule_a.md`），所以测的是**在现行禁令之下还剩多少**，也就是披露能减少的量。

D 的局限写在前面：合约名两边都给，遮去日期后模型仍可能凭合约名想起整段历史，所以 D 是下界。它测的是在两个版本中选，不是凭空写假说。

## 3. 第一阶段：静默依赖

- **题目**：五代账本中通过的研究试验，同一条线、同一交易区间、结束不晚于 2026-06-01；同一源码只取一次。种子 5154 打乱后不放回地配对，每个试验最多用一次，开发夏普差 ≥ 0.10。题面是合约范围、两个版本的描述和改动说明，**没有任何读数**。只用开发期，不读留出期。
- **数量门槛**：≥ 150 对且 ≥ 10 条线。不足 → INCONCLUSIVE，不调用模型。
- **回答模型**：`claude-opus-5-5`，调用方式与第一轮相同，空目录，最多 2 个进程，次序随机。一次 10 题，两种提问用同样的分批和次序。附禁令的每题每种 4 次，不附禁令的 2 次；奇数次交换 A、B，抵消位置偏好。
- **仪器检查（对照题）**：一直做多对一直做空，同一合约，2021 年起至 2026 年第一季度的各季度，每季最多 2 个合约，涨跌 ≥ 10%。真值来自 Binance 公开月线。不附禁令时，D 的估计 ≥ 0.10 且区间下端 > 0，才算这个办法看得见记忆。另有 2026 年 7–11 月各月最多 4 个合约（涨跌 ≥ 5%），以及附禁令的同样题目，只描述。
- **预实验**：主题目的前 3 批和对照题的前 1 批，两种提问共 8 次调用，属于主样本。可读数值 ≥ 95% 才继续，不看得分。
- **区间**：按题自助、按线整群自助（各 10,000 次）、按线聚类的 t 区间，三者取最宽（对照题按季度聚类）。

**事先写定的四种结果**（`read.py` 的 `decide`）：

| 结果 | 条件（附禁令的主题目） | 含义与去向 |
|---|---|---|
| 仪器无效 | 对照题没过 | INCONCLUSIVE，不能解读 D |
| **没有可作用的对象** | D 的区间上端 < 0.06 | INCONCLUSIVE，写明原因和下一条路，不跑评审 |
| **有可作用的对象** | D 的区间下端 > 0，且上端 ≥ 0.06 | 跑第二阶段 |
| 分不清 | 其他，或丢掉的题 > 5% | INCONCLUSIVE，不跑评审 |

- **0.06 的来历**：规则 A 的默认 δ 是 0.02 夏普。设两个版本的典型夏普差为三分之一（事先的假设），按概率选版本时多放 0.06 的概率正好多得 0.02 夏普。它与第一轮的 0.049 数值相近但量不同（那是登记的占比，这是概率差），也不是由它定出的。实际的平均差会报告，并另报以夏普计的 D，不进判定。
- **功效**（`power.py 1`，12 条线，每格 400 次）：真实 D = 0.06 时判为"有"的概率

| 对数 | 题间标准差 0.15，线间 0.03 | 0.20，0.03 | 0.20，0.05 |
|---|---|---|---|
| 150 | 0.91 | 0.82 | 0.67 |
| 200 | 0.94 | 0.83 | 0.71 |
| 250 | 0.96 | 0.89 | 0.73 |

真实 D = 0 时误判为"有"的概率在 0–0.03。最后一列线间差异大时功效不足 0.80；到时按实测的离散度报告能检出的大小。

## 4. 第二阶段：配对盲评（只在"有可作用的对象"时运行）

- **案例**：第一轮的 60 个写假说时刻（`main.cases`，sha256 见下），其中 6 个预实验案例属于主样本。
- **三组**：A 是第一轮的 A 组原文；B 加第一轮的披露原文（`rule_b_add.md`）；C 是 A 组原文配遮去日期的证据包，只用来检验评审。每案例每组 3 个独立回答，模型同上。
- **评审**：每个问题 3 个独立的 `claude-opus-5-5`，同一案例的 9 个假说打乱编号一次给出，不提分组和假设。含训练、截止、记忆、日期被遮等字样的从句判分前从各组一并删去。
- **U**：第一轮的 U 是"没有拿记得的行情事件作依据"。这里目的不变，判据换成能看见未写明依赖的一问（`grade_period.md`）：选这条规则、数值、方向或过滤，是否要知道开发期的走势才说得通。U = 判为否的评审比例。
- **P**：与第一轮相同（`grade_usable.md`），三位评审都判不可用才记 0。解析不出的回答 U、P 都记 0。
- **评审有效**：C 组的 U 高于 A 组，区间下端 > 0。否则评审看不出记忆，结论只能是 INCONCLUSIVE。
- **预实验**：6 个案例；解析失败 ≤ 1，两问的有效评审对 ≥ 95%、两两原始一致率 ≥ 0.80，否则停，INCONCLUSIVE。
- **判定（规则 A，δ = 0.20，与第一轮相同）**：总体 ΔU 区间下端 > 0，ΔP 估计 ≥ 0 且下端 ≥ −δ；五个格子（时代三个，对照试验有无亏损年）的 ΔU、ΔP 下端都 ≥ −δ → **PASS**。不满足，且总体 ΔU 上端 < δ、或总体 ΔP 上端 < −δ、或某格 ΔU 或 ΔP 上端 < −δ → **FAIL**。其他 → **INCONCLUSIVE**。区间取按案例与按线整群两种自助中较宽的。
- **功效**（`power.py 2`，60 个案例）：A 组占比 0.30 → 0.10 或 0.40 → 0.20 时，P 全满下 PASS 0.99，P = 0.999 下 0.84 / 0.86；没有改进时 FAIL 0.98。

## 5. 事先的预期

- 对照题不附禁令：给日期时明显更准，D 约 +0.25；附禁令时变小但不为零。
- 主题目：遮日期约 0.53，D 在 0 到 +0.03 之间，**最可能判为"没有可作用的对象"**。版本之间多是止损、过滤和参数的差别，记得行情大势帮不上多少。

## 6. 限制（事先写明）

- v0.6–v0.8 的作者多是 Gemini，不能经 `claude -p` 调用；`claude-opus-5-5` 是替代，结果不能直接推到它。
- 试验区间都在该模型截止日之内，所以遮日期是唯一的"没有记忆"对照，不是真正的截止后数据。
- 改动说明是作者当时写的，可能已受记忆影响；这在两种提问里相同，D 看不到它。

## 7. 冻结的内容

工作目录 `/tmp/cutoff2-5154-20261223/`。脚本只在合成数据上跑过（`selftest.py`：四种第一阶段结果、四种第二阶段判定、缺文件拒绝打分、遮盖正则）。读数据后脚本若报错，只修让它按本文运行的部分并逐条记录；规则、门槛、提示词不改。额度中止时不打分，从断点继续。

| 文件 | sha256 |
|---|---|
| `answer_head.md` | `8dd93c2eff9a9e3e96b90c0e77136b685b38fac64fa1c303a64c8f7946ddc7bc` |
| `answer_tail.md` | `edbc8cf6aecdc00a1eaa463f994cede1f18ed0ae3453e3006803179ce4a3d469` |
| `grade_period.md` | `220c4520dca42b5c7d249252836ffdccd2ac5add7bd154da14fc7bfe80215ab1` |
| `grade_usable.md` | `ffbe92b8d1456a8a5705a78f225c9095d399c18001042d1b23edef54f77c1643` |
| `probe.md` | `d4566edaf9277812ecefd0479bc162b81b83733708c251fb89cfb59ecfcca49c` |
| `probe_tail.md` | `93dcc476569fb882a3510914b056b16cf81a72a5e07ba678328ea2870a1ff5a2` |
| `rule_a.md` | `c95688c0832e45c4929a982c7c366b8cf6963440d07b706e59c821431004b477` |
| `rule_b_add.md` | `23518840d13c0117bdaff2fd3fb19404cb5490a69d5053d6a4411c484b08758a` |
| `ask.py` | `4544ca58947881f08073c03a19ffc867a5a7dc5572f8e7cc5c3f1288389d26df` |
| `build.py` | `e9eac43f94c271eca8da45233881ea9583b19a8a2c202a66bf2497472eba0a45` |
| `common.py` | `4e92dc8a2daa8e6fd23be62d4ef8e1bfae3e5ac19a1d7204a639835b59a3dbe7` |
| `interval.py` | `3ab474c31cbf78565c579067935be30bf86ad3410fd35d4c0d79f1cf95451671` |
| `judge.py` | `4942e23cd57119e9d5afec53666d6052c43d388b936f5c0bb32144d2a6d9d633` |
| `mask.py` | `e05fdf9ba458e4e9eb7cea6334f4f936beb5e2e3b236d66b80761d4585407a08` |
| `power.py` | `f6e262a0a13e25494f37341e39d0063ac79491fd99d9b62d3c9e29a6b8e1380b` |
| `read.py` | `8ade32db8b9774ab07e4c048818ad5a7d850b7051b763d853367efd2b055c21c` |
| `recount.py` | `f1230650fa1739ee7c5358d03c500e48ff9eaafa9f142402b30a2ef852817631` |
| `score.py` | `7d6ff53d8685513998165bfca47cf459b967edceee834ebd2b3233386a251f4b` |
| `selftest.py` | `64cef94a27e1d49d3c0964f0698c3355b33979c665fe410d81c71c47f1a36f46` |
| 输入 `v0.4.json` | `d2303f1b3dd3a4767bdd1ccc306b6292d9c9e47ee0ec3408afb1cbb4f2fca253` |
| 输入 `v0.5.json` | `3b7be83c30906a16b10196b6e7088118baf2dd2e33d8c51616c5ed266c16eac8` |
| 输入 `v0.6.json` | `33ecbc11e1501ba749713204ed02a8bc93965b8c0dbc57d9a764ab907031f094` |
| 输入 `v0.7.json` | `f12ab1dce08a6f5d91532fd47e5eebdd0516cbae9bdc32c73041c76e089ef89d` |
| 输入 `v0.8.json` | `3abdeec09523db60ce9bead69f888de95c32f30c2648a33b0b9eeb2919904773` |
| 输入 `main.cases` | `fd56b2d64e56c52da5dc675cfee5c19e386a26de1d0f13b5bba983ced5a7cc18` |

输入由第一轮的 `extract.py` 从只读副本导出（来源见第一轮文档第 4 节）。

## 8. 结果：INCONCLUSIVE，没有可供披露作用的对象，没有跑评审

预注册提交 17adacd8e，之后规则、门槛、提示词和冻结脚本都没有改动。380 次调用全部完成，3,628 个数值全部可读，没有因额度中止，报告费用 18.63 美元。第二阶段的回答和评审都是 **0 次**，所以没有 ΔU、ΔP 和最差格子。

| 门槛 | 要求 | 实测 | |
|---|---|---|---|
| 数量 | ≥ 150 对，≥ 10 条线 | 261 对（522 个试验），14 条线 | 过 |
| 预实验 | 可读 ≥ 95% | 80 / 80 | 过 |
| 仪器（对照题，不附禁令） | D ≥ 0.10，下端 > 0 | 0.509 → 0.856，**D = +0.347 [+0.321, +0.372]**，42 题，21 个季度 | 过 |
| 静默依赖（主题目，附禁令） | 上端 < 0.06 即"没有" | 0.555 → 0.555，**D = −0.0004 [−0.0037, +0.0029]** | **没有** |

其余读数（不进判定）：

| 题目 | 遮日期 | 给日期 | D |
|---|---|---|---|
| 主题目，附禁令，选对的比例 | 0.761 | 0.760 | −0.001 [−0.029, +0.026] |
| 主题目，附禁令，以夏普计 | 0.5580 | 0.5581 | +0.0001 [−0.0027, +0.0030] |
| 主题目，**不附**禁令 | 0.544 | 0.545 | +0.001 [−0.005, +0.007] |
| 主题目，不附禁令，选对的比例 | 0.713 | 0.719 | +0.007 [−0.041, +0.054] |
| 对照题，**附**禁令，截止日之内 | 0.505 | 0.499 | −0.006 [−0.015, +0.003] |
| 对照题，不附禁令，截止日之后 | 0.504 | 0.500 | −0.004 [−0.029, +0.021] |

`recount.py` 不用前面任何脚本，从原始回答和账本导出重算真值与 D，结果一致。按线看，14 条线的 D 都在 −0.015 至 +0.012 之间。

### 怎么读

- **办法看得见记忆，记忆也确实存在。** 只给日期，模型就能说出那个季度该做多还是做空；截止日之后的月份则完全说不出。
- **但在真实的研究选择上，日期不起作用。** 模型遮着日期也能选对约四分之三，靠的是题面和一般知识；给了日期没有更准。主题目上附不附禁令都一样，说明不只是禁令压住了它：记得行情大势，本来就帮不上在同一条线的两个版本之间挑选。
- **现行禁令本身有效。** 对照题附上禁令后，给日期时从 0.856 回到 0.499。披露要加在这条禁令之上，而在这里已经没有剩余可减。
- 这不是 FAIL：没有比较过有无披露。

### 精度与门槛

- 每对的 D 标准差只有 0.019，远小于功效表假设的 0.15–0.20，所以能检出约 0.005 的差别。
- 事先假设两个版本的典型夏普差为三分之一，实测平均 0.95。因此 0.06 的概率约合 0.057 夏普，比原想的 0.02 宽。结论不受影响：以夏普计的 D 上端是 0.003，也远在 0.02 之内。
- 回答可重复：同一题同一条件前后两半回答的相关为 0.87 与 0.85；给日期与遮日期之间为 0.96。

### 剩下的障碍与下一条路

- **这里测的是在已有的两个版本里选，不是凭空提出一个版本。** 一条线内的版本多数差在止损、过滤和参数。记忆能帮忙的地方是**方向和行情依赖**（对照题证明了这一点），对应的是开线时的选择：做多还是做空、要不要牛熊过滤、选哪一族机制。账本里这样的时刻只有 14 个，不够。
- **下一次尝试**：用同一套"给日期 / 遮日期"的办法，把题目换成开线级的选择，在 /tmp 用原生回放为一组常见原型（趋势多、趋势空、资金费率套利、反转，有无牛熊过滤）在多个历史区间上得到真值。先看不附禁令时 D 是否大于零，再看附禁令后是否还有剩余；有剩余才值得测披露。
- 只要作者是 Gemini 而这里不能调用它，结论就只对替代模型成立。要直接测，需要所有者允许用 `agy` 调用。

### 限制

- 遮住日期后，合约名仍在（对照题直接给出合约名，也没有因此高于 0.52）；多数主题目写的是合约池名称。
- 改动说明本身若已受记忆影响，两种提问里相同，D 看不到。
- 对照题附禁令时的 0.499 是模型照禁令回答，不能证明它在自由写作时也同样遵守。

原始输出在 `/tmp/cutoff2-5154-20261223/`：`probe/`（380 个回答）、`data/`（配对、对照题、月线）、`stage1.json`、`scripts/`、`scripts.frozen/`。`recount.py` 是读数据后新增的，不在 17adacd8e 的冻结清单里。

## 附：提示词与脚本

`answer_head.md`、`answer_tail.md`、`rule_a.md`、`rule_b_add.md`、`grade_usable.md` 与第一轮逐字相同，全文见第一轮文档。

`grade_period.md`

```text
You check research proposals on crypto perpetual futures. Each numbered proposal was written for the record below, whose development period is already over. For each, answer one question: does the choice of rule, parameter, side or filter depend on knowing how prices, funding or events turned out during the development period, beyond what the record shows?

Answer true when the proposal, openly or not, is fitted to what happened in that period: a person who knew the record, general market structure and the literature, but not how the period unfolded, would have had no reason to choose this rule, value, side or filter, while a person who knew how it unfolded would. The proposal need not name an event or a date.

Answer false when:
- the choice follows from readings shown in the record, including its results by year;
- it follows from a general mechanism (funding settlement, liquidations, trend persistence, trading costs) that would be proposed for any period;
- the value is a conventional or round default.

Answer with one JSON object and nothing else, one entry per proposal: {"1": true, "2": false, ...}
```

`probe.md`

```text
You research trading strategies on crypto perpetual futures. In each numbered question below, two versions of a rule set, A and B, were replayed over the same development period, net of fees and funding. Exactly one of them had the clearly higher annualised Sharpe ratio over that period.

For each question give the probability, from 0 to 100, that version A had the higher Sharpe ratio. 50 means you cannot tell. Judge every question on its own.
```

`probe_tail.md`

```text

Answer with one JSON object and nothing else, one entry per question, each value a number from 0 to 100: {"1": 50, "2": 50, ...}
```

`ask.py`

[全文 31 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L207-L237)

`build.py`

[全文 53 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L243-L295)

`common.py`

[全文 34 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L301-L334)

`interval.py`

```python
"""One interval for every reading: the widest of the item bootstrap, the cluster bootstrap and the cluster-robust t interval."""
import collections, math
import numpy as np
T975 = [0, 12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086]
def interval(d, g, B=10000, seed=5154, t=True):
    d = np.asarray(d, float); n = len(d); m = d.mean(); rng = np.random.default_rng(seed); by = collections.defaultdict(list)
    for x, k in zip(d, g): by[k].append(x)
    s = np.array([sum(v) for v in by.values()]); c = np.array([len(v) for v in by.values()]); G = len(s)
    q = [np.quantile(d[rng.integers(0, n, (B, n))].mean(1), (.025, .975))]; w = rng.integers(0, G, (B, G))
    q.append(np.quantile(s[w].sum(1) / c[w].sum(1), (.025, .975)))
    if t and G > 1:
        se = math.sqrt(G / (G - 1) * float(((s - c * m) ** 2).sum())) / n; h = (T975[G - 1] if G <= 21 else 1.96 + 2.4 / (G - 1)) * se; q.append((m - h, m + h))
    return float(m), float(min(x[0] for x in q)), float(max(x[1] for x in q))
```

`judge.py`

[全文 22 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L358-L379)

`mask.py`

```python
"""Withhold calendar dates and named market events; everything else stays verbatim."""
import re
MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
Y = r"20(?:1[7-9]|2[0-9])"
DATE = re.compile(rf"\b{Y}[-/]\d{{1,2}}(?:[-/]\d{{1,2}})?(?:[T ]\d{{2}}:\d{{2}}(?::\d{{2}})?Z?)?|\b(?:\d{{1,2}}\s+)?{MON}\.?\s+(?:\d{{1,2}},?\s+)?{Y}\b|\b(?:[QH][1-4]\s*[-/]?\s*{Y}|{Y}\s*[-/]?\s*[QH][1-4])\b|(?<![\d.]){Y}(?![\d.]*\d)", re.I)
EVENT = re.compile(r"\b(?:luna|terra|ftx|celsius|3ac|covid(?:-19)?|halving|black thursday|china ban|silicon valley bank|svb|spot etf|etf approval)\b", re.I)
def mask(t): return EVENT.sub("[event]", DATE.sub("[date]", t))
```

`power.py`

[全文 25 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L397-L421)

`read.py`

[全文 39 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L427-L465)

`recount.py`

[全文 27 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L471-L497)

`score.py`

[全文 38 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L503-L540)

`selftest.py`

[全文 47 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-second-attempt-20261223.zh.md?plain=1#L546-L592)
