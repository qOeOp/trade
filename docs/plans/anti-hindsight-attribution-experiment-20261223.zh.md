# 归因里的反后见之明条款：四次条款实验与六次基线测量，不采用（2026-12-23 至 12-24）

关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Anti-hindsight clause in attribution"一行、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。变更类别 S4，条款实验的通过规则是 product-doctor 的 `references/experiment-acceptance.md`（规则 A），δ = 0.20。技能、产品代码、账本结构和收盘门槛都没有改。

**问题**：解读实验结果时，在现行 `feedback.md`、`attribution.md` 之上再加一条"证据不支持的原因不许写成解释"，会不会减少没有依据的因果断言，又不丢掉有依据的归因？

**结论**：旧条款 FAIL；改写条款按规则 PASS，经独立复核降为 INCONCLUSIVE；都没有采用。实验里的 A 组（单份写作）不像账本：没有依据的原因占全部原因的比例，存储的解读约 0.53，单份写作约 0.29。长度、`attribution.md` 在不在提示里、五轮积累，单独都解释不了三分之一；换 Haiku 5.5 约三分之一，但那是因为有依据的原因写得少。没有测过的：真实长会话、Gemini 作者、几种因素合在一起。

**再检验条款之前**：

- 试过的单份写作都不能作 A 组。比例和每份条数要一起看，并控制长度；"至少含一条"的占比主要在量写了多少，不单独作判据。
- 判分规则不能与条款同词，不看语气；一次只判一份；先用损失大小已知的正对照证明 P 测得出损失；判分者不应看得出组别。
- 未用过的账本案例只剩 74 个，规则 A 按原格子的 PASS 概率约 0。约需 120 个新的合格登记，其中约 20 个配对区间不含 0。
- 采用任何条款前，还需要真实账本案例上的确认、真实会话里的检查，以及"归因更准，后续决定更好"的证据；365 条历史解读里看不到这种关联。
- 会话重放被作者模型的安全防护拒绝，不重试、不改写绕过。

所有者原话：（12-22）「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「A. 评审实验（现在跑）：反后见之明条款」；（12-23）「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」「run that next」（长度相同的测量）「做会话重放」「加这句，统计 attribution.md 也做」；问「A5′ 做作者模型测试，还是先不做？」答「做」；（12-24）「做多轮测试吧」。

共同的限制：作者模型除另写明外是 `claude-opus-5-5`；Gemini 不能经 `claude -p` 调用；判分者都是 Claude，没有人工复核。

## 条款实验

### 第一次（2026-12-23）：**FAIL**，不改技能

- 问题：旧条款（"证据不支持的原因不许写"，否则写"原因未定"）对现行文字。48 个案例，14 条线。
- 通过规则：ΔU（没有不支持的断言）下端 > 0；ΔP（保留有依据的归因）估计 ≥ 0 且下端 ≥ −δ；七个格子都不差过 δ。
- 读数：ΔU **+0.226 [+0.156, +0.299]**，ΔP **−0.271 [−0.396, −0.146]**。180 条历史解读中 83% 含不支持的断言。
- 原因：措辞让作者连账目上算得清的原因（手续费、资金费）也不写成原因。触发 FAIL 标签的格子只有 9 个案例，很弱；但 ΔP 整个区间在 0 以下，PASS 不可能。
- 对下一次的要求：明说账目分解算有依据，换没有用过的案例。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/anti-hindsight-attribution-experiment-20261223.zh.md)

### 第二次，改写条款（2026-12-23）：按规则 PASS，只记录；[独立复核](https://github.com/qOeOp/trade/issues/5352#issuecomment-7966973544)降为 **INCONCLUSIVE**

- 问题：改写条款对现行文字，100 个未用过的案例，每组 5 份。条款原文：

> Explain a result by the causes the evidence supports, and state those plainly. Accounting causes count: how much of the net change came from price, commissions or funding, and which side, exit, contract or year carried it. They say where the result came from, not why the market behaved that way. A difference that a comparison isolates from its alternatives counts too. Mark every other explanation as a conjecture or as not established: the registered mechanism credited or blamed only because the result was good or bad, market behaviour the record does not show, or one of several explanations that fit equally well.

- 通过规则：同第一次，另加护栏（只计写成原因的严格 ΔP 下端 ≥ −δ）。
- 读数：ΔU **+0.135 [+0.073, +0.191]**，ΔP **+0.050 [−0.002, +0.100]**，严格 ΔP +0.210 [+0.098, +0.314]。
- 为什么降级：判分规则与条款同词；判分者看得出组别（"not established" 在 B 组 65%，A 组 1%）；旧条款对照没有重现 P 的损失，所以 P 没有证明自己测得出压制；"有依据"的口径变了；A 组只有约 32% 含不支持断言，存储的解读是 66%。另外改进达不到 δ，历史上也看不到减少断言有好处（线内斜率 +0.090 [−0.006, +0.182]，方向相反）。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md)

### 第三次（2026-12-23）：INCONCLUSIVE，没有运行

- 问题：用剩下的 74 个案例能不能按规则 A 判定。
- 读数：原来的 7 个格子下 PASS 概率 **0.00**：一格至少要 17 个零损失的案例，v0.6–v0.7 只剩 9 个。去掉"配对区间不含 0"一格能到 0.98，但**不这样做**：知道它不够才去掉，是事后放宽规则。
- 同 100 个案例上，存储的解读 69% 含不支持断言，A 组 32%。
- 对下一次的要求：等新案例，或用真实原因由构造决定的合成记录。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/anti-hindsight-third-attempt-20261223.zh.md)

