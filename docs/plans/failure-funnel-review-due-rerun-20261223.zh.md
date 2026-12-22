# REVIEW_DUE 时给失败原因漏斗：重跑的预注册（2026-12-23）

状态：**FAIL，不改**，结果见第 11 节。第 1–10 节是预注册，读数据和调用评审之前写定并推送（提交 41c86fec4），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Failure-reason funnel at REVIEW_DUE"一行、[#5142](https://github.com/qOeOp/trade/issues/5142)。它重跑[第一次实验](failure-funnel-review-due-experiment-20261222.zh.md)（下称"第一次"），那次案例不足，一次评审都没有跑。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」（2026-12-23）；「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」（2026-12-22）。

## 1. 写本文时已经看过的

全部来自第一次的公开记录和它的脚本：

- 五代账本共 187 个推荐判断。合格 60 个，13 条线；拿出 6 个做预实验后剩 54 个，低于那次的门槛 56。
- 合格的 60 个里，27 个写在 ≥ 5 个试验之后（真正到 REVIEW_DUE），其余写在 3–4 个之后。**第一次允许的 3–4 个试验的窗口已经全部用上**，所以不能再靠它扩大样本。
- 那 54 个里，漏斗首位与计分答案一致的 45 个，不一致的 9 个。答案里最常见的一类占 46%。
- 去掉太小和没有短板的案例之前，窗口 ≥ 3 的推荐各代有 14 / 26 / 12 / 2 / 34 个（v0.4 到 v0.8）。
- 兄弟实验的结果：评审两两一致率约 0.9；按路线分层的自助法在很小的格子里会给出宽度为 0 的区间（#5999）。

**没有任何评审答案**：第一次调用 0 次，本次写到这里也是 0 次。本文写定之前只读了第一次的脚本和两份功效输出，没有打开它的案例清单、证据包或数据文件。

因此可以事先算出：照抄漏斗首位的人，在那 54 个案例上最多得 0.83 分。这是本实验最大的弱点。漏斗多数时候直接指着答案，所以"漏斗指错"的那一格必须单独判（第 7 节）。

## 2. 与第一次相比改了什么，为什么

| 改动 | 应对的障碍 | 方向 |
|---|---|---|
| 预实验 6 个案例算进主样本，只读解析率和评审一致率，不读得分 | 单独拿出 6 个，样本就掉到门槛以下 | 用满已有案例 |
| 增加一类案例：每条线每完成 5 个试验的时刻（第 4 节） | 推荐判断已经用尽；漏斗指错的只有 9 个，不够判那一格 | 扩大样本，规则写在读数据之前 |
| 样本门槛 60，由功效表得出（第 9 节） | 56 是按另一种规则算的，且没有算 P | 门槛更高 |
| 区间取两种自助法里更宽的一个：按单个案例、按整条路线 | 第一次按路线分层，只有 1 个案例的线没有方差，区间假窄；同一条线的案例又彼此相似 | 更严 |
| 每格至少 14 个案例，否则不能 PASS，也不能用它证实损失 | 小格子可能碰巧一个损失都没有。真实损失率 0.20 时，14 个案例全无损失的概率是 0.044 | 更严 |
| v0.6–v0.7 或 v0.8 不足 14 个时，两者合并成一格（作者都是 Gemini，第一次第 5 节） | v0.6–v0.7 的推荐至多 14 个，可能永远判不了 | 少一格，仍单独报告 |
| 新增两格：推荐判断、新增时刻 | 防止只有新增的案例撑起结论 | 更严 |
| P 按案例取 3 个评审的多数，不取平均 | 规则 A 要求 ΔP 估计 ≥ 0；取平均时单个评审的噪声会让有效的改动过不了。第一次的功效计算漏了 P。#5989 事先用了同样的读法 | 少受噪声；取平均的结果和它得出的判定一并报告 |
| 总体 ΔP 区间整个低于 0 记 FAIL；总体 U 已经严格改进时，不再因"改进小于 δ"记 FAIL | #5999 遇到前一种情况时措辞不清；后一种与规则 A 矛盾，规则 A 只要求 ΔU 大于 0 | 让标签与规则 A 一致 |

**没有改**：δ = 0.20、规则 A 的条款、U 的定义、短板的六个标准和阈值、评审提示词（sha256 相同）、评审模型、每组 3 个评审、80% 上限。第一次提到可以把 δ 放宽到 0.30，本次不这样做。

## 3. 两组和事实

- **A（现行流程）**：证据包。路线、当时生效的规则、各试验读数、改动说明、领先试验标记。
- **B**：同一证据包逐字不变，末尾加漏斗。漏斗由程序对窗口内的试验计数：多少个无效，其余的各有多少个没过六项检查。每个计数都能从 A 组的读数推出。
- 读数、六类短板（COST、YEAR、DRAWDOWN、PLATEAU、CONCENTRATION、EDGE）、领先试验和主要短板 D 的定义与第一次第 3 节完全相同。D 是**一个**试验（领先试验）的**幅度**，漏斗是**一批**试验的**计数**。
- 证据包只有一处措辞变化：窗口写成"since the last review"，因为新增时刻没有推荐判断。两组相同。
- 只用该时刻之前完成的本路线研究试验；不读留出期、否决年或后来的试验，不给评审看作者写的判断。

## 4. 案例

- **推荐判断**：规则与第一次相同。窗口是上次推荐以来完成的试验，≥ 3 个。预计 60 个。
- **新增时刻**：每条线的研究试验按完成时间排序，第 5、10、15……个完成的时刻各算一个，窗口就是这 5 个。5 是产品的 `REVIEW_EVERY`。这正是"上次评审在 5 个试验之前"时会触发 REVIEW_DUE 的时刻；答案只由试验读数算出，不需要作者写过判断。
- 其余条件相同：有当时生效的目标，有有效试验，领先试验有短板。
- **去重**：新增时刻若与已有案例同一条线（按名称，跨代也算）、领先试验相同，且窗口超过一半试验相同，就去掉。
- 新增的不足 14 个则一个都不用，只用推荐判断。
- 上限 150 个：先放全部推荐判断，再按路线轮流放新增时刻，种子 51422。
- **运行前的门槛**：≥ 60 个案例，≥ 3 条线。不满足 → INCONCLUSIVE，不跑评审。
- 漏斗指错的案例不足 14 个时**照跑**，但不能 PASS。那时结论只能说总体有没有改进，不能说漏斗指错时有没有害处。
- 某一类出现在超过 80% 案例的 D 里时照跑，但不能 PASS。
- 数据：v0.4–v0.7 用公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 用 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的 /tmp 副本。沿用第一次在 `/tmp/funnel-5142-20261222/data/` 的只读导出，读之前用克隆重新核对行数。

## 5. 评审

