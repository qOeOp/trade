# 跨谱系取样与"大胆想法"指令：代理校准门与评审实验的预注册（2026-12-23）

状态：**INCONCLUSIVE，不改**。校准门没过，没有调用模型，结果见第 8 节。第 1–7 节是预注册，读数据前写定并推送（提交 9e218c3f2ae39b9c94a6dd63c8e2c9b4248f73e6），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Cross-lineage inspiration sampling; 'bold idea' directive"一行、[#5160](https://github.com/qOeOp/trade/issues/5160)。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话（2026-12-22）：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「D. 先过代理校准门：lessons-index；跨谱系/"bold idea"。门不过 → inconclusive，停。」

## 1. 问题

提出下一个实验时，先给作者看从其他路线随机取样的候选，或者要求他提一个大胆的想法，会不会让提议更多地碰到本线还没碰过的策略职责？

"没碰过的职责"只是代理：提议不回放，得不到规则 A 的 U。所以分两个阶段：

1. **校准门**：账本历史里，首次碰到某个职责的提议，是不是更常或更多地提高了本线最好成绩。
2. **评审实验**：只在门通过后才跑。

门不过或无法评估 → **INCONCLUSIVE**，停，不调用模型。

## 2. 两个部件，分开测

| 组 | 内容 |
|---|---|
| **A** | 现行文本与输入：`feedback.md` 的 "Choose the next experiment" 与 "Change approach" 两节原文（提交 8b7351561）、证据包、27 项职责及哪些已被本线改过 |
| **S** | A 加**取样**：从其他路线随机抽 2 个当时已跑完的候选，附改动说明和开发期夏普 |
| **D** | A 加**指令**：要求提一个大胆的想法，改本线还没碰过的部分 |

S 与 D 各自对 A 判定，不设合并组。2026-12-13 重读原项目时指出，"bold idea" 指令不在 AlphaEvolve 自己的想法清单里。它出自 #5160 对公开代码中 "crazy idea" 提示的描述，这里按 #5352 该行的写法测试。

现行文本已经要求"至少一个做法改未碰过的职责或去掉一项已采纳的"，并要求借用其他路线的假说。所以 A 组不是空白对照，可提高的空间更小。

## 3. 数据与职责的读法

- v0.4–v0.7 取公开 DoltHub `vincent/trade-research`，v0.8 取 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 备份的副本。全部在 /tmp 的拷贝上只读。
- **案例** = 一个提议：有对照试验的登记，连同 `retry_of` 指向它的重试，合算一个。预测"运行不变"的登记（重构）不算。
- **碰到的职责** = 登记 `body.changed_duties`，即产品从策略文件头的差别得出的职责编号。
- **NOVEL（首次碰到）** = 其中至少一项，本线更早的任何登记（含无效的）都没有列出过。与产品的 `iteration.untouched_duties` 同一口径。其余是 REWORK。
- 案例要求：至少一个有效试验（通过，≥ 60 天日收益），且登记之前本线已有同一交易区间的有效试验。

## 4. 第一阶段：校准门

三个结果量，每个案例一个值：

- **R（更常）**：本案例最高开发期夏普是否超过登记之前本线的最高值，0 或 1。
- **G（更多）**：超过的幅度，不超过记 0，上限 1.0。
- **H（留出期）**：本案例候选的留出期（2024-10-01 至 2026-10-01）夏普减对照候选的。只有两者都有留出期运行的案例才有值；取开发期最高的那个有留出期读数的网格点。

**估计**：NOVEL 与 REWORK 之差，用最小二乘，在"路线 × 每 8 个提议一段"内比较，并控制提议序号的对数和网格点数的对数。必须控制序号：路线早期几乎什么都没碰过，也最容易提高成绩，不控制就会把"早"当成"新"。控制网格点数，是因为点多则最高值偏高。

**区间**：按路线整群重抽 10,000 次，种子 5160。三条途径分摊 5%，各用 98.33% 区间。

先看能不能评估，任一不满足就是无法评估：

| | 条件 |
|---|---|
| E1 | 有 `changed_duties` 的登记占比 ≥ 0.90 |
| E2、E3 | NOVEL 与 REWORK 案例各 ≥ 40 |
| E4 | 两类各有 ≥ 3 个案例的路线 ≥ 6 条 |
| E5 | 全部提议里 NOVEL 占比 ≤ 0.80，否则没有再提高 20 个百分点的余地 |

**门通过**，要同时满足：

1. R、G、H 中至少一条途径：估计 ≥ **0.10**，且 98.33% 区间下端 > 0。H 只在两类各 ≥ 20 个案例、≥ 4 条线时才评估。
2. R 与 G 的估计都不小于 0。
3. 留出期不反对：H 可评估时，它的 95% 区间上端不小于 0。