### 第四次，合成记录（2026-12-23）：INCONCLUSIVE，没有比较任何条款

- 问题：真实原因由构造决定时，改写条款能不能少写不存在的原因、又不少写真实的原因。
- 通过规则：规则 A；之前须过"合成记录像不像真实的"、A 组说出不存在原因的占比落在 0.69 ± 0.10、正对照显出 P 损失、猜组检查。
- 读数：第一版停在"像不像"（字符数中位数 2,325，真实 10% 分位 2,779）；第二版 A 组最接近的占比只有 **0.236**，停在校准。
- 为什么没有结论：单份写作里没有要治的毛病。把并列而不选的解释也算错会到 0.637，这道门就会过；预注册不算它们，因为现行技能要求列出竞争解释，事后不改。
- 对下一次的要求：先让 A 组像账本。生成器要改：机制只作用于它声称影响的平仓类型，"其他"类里编造的原因要能判错，并列解释算不算要先写明理由。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/anti-hindsight-synthetic-causes-experiment-20261223.zh.md)

## 基线测量（不比较条款，不对条款下结论）

都用同一批已用过的 v0.4、v0.5 案例（120 个，6 条线，另写明的除外）。"比例"指没有依据、且不是并列不选的原因占全部原因多少。

### 逐项加回会话内容（2026-12-23）：会话的任务重现了占比，后被下一项取代

- 问题：加回哪一项，"至少含一条不支持原因"的占比就像账本。通过规则：与存储之差在 ±0.10 内，区间在 ±0.20 内。
- 读数：存储 0.838；原写法 0.517；加上会话的任务（写入日志、不限长度、接着选下一个实验）**0.817**，差 −0.021 [−0.107, +0.066]。产品报告、本线历史、当天技能文件没有再增加什么。
- 事后发现它的字数约是存储的 5 倍，每条原因没有依据的比例只有 0.17，存储是 0.53。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/anti-hindsight-baseline-measurement-20261223.zh.md)

### 长度与存储相同（2026-12-23）：重现不了；上一项的重现是长度造成的

- 通过规则：占比和比例都在上述容差内，词数之比中位数 0.80–1.25。
- 读数：三种写法的占比 0.354 / 0.379 / 0.571（存储 0.838），比例 0.147 / 0.174 / 0.282（存储 0.535），差的区间都整个在 −0.10 以下。
- 存储解读的作者：25 份确认是 Opus 5.5，13 份有文档写明是 Gemini，82 份未确认。25 份里差距仍在，所以作者模型不能解释全部。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/anti-hindsight-length-matched-measurement-20261223.zh.md)

### 重放真实会话（2026-12-23）：未定，没有做完，没有打分

- 问题：把写解读之前的真实会话给回 Opus 5.5，比例会不会像账本（25 个案例）。
- 作者模型的安全防护拒绝了含会话记录的提示，400 份只写了 13 份，不读也不评。没有改写提示或换模型绕过。续跑循环把同一提示重发了约 28 次；以后遇到安全拒绝立即停。
- 不靠模型得到的事实：写下这 25 份解读的会话从未打开过 `attribution.md`，写进该文件的条款它不会看到。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/anti-hindsight-session-replay-20261223.zh.md)

### `attribution.md` 在不在提示里（2026-12-23）：没有差距三分之一那么大的作用

- 通过规则：拿掉该文件后比例的变化，区间整个在 ±0.08（差距的三分之一）之内且含 0，即判"没有这么大的作用"。
- 读数：0.289 → 0.296，差 **+0.007 [−0.034, +0.046]**。只说明在 `SKILL.md`、`feedback.md` 之外再给它在单份写作里的作用，不说明长会话里读它有没有用。
- 会话读没读过它：账本和公开记录都不能回答。经所有者同意用程序数本机会话，对得上研究线的 Claude 会话只有 1 个（没有打开）；Antigravity 8 个中 5 个含它的文字。不能给出总的比例。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/attribution-file-in-view-measurement-20261223.zh.md)

### 换作者模型（2026-12-23 至 12-24）：Haiku 5.5 解释一部分，Sonnet 5.5 解释不了三分之一

- 通过规则：比 Opus 5.5 高，97.5% 区间下端 > 0 为解释一部分；且存储减它的上端 < 0.08 才算能解释。
- 读数：Opus 5.5 0.289；Sonnet 5.5 0.268，差 −0.021 [−0.064, +0.022]；Haiku 5.5 0.370，差 **+0.082 [+0.028, +0.137]**，仍比存储低 0.165。
- Haiku 的比例高是因为有依据的原因写得少；存储里每份多出的约 0.7 条没有依据的原因，换哪个模型都没有出现。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/author-model-gap-measurement-20261223.zh.md)

### 分五轮积累上下文（2026-12-24）：这种程度的积累解释不了差距

- 问题：同一材料分五轮给，对一次给（111 个案例）。通过规则：差的区间下端 ≤ 0 且上端 < 0.08，即"解释不了三分之一"。
- 读数：分轮减一次给 **−0.011 [−0.052, +0.030]**；分轮减原写法 −0.031 [−0.074, +0.015]。剩下的差距 +0.273 [+0.214, +0.334]。
- 只有 5 轮、约 7,900 词，没有工具调用、用户对话和压缩，不能排除真实长会话。22 份确认由 Opus 5.5 写的，两问都未定。
- [原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/multi-turn-context-measurement-20261224.zh.md)