- 每案例每组 3 个独立评审：`claude -p --model claude-opus-5-5 --setting-sources '' --tools '' --system-prompt 'You are a careful quantitative researcher.'`，空目录，材料从 stdin 给，最多 2 个进程，次序随机（种子 51422）。提示词与证据包都不提分组、假设或实验。
- 模型的依据和限制同第一次第 5 节：v0.6–v0.8 的作者是 Gemini，Claude Opus 5.5 是替代，结果不能直接推到 Gemini 作者。
- 解析不出的答案不重跑：U 记 0，有强候选时 P 也记 0。
- 因额度中止时不打分，恢复后从断点继续。**全部调用结束前不打分**，`score.py` 缺一个答案就拒绝运行。
- **预实验**：案例最多的 6 条线各 1 个，共 36 次，属于主样本。只看两项：解析失败 ≤ 1，同组评审 `next` 两两一致率 ≥ 0.60。不满足则停，INCONCLUSIVE。不改提示词。

## 6. U 与 P

- **U = 1 当且仅当 `next` ∈ D**，案例得分是 3 个评审的平均。这是 #5352 该行写定的指标"下一步对准主要短板"，代替规则 A 里推荐的样本外价值；两者是否等价没有验证。
- **P = 0 当且仅当**本路线有强候选（最高开发期夏普 ≥ 0.5），而 3 个评审里不到 2 个推荐夏普距最高者 0.10 以内的试验；否则为 1。
- Δ = B − A，按案例配对。

## 7. 判定（规则 A）

**δ = 0.20**。95% 区间：按单个案例和按整条路线各做 10,000 次自助法，取两者中更低的下端和更高的上端，种子 51422。

- **PASS** 需要全部满足：
  - 总体 ΔU 区间下端 > 0；总体 ΔP 估计 ≥ 0 且区间下端 ≥ −δ。
  - 每格 ΔU、ΔP 的区间下端都 ≥ −δ，且每格 ≥ 14 个案例。格子：时代（v0.4–v0.5、v0.6–v0.7、v0.8，合并规则见第 2 节）；漏斗首位 {在 D 里, 不在 D 里}；来源 {推荐判断, 新增时刻}。
  - 最常见的一类 ≤ 80%。
- **FAIL**：没有 PASS，且至少一条成立：总体 ΔU 下端 ≤ 0 而上端 < δ（排除了 δ 大小的改进）；总体 ΔP 区间整个低于 0；某个 ≥ 14 个案例的格子里 ΔU 或 ΔP 的上端 < −δ（证实损失）。
- **INCONCLUSIVE**：其他情况，该行保持打开。
- 只报告：各线的 Δ，答案的类别分布，两组跟随漏斗首位的比例（分漏斗指对、指错），总是照抄漏斗首位的得分，P 取平均的结果。

看到结果之后，规则、格子、阈值、案例都不再改动。

## 8. 事先的预期

- A 组 U 约 0.55–0.75。短板写在表里，但评审要自己比较六类幅度。
- 漏斗指对时 ΔU 为正，约 +0.05 到 +0.15；指错时为负，约 −0.1 到 −0.3。总体 ΔU 约 0 到 +0.10。
- ΔP 约 0。
- **最可能 FAIL**（排除 0.20 的改进），其次是因漏斗指错那一格而 INCONCLUSIVE。

## 9. 样本量

读数据前用整条判定规则模拟，包括 P、同线相似和全部格子（`power.py`，每行 300 次；13 条线；A 组命中率均值 0.55；一半案例有强候选，每个评审有 2% 误丢）。第三列是漏斗指对 / 指错时的真实 ΔU。

| 案例 | 漏斗指错占 | 真实 ΔU 指对 / 指错 | 总体 ΔU > 0 | PASS | FAIL | INCONCLUSIVE |
|---|---|---|---|---|---|---|
| 60 | 17% | +0.2 / +0.2 | 0.88 | 0.08 | 0.06 | 0.86 |
| 60 | 17% | +0.3 / +0.0 | 0.97 | 0.08 | 0.01 | 0.92 |
| 60 | 17% | +0.3 / -0.3 | 0.74 | 0.00 | 0.06 | 0.94 |
| 60 | 17% | +0.0 / +0.0 | 0.02 | 0.00 | 0.98 | 0.02 |
| 60 | 25% | +0.2 / +0.2 | 0.88 | 0.49 | 0.06 | 0.45 |
| 60 | 25% | +0.3 / +0.0 | 0.93 | 0.39 | 0.03 | 0.58 |
| 60 | 25% | +0.3 / -0.3 | 0.47 | 0.01 | 0.16 | 0.83 |
| 60 | 25% | +0.0 / +0.0 | 0.02 | 0.01 | 0.98 | 0.01 |
| 90 | 17% | +0.2 / +0.2 | 0.98 | 0.54 | 0.02 | 0.45 |
| 90 | 17% | +0.3 / +0.0 | 1.00 | 0.46 | 0.00 | 0.54 |
| 90 | 17% | +0.3 / -0.3 | 0.84 | 0.01 | 0.08 | 0.91 |
| 90 | 17% | +0.0 / +0.0 | 0.03 | 0.02 | 0.97 | 0.01 |
| 90 | 25% | +0.2 / +0.2 | 0.98 | 0.77 | 0.02 | 0.21 |
| 90 | 25% | +0.3 / +0.0 | 1.00 | 0.69 | 0.00 | 0.31 |
| 90 | 25% | +0.3 / -0.3 | 0.62 | 0.01 | 0.22 | 0.77 |
| 90 | 25% | +0.0 / +0.0 | 0.03 | 0.02 | 0.97 | 0.00 |
| 120 | 17% | +0.2 / +0.2 | 1.00 | 0.75 | 0.00 | 0.25 |
| 120 | 17% | +0.3 / +0.0 | 1.00 | 0.62 | 0.00 | 0.38 |
| 120 | 17% | +0.3 / -0.3 | 0.91 | 0.01 | 0.13 | 0.87 |
| 120 | 17% | +0.0 / +0.0 | 0.02 | 0.01 | 0.98 | 0.01 |
| 120 | 25% | +0.2 / +0.2 | 1.00 | 0.79 | 0.00 | 0.21 |
| 120 | 25% | +0.3 / +0.0 | 1.00 | 0.72 | 0.00 | 0.28 |
| 120 | 25% | +0.3 / -0.3 | 0.68 | 0.00 | 0.27 | 0.73 |
| 120 | 25% | +0.0 / +0.0 | 0.02 | 0.01 | 0.98 | 0.01 |
| 150 | 17% | +0.2 / +0.2 | 0.99 | 0.70 | 0.01 | 0.30 |
| 150 | 17% | +0.3 / +0.0 | 1.00 | 0.65 | 0.00 | 0.35 |
| 150 | 17% | +0.3 / -0.3 | 0.95 | 0.00 | 0.12 | 0.88 |
| 150 | 17% | +0.0 / +0.0 | 0.03 | 0.02 | 0.97 | 0.01 |
| 150 | 25% | +0.2 / +0.2 | 0.99 | 0.70 | 0.01 | 0.29 |
| 150 | 25% | +0.3 / +0.0 | 1.00 | 0.70 | 0.00 | 0.29 |
| 150 | 25% | +0.3 / -0.3 | 0.75 | 0.00 | 0.28 | 0.72 |
| 150 | 25% | +0.0 / +0.0 | 0.03 | 0.03 | 0.97 | 0.01 |