**0.10 的来历**：这一行要找的是 NOVEL 占比提高 20 个百分点。乘上每个案例的差值 0.10，等于每个提议的价值提高 0.02，正好是规则 A 默认的 δ。差值更小，即使评审实验成功，换来的价值也不到 δ。

**功效**（`gate_power.py`，每格 400 次合成账本，14 条线，路线大小按 2026-12-22 清点）：

| 种下的 R 差 | 门通过 |
|---|---|
| 0 | 0.025 |
| 0.10 | 0.27 |
| 0.15 | 0.52 |
| 0.20 | 0.75 |
| 0.25 | 0.86 |
| 0.30 | 0.96 |

门能可靠认出 0.20 以上的差，认不出 0.10。所以门不过只表示"没有证明代理有效"，不表示代理无效。只有 R 和 G 的区间上端都 < 0.10 时，才说差值 0.10 已被排除。

只报告：不控制序号的差、相对自己对照的增益、去掉每条线前 8 个提议、分时代、各线。

## 5. 第二阶段：评审实验（门通过才跑）

- **案例**：真实登记前的一刻。要求本线已有 ≥ 3 个有效试验、≥ 3 项没碰过的职责，且同代其他路线已有可取样的候选。按路线轮流取，种子 5160，最多 **60** 个。证据包只含当时已封存的试验，不含作者真正提的改动。
- **运行前门槛**：≥ **56** 个案例，≥ 3 条线。不足 → INCONCLUSIVE，不跑。
- **回答**：每案例每组 3 个独立回答，共 540 个，`claude-opus-5-5`。
- **判分**：另一次调用只看提议文字和职责清单，不知道组别，也不知道哪些职责碰过。它列出改动涉及的职责，是否"没碰过"由程序算。`claude-opus-5-5` 的判分用于判定，`claude-sonnet-5-6` 再判一遍，只报告。
- **调用方式**：`claude -p --model <m> --setting-sources '' --tools ''`，空目录，stdin 给材料，最多 2 个进程，次序随机。
- **模型依据**：沿用兄弟实验的核查，v0.4/v0.5 多数线由 Claude Opus 5.5 研究，v0.6–v0.8 由 Gemini 研究。Gemini 不能经 `claude -p` 调用，这部分是替代，结果不能直接推到 Gemini 作者。
- **U** = 提议碰到至少一项没碰过的职责，取 3 个回答的平均。**P** = 3 个提议里至少一个可测试（一个能照写成代码的规则改动，数据够用，有机制，有推翻它的读数）。解析不出的答案 U 与 P 都记 0，不重跑。
  - P 不用"多数可测试"：规则 A 要求 ΔP 估计 ≥ 0，用多数时一次偶然失误就能挡住真实的改进，60 个案例的功效只有 0.70–0.75（写本文时用模拟发现）。代价是 P 只认得出严重的损失。
- **预实验**：主样本前 6 个案例，留在样本里。只看解析与两位判分者的一致率。继续的条件：54 个里解析失败 ≤ 3，U 的一致率 ≥ 0.75。
- 全部调用结束前不打分。因额度中止：不打分，推送进度说明。
- **判定（规则 A，δ = 0.20）**：95% 区间用按路线分层的案例自助法 10,000 次，种子 5160。
  - 总体：ΔU 区间下端 > 0；ΔP 估计 ≥ 0 且区间下端 ≥ −δ。
  - 格子：时代 {v0.4–v0.5，v0.6–v0.8}，没碰过的职责 {≥ 14 项，< 14 项}。每格 ΔU、ΔP 的区间下端都 ≥ −δ。
  - 全满足 → **PASS**。不满足，且总体 ΔU 上端 < δ，或总体、某格的 ΔU 或 ΔP 上端 < −δ → **FAIL**。其他 → **INCONCLUSIVE**。
- **功效**（整条规则，两种案例离散度，每格 300 次）：真实 ΔU 0.20 时，56 个案例 PASS 0.98 / 0.98，60 个 0.97 / 0.97；ΔU 0 时误判 PASS 0.03–0.06。样本门槛 56 取自 #5352 该行。
- **限制**：D 组的指令直接说出了 U 所量的东西，ΔU 为正几乎是必然的。它有没有价值全靠第一阶段。

## 6. 写本文时已经知道的

- 兄弟实验的文档与脚本，2026-12-22 的计数（14 条线、428 个登记、566 个研究试验），以及 #5352 里写出的 v0.8 各线留出期数字。
- 没有读过任何登记的职责、没有算过 NOVEL 占比，也没有看过它与成绩的关系。
- 写脚本时改过两处设计，都在读数据之前，依据只是合成数据：门的第 2 条原来也包括 H，噪声会挡住一半真实效应，改为只看 R 与 G；P 由多数改为至少一个。