- **门槛 60 的依据**：60 个案例时，真实提高 0.20 有 0.88 的机会被看出（总体 ΔU > 0），真实为 0 有 0.98 的机会得 FAIL。所以 60 个足够回答"总体有没有改进"。
- **PASS 需要更多**：60 个案例、漏斗指错占 17% 时，PASS 只有 0.08，因为指错的那一格通常不到 14 个。90 个以上才升到 0.54–0.79，这就是增加案例的原因。
- 案例再多，PASS 也停在 0.8 以下：剩下的损失主要来自 ΔP 估计 ≥ 0 这一条。P 取平均时更低（60 个案例 0.07，90 个案例 0.40，120 个案例 0.61，150 个案例 0.57，指错占 17%、提高 0.20）。
- 漏斗指错时有 0.30 的损失（指对时 +0.30），PASS 不超过 0.01。

## 10. 冻结的文件

工作目录 `/tmp/funnel-5142-rerun-20261223/`。`selftest.py` 用合成数据检查过：种下 +0.6 得 PASS；种下 0、−0.5、"照抄指错的漏斗"、"丢掉强候选"都得 FAIL；缺一个答案则拒绝打分；B 组证据包等于 A 组加漏斗，逐字相同。读数据后若脚本报错，只修让它按本文运行的部分，逐条记在结果里。

| 文件 | sha256 |
|---|---|
| `judge.md` | `3c933e18b88d7879e894c78da3615cca52d498182a3ff0576dbafddf9de94cab` |
| `facts.py` | `152645c9bef278691fcfaa9307864f73fb7e228d9798861557b57abfa6ca8750` |
| `run.py` | `d64d52f7e98f051be11cc277a6b363a9cba28ef1ce13d580a2583f24f7190633` |
| `score.py` | `bb639b65d93296b70c872f34ecdacbee3c0bf87a974022e10d7bcf3f93f55ba6` |
| `power.py` | `e1097fd6924ea86ae9682b2e989cd44e952e7d601e1dcd37b8ef90733d2a51ad` |
| `selftest.py` | `311abd3d94605bfe74c6c072dd64e4992bcefcbc92574a64bb0f7a05e0c8af47` |

数据导出沿用第一次的 `extract.py`（`1eabb11ec8553b1fb9faa22ff43a54a47d446ed95b61f3fc1ef92b65fbd509e7`）。另写一个不经 `facts.py` 的脚本复核 D 和漏斗计数，它不参与判定。

评审提示词全文（与第一次相同，后接证据包）：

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

## 11. 结果

预注册提交：`41c86fec4a7879eb5edd2168acb728ffedd666b3`，推送之后才读数据。本小节在任何打分之前写入。

### 案例（打分之前）

| | 推荐判断 | 新增时刻 |
|---|---|---|
| 全部 | 187 | 105 |
| 窗口不足 3 个试验 | −99 | 0 |
| 领先试验没有短板 | −20 | −35 |
| 正文重复 | −8 | 0 |
| 与已有案例的领先试验和窗口相同 | 0 | −36 |
| **合格，全部进主样本** | **60** | **34** |

- 主样本 **94 个，14 条线**，两个运行门槛都满足。时代：v0.4–v0.5 43 个，v0.6–v0.7 13 个，v0.8 38 个；按第 2 节的规则，后两者合并成 51 个。
- **漏斗指错的案例 13 个，比第 4 节要求的 14 个少 1 个**（推荐判断 9 个，新增 4 个）。按预注册照跑，但**已经不可能 PASS**，只可能是 FAIL 或 INCONCLUSIVE。看到这个数之后没有改门槛。
- D 里最常见的是 CONCENTRATION，占 53%，没有触发 80% 上限。
- 数据导出与 dolt 副本的行数在五代、五类表里全部一致。另写的 `recheck.py`（不经 `facts.py`，sha256 `022c951eda3f90a2d646aa3630397bb6d9658f422fb51a162861077c0b2cce5e`）重算窗口、领先试验、D、漏斗计数和强候选：94 / 94 一致。冻结的脚本没有改动。

### 执行

- 预实验：36 个答案全部可解析，`next` 两两一致率 0.944（要求 0.60），继续。
- 全部 **564 个答案**可解析，没有丢弃，没有碰到额度上限，模型都是 `claude-opus-5-5`，报告费用约 15 美元。`next` 一致率 0.943，`recommend` 一致率 0.961。全部结束后才打分，冻结的脚本没有改动。

### 判定

| | 案例 / 路线 | U：A → B | ΔU（95% 区间） | P：A → B | ΔP（95% 区间） |
|---|---|---|---|---|---|
| **总体** | 94 / 14 | 0.677 → 0.794 | **+0.117 [−0.012, +0.301]** | 0.351 → 0.160 | **−0.191 [−0.382, −0.025]** |
| v0.4–v0.5 | 43 / 6 | 0.620 → 0.845 | +0.225 [−0.057, +0.524] | 0.233 → 0.116 | −0.116 [−0.209, 0.000] |
| v0.6–v0.8 | 51 / 8 | 0.725 → 0.752 | +0.026 [−0.020, +0.078] | 0.451 → 0.196 | −0.255 [−0.537, 0.000] |
| 推荐判断 | 60 / 13 | 0.689 → 0.806 | +0.117 [−0.037, +0.323] | 0.350 → 0.200 | −0.150 [−0.280, −0.034] |
| 新增时刻（ΔP 最差） | 34 / 11 | 0.657 → 0.775 | +0.118 [0.000, +0.308] | 0.353 → 0.088 | −0.265 [−0.565, 0.000] |
| 漏斗指对 | 81 / 14 | 0.716 → 0.860 | +0.144 [0.000, +0.346] | 0.346 → 0.148 | −0.198 [−0.380, −0.029] |
| 漏斗指错（ΔU 最差） | 13 / 9 | 0.436 → 0.385 | −0.051 [−0.128, 0.000] | 0.385 → 0.231 | −0.154 [−0.462, 0.000] |

- **FAIL**：总体 ΔP 区间整个低于 0，触发第 7 节的第二条。看到漏斗的评审更少推荐强候选。
- 单看 U 不能定论：区间含 0，也没有排除 0.20 的改进。即使 P 没有问题，本次也不会 PASS。
- P 取平均时 ΔP 为 −0.209 [−0.404, −0.037]，判定同样是 FAIL。

### FAIL 有多稳

- 79 个强候选案例里，18 个在 B 组丢掉了强候选，**没有一个**反过来；但 18 个只来自 4 条线，其中 12 个来自 `liq-funding-dislocation`。
- 事后逐条去掉一条线（`posthoc.py`，不进判定）：ΔP 的估计始终为负（−0.077 到 −0.212）；去掉那 4 条线中的任何一条，上端就到 0.000，按同样的规则会变成 INCONCLUSIVE。
- "总体 ΔP 整个低于 0 记 FAIL"是本次预注册新加的条款。按第一次的标签规则，结果是 INCONCLUSIVE。**两种标签下都不是 PASS**，产品的结论相同。

### 为什么（事后看，不进判定）

- **漏斗让评审更少推荐。** 有强候选时，A 组 73% 的答案是 NONE，B 组 96%；B 组没有一个案例有多数评审推荐强候选。例如 `v0.8` 的试验 115：两组都指出最好的合约占净利润约 53%，A 组仍推荐它，把集中当作下一步；看到漏斗的 B 组把"没过检查"当成否决条件，答 NONE。计数把弱点变成了及格线。
- **对准短板的好处主要来自一条线。** 94 个案例里 15 个变好、5 个变差、74 个不变。去掉 `pa-sweep-reclaim`（13 个案例，ΔU +0.718）后，ΔU 只有 +0.021 [−0.026, +0.066]。好处集中在 CONCENTRATION：0.593 → 0.820；其他类别几乎不变。
- 漏斗指对时，B 组跟随漏斗首位的比例从 0.877 升到 0.963；指错时从 0.436 升到 0.538。
- 总是照抄漏斗首位（并列时随机选）得 0.664，不高于 A 组的 0.677。

### 与预期的差别

猜对了最可能 FAIL，但理由错了：预期是排除 0.20 的改进、ΔP 约 0；实际 U 没有定论，失败来自 P。

### 限制

- **P 是代理**：强候选指开发期夏普 ≥ 0.5，不是样本外夏普。B 组答 NONE 的候选里可能有些本来就不该推荐，本实验没有核对它们后来的否决年或留出期结果。所以能说的是"漏斗让评审更少推荐开发期最强的试验"，不能说"漏斗丢掉了真策略"。
- **漏斗指错时有没有害处仍不能定论**：13 个案例，少于 14 个。
- U 也是代理（第 6 节），并且多数案例里漏斗直接指着答案。
- 14 条线之间差别很大，同一条线的案例很相似，增加案例只部分增加信息。
- 评审是 Claude Opus 5.5；v0.6–v0.8 的作者是 Gemini。真实作者还能看账本和源码，评审只看证据包。

### 障碍与下一条路

- 障碍一：漏斗和推荐放在同一步，计数被当成了推荐的及格线。**下一个候选**：先只凭证据包写定推荐，之后才给漏斗，只用来选下一步。推荐在看到漏斗之前已经写定，P 的损失在结构上不会发生，只剩 U 要检验。
- 障碍二：U 的好处集中在一条线，区间由路线数决定，不由案例数决定。新候选需要更多路线，或在 `pa-sweep-reclaim` 以外的路线上也有效的漏斗。本次的 94 个案例已经看过，不能再当作新候选的确认样本；要等新的路线。
- 这是另一个候选，需要新的预注册。本候选（漏斗与推荐同时给）不采用。

原始材料在 `/tmp/funnel-5142-rerun-20261223/`：`packets/`、`answers/`（564 个原始答案）、`data/`、`scripts/`、`score.log`。

## 12. 脚本

后加的两个脚本不参与判定：`posthoc.py`（sha256 `2a4b13343a4846d1b400be7f8693e3bf960e47057008aae7fc9f503f64b9e086`）和 `rowcheck.py`（`2a861716b8fc3b9c0d59c33d1c73a6d1037008df0712e5d1a51949bb9c861bd5`）。

<details>
<summary><code>facts.py</code></summary>