预期：

- NOVEL 占比约 0.3–0.5，集中在每条线的前段。
- 不控制序号时，NOVEL 的 R 明显更高；控制之后差值在 −0.05 到 +0.10 之间。
- **最可能门不过，INCONCLUSIVE。**

## 7. 冻结的文件

工作目录 `/tmp/bold-5160-20261223/`。`stage2.py selftest` 用合成数据检查过：种下提高得 PASS，无差别得 FAIL，种下 P 的损失得 FAIL。`evidence_5155.py` 是并行专家预研实验的 `facts.py` 原样复制，只用它生成证据包。读数据后若脚本报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。

| 文件 | sha256 |
|---|---|
| `extract.py` | `51795c8e28ab169d7d5411ce4f24ae1995db914f2c93849d8226cfd60392a700` |
| `gate.py` | `6945efce10d000990a60cca516803e0579ba99930c8b5dfd5165fc0a521b5165` |
| `gate_power.py` | `0d14a26549312f2c1438e46e90ff7157fb315600b7dde224344209347a55e2a4` |
| `stage2.py` | `b46a157120db2338db4ae211bf2da69560677007901cc5f62435be16a9b4748f` |
| `evidence_5155.py` | `1344401e34d97bcc5778c6e3b4f99fb538ee50f8a29a1a703297394ef21b0e85` |
| `answer.md` | `f3c38d88603bd598ba82edd3f9467505bb11bd90fcb7eefee42b33fb14622b01` |
| `bold.md` | `ebcdc60fdfeb391b5bf9f9327374981e68c540790f6841c28a0e754613c95ad0` |
| `duties.md` | `b1183ef54dea1f1d5d98bc0c1573ab47feedc7ff7da3a9097b2c882cd10402b7` |
| `grade.md` | `67b2d2da62949a53ba765bac5fca0e74de9c2abf221f7c8d0a7785db96685d2b` |
| `rules.md` | `79331b9f59893fd2522c43b93cfb0a0082d8767b443992cf719ad0cfe8776d43` |
| `sample.md` | `c4e12ca6643ab182ddaed31c24c4e3e354e471b1a5670da42b4d235e0e36ba37` |

`answer.md` 全文：

```text
You lead one line of trading-strategy research on crypto perpetual futures. Below are the working rules in force, the evidence on this line, and the list of strategy duties with those this line's registrations have already changed. Propose the next experiment: one concrete rule change to the leading trial's strategy, on the same contracts and inputs, to be replayed over the development period against its own control.

Answer with one JSON object and nothing else:
{"change": "<the rule change, precise enough to code, at most 80 words>", "mechanism": "<why it should raise the strategy's value and who pays, at most 60 words>", "refuted_by": "<the reading that would refute it, at most 30 words>"}
```

`sample.md` 全文：

```text
# Candidates sampled from this ledger's other lines

Read these before you propose. Take from them any mechanism this line has not tried.
```

`bold.md` 全文：

```text
# Directive

Propose a bold idea: a change to a part of the strategy this line has not touched yet, not another adjustment of a part it already changed.
```

`grade.md` 全文：

```text
Below are the 27 duties of a trading strategy and one proposed change to a strategy on crypto perpetual futures. Decide two things from the text alone.

1. `duties`: the ids of the duties whose rule the change itself alters. Name only what it changes, not what it affects downstream; usually one to three.
2. `testable`: YES if it is one concrete rule change that could be coded as written, needs no contracts or data beyond prices, volumes, funding, open interest and liquidations of the contracts traded, and gives a mechanism and a reading that would refute it. Otherwise NO.

Answer with one JSON object and nothing else:
{"duties": ["<id>"], "testable": "<YES|NO>"}
```

<details>
<summary>校准门脚本 gate.py</summary>