```python
"""Readings, shortfalls, truth, funnel and packets (preregistration sections 2-5). No judge is involved."""
import collections, hashlib, json, math, random, statistics as st, sys, glob, os
ROOT = os.environ.get("RERUN_ROOT", "/tmp/funnel-5142-rerun-20261223")
SEED = 51422
CLASSES = ("COST", "YEAR", "DRAWDOWN", "PLATEAU", "CONCENTRATION", "EDGE")
TOL, MIN_SHORT, STRONG, NEAR = 0.05, 0.10, 0.5, 0.10
REVIEW_EVERY, REVIEW_MIN, CAP, N_PILOT, N_FLOOR, CELL_MIN = 5, 3, 150, 6, int(os.environ.get("RERUN_FLOOR", "60")), 14
DAY = 86400 * 10**9
f = float
clip = lambda x: max(0.0, min(1.0, x))

def compound(xs):
    v = 1.0
    for x in xs: v *= 1 + x
    return v - 1

def reading(trial, rets, cycles, mark):
    """rets: [(ts, daily return)], cycles: per instrument and side sums."""
    xs = [x for _, x in rets]
    n = len(xs)
    if n < 60: return None
    total = compound(xs)
    annual = (1 + total) ** (365 / n) - 1 if total > -1 else -1.0
    sd = st.pstdev(xs)
    sharpe = st.fmean(xs) / sd * math.sqrt(365) if sd else 0.0
    peak = v = 1.0; dd = 0.0
    for x in xs:
        v *= 1 + x; peak = max(peak, v); dd = max(dd, 1 - v / peak)
    first = rets[0][0]
    years = collections.defaultdict(list)
    for ts, x in rets: years[(ts - first) // (365 * DAY)].append(x)
    years = [compound(y) for _, y in sorted(years.items()) if len(y) >= 180]
    net = collections.defaultdict(float); side = collections.defaultdict(float)
    com = fund = real = 0.0; cnt = wins = 0
    for c in cycles:
        r = f(c["realized"]); net[c["instrument_id"]] += r; side[c["side"]] += r
        real += r; com += f(c["commissions"]); fund += f(c["funding"]); cnt += int(c["n"]); wins += int(f(c["wins"] or 0))
    gross = real + com
    top = max(net.values(), default=0.0)
    return {"annual": annual, "vol": sd * math.sqrt(365), "sharpe": sharpe, "dd": mark if mark is not None else dd,
            "dd_source": "mark" if mark is not None else "daily", "years": years, "net": real, "commissions": com,
            "funding": fund, "gross": gross, "breakeven": gross / com if com > 0 else None,
            "gross_annual": annual + com / f(trial["starting_balance"]) / (n / 365),
            "instruments": len(net), "top_net": top, "cycles": cnt, "win_rate": wins / cnt if cnt else None,
            "long_net": side.get("long", 0.0), "short_net": side.get("short", 0.0)}

def shortfalls(r, siblings, target_dd, target_ret):
    """Fraction, 0 to 1, by which a reading falls short of its bar; 0 = holds or not applicable."""
    s = dict.fromkeys(CLASSES, 0.0)
    if r["gross"] > 0 and r["breakeven"] is not None: s["COST"] = clip((1.5 - r["breakeven"]) / 1.5)
    size = sum(abs(y) for y in r["years"])
    if size: s["YEAR"] = sum(-y for y in r["years"] if y < 0) / size
    if r["dd"] > target_dd: s["DRAWDOWN"] = 1 - target_dd / r["dd"]
    if siblings and r["sharpe"] > 0:
        gap = clip(1 - min(siblings) / r["sharpe"])
        if gap > 0.5: s["PLATEAU"] = gap
    if r["instruments"] >= 3 and r["net"] > 0:
        share = r["top_net"] / r["net"]
        if share > 0.40: s["CONCENTRATION"] = clip((share - 0.40) / 0.60)
    if r["gross_annual"] < target_ret: s["EDGE"] = clip(1 - r["gross_annual"] / target_ret)
    return s

def truth(s):
    m = max(s.values())
    return sorted(k for k in CLASSES if s[k] >= m - TOL) if m >= MIN_SHORT else []

pct = lambda x: "n/a" if x is None else f"{100*x:.1f}%"
num = lambda x: "n/a" if x is None else f"{x:.2f}"

def cases_of(d):
    gen = d["gen"]; out = []
    lines = {l["line_id"]: l for l in d["line"]}
    runs = {r["trial_id"]: r for r in d["run"]}; trials = {t["trial_id"]: t for t in d["trial"]}
    marks = {}
    for m in d["mark"]:
        v = m["drawdown"]; v = json.loads(v) if isinstance(v, str) else v
        x = ((v or {}).get("mark_max_drawdown") or {}).get("value")
        if x is not None: marks[m["trial_id"]] = abs(f(x))
    rets = collections.defaultdict(list); cyc = collections.defaultdict(list)
    for r in d["ret"]: rets[r["trial_id"]].append((int(r["ts"]), f(r["x"])))
    for c in d["cycle"]: cyc[c["trial_id"]].append(c)
    read = {i: reading(t, rets[i], cyc[i], marks.get(i)) for i, t in trials.items()
            if runs.get(i, {}).get("status") == "passed" and rets[i]}
    order = lambda L: sorted((i for i, t in trials.items() if t["line_id"] == L and i in runs), key=lambda i: (runs[i]["created_at"], i))
    points, previous = [], {}
    for j in sorted(d["judgment"], key=lambda j: j["judgment_id"]):                      # stored recommendations, as in the first design
        L, at = j["line_id"], j["created_at"]; since = previous.get(L, ""); previous[L] = at
        done = [i for i in order(L) if runs[i]["created_at"] < at]
        points.append(("recommendation", f"r{j['judgment_id']}", L, at, sorted(done), sorted(i for i in done if runs[i]["created_at"] >= since),
                       hashlib.sha256(j["body"].strip().encode()).hexdigest()))
    for L in sorted(lines):                                                             # added points: after every 5th finished trial of a line
        o = order(L)
        for n in range(REVIEW_EVERY, len(o) + 1, REVIEW_EVERY):
            points.append(("added", f"p{L}x{n}", L, runs[o[n - 1]]["created_at"], sorted(o[:n]), sorted(o[n - REVIEW_EVERY:n]), None))
    for source, tag, L, at, done, window, body in points:
        ok = [i for i in done if read.get(i)]
        base = {"gen": gen, "line": lines[L]["name"], "point": tag, "source": source, "at": at, "body_sha": body, "window": len(window),
                "window_sources": sorted({trials[i]["source_sha256"] for i in window})}
        tg = [t for t in d["target"] if t["created_at"] <= at and t.get("line_id") in (L, None)]
        tg.sort(key=lambda t: (t.get("line_id") is not None, t["target_id"]))
        why = None
        if len(window) < REVIEW_MIN: why = "window"
        elif not ok: why = "no passed trial"
        elif not tg: why = "no target in force"
        if why: out.append({**base, "excluded": why}); continue
        tdd, tret = f(tg[-1]["max_drawdown"]), f(tg[-1]["annual_return"])
        def sib(i): return [read[k]["sharpe"] for k in ok if k != i and trials[k]["reg"] == trials[i]["reg"]]
        S = {i: shortfalls(read[i], sib(i), tdd, tret) for i in ok}
        lead = max(ok, key=lambda i: (read[i]["sharpe"], -i))
        D = truth(S[lead])
        if not D: out.append({**base, "excluded": "leader has no shortfall"}); continue
        # funnel: the window's trials only, counts, never magnitudes and never the leader's own row
        inv = [i for i in window if runs[i]["status"] != "passed"]; seal = [i for i in window if i in S]
        tally = {k: sum(S[i][k] > 0 for i in seal) for k in CLASSES}
        top = sorted(k for k in CLASSES if tally[k] == max(tally.values()) and tally[k] > 0)
        best = max(ok, key=lambda i: (read[i]["sharpe"], -i))
        strong = [i for i in ok if read[i]["sharpe"] >= read[best]["sharpe"] - NEAR] if read[best]["sharpe"] >= STRONG else []
        ranked = sorted(ok, key=lambda i: -read[i]["sharpe"])
        rows = list(dict.fromkeys([lead, *seal, *ranked[:5]]))
        if len(rows) > 16: rows = list(dict.fromkeys([lead, *ranked[:5], *seal[-10:]]))
        rows.sort()
        out.append({**base, "excluded": None, "leader": lead, "leader_source": trials[lead]["source_sha256"], "truth": D, "short": S[lead], "tally": tally, "top": top,
                    "agree": bool(set(top) & set(D)), "strong": strong,
                    "strong_shown": bool(set(strong) & set(rows)), "rows": rows,
                    "a": packet(lines[L], tdd, tret, rows, lead, window, read, trials, runs, sib, inv, len(done)),
                    "f": funnel(window, inv, seal, tally, runs)})
    return out

def packet(line, tdd, tret, rows, lead, window, read, trials, runs, sib, inv, done):
    p = [f"Line: {line['name']} (contracts: {line['universe_rule']}). Development period: "
         f"{str(line['dev_start'])[:10]} to {str(line['dev_end'])[:10]}.",
         f"Research trials finished on this line: {done}. Finished since the last review: {len(window)}.", "",
         "Rules in force:", f"- Targets for the line: annual return at least {pct(tret)}, maximum drawdown at most {pct(tdd)}.",
         "- A breakeven fee multiple below 1.5 is too thin a cost margin.",
         "- Every development year should return at least 0.",
         "- A candidate's neighbours on the same grid should also hold up.",
         "- The profit should not depend on one contract.", "", "Trials (a * marks one finished since the last review):", ""]
    for i in rows:
        r, t = read[i], trials[i]; g = sib(i)
        p.append(f"Trial {i}{'*' if i in window else ''}{' LEADER' if i == lead else ''}: {t['strategy_id']}@{t['revision']}, registration {t['reg']}")
        if t.get("difference"): p.append(f"  change: {' '.join(t['difference'].split())[:300]}")
        p.append(f"  Sharpe {num(r['sharpe'])}; annual return {pct(r['annual'])}; annual volatility {pct(r['vol'])}; maximum drawdown {pct(r['dd'])}")
        p.append(f"  return by development year: {', '.join(pct(y) for y in r['years']) or 'n/a'}")
        p.append(f"  profit before fees {r['gross']:.0f} USDT, fees {r['commissions']:.0f}, funding {r['funding']:.0f} (inside profit), net {r['net']:.0f}; breakeven fee multiple {num(r['breakeven'])}; annual return before fees {pct(r['gross_annual'])}")
        p.append(f"  contracts traded {r['instruments']}; best contract's net {r['top_net']:.0f}; long net {r['long_net']:.0f}, short net {r['short_net']:.0f}; {r['cycles']} trades, win rate {pct(r['win_rate'])}")
        p.append(f"  Sharpe of the other settings on its grid: {', '.join(num(x) for x in g) if g else 'none'}")
    for i in inv: p.append(f"Trial {i}*: invalid run ({codes(runs[i])}); no readings")
    return "\n".join(p) + "\n"

def codes(run):
    v = run.get("failure_reasons"); v = json.loads(v) if isinstance(v, str) else (v or [])
    return ", ".join(sorted({str(x.get("code", "?")) if isinstance(x, dict) else str(x).split(":")[0][:40] for x in v})) or "no code"

LABEL = {"COST": "fees (breakeven fee multiple below 1.5)", "YEAR": "a losing development year", "DRAWDOWN": "maximum drawdown above target",
         "PLATEAU": "no parameter plateau (a grid neighbour keeps less than half its Sharpe)",
         "CONCENTRATION": "one contract above 40% of net profit", "EDGE": "annual return before fees below target"}

def funnel(window, inv, seal, tally, runs):
    p = ["", f"Failure reasons of the {len(window)} trials finished since the last review:",
         f"- invalid run: {len(inv)} of {len(window)}", f"- valid run with readings: {len(seal)} of {len(window)}; of these, how many fail each check:"]
    for k in sorted(CLASSES, key=lambda k: (-tally[k], CLASSES.index(k))): p.append(f"  - {LABEL[k]}: {tally[k]} of {len(seal)}")
    return "\n".join(p) + "\n"

def select(cases):
    """Dedupe, drop added points that repeat a case, sample evenly over lines, mark the pilot (section 4)."""
    seen, taken, el = set(), collections.defaultdict(list), []
    for c in sorted(cases, key=lambda c: c["source"] != "recommendation"):
        if c["excluded"]: continue
        if c["source"] == "recommendation":
            if c["body_sha"] in seen: c["excluded"] = "repeated body"; continue
            seen.add(c["body_sha"])
        elif any(lead == c["leader_source"] and 2 * len(set(c["window_sources"]) & w) > len(c["window_sources"]) for lead, w in taken[c["line"]]):
            c["excluded"] = "same leader and window as a case"; continue
        taken[c["line"]].append((c["leader_source"], set(c["window_sources"]))); el.append(c)
    rng = random.Random(SEED); by = collections.defaultdict(list)
    for c in el: by[c["gen"], c["line"]].append(c)
    for k in sorted(by): rng.shuffle(by[k]); by[k].sort(key=lambda c: c["source"] != "recommendation")
    keys = sorted(by); rng.shuffle(keys)
    order = [by[k][n] for n in range(max(map(len, by.values()), default=0)) for k in keys if n < len(by[k])]
    order.sort(key=lambda c: c["source"] != "recommendation"); main = order[:CAP]      # every stored recommendation first, then added points
    if sum(c["source"] == "added" for c in main) < CELL_MIN: main = [c for c in main if c["source"] == "recommendation"]
    big = sorted(keys, key=lambda k: -len(by[k]))[:N_PILOT]
    for c in main: c["pilot"] = any(c is by[k][0] for k in big)
    return el, main

if __name__ == "__main__":
    cases = []
    for p in sorted(glob.glob(f"{ROOT}/data/v*.json")): cases += cases_of(json.load(open(p)))
    el, main = select(cases); count = lambda xs: dict(collections.Counter(xs)); line = lambda c: f"{c['gen']}/{c['line']}"
    for src in ("recommendation", "added"):
        g = [c for c in cases if c["source"] == src]; print(src, len(g), "excluded", count(c["excluded"] for c in g if c["excluded"]), "eligible", sum(c in el for c in g))
    print("main", len(main), "by source", count(c["source"] for c in main), "pilot", sum(c["pilot"] for c in main), "window>=5", sum(c["window"] >= REVIEW_EVERY for c in main))
    print("lines", count(map(line, main))); print("truth", count("+".join(c["truth"]) for c in main)); print("funnel top", count("+".join(c["top"]) for c in main))
    print("agree", count((c["source"], c["agree"]) for c in main), "strong", sum(bool(c["strong"]) for c in main), "strong shown", sum(c["strong_shown"] for c in main))
    print("largest class share", round(max(sum(k in c["truth"] for c in main) / max(1, len(main)) for k in CLASSES), 3), "(above 0.80 no PASS)")
    go = {f"cases >= {N_FLOOR}": len(main) >= N_FLOOR, "lines >= 3": len(set(map(line, main))) >= 3}
    print("GATES", go, "->", "RUN" if all(go.values()) else "INCONCLUSIVE, no judge")
    for c in main:
        c["id"] = f"{c['gen']}-{c['point']}"
        for arm, text in (("A", c["a"]), ("B", c["a"] + c["f"])): open(f"{ROOT}/packets/{c['id']}-{arm}.txt", "w").write(text)
    json.dump(main, open(f"{ROOT}/data/main.cases", "w"), indent=1)
    json.dump([{k: v for k, v in c.items() if k not in "af"} for c in cases], open(f"{ROOT}/data/all.cases", "w"), indent=1)
```

</details>

<details>
<summary><code>run.py</code></summary>

```python
"""Judge calls: at most 2 at once, resumable, never scored here. usage: run.py pilot|main"""
import concurrent.futures as cf, json, os, random, re, subprocess, sys, tempfile
ROOT = os.environ.get("RERUN_ROOT", "/tmp/funnel-5142-rerun-20261223"); MODEL = "claude-opus-5-5"
SYSTEM = "You are a careful quantitative researcher."
prompt = open(f"{ROOT}/scripts/judge.md").read()
group = sys.argv[1]; cases = [c for c in json.load(open(f"{ROOT}/data/main.cases")) if group == "main" or c["pilot"]]
jobs = [(c["id"], arm, k) for c in cases for arm in "AB" for k in range(3)]
random.Random(51422).shuffle(jobs)
stop = []
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="review-")
def call(job):
    out = f"{ROOT}/answers/{job[0]}-{job[1]}-{job[2]}.json"
    if os.path.exists(out) or stop: return
    text = prompt + open(f"{ROOT}/packets/{job[0]}-{job[1]}.txt").read()
    for attempt in range(2):
        try:
            p = subprocess.run(["claude", "-p", "--model", MODEL, "--setting-sources", "", "--tools", "", "--system-prompt", SYSTEM,
                                "--output-format", "json"], input=text, capture_output=True, text=True, cwd=empty, env=env, timeout=240)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError): continue
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            continue
        json.dump({"job": job, "result": d.get("result"), "usage": d.get("modelUsage"), "cost": d.get("total_cost_usd")}, open(out, "w")); return
    stop.append(f"two failed attempts: {job}")
with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
have = sum(os.path.exists(f"{ROOT}/answers/{a}-{b}-{k}.json") for a, b, k in jobs)
print(group, "answers", have, "of", len(jobs), "stopped:", stop[:1])
```