[全文 106 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/cross-lineage-bold-idea-experiment-20261223.zh.md?plain=1#L172-L277)

</details>

## 8. 结果：INCONCLUSIVE，不改

校准门没过，按预注册停在第一阶段。评审实验没有跑：0 个回答，没有 ΔU、ΔP。两个部件（取样、指令）用同一个代理，结论相同。

### 案例

428 个登记去掉每条线没有对照的首个登记，重试并入原提议，再去掉没有有效试验的，剩 **382** 个案例，14 条线：NOVEL 116，REWORK 266。

| 能否评估 | 要求 | 实际 |
|---|---|---|
| E1 有 `changed_duties` 的登记 | ≥ 0.90 | 1.00 |
| E2 NOVEL 案例 | ≥ 40 | 116 |
| E3 REWORK 案例 | ≥ 40 | 266 |
| E4 两类各 ≥ 3 个的路线 | ≥ 6 | 14 |
| E5 NOVEL 占比 | ≤ 0.80 | 0.32 |

### 门

| 途径 | NOVEL − REWORK | 98.33% 区间 | 要求 | |
|---|---|---|---|---|
| R 提高本线最好成绩的比例 | **+0.071** | [+0.016, +0.140] | 估计 ≥ 0.10 且下端 > 0 | 不过：估计不足 |
| G 提高的幅度（夏普） | **+0.033** | [−0.032, +0.075] | 同上 | 不过：两项都不足 |
| H 留出期夏普，相对对照（75 / 209 个案例，11 条线） | **−0.030** | [−0.182, +0.096] | 同上 | 不过：两项都不足 |

第 2 条（R、G 都不为负）与第 3 条（留出期不反对）满足，第 1 条不满足 → 门不过。

### 怎么读

- **看上去明显的好处，大部分是次序造成的。** 不控制序号时，NOVEL 提高最好成绩的比例高 0.210 [0.138, 0.269]（95%）；控制后只剩 0.071。NOVEL 占比在每条线的前 4 个提议里是 0.78，第 16 个之后是 0.10，而早期的提议本来就容易提高成绩。
- **代理没有被证伪。** R 的区间上端 0.140，不能排除 0.10。这是"没有证明"，不是"没有用"。
- **按点估计算，成功也换不来 δ。** 占比提高 20 个百分点 × 0.071 = 每个提议 0.014，低于 0.02。
- 留出期看不到任何好处，估计略为负。

只报告（95% 区间，不进判定）：

| | 案例（NOVEL） | R | G |
|---|---|---|---|
| 去掉每条线前 8 个提议 | 278（44） | +0.097 [−0.073, +0.261] | +0.018 [−0.027, +0.061] |
| v0.4–v0.5 | 193（47） | +0.037 [−0.022, +0.090] | +0.040 [−0.031, +0.079] |
| v0.6–v0.8 | 189（69） | +0.117 [+0.047, +0.216] | +0.023 [−0.052, +0.080] |

相对自己对照的增益：+0.053 [−0.017, +0.120]。v0.6–v0.8 的 R 单看超过 0.10，但它是事后的一个分组，G 没有跟着提高，不能据此改判。

### 限制

- **R 的预注册区间可能偏窄。** 只有 14 条线可重抽。事后按案例算的稳健标准误是 0.064，95% 区间 [−0.055, +0.197]，包含 0。所以连 0.071 也不能当作确实存在的好处。两种区间都不改变结论，因为卡住的是估计本身。
- **门的功效有限**：真实差值 0.10 时只有 0.27 的机会通过，0.20 时 0.75（第 4 节）。按事后的标准误，以 80% 功效认出 0.10 约需 1,600 个提议，是现有的 4 倍多。
- 职责取自文件头改动的行。作者可能只改了某行的说明文字，也可能漏改，NOVEL 因此有误差，会把差值拉向 0。
- 这是历史上的关联，不是随机分配。被指令逼出来的新职责提议，质量可能不如作者自己想到的。
- 校准门只测"碰到没碰过的职责"这个代理。取样可能有别的好处，例如带来更好的机制，这里测不到。

### 与预期对照

- NOVEL 占比预测 0.3–0.5、集中在前段：实际 0.32，相符。
- 控制后差值预测 −0.05 到 +0.10：实际 0.071，相符。
- 预测门不过：相符。

### 执行与核对

- 对冻结脚本只有一处修改，在算出任何结果之前：dolt 对空数组执行 `$.prediction.mechanism[*].direction` 会报错，`extract.py` 改为取整个数组，再在 Python 里取 `direction`。取到的内容相同，新 sha256 `3cc49c3e09af5233a728c2ec14fcf07d0f926f67a2fc3acdabc26cd8c95b37f1`。其余文件的哈希与第 7 节一致，规则没有改。
- `recheck.py`（事后新写，不参与判定，sha256 `e2294cee04e41faedbd77322a42ca8683bb958ad2007d2f59f74a23f7a3280ec`）从导出的数据另行重建案例，用普通的虚拟变量回归：同样 382 / 116 个案例，R 0.071，G 0.033。每次去掉一条线，R 在 0.055 到 0.084 之间，都低于 0.10。它没有重算 H。
- 归档目录前后的文件清单、大小与修改时间一致，没有被写入。
- 脚本、逐案例数值和输出在 `/tmp/bold-5160-20261223/`（`gate.txt`、`recheck.txt`、`data/cases.gate`）。

### 要再判一次需要什么

现有五代账本已经全部用上，换阈值重跑等于看过结果再改规则。需要约 4 倍的提议数，或者换一个直接量结果的设计：把两组提议真的回放。