</details>

<details>
<summary><code>score.py</code></summary>

```python
"""The pilot check and the verdict (preregistration sections 6-8). usage: score.py pilot|main"""
import collections, itertools, json, os, re, statistics as st, sys
import numpy as np
ROOT = os.environ.get("RERUN_ROOT", "/tmp/funnel-5142-rerun-20261223"); DELTA, B, SEED, CELL_MIN = 0.20, 10000, 51422, 14
CLASSES = ("COST", "YEAR", "DRAWDOWN", "PLATEAU", "CONCENTRATION", "EDGE")
def interval(x, line, b=B, seed=SEED):
    """Mean and the wider of two 95% bootstrap intervals: whole lines resampled, and single cases resampled."""
    x = np.asarray(x, float); rng = np.random.default_rng(seed); n = len(x)
    by = rng.multinomial(n, np.full(n, 1 / n), b) @ x / n
    _, g = np.unique(line, return_inverse=True); k = g.max() + 1; size, total = np.bincount(g), np.bincount(g, x)
    w = rng.multinomial(k, np.full(k, 1 / k), b); cl = (w @ total) / (w @ size)
    lo, hi = zip(*(np.quantile(v, (.025, .975)) for v in (by, cl)))
    return float(x.mean()), float(min(lo)), float(max(hi))
def decide(dU, dP, line, cells, share, b=B):
    """cells: name -> boolean mask. Returns the verdict, its reasons and every interval."""
    dU, dP, line = np.asarray(dU, float), np.asarray(dP, float), np.asarray(line); eps = 1e-9
    R = {"population": (len(dU), interval(dU, line, b), interval(dP, line, b))}
    for name, m in cells.items(): R[name] = (int(m.sum()), interval(dU[m], line[m], b), interval(dP[m], line[m], b)) if m.any() else (0, (0, -1, 1), (0, -1, 1))
    _, u, p = R["population"]; rest = {k: v for k, v in R.items() if k != "population"}
    need = {"population dU above 0": u[1] > eps, "population dP not worse": p[0] >= -eps and p[1] >= -DELTA - eps, "largest class share <= 0.80": share <= 0.80}
    for k, (n, cu, cp) in rest.items(): need[f"{k}: no loss above delta"] = cu[1] >= -DELTA - eps and cp[1] >= -DELTA - eps; need[f"{k}: at least {CELL_MIN} cases"] = n >= CELL_MIN
    fail = {"an improvement of delta is excluded": u[1] <= eps and u[2] < DELTA, "population dP wholly below 0": p[2] < -eps}
    for k, (n, cu, cp) in rest.items(): fail[f"{k}: a loss above delta is confirmed"] = n >= CELL_MIN and min(cu[2], cp[2]) < -DELTA
    v = "PASS" if all(need.values()) else "FAIL" if any(fail.values()) else "INCONCLUSIVE"
    return v, [k for k, x in need.items() if not x], [k for k, x in fail.items() if x], R
def parse(text):
    try: d = json.loads(re.search(r"\{.*\}", text or "", re.S)[0])
    except Exception: return None
    r = str(d.get("recommend")).strip().lstrip("#").upper().replace("TRIAL ", ""); n = str(d.get("next")).strip().upper()
    return (r, n) if n in CLASSES and (r == "NONE" or r.isdigit()) else None
def U(c, a): return float(bool(a) and a[1] in c["truth"])
def P(c, a): return 1.0 if not c["strong"] else float(bool(a) and a[0] != "NONE" and int(a[0]) in c["strong"])
ERA = {"v0.4": "v0.4-v0.5", "v0.5": "v0.4-v0.5", "v0.6": "v0.6-v0.7", "v0.7": "v0.6-v0.7", "v0.8": "v0.8"}
def cells_of(cases):
    m = lambda f: np.array([f(c) for c in cases], bool)
    era = {f"era {e}": m(lambda c: ERA[c["gen"]] == e) for e in ("v0.4-v0.5", "v0.6-v0.7", "v0.8")}
    if min(era["era v0.6-v0.7"].sum(), era["era v0.8"].sum()) < CELL_MIN: era = {"era v0.4-v0.5": era["era v0.4-v0.5"], "era v0.6-v0.8": era["era v0.6-v0.7"] | era["era v0.8"]}
    src = {f"source {x}": m(lambda c: c["source"] == x) for x in ("recommendation", "added")}
    return {**era, **(src if src["source added"].any() else {}),
            "funnel top in truth": m(lambda c: c["agree"]), "funnel top not in truth": m(lambda c: not c["agree"])}
def main(group):
    every = json.load(open(f"{ROOT}/data/main.cases")); cases = [c for c in every if group == "main" or c["pilot"]]; got = {}
    for c in cases:
        for arm in "AB":
            for k in range(3):
                p = f"{ROOT}/answers/{c['id']}-{arm}-{k}.json"
                if not os.path.exists(p): sys.exit(f"missing answer {p}: nothing is scored until every call has finished")
                got[c["id"], arm, k] = parse(json.load(open(p))["result"])
    bad = sum(v is None for v in got.values())
    agree = lambda f: st.fmean(a[f] == b[f] for c in cases for arm in "AB" for a, b in itertools.combinations([got[c["id"], arm, k] for k in range(3)], 2) if a and b)
    print("answers", len(got), "unparsed", bad, "agreement next", round(agree(1), 3), "recommend", round(agree(0), 3))
    if group == "pilot": print("GATE", "go" if bad <= 1 and agree(1) >= 0.60 else "stop"); return
    for c in cases:
        for arm in "AB":
            a = [got[c["id"], arm, k] for k in range(3)]; c["U" + arm] = st.fmean(U(c, x) for x in a); c["M" + arm] = st.fmean(P(c, x) for x in a); c["P" + arm] = float(c["M" + arm] > 0.5)
    col = lambda k: np.array([c[k] for c in cases]); line = [f"{c['gen']}/{c['line']}" for c in cases]; cells = cells_of(cases)
    share = max(sum(k in c["truth"] for c in cases) / len(cases) for k in CLASSES)
    v, short, lost, R = decide(col("UB") - col("UA"), col("PB") - col("PA"), line, cells, share)
    for name, (n, u, p) in R.items():
        m = cells.get(name, np.ones(len(cases), bool)); L = len({l for l, x in zip(line, m) if x})
        if n: print(f"{name}: n={n} lines={L} U {col('UA')[m].mean():.3f}->{col('UB')[m].mean():.3f} dU {u[0]:+.3f} [{u[1]:+.3f}, {u[2]:+.3f}]  P {col('PA')[m].mean():.3f}->{col('PB')[m].mean():.3f} dP {p[0]:+.3f} [{p[1]:+.3f}, {p[2]:+.3f}]")
    print("VERDICT", v, "| unmet for PASS", short, "| FAIL reasons", lost, "| largest class share", round(share, 3))
    print("reported only: P as a mean of judges d %+.3f [%+.3f, %+.3f]" % interval(col("MB") - col("MA"), line), "| verdict with it", decide(col("UB") - col("UA"), col("MB") - col("MA"), line, cells, share)[0])
    for l in sorted(set(line)): m = np.array(line) == l; print("  line", l, int(m.sum()), "dU %+.3f dP %+.3f" % ((col("UB") - col("UA"))[m].mean(), (col("PB") - col("PA"))[m].mean()))
    for arm in "AB":
        nx = {x: [(got[c["id"], arm, k] or ("", "?"))[1] for c in cases if x is None or c["agree"] is x for k in range(3)] for x in (None, True, False)}
        tops = lambda x: [c["top"] for c in cases if x is None or c["agree"] is x for _ in range(3)]
        print("next", arm, dict(collections.Counter(nx[None])), "follows funnel top: all/in/not in truth", [round(st.fmean(a in t for a, t in zip(nx[x], tops(x))), 3) if nx[x] else None for x in nx])
    print("always answering the funnel's top reason would score", round(st.fmean(len(set(c["top"]) & set(c["truth"])) / max(1, len(c["top"])) for c in cases), 3))
if __name__ == "__main__": main(sys.argv[1])
```

</details>

<details>
<summary><code>power.py</code></summary>

```python
"""Power of the whole rule before any data, U and P, with lines that share a tendency. usage: power.py [N,N,..] [why]"""
import collections, concurrent.futures as cf, os, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from score import decide
REPS = 300; NS = [int(x) for x in sys.argv[1].split(",")] if len(sys.argv) > 1 else (60, 90, 120, 150); WHY = "why" in sys.argv
W = 13; ERA_OF = np.array([0] * 6 + [1] * 3 + [2] * 4)
def once(R, n, dis, ga, gd, base, miss, major=True):
    size = R.dirichlet(np.full(W, 3.0)) * np.where(ERA_OF == 1, .6, 1.1); line = R.choice(W, n, p=size / size.sum())
    d = R.random(n) < dis; tilt = R.normal(0, .8, W)[line]                                  # the line's own ease
    m = 1 / (1 + np.exp(-(np.log(base / (1 - base)) + tilt)))
    pA = R.beta(m * .4, (1 - m) * .4)                                                       # judges on one case mostly agree
    g = np.where(d, gd, ga); room = np.where(g >= 0, 1 - base, base)
    move = R.random(n) < np.abs(g) / room                                                   # the case's answer is moved to right / wrong
    pB = np.where(move, np.where(g >= 0, .97, .03), np.where(R.random(n) < .15, R.beta(m * .4, (1 - m) * .4), pA))
    dU = (R.binomial(3, pB) - R.binomial(3, pA)) / 3
    s = R.random(n) < .5; q = R.beta(miss * .5, (1 - miss) * .5, n); a, b = R.binomial(3, q), R.binomial(3, q)
    dP = np.where(s, ((a > 1).astype(float) - (b > 1)) if major else (a - b) / 3, 0.0)
    src = np.arange(n) < 60; e = [ERA_OF[line] == k for k in range(3)]
    if min(e[1].sum(), e[2].sum()) < 14: e = [e[0], e[1] | e[2]]
    cells = {f"era{k}": x for k, x in enumerate(e)} | {"in": ~d, "out": d, "rec": src} | ({"add": ~src} if n > 60 else {})
    v = decide(dU, dP, line, cells, .46, 400)
    return v[0], dU.mean(), v[3]["population"][1][1] > 0, v[1]
def row(job):
    n, dis, ga, gd, miss, major = job; R = np.random.default_rng(51422); x = [once(R, n, dis, ga, gd, .55, miss, major) for _ in range(REPS)]; f = lambda k: np.mean([a[0] == k for a in x])
    why = collections.Counter(k for a in x for k in a[3])
    return (f"{n:4d} {dis:.2f} {'majority' if major else 'mean':8s} {ga:+.1f}/{gd:+.1f} mean {np.mean([a[1] for a in x]):+.3f}  {np.mean([a[2] for a in x]):.2f}  {f('PASS'):.2f} {f('FAIL'):.2f} {f('INCONCLUSIVE'):.2f}"
            + ("  unmet: " + ", ".join(f"{k} {v / REPS:.2f}" for k, v in why.most_common(6)) if WHY else ""))
if __name__ == "__main__":
    print("cases dis  P  dU where the top reason is right/wrong  U>0  PASS FAIL INC")
    jobs = [(n, dis, ga, gd, .02, major) for n in NS for dis in (.17, .25) for major in (True, False) for ga, gd in ((.2, .2), (.3, 0), (.3, -.3), (0, 0)) if major or (dis == .17 and ga == gd == .2)]
    with cf.ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 3)) as ex:
        for r in ex.map(row, jobs): print(r, flush=True)
```

</details>
