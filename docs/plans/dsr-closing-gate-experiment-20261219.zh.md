# 关线推荐三臂预注册配对实验：现行、现行加紧缩夏普门槛、机构式（2026-12-19）

状态：**已运行，结论不定**。两种模拟器结构都无法按历史校准：结构 A（第 4.2 节）没有一个接受向量（第 11.3 节）；结构 B（第 13 节）在两个种子上只接受 1 个，停止规则要求至少 50 个（第 13.7 节）。三臂比较没有运行。现行关线规则和用户的两个目标不变。第 1–10 节是运行前提交的预注册，运行后没有改动。

变更类别（按 product-doctor 的 [change-classes.md](../../.agents/skills/product-doctor/references/change-classes.md)）：

- A1 是 S2：关线推荐多一道门槛。门槛读的统计量，以及它的试验数取哪一端，属于 S3。
- A2 同时改两样东西：
  - 用户目标的含义：回撤从选择门槛变成定仓位用的风险预算，年化目标取消。这属于 S1，只由所有者决定，从来不由实验决定。
  - 关线推荐规则：属于 S2。
- 本实验只判 S2 部分。A2 若通过，再由所有者决定是否改目标；A2 不通过，目标问题也不因此而定。

验收走规则 A（[experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)，唯一的通过规则；本文只引用，不复述其条文的变体）。A0、A1 原样使用用户的两个目标（年化 ≥ 20%、最大回撤 ≤ 15%）。

所有者决定（原话，2026-12-19）：

- 协调会话提出"保留目标，只测在关线推荐上加一道'结果是否真实'的统计门槛"之后：「设计实验吧」。
- 所有者先说「我个人其实比较偏向机构式」，然后：「把A2加进实验设计吧」。

## 1. 问题与动机

所有者问：机构做法（紧缩夏普、PBO、更长样本外、孵化期）是否应取代用户的两个目标。本实验比较三种关线做法：

- 保留目标的现行做法（A0）；
- 保留目标、再加一道"结果是否真实"的统计门槛（A1）；
- 机构式（A2）：回撤只用来定仓位，选候选只看统计上是否真实，没有收益目标。

### 1.1 账本读数（只作动机，不作验收）

读数来自 `research multiple-testing`，只读，账本提交 `62jdj6smh00udl7e51cnp8f2ach0rqfm`。四条开放路线共用同一组计数：

| 量 | 值 |
|---|---|
| `research_trials` | 186 |
| `trials_with_sweeps` | 773 |
| `mean_squared_correlation` | 0.1535 |
| `effective_trials` | 6.33 |
| `daily_sharpe_variance` | 0.002943（年化夏普的标准差约 1.04） |

94 个有读数的研究运行，紧缩夏普的分布：

- 在 `effective_trials` 一端：四条线各自的最大值为 0.46–0.64；≥ 0.5 的 18 个，≥ 0.95 的 0 个。
- 在 `trials_with_sweeps` 一端：全部 < 0.001。

两端相差约三个数量级，所以"读哪一端"几乎决定了门槛放不放行，必须事先写定、分开比较。协调会话转述的"768 次试验、有效约 144"是更早一次的读数，本文以上面这次为准。

### 1.2 12-12 各轮为什么结束

见[原计划第 9A 节](research-acceptance-without-user-targets-20261212.zh.md#9a-研究能力不下降强制执行前的验收门)与 #5177 的变体 K 评论。

| 轮次 | 比较的是什么 | 结果 |
|---|---|---|
| 第四轮 | 去掉目标的整套新流程 | 推荐率 68.9%（旧 4.2%），推荐纯噪声 36.4%（旧 0），123 个校准向量全部更差 |
| 第四轮，逐个组件 | 只把 A1（DSR 0.95–0.99）加到旧流程上 | 差值接近 0，区间跨 0 |
| 第五轮 | 门 H：每线只检验一个候选的留出期夏普下界 | 守不住 P：旧流程每线约读 40 次留出期，再推荐最后一个过关的，这种反复挑选在低波动格子里多找到真策略 |
| 第六轮 | 变体 R：每次运行都套夏普下界 | 方向相反：固定 α 守住 P，但 U 变差；Bonferroni 守住 U，但丢了 P |
| 汇总口径复判 | 同上，改按总体汇总判 | 同样不过 |
| 变体 K（与 A2 最接近） | 用户只给回撤预算 B；每个运行按开发期回撤缩放到预算；收益要求为 k·B | 36 种设置没有一种通过。25% 波动下 P 明显提高（找到"60% 年化、25% 回撤"这类策略）；15%–20% 波动下丢 P；k 低则推荐多、U 降，k 高则 U 回升、P 降 |

#5177 由所有者同意关闭（「可以」），旧流程和用户目标原样保留。

结束的原因有两条：

1. **当时的通过规则**：每一格、每一个校准向量上 U 都严格提高，且每一格 P 的区间下端 ≥ 0（后来改为汇总口径复判）。
2. **校准世界里没有真优势**：最高真实样本外夏普只有 0.10–0.45。所以在总体上，提高 U 的唯一办法是少推荐；而在格子里，少推荐就丢 P。

### 1.3 这次有什么不同

- **通过规则换成了规则 A**（2026-12-19，见[方法记录](research-process-change-method-20261214.zh.md)）。
  - 校准总体上合并判断：U 要严格提高，P 不变差。
  - 其他格子只要求"排除大于 δ 的损失"，不再要求格格严格提高。
  - 按这个规则，12-12 的某些设置可能会有不同结论。例如变体 K 在 k = 5/3、B = 20% 时：总体 ΔU0.5 为 +0.006 [+0.006]，合并格子 ΔP 为 +0.006。但它在 945 格中只有 785 格守住 P，丢 P 的那些格损失多大没有逐格报告，脚本也已丢失。所以它在规则 A 下能不能过，要重新跑才知道。
- **紧缩夏普的读法变了**：现在是有效秩计数、`serial_factor` 的回退，加上 `trials_with_sweeps`；不再是当时设计的"簇数加 K"。
- **每臂只改关线规则**：研究过程本身（爬山、运行数、停线）三臂相同。

不变的是：校准世界大概率仍然没有真优势（第 4.5 节）。所以总体上的判断仍然主要奖励少推荐，格子里的判断仍然惩罚少推荐。

## 2. 三臂

三臂在同一批随机数上运行：同一串研究运行，同一组开发、否决、留出日收益。三臂只在两件事上不同：关线时怎样判一个运行过关，以及（A2）运行按什么仓位读。三臂都推荐**最后一个过关的运行**，没有过关者则不推荐。这条选取规则来自第 9A 节第四轮的拟合：推荐候选几乎都是本线最后几次运行。

### A0（现行）

一个运行过关，要同时满足三条：

- 开发期达到目标：年化 ≥ 20%，MARK 最大回撤 ≤ 15%（`report.history._passes` 的口径）。
- 否决年达到目标：每个整年的回撤 ≤ 15%，且这些整年年化的中位数 ≥ 20%（`report.history` 的否决规则）。
- 留出期达到目标：年化 ≥ 20%，回撤 ≤ 15%。

没有整年否决年的线，只看留出期（与产品相同）。

### A1(E, θ)（现行 + 紧缩夏普门槛）

在 A0 的过关条件上再加一条：该运行开发期的紧缩夏普，在端点 E 上 ≥ θ。紧缩夏普缺失（`deflated_sharpe` 返回空）视为不满足。

预注册 6 个设置：E ∈ {`effective_trials`, `trials_with_sweeps`} × θ ∈ {0.5, 0.9, 0.95}。

- θ = 0.5：观测夏普高于"同样多的纯噪声试验里最好者的期望"。
- θ = 0.95：单侧 5%，2026-12-12 所有者为 A1 定过的阈值。
- θ = 0.9：介于两者之间。

### A2(θ_D, θ_H)（机构式）

用户只给一个回撤预算 B，本实验取 B = 15%，即用户现在的回撤值。没有收益目标。

**仓位缩放。** 运行 k 的缩放倍数只用开发期数据决定：

f_k = min(B / 开发期 MARK 最大回撤_k, 3 / 开发期峰值名义敞口与权益之比_k)

- 3 是 `engine/order_rules.py` 的 `ENTRY_EQUITY_MULTIPLE`。
- 缩放后的日收益 = f_k × 原日收益，开发、否决、留出三段用同一个 f_k。
- 缩放后开发期回撤 = B（触到 3 倍上限时 < B），所以开发期不再有回撤门槛。

**缩放不改变夏普。**

- 日收益乘以常数 f > 0 后，均值和标准差都乘以 f。所以夏普不变；偏度、峰度、自相关也不变，紧缩夏普随之不变。
- 产品读夏普用的是简单日收益，所以这一条对产品读数严格成立，与复利无关。
- 缩放只改变年化（复利后不再成比例）和回撤：回撤近似乘以 f（Magdon-Ismail 等 2004，J. Appl. Prob.，式 (6)，变体 K 已读全文）。
- U、P 按真实样本外夏普定义，也与 f 无关。所以 A2 不能靠加杠杆得分，只能靠选出更真的候选得分。

**过关条件：** 下面三条同时满足。

| 段 | 条件 |
|---|---|
| 开发期 | 紧缩夏普（端点 `effective_trials`，与 A1 同一读法）≥ θ_D。θ_D 为"无"时这一条不判 |
| 否决年 | 每个整年缩放后的回撤 ≤ B；所有整年合起来的夏普 ≥ 0。否决年只用来证伪，不设收益要求 |
| 留出期 | 缩放后的回撤 ≤ B；留出期紧缩夏普 ≥ θ_H。读法与产品 `research history --holdout` 的 `summary.holdout.deflated_sharpe` 相同：试验数 = 本线参与者数，方差 = 参与者每日留出期夏普的样本方差 |

- 缩放后的年化只作为读数显示，从不作门槛。
- 预注册 6 个设置：θ_D ∈ {无, 0.5, 0.95} × θ_H ∈ {0.5, 0.95}。

**A2 下用户在开线时被问什么：** 只问一个数——"你能承受的最大回撤（风险预算）是多少"。年化收益不再问，只在推荐时作为"按预算缩放后的年化"显示。这改变了 `line targets` 记录的含义和用户界面，属于 S1，也可能涉及存储，都不在本实验内；本实验只模拟 B = 15%。

**为什么 A2 不设 `trials_with_sweeps` 端：** 按第 7 节的估算，严格端要求开发期年化夏普 ≥ 3.2。真实优势达到这个水平的格子几乎不存在，这一端只会拦掉一切。A1 已经测了这一端。

### 共同的紧缩夏普读法

与 `research status` / `research multiple-testing` 完全相同。模拟脚本直接调用产品函数，不另写公式。

- **统计量**：`report.measures.deflated_sharpe(日收益, N, V)`。
- **开发期的两个端点**：
  - `effective_trials`，宽松端：`report.correlation.effective_trials(mean_squared_correlation(…), research_trials)`。
  - `trials_with_sweeps`，严格端。
- **V**：同一群体每日夏普的样本方差（`daily_sharpe_variance`）。
- **群体**：同一"代"的路线共用一组计数，与账本一致（账本里四条线在同窗口、同合约上共用计数）。
  - 模拟中一代 = 3 条路线（v0.4、v0.5 各 3 条）。
  - `research_trials` = 这一代全部研究运行数。
  - `trials_with_sweeps` = `research_trials` × r_sweep。r_sweep 是"全部用途试验加扫描变体"与研究试验之比，按产品口径在 v0.4/v0.5 克隆上测得。测不出（旧格式缺少所需记录）时，用现行账本的 773 / 186 = 4.156，并在结果里注明。
- **读数时点**：关线时，即本代全部运行完成之后（与关线时读 `research status` 相同）。
- 缩放不改变任何一个读数，所以 A2 的紧缩夏普直接读未缩放的日收益。

### 门槛对应的开发期年化夏普

用现行账本的 V = 0.002943、1,096 个开发日、正态日收益估算：

| | θ = 0.5 | θ = 0.9 | θ = 0.95 |
|---|---|---|---|
| E = `effective_trials`（N = 6.33） | 1.38 | 2.12 | 2.33 |
| E = `trials_with_sweeps`（N = 773） | 3.30 | 4.05 | 4.26 |

作为比较：年化 20% 的目标，在 15% / 20% / 25% 波动下约对应夏普 1.3 / 1.0 / 0.85。

### 不在本实验内

- PBO/CSCV、更长样本外、孵化期：它们改的是数据切分或前向段，是别的 S2 改动。
- A2 换一种 B、或改选取规则。

## 3. 目标、底线与通过规则

- U、P、δ、通过规则、"多个设置通过时取 P 最高者"、"功效不足即不定"、"失败的改动不做"：全部按 experiment-acceptance.md 原文，不改。U 的价值线是其中写定的 0.5。
- **δ = 0.02**（方法文件的默认值）。
- **区间**：每个差值（A1 − A0、A2 − A0）取配对均值的正态 95% 区间（均值 ± 1.96 × 标准误）。同一代三条线共用计数，彼此不独立，所以校准总体和格子里都以"代"为单位算聚类标准误。
- **两臂完全相同的例外不适用**：A1、A2 只要在任何一条线上与 A0 做出不同的推荐，两臂就不同。若结果真是校准总体上每条线都相同，就按方法文件的例外条款判，并如实写明。
- **12 个设置各自与 A0 比较，各自判。**
  - A1 与 A2 是两个不同的改动，分开选：各自在通过的设置中取 P 最高者（P 相同取 U 最高者）。
  - 两者都有通过的设置时，都报告；采用哪一个由所有者决定。A2 还要另外由所有者决定 S1。
  - 没有设置通过就如实报告，不挑一个凑数。

判决：

- 规则 A 的全部条款满足 → **通过**。
- 否则，若每一条不满足的条款，其区间半宽都 > δ（实验分辨不了）→ **功效不足（不定）**。
- 否则 → **不通过**。

## 4. 校准总体：重建模拟器

第 9A 节各轮和变体 K 的模拟脚本都已丢失，只留下文字描述、拟合目标和结果数字。所以先重建模拟器，用那些数字作复现检验；复现不了就停。

### 4.1 第 0 步：重测历史数字（只读）

按第 9A 节"历史测量"的方法与语句，重测 v0.4、v0.5 六条已关路线。

**数据：**

- 公开 DoltHub `vincent/trade-research` 的 `v0.4`、`v0.5` 分支浅克隆。head 必须是第 9A 节记录的 `rah0i0u9ehq2besq95isujpun0lkqerm`、`fdui41v1djgecbfhd02k46me8knl99qr`；本机已有同 head 的归档就用归档。
- 克隆放在 `/tmp`，只用 `SELECT`，不写回，不碰现行账本。

**复现要求（不放宽）：**

- 每线计数运行：28/37/44 与 34/62/83。
- 开发期达标：45 与 96。
- 开发期达标者中，留出期同时达标：0。
- 达标运行的年化中位、夏普中位、斜率、分位、两两相关，与第 9A 节表格逐项相符，差异只允许在表格所示末位的舍入之内。

**同一批数据再测：**

- 紧缩夏普量：每代的 `mean_squared_correlation`、`effective_trials`、`daily_sharpe_variance`、r_sweep，以及每线开发期达标运行在两个端点上的紧缩夏普。用产品函数 `report.correlation`、`report.measures` 在 `/tmp` 脚本里计算，不经产品命令读旧格式。
- 否决年：每线的整年否决年个数；开发期达标运行中，否决年达到目标的比例。
- 峰值敞口：每个研究运行的 `capital.peak_gross_notional` 与权益之比，按变体 K 的口径拟合为"每线 c × 波动 × 对数正态"。变体 K 测得 c = 8.4–23.7、对数标准差 0.12–0.45，作核对。
- 日收益的标准化残差池（厚尾），记下它的 SHA-256。

任何一项计数复现不了：**停**，报告所有者，不继续。否决年或峰值敞口测不出时，处理办法事先写定：

- 否决年测不出：三臂都不模拟否决年（与第四轮相同），并注明。
- 峰值敞口测不出：用变体 K 记录的区间中值，并注明。

### 4.2 模型（拟合前写定）

一条路线 ℓ 有 n_ℓ 个研究运行，按顺序 k = 1…n_ℓ。

**固定为测量值（第 0 步）：**

- n_ℓ：校准时按六条线的测量值循环取用。
- 年化波动 σ：每代的开发期波动中位，13.6% / 14.5%。
- 改规则比例：1 − 只改常数占比，即 63.2% / 52.3%。
- 线内两两相关 c_ℓ：0.35、0.52、0.69 / 0.64、0.79、0.75。
- 代内跨线相关 c_X：取让模拟的一代 `mean_squared_correlation` 等于第 0 步测得值的那个值。
- 整年否决年个数。
- 峰值敞口分布。

**真实开发期夏普 θ_k（年化）：**

- 以概率 π₀ 本线为纯噪声，θ_k ≡ 0。
- 否则本线有上限 s_ℓ ~ U(0, S)，θ_1 ~ U(0, s_ℓ)。
- Agent 从本线迄今"开发期离目标缺口最小"的运行出发（爬山）：
  - 改规则时 θ_k = clip(θ_最好 + τ·z, 0, s_ℓ)，z ~ N(0, 1)；
  - 调参时 θ_k = θ_最好。
- 三臂共用这一串运行。第 9A 节第五轮测得，爬夏普与爬缺口等价。另报一个只作参考的敏感性：A2 改为爬开发期夏普。

**开发期专属拟合成分：**

- 每个运行以概率 p_f 带一个只在开发期出现的成分，大小 a（年化夏普单位），每次替换、不累积。
- 它落在开发期随机选出的 κ 比例的日子上（拟合集中度 κ：κ 越小越集中，偏度与峰度越大）。这直接影响紧缩夏普的分母。

**样本外：**

- 否决年与留出期的真实夏普 = d·θ_k + m_e。d 是衰减，m_e 是整条线共享的环境下移。
- U 与 P 所用的"真实样本外夏普"就是这个值。
- 否决年与留出期共用 d 和 m_e，这是一个假设，见第 10 节局限。

**日收益：**

- r_t = 夏普 × σ / 365 + σ / √365 · ε_t。夏普为该段的真实年化夏普，开发期再加上拟合成分。
- ε 来自第 0 步的残差池，按 √c 的因子结构在线内、代内相关。
- 天数：开发期 1,096 天，留出期 730 天，每个否决年 365 天（与 v0.4/v0.5 一致）。
- 年化 = prod(1+r)^(365/天数) − 1；回撤用日收盘权益（MARK 回撤的代理，见第 10 节局限）。

**自由参数（只有这些参与拟合）：**

| 参数 | 范围 |
|---|---|
| π₀ | [0, 0.5] |
| S | [0.5, 3] |
| τ | [0.05, 1] |
| p_f | [0, 1] |
| a | [0, 2] |
| κ | [0.05, 1] |
| d | [0, 1] |
| m_e | [−1, 0.2] |

用 Sobol 序列取 8,000 个向量。

第 9A 节提到的"拟合集中度"和"改规则步长"当时没有写出定义，这里分别定义为 κ 和 τ。重建是否够用，由下面的复现检验决定，不由定义是否与原脚本一致决定。

### 4.3 拟合目标与容差（拟合前写定，拟合中不放宽）

一个向量（每个种子 360 条线 = 120 代）被接受，要同时满足：

| 组 | 历史值（第 9A 节 / 第 0 步） | 容差 |
|---|---|---|
| 1 开发期达标 | 运行中占 141/288 = 49% | 39%–59% |
| 1 留出期同时达标 | 开发期达标者中 0/141 | ≤ 2.1%（0/141 的单侧 95% 上界） |
| 2 达标运行年化中位：开发 → 留出 | 35.7%、28.1% → −0.5%、−1.5% | 开发 25%–40%；留出 −8% 到 +5% |
| 3 留出夏普对开发夏普的斜率 | 合并 0.30（截距 −0.46）；线内 0.40 | 合并 0.15–0.45，截距 −0.8 到 −0.15；线内 0.25–0.55 |
| 4 开发期最佳者在留出期的分位 | 六线中位 0.68；#5188 的"最佳落在样本外中位之上"为 0.45–0.56 | 中位 0.45–0.85；概率 0.40–0.65 |
| 5 紧缩夏普量（第 0 步测得值 x） | 每代 `mean_squared_correlation`、`daily_sharpe_variance`、`effective_trials`；开发期达标运行在两端的紧缩夏普中位 | 前三项在 x 的 0.67–1.5 倍之内；两端中位在 x ± 0.15 之内（严格端若 x < 0.01，则要求模拟中位 < 0.05） |
| 6 否决年 | 开发期达标运行中否决年达到目标的比例（第 0 步测得值 y） | y ± 10 个百分点 |

第 5、6 组是新加的：A1、A2 读紧缩夏普，A2 用否决年证伪，所以模拟出的这两样必须和历史相符，否则门槛的作用会被估错。第 6 组只在第 0 步测得否决年时使用。

一个向量要在两个独立种子上都被接受，才进入比较总体（第 9A 节第四轮也这样做）。

### 4.4 复现检验与停止条件

只用第 1–4 组拟合（不加第 5、6 组），并且 A0 不模拟否决年（与第四轮相同）时，接受集必须复现第 9A 节第四轮的结果：

- **被钉住的参数**：每个参数接受集的 10%–90% 分位区间，与第四轮的区间有重叠。第四轮的区间是：π₀ 0–0.30，最大真实优势（S）1.05–1.85，d 0.37–0.58，m_e −0.52 到 −0.28，a 0.55–1.08。
- **接受集中位**，与第四轮对照：

  | 读数 | 容差 | 第四轮 |
  |---|---|---|
  | A0 推荐率 | 2%–8% | 4.2% |
  | 推荐纯噪声的概率 | ≤ 0.5% | 0 |
  | 推荐中样本外 ≤ 0 的比例 | 10%–35% | 21% |
  | U | −0.04 到 0 | −0.017 |

- **没有真优势**：接受集中至少 90% 的向量，最高真实样本外夏普 < 0.5（第四轮为 0.10–0.45）。
- **接受集大小**：两种子都接受的向量 ≥ 50 个（第四轮 123 个）。

**停止**：出现下面任一情况，就不做比较。

- 上面任何一条不满足；
- 加上第 5、6 组后，两种子都接受的向量 < 50 个。

这时结论是"模拟器无法按历史校准"，实验判为**不定**，报告所有者。不放宽容差，不改模型结构再试；改结构要先写新的预注册，经所有者批准。

### 4.5 校准世界里有没有要找的效应

- **A1 要找的效应**：拦下"过关但不真实"的推荐。第四轮的校准世界里正有这种效应：A0 推荐了 4.2% 的路线，其中 21% 样本外 ≤ 0，U 为负。所以校准总体含有这个效应，不需要例外条款。
- **A2 要找的效应有两个**：
  - 用统计门槛代替收益目标，推荐更真的候选。这在校准总体上可以量到：推荐得更少或更准，U 就升。
  - 找到被 15% 回撤门槛挡住的高波动真策略（"60/25"那类）。这要真优势才存在，校准世界里没有。
- **都量不到的**：校准世界里没有真优势，双方的 P 恒为 0。所以把真策略拦下的代价，以及 A2 在高波动下多找到真策略的收益，在校准总体上都量不到，只能在格子里量（第 5 节）。按方法文件，不为制造真优势而改校准。
- **敏感性总体（只报告，不作关卡）**：在比较总体上把 10% 的路线换成第 5 节 s = 1.5、d = 0.6 的路线，再换一次成 s = 1.5、d = 1.0、σ = 25% 的路线（A2 的情形），看结论在"少量真优势"下是否翻转。

## 5. 格子

- 共 45 格：
  - 真实优势 s ∈ {0, 1.0, 1.5, 2.0, 2.5}，即本线 θ 的上限 s_ℓ = s；s = 0 为纯噪声；
  - 衰减 d ∈ {0.3, 0.6, 1.0}；
  - 年化波动 σ ∈ {15%, 20%, 25%}。
- **其余参数**：
  - 每代从比较总体中随机抽一个接受向量，取它的 τ、p_f、a、κ、m_e；
  - n_ℓ、改规则比例、相关、否决年个数、峰值敞口，按第 0 步的测量值循环取用。峰值敞口与权益之比按 σ 换算（c × σ）。
- **样本量**：每格 20,000 条路线，3 条一代，约 6,667 代。

## 6. 功效

- **校准总体**：
  - 从比较总体的向量中，每个向量取 360 条线，合计至少 40,000 条。
  - A1 与 A0 只在 A0 推荐、A1 拦下的线上不同，这部分 ≤ A0 的推荐率，约 4%。每条线的差值 = 0.5 − 真实样本外夏普，在 0 到约 1 之间。
  - 所以 Var(D) ≤ 0.04，95% 区间半宽 ≤ 1.96 × √(0.04 / 40,000) ≈ 0.002；按代聚类后乘以至多 √3，约 0.0034。
  - A2 可能在更多的线上与 A0 不同。不同比例达 15% 时，Var(D) ≤ 0.15，半宽 ≤ 0.004 × √3 ≈ 0.007。
  - 门槛拦下 A0 推荐的一半时，预期 ΔU ≈ +0.008，可以检出。作用小于区间半宽时，结果按第 3 节判：这不是功效不足，而是作用太小。
- **格子里的 P**：每条线的 D_P ∈ {−1, 0, 1}，Var ≤ 1。20,000 条线下半宽 ≤ 1.96 / √20,000 ≈ 0.014。所以大于 δ = 0.02 的真实 P 损失都会被检出。聚类后实测的半宽若 > δ，该格计为分辨不了。
- **格子里的 U**：
  - 只在两臂不同的线上非零。不同比例 ≤ 0.3、|D| ≤ 2 时，Var ≤ 1.2，半宽 ≤ 0.015 < δ。
  - s = 2.5、d = 1.0 且不同比例高的格子，半宽可能超过 δ。这时按第 3 节计为分辨不了，不事后加样本。
- 每个差值的区间半宽都在结果中逐项报告。

## 7. 预测结果与理由（运行前写下，供所有者判断值不值得跑）

### A1

- **校准总体：6 个设置大概率都满足规则 A 第 1 条。**
  - 在第四轮的校准世界里，A0 的每个推荐真实样本外夏普都 < 0.5，所以拦下任何一个都提高 U；P 双方都是 0。
  - 严格端一代约 120 个研究运行，N ≈ 500，门槛在年化夏普 3.2 以上，几乎拦下全部推荐，ΔU 约 +0.017（拦光时的上限）。
  - 宽松端 θ = 0.5 的门槛约 1.4，只拦一部分，ΔU 较小。
- **格子：预计大多数设置不通过第 2 条，失败在有优势的格子里丢 P。**
  - 第四轮里，A0 在 s ≥ 1.5、d = 1、15%–20% 波动的格子中 P 为 0.84–0.97。
  - 严格端要求开发期夏普 ≳ 3.2–4.1，真实 s = 1.5–2.0 加上拟合成分达不到，P 损失接近 A0 的全部 P。
  - 宽松端 θ = 0.9、0.95（门槛 2.1–2.3）预计在 s = 1.5 的格子里拦下相当一部分真策略，ΔP 约 −0.2 到 −0.5。
- **唯一有实际机会的是宽松端 θ = 0.5。**
  - 它的门槛约 1.4，与 15% 波动下目标对应的夏普 1.3 相近，所以在 15%–20% 波动下很少拦真策略。
  - 风险在 25% 波动、s = 1.0–1.5 的格子：那里目标只要夏普约 0.85，门槛 1.4 会拦下一部分 A0 找得到的真策略。预测这些格子的 ΔP 区间下端落在 −δ 附近，结论可能是不通过或分辨不了。
  - 即使它通过，在现行账本上，它会放行 94 个有读数运行中的 18 个；严格端和高阈值则一个都不放行。

### A2

- **与 A0 的严格程度对比：**
  - 开发期：A2 用 θ_D = 0.5 时，门槛约为夏普 1.4，与 A0 在 14% 波动下的开发期目标（约 1.3）相近。θ_D = 无时，A2 比 A0 宽。
  - 留出期：A2 的紧缩夏普以本线约 40 个参与者为试验数，θ_H = 0.5 约要求留出期夏普 ≥ 1.5（40 个噪声里最好者的期望，按留出期夏普的抽样标准差约 0.71 估算）。这与 A0 在 14% 波动下的留出期点阈值（约 1.4）相近。θ_H = 0.95 约要求 ≥ 2.7。
  - 再加上留出期缩放后回撤 ≤ B：这一条随波动率不变。缩放让开发期回撤正好等于 B，所以留出期回撤超过 B 的情形不少，这道检查会比 A0 的回撤检查更常起作用。
- **校准总体：**
  - 波动约 14%，A2 宽松的设置与 A0 严格程度相近，ΔU 预计接近 0，难以严格提高。
  - θ_H = 0.95 的设置推荐得少，ΔU 预计 > 0，满足第 1 条。
  - θ_D = 无 的设置可能推荐得比 A0 多，ΔU < 0，不满足第 1 条。
- **格子：**
  - 25% 波动的有优势格子里，P 预计明显提高，与变体 K 相同：A0 永远不推荐自身回撤超过 15% 的策略，A2 把它缩放后可以推荐。
  - 15%–20% 波动下，A0 的回撤门槛容易达到，而且 A0 反复读每个运行的留出期点阈值，能多找到一些真策略。所以 A2 的严格设置（θ_H = 0.95）预计在这些格子里丢 P，超过 δ。
- **总的预测：A2 大概率没有设置通过。** 失败的方式和第六轮、变体 K 一样，两头不能兼顾：
  - 宽松的设置守住 P、在高波动下多找到真策略，但在没有真优势的校准总体上不能严格提高 U；
  - 严格的设置提高 U，但在 15%–20% 波动的有优势格子里丢 P。
- **规则 A 给了 A2 一个 12-12 没有的机会**：只要丢 P 的格子损失都 ≤ δ，一个在总体上少推荐的设置就能通过。最可能通过的是 (θ_D = 0.5, θ_H = 0.95)，前提是它在 15%–20% 波动格子里的 P 损失不超过 0.02。按第四轮那些格子里 A0 的 P 高达 0.84–0.97 来看，这个前提不大可能成立。

## 8. 只报告、不作关卡的读数

**每个设置，在校准总体与每格上：**

- U（另报 0.3、0.8 两档价值线）、P；
- 推荐率、推荐纯噪声的概率、推荐中样本外 ≤ 0 的比例；
- A1 门槛拦下的 A0 推荐所占比例；改推更早一个运行的比例；
- A0 推荐在两个端点上的紧缩夏普分布。

**A2 另报：**

- 缩放倍数 f 的分布，以及触到 3 倍上限的比例；
- 推荐候选按预算缩放后的年化（这就是 A2 下用户会看到的"收益"）；
- 被推荐的"自身回撤 > 15%"的真策略比例；
- 留出期回撤 > B 而被证伪的比例；
- 爬开发期夏普的敏感性结果。

**校准与敏感性：**

- 校准拟合每组的拟合度，以及接受集大小；
- 两个敏感性总体（第 4.5 节）上的 ΔU、ΔP。

## 9. 执行与成本

### 执行顺序

每一步之前都不读比较结果。

1. 第 0 步重测，复现不了就停。
2. 写模拟脚本，附在本文第 12 节，先提交，再运行拟合。
   - 脚本只实现第 2–6 节，不加任何未写明的选择。
   - 运行前只做一次冒烟检查：一代模拟出的计数、紧缩夏普（开发与留出），与产品函数在同一序列上的读数一致；缩放前后夏普相同；同时测每条线的耗时。
3. 拟合与复现检验（第 4.3、4.4 节），不满足就停。
4. 比较：校准总体、45 格、敏感性总体。三臂 13 种做法（A0 加 12 个设置）共用同一批随机数。
5. 结果追加为第 11 节，交所有者。

### 种子

- 拟合：第一种子 20261219，第二种子 20261220。
- 比较总体：20261221。
- 格子 i：20261222 + 1,000,000·i。
- 三臂、全部设置读同一批随机数。

### 算力

- 只用本机 2 个工作进程。本机正在跑四个长 `line history` 回放，不碰它们的进程和 `replay-research-*` 容器，不用 Docker。
- 粗估规模：按每条线 40 个运行 × 约 2,200 天的日收益，拟合 8,000 向量 × 2 种子 × 360 条线，约 580 万条线；比较约 100 万条线。
- A1、A2 的设置只在已模拟的日收益上重新判定，几乎不增加成本。
- 预算：冒烟检查实测后，若拟合预计超过 12 小时，就按事先写定的办法把拟合向量减到 4,000 个（比较的样本量不减）；减后仍超过 24 小时，停下报告所有者。

### 写入

- 只写 `/tmp`，不写任何账本。本实验不需要写账本，现行账本只读。
- DoltHub 克隆只读，不推送。
- 本机没有同 head 的归档时，运行需要从 DoltHub 下载 v0.4、v0.5 两个公开分支的浅克隆。批准本设计即包括这次下载。

## 10. 局限

- 模拟器是按文字描述重建的，不是原脚本；第 4.4 节的复现检验是唯一的保证。
- 校准只建立在 v0.4、v0.5 的 6 条已关路线上。接受集可能很脆：第四轮只有 17% 的向量跨种子稳定，变体 K 在新种子上只剩 5/123。
- 否决年与留出期共用衰减和环境下移，这是假设。
- 回撤用日收盘权益代理 MARK 回撤，会略低估回撤。
- 缩放没有计入随杠杆增加的手续费、滑点和强平风险，只用 3 倍上限约束（与变体 K 相同）。这对 A2 有利。
- 模拟的计数只有本代研究运行与按比例换算的扫描变体，没有其他用途试验的日收益。
- 格子里的真优势是假设的，账本没有测出任何一条真优势路线。格子结论回答的是"如果有真策略，各做法会找到多少"。
- 结果通过，也只说明这种做法在这个模型里更好。真要采用，要另开 PR：
  - A1：修改技能规则。`nautilus-report-analysis` 现在写明紧缩夏普"只读、不作门槛"，`research-start` 有关线推荐规则。
  - A2：还要所有者先就 S1（目标改为风险预算）作出决定，再改产品与界面。

## 11. 结果

所有者批准运行（原话，2026-12-19，经协调会话转达）：「按三臂设计跑实验吧」。

### 11.1 第 0 步：历史数字复现（通过）

本机没有同 head 的归档，所以从 DoltHub 浅克隆了 `v0.4`、`v0.5`。两个 head 与第 9A 节记录的相同：`rah0i0u9ehq2besq95isujpun0lkqerm`、`fdui41v1djgecbfhd02k46me8knl99qr`。只运行了第 9A 节的 `SELECT` 语句，以及同样只读的峰值敞口与 `search_exposure` 读取。

| 量 | 第 9A 节 | 重测 |
|---|---|---|
| 每线计数运行 | v0.4 37/28/44，v0.5 62/34/83（中位/最小/最大） | 44、37、28；34、83、62 |
| 开发期达标 | 45、96 | 45、96 |
| 开发期达标者中留出期同时达标 | 0、0（v0.5 另有 1 个非达标者两项都达标） | 0、0（任意运行：0、1） |
| 开发期波动中位 | 13.6%、14.5% | 13.6%、14.5% |
| 达标运行年化中位：开发 → 留出 | 35.7% → −0.5%；28.1% → −1.5% | 35.7% → -0.5%；28.1% → -1.5% |
| 达标运行夏普中位：开发 → 留出 | 2.26 → −0.01；1.86 → −0.13 | 2.26 → -0.01；1.86 → -0.13 |
| 斜率：合并（截距，r）；线内（r） | 0.30（−0.46，0.52）；0.40（0.65） | 0.3（-0.46，0.52）；0.4（0.65） |
| 每线斜率 | 0.11、0.40、0.09；0.47、0.22、0.66 | 0.11、0.4、0.09；0.47、0.22、0.66 |
| 开发期最佳者的留出期分位 | 0.82、0.54、0.18、0.88、0.92、0.18 | 按"严格低于者所占比例"：0.82、0.54、0.18、0.88、0.92、0.18 |
| 平均两两相关 | 0.35、0.52、0.69、0.64、0.79、0.75 | 0.35、0.52、0.69、0.64、0.79、0.75 |
| 只改常数占比 | 36.8%、47.7% | 36.8%、47.7% |

全部计数逐项复现；所有比例都在末位舍入之内。分位一项：用"小于或等于者所占比例"会得到 0.84、0.57、0.21、0.91、0.93、0.19，每个都正好多出 1/n。所以第 9A 节用的是"严格低于"，本实验第 4.3 节第 4 组也用这个定义。

第 0 步另测的量（第 4.1 节）：

| 量 | v0.4 | v0.5 |
|---|---|---|
| 各线开发期天数 | 1,096、366、366 | 1,096、1,004、1,004 |
| 各线整年否决年数 | 1、3、3 | 1、2、0 |
| 开发期达标者中否决年达到目标的比例 | 11.1%（45 个） | 12.0%（83 个） |
| research_trials / 重叠的全部用途试验 / 扫描变体 / trials_with_sweeps | 109 / 561 / 22 / 583（r_sweep 5.349） | 179 / 677 / 15 / 692（r_sweep 3.866） |
| mean_squared_correlation / effective_trials / daily_sharpe_variance | 0.1186 / 7.89 / 0.003869 | 0.2463 / 3.99 / 0.002968 |
| 开发期达标者紧缩夏普，`effective_trials` 端：中位 / 最大 / ≥ 0.5 / ≥ 0.95 | 0.704 / 0.854 / 38 / 0（共 45） | 0.857 / 0.958 / 95 / 6（共 96） |
| 同上，`trials_with_sweeps` 端：中位 / 最大 | 0.076 / 0.221 | 0.025 / 0.096 |
| 峰值名义敞口 / 起始权益 / 年化波动，各线中位 | 28.0、8.6、10.2 | 19.0、15.2、12.9 |
| 残差池 | 254570 个，峰度 44.66，SHA-256 `6999a260eb5f87b0af6f2e229fa00ec98846a3098f868d7f43bd6bc68858f80b` | |

两点值得注意：

- 在 v0.4/v0.5 上，开发期达标者在宽松端的紧缩夏普中位是 0.70 和 0.86，141 个里有 133 个 ≥ 0.5；≥ 0.95 的只有 6 个。所以 A1 宽松端 θ = 0.5 在历史上几乎不拦人。
- 现行账本（第 1.1 节）的读数比这低得多。

### 11.2 执行中按预注册意图作出的说明（拟合前写下）

- **开发期天数**：第 4.2 节写的是"开发期 1,096 天……（与 v0.4/v0.5 一致）"。实测六条线的开发期并不都是 1,096 天，所以按括号里的意图，每条线用实测天数（上表）。留出期 730 天、每个否决年 365 天不变。
- **峰值敞口与权益之比**：用峰值名义敞口除以运行的起始权益。每线取"该比值除以开发期年化波动"的中位作 c，取它的对数标准差作离散度。所得 c = 8.6–28.0，与变体 K 记录的 8.4–23.7 同一量级。
- **"代"的读数**：各代的 `all_purpose_trials` 按产品口径数——与本代任一开发窗口重叠、且不是 invalid 的研究、预检、探索与历史试验。扫描变体是各 `search_exposure` 判断声明的 `Evaluated variants` 之和。
- **拟合目标的汇总方式**：第 1–4、6 组在一个向量的全部线上合并计算，与第 9A 节的历史数字口径相同。第 5 组按代的类型（v0.4 型、v0.5 型）分别与该代的测量值比较。
- **"推荐纯噪声的概率"**：纯噪声路线中被推荐的比例。
- **校准总体每向量的线数**：取 max(360, 让总数 ≥ 40,000 的最小 6 的倍数)。
- **敏感性总体**：在每个向量中，把 10% 的代换成真优势线。
  - 第一个敏感性总体用该代类型的实测波动。
  - 爬开发期夏普的敏感性只在校准总体上运行。
- **种子**：第 9 节的种子作 `numpy.random.SeedSequence` 的第一个元素，后面接向量或批次编号以及代的类型。
- **紧缩夏普的计算**：一个运行的每日夏普低于 SR0 时，产品函数给出的紧缩夏普必然 < 0.5（Φ 的自变量为负），所以不调用产品函数，直接记为不满足。这对 θ ≥ 0.5 的每个设置都是精确的。冒烟检查确认，调用时的读数与产品函数相同。
- **冒烟检查**：
  - 两项一致：产品函数与脚本算出的每日夏普相同；缩放前后夏普相同。
  - Sobol 序列的前几个点与标准序列相同。
  - 耗时：10 个 v0.5 型代的模拟约 0.2 秒，三臂判定约 0.7 秒。按此估计，拟合 8,000 个向量约 3–5 小时（2 个进程），比较约 5 小时，都在第 9 节的上限之内。

### 11.3 拟合：模拟器无法按历史校准（实验结论：不定）

8,000 个 Sobol 参数向量全部跑完（种子 1，约 1.6 小时，未触及第 9 节上限）。没有一个向量在种子 1 上同时落入第 1–4 组容差，所以按 §4.3 不再跑种子 2。接受数为 0，远低于停止规则的 50；§4.4 的复现检查也无从进行。按第 4.5 节预注册的停止规则，结论是"模拟器无法按历史校准"，三臂比较不运行，A1 和 A2 的每个设置都是**不定**：现行关线规则不变，问题保持开放。

各条容差单独满足的向量数（共 8,000）：

| 容差 | 满足 | 除它以外第 1–4 组全满足 |
| --- | ---: | ---: |
| 开发期通过率 0.39–0.59 | 1,465 | 1 |
| 留出期条件通过率 ≤ 0.021 | 3,619 | 6 |
| 开发期年化中位 0.25–0.40 | 7,690 | 0 |
| 留出期年化中位 −0.08–0.05 | 5,313 | 0 |
| 合并斜率 0.15–0.45 | 2,618 | 0 |
| 截距 −0.80 至 −0.15 | 4,245 | 0 |
| 线内斜率 0.25–0.55 | 360 | 20 |
| 最佳者分位两项 | 7,527 | 0 |
| （第 6 组）否决通过率 ±0.10 | 5,368 | — |

线内斜率是主要卡点：10/50/90 分位为 0.005 / 0.045 / 0.182，而历史为 0.40。其次是开发期通过率与留出期条件通过率不能同时落入（开发期通过率高的向量，留出期也通过得多）。这与 12-12 第四轮第一种模型结构的失败方式相同：在这个模型族里，开发期夏普与留出期夏普在同一条线内的联系，弱于两个版本的历史。

按预注册，不放宽容差、不改模型结构；任何新结构都要新的预注册和用户批准。

## 12. 实验脚本

运行目录是一个 `/tmp` 工作目录 W；每个脚本都在仓库根目录用 `uv run --frozen python` 运行。脚本的 SHA-256（提交时）：

- `extract.sh`：`a09c944db061910acf0b36bfacf05fb1db08e8a1701842f1a1ba36b785af5803`
- `measure.py`：`a2ad662a63deff4b811211c5f0a8a10de857d5222815440ad8b410458623893d`
- `measure_dsr.py`：`0432102c4e54c0e7a72e135fa3cd41bbd054939b253d1928ff25f0e880b7b6ef`
- `exp3arm.py`：`be607471e5b2c37653934572e7eb83bd276e890d7bd412f3db26613ff6154770`

### extract.sh

```sh
#!/bin/zsh
# Read-only SELECTs of §9A "historical measurement" plus peak notional, per clone.
set -e
W=${0:A:h}
for g in v04 v05; do
  cd $W/clones/c_$g
  q() { dolt sql -r json -q "$2" > $W/data/$g-$1.json }
  q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end, l.universe_rule, l.created_at, (SELECT MIN(c.created_at) FROM line_close c WHERE c.line_id = l.line_id) AS closed_at FROM research_line l ORDER BY l.line_id"
  q targets "SELECT target_id, line_id, scope_key, root_scope, annual_return, max_drawdown, supersedes, created_at FROM line_target ORDER BY target_id"
  q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256, t.trade_start, t.trade_end, t.created_at, t.starting_balance, r.status, r.failure_reasons FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') ORDER BY t.trial_id"
  q readings "SELECT rr.trial_id, JSON_EXTRACT(rr.report, '$.drawdown.mark_max_drawdown.value') AS mark_max_drawdown, JSON_EXTRACT(rr.report, '$.drawdown.years.value') AS dd_years, JSON_EXTRACT(rr.report, '$.capital.peak_gross_notional.value') AS peak_notional FROM run_reading rr JOIN trial t ON t.trial_id = rr.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history')"
  q returns "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY rt.trial_id, rt.ts_event_ns"
  q candidates "SELECT source_sha256, strategy_id, revision, parent_source_sha256, TO_BASE64(source) AS source_b64, created_at FROM candidate"
  q counted "SELECT t.trial_id, t.line_id, t.purpose, t.trade_start, t.trade_end, r.status FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id ORDER BY t.trial_id"
  q judgments "SELECT j.judgment_id, j.kind, j.line_id, j.body, j.created_at FROM judgment j ORDER BY j.judgment_id"
done
```

### measure.py

```python
"""Step 0: re-measure the §9A historical table on the v0.4/v0.5 clones (read-only SELECT outputs in data/)."""
import base64, json, math, statistics as st, sys, hashlib
from collections import defaultdict
from datetime import datetime, timezone
import numpy as np
from report import measures, correlation, iteration

W = sys.argv[1]
T20, D15 = 0.20, 0.15


def rows(g, name):
    return json.load(open(f"{W}/data/{g}-{name}.json"))["rows"]


def ns(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() * 1e9)


def annual(r):
    return float(np.prod(1 + np.asarray(r)) ** (365 / len(r)) - 1)


def sharpe(r):
    r = np.asarray(r); s = r.std(ddof=1)
    return float(r.mean() / s * math.sqrt(365)) if s > 0 else None


def close_dd(r):
    eq = np.cumprod(1 + np.asarray(r)); peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
    return float((1 - eq / peak).max())


out = {}
for g in ("v04", "v05"):
    lines = {l["line_id"]: l for l in rows(g, "lines")}
    trials = rows(g, "trials")
    read = {r["trial_id"]: r for r in rows(g, "readings")}
    rets = defaultdict(list)
    for r in rows(g, "returns"):
        rets[r["trial_id"]].append((int(r["ts_event_ns"]), float(r["native_return"])))
    cands = {c["source_sha256"]: c for c in rows(g, "candidates")}
    gen = {}
    for lid, line in lines.items():
        ds, de = ns(line["dev_start"] + "T00:00:00"), ns(line["dev_end"] + "T00:00:00")
        ho_end = ns(str(int(line["dev_end"][:4]) + 2) + line["dev_end"][4:] + "T00:00:00")
        mine = [t for t in trials if t["line_id"] == lid]
        research = [t for t in mine if t["purpose"] == "research" and t["status"] == "passed"]
        def series(t):
            a, b = ns(t["trade_start"]), ns(t["trade_end"])
            return [v for ts, v in rets[t["trial_id"]] if a <= ts < b]
        def mdd(t):
            v = read.get(t["trial_id"], {}).get("mark_max_drawdown")
            return None if v is None else float(v)
        runs = []
        for t in research:
            r = series(t)
            hist = [h for h in mine if h["purpose"] == "history" and h["source_sha256"] == t["source_sha256"] and h["status"] == "passed"]
            hold = [h for h in hist if ns(h["trade_start"]) >= de and ns(h["trade_end"]) <= ho_end + 86400e9 * 2]
            veto = [h for h in hist if ns(h["trade_end"]) <= ds]
            hold = max(hold, key=lambda h: (ns(h["trade_end"]) - ns(h["trade_start"]), h["trial_id"])) if hold else None
            hr = series(hold) if hold else None
            vy = []
            for v in sorted(veto, key=lambda h: h["trial_id"]):
                vr = series(v)
                if len(vr) >= 300:
                    vy.append({"days": len(vr), "annual": annual(vr), "mdd": mdd(v), "sharpe": sharpe(vr), "start": v["trade_start"]})
            # keep the latest run per veto start
            byst = {}
            for v in vy: byst[v["start"]] = v
            vy = list(byst.values())
            c = cands.get(t["source_sha256"]); parent = cands.get(c["parent_source_sha256"]) if c and c.get("parent_source_sha256") else None
            retune = None
            if c and parent:
                try:
                    retune = iteration.rules_of(base64.b64decode(c["source_b64"])) == iteration.rules_of(base64.b64decode(parent["source_b64"]))
                except SyntaxError:
                    retune = None
            peak = read.get(t["trial_id"], {}).get("peak_notional")
            runs.append({"trial_id": t["trial_id"], "r": r, "days": len(r), "annual": annual(r), "mdd": mdd(t), "sharpe": sharpe(r),
                         "vol": float(np.std(r, ddof=1) * math.sqrt(365)), "hold": hr, "hold_annual": annual(hr) if hr else None,
                         "hold_mdd": mdd(hold) if hold else None, "hold_sharpe": sharpe(hr) if hr else None, "veto": vy,
                         "retune": retune, "peak_ratio": float(peak) / float(t["starting_balance"]) if peak else None})
        gen[lid] = {"name": line["name"], "runs": runs, "dev_days": (de - ds) / 86400e9}
    out[g] = gen

# ---- the §9A table
summary = {}
pool = []
allx, ally, wx, wy = [], [], [], []
for g, gen in out.items():
    rs = [r for l in gen.values() for r in l["runs"]]
    passers = [r for r in rs if r["annual"] >= T20 and r["mdd"] is not None and r["mdd"] <= D15]
    both = [r for r in passers if r["hold_annual"] is not None and r["hold_annual"] >= T20 and r["hold_mdd"] <= D15]
    anyboth = [r for r in rs if r["hold_annual"] is not None and r["hold_annual"] >= T20 and r["hold_mdd"] <= D15]
    lines_s = {}
    for lid, l in gen.items():
        x = [r["sharpe"] for r in l["runs"] if r["hold_sharpe"] is not None]
        y = [r["hold_sharpe"] for r in l["runs"] if r["hold_sharpe"] is not None]
        allx += x; ally += y
        mx, my = np.mean(x), np.mean(y); wx += [v - mx for v in x]; wy += [v - my for v in y]
        slope = float(np.polyfit(x, y, 1)[0])
        best = max((r for r in l["runs"] if r["hold_sharpe"] is not None), key=lambda r: r["sharpe"])
        pct = float(np.mean([v <= best["hold_sharpe"] for v in y]))
        dev = [r["r"] for r in l["runs"]]
        n = min(len(v) for v in dev); M = np.array([v[:n] for v in dev])
        C = np.corrcoef(M); iu = np.triu_indices(len(dev), 1)
        lines_s[l["name"]] = {"runs": len(l["runs"]), "dev_days": l["dev_days"], "slope": round(slope, 2),
                              "best_pct": round(pct, 2), "mean_pair_corr": round(float(C[iu].mean()), 2),
                              "veto_years": max(len(r["veto"]) for r in l["runs"])}
    rt = [r["retune"] for r in rs if r["retune"] is not None]
    summary[g] = {"runs": len(rs), "per_line": [len(l["runs"]) for l in gen.values()],
                  "dev_vol_median": round(st.median(r["vol"] for r in rs), 3), "dev_passers": len(passers),
                  "passer_annual_median_dev": round(st.median(r["annual"] for r in passers), 3),
                  "passer_annual_median_hold": round(st.median(r["hold_annual"] for r in passers if r["hold_annual"] is not None), 3),
                  "passer_sharpe_median_dev": round(st.median(r["sharpe"] for r in passers), 2),
                  "passer_sharpe_median_hold": round(st.median(r["hold_sharpe"] for r in passers if r["hold_sharpe"] is not None), 2),
                  "passers_with_holdout": sum(r["hold_annual"] is not None for r in passers),
                  "passers_holdout_pass": len(both), "any_run_holdout_pass": len(anyboth),
                  "retune_share": round(sum(rt) / len(rt), 3) if rt else None, "retune_n": len(rt), "lines": lines_s}
    # veto-year pass share among dev passers
    vp = []
    for r in passers:
        if r["veto"]:
            whole = [v for v in r["veto"]]
            vp.append(all(v["mdd"] is not None and v["mdd"] <= D15 for v in whole) and st.median(v["annual"] for v in whole) >= T20)
    summary[g]["veto_pass_share_passers"] = (round(sum(vp) / len(vp), 3) if vp else None, len(vp))
    pk = [r["peak_ratio"] / r["vol"] for r in rs if r["peak_ratio"]]
    summary[g]["peak_over_vol_median"] = round(st.median(pk), 1) if pk else None
    for r in rs:
        x = np.asarray(r["r"]); x = (x - x.mean()) / x.std()
        phi = float(x[1:] @ x[:-1] / (x @ x)); e = x[1:] - phi * x[:-1]; pool.append(e / e.std())
b = np.polyfit(allx, ally, 1)
summary["pooled"] = {"slope": round(float(b[0]), 2), "intercept": round(float(b[1]), 2), "r": round(float(np.corrcoef(allx, ally)[0, 1]), 2),
                     "within_slope": round(float(np.polyfit(wx, wy, 1)[0]), 2), "within_r": round(float(np.corrcoef(wx, wy)[0, 1]), 2), "n": len(allx)}
pool = np.concatenate(pool)
np.save(f"{W}/data/pool.npy", pool)
summary["pool"] = {"n": int(len(pool)), "sha256": hashlib.sha256(pool.tobytes()).hexdigest(), "kurtosis": round(float((pool ** 4).mean()), 2)}
json.dump(summary, open(f"{W}/data/step0.json", "w"), indent=1)
import pickle; pickle.dump(out, open(f"{W}/data/runs.pkl", "wb"))
print(json.dumps(summary, indent=1))
```

### measure_dsr.py

```python
"""Step 0, part 2: deflated-Sharpe quantities of each generation, the product's functions on the clones' data."""
import json, math, pickle, re, statistics as st, sys
from datetime import datetime, timezone
import numpy as np
from report import measures, correlation

W = sys.argv[1]
runs = pickle.load(open(f"{W}/data/runs.pkl", "rb"))
ns = lambda s: int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() * 1e9)
res = {}
for g, gen in runs.items():
    lines = {l["line_id"]: l for l in json.load(open(f"{W}/data/{g}-lines.json"))["rows"]}
    counted = json.load(open(f"{W}/data/{g}-counted.json"))["rows"]
    judg = json.load(open(f"{W}/data/{g}-judgments.json"))["rows"]
    lo = min(ns(l["dev_start"] + "T00:00:00") for l in lines.values()); hi = max(ns(l["dev_end"] + "T00:00:00") for l in lines.values())
    allp = [c for c in counted if c.get("status") != "invalid" and ns(c["trade_start"]) < hi and ns(c["trade_end"]) > lo]
    sweeps = sum(int(m.group(1)) for j in judg if j["kind"] == "search_exposure" for m in [re.match(r"Evaluated variants: (\d+)", j["body"])] if m)
    rs = [r for l in gen.values() for r in l["runs"]]
    research = len(rs)
    # per-trial dict series by day index (all generations' series are UTC daily; key by position from each run's own start)
    trial_rows = {t["trial_id"]: t for t in json.load(open(f"{W}/data/{g}-trials.json"))["rows"]}
    rets = {}
    for r in json.load(open(f"{W}/data/{g}-returns.json"))["rows"]:
        rets.setdefault(int(r["trial_id"]), {})[int(r["ts_event_ns"])] = float(r["native_return"])
    series = []
    daily = []
    for r in rs:
        t = trial_rows[r["trial_id"]]; a, b = ns(t["trade_start"]), ns(t["trade_end"])
        s = {k: v for k, v in rets[r["trial_id"]].items() if a <= k < b}
        sh = measures.sharpe_365([s[k] for k in sorted(s)])
        if sh is not None:
            series.append(s); daily.append(sh / math.sqrt(365))
    msc = correlation.mean_squared_correlation(series)
    eff = correlation.effective_trials(msc, research)
    V = st.variance(daily)
    n_hi = len(allp) + sweeps
    passers = [r for r in rs if r["annual"] >= 0.2 and r["mdd"] is not None and r["mdd"] <= 0.15]
    d_lo = [measures.deflated_sharpe(r["r"], eff, V) for r in passers]
    d_hi = [measures.deflated_sharpe(r["r"], n_hi, V) for r in passers]
    d_lo = [x for x in d_lo if x is not None]; d_hi = [x for x in d_hi if x is not None]
    res[g] = {"research_trials": research, "all_purpose_trials": len(allp), "sweep_variants": sweeps, "trials_with_sweeps": n_hi,
              "r_sweep": n_hi / research, "mean_squared_correlation": msc, "effective_trials": eff, "daily_sharpe_variance": V,
              "passer_dsr_eff_median": st.median(d_lo), "passer_dsr_eff_max": max(d_lo), "passer_dsr_eff_ge_0.5": sum(x >= 0.5 for x in d_lo),
              "passer_dsr_eff_ge_0.95": sum(x >= 0.95 for x in d_lo),
              "passer_dsr_sweeps_median": st.median(d_hi), "passer_dsr_sweeps_max": max(d_hi), "passers": len(passers)}
json.dump(res, open(f"{W}/data/step0_dsr.json", "w"), indent=1)
print(json.dumps(res, indent=1))
```

### exp3arm.py

```python
"""Three-arm closing-rule experiment: A0 (current), A1 (current + development deflated-Sharpe gate), A2 (institutional:
runs scaled to a drawdown budget, deflated-Sharpe selection, no return target).
Preregistration: docs/plans/dsr-closing-gate-experiment-20261219.zh.md (sections 2-6 are the specification).

Usage (repository root, uv run --frozen python exp3arm.py CMD W):
  prepare W   fixed quantities from step 0 (W/data/step0.json, step0_dsr.json, runs.pkl, pool.npy) -> W/fixed.json
  smoke W     one generation per type: product readings agree, scaling keeps Sharpe, timing
  fit W       8,000 Sobol vectors (FIT_VECTORS), two seeds, groups 1-6 -> W/fit.json
  compare W   calibrated population, 45 cells, sensitivity populations -> W/compare.json
"""
import json, math, pickle, statistics as st, sys, time
from multiprocessing import Pool
import numpy as np
from report import measures, correlation

W = sys.argv[2] if len(sys.argv) > 2 else "."
WORKERS = 2
FIT_VECTORS = int(sys.argv[3]) if len(sys.argv) > 3 else 8000
FIT_LINES = 360            # per vector and seed (120 generations, 60 of each type)
SEED_FIT, SEED_FIT2, SEED_POP, SEED_CELL = 20261219, 20261220, 20261221, 20261222
T_ANNUAL, T_DD, BUDGET, CAP = 0.20, 0.15, 0.15, 3.0   # CAP: engine/order_rules.py ENTRY_EQUITY_MULTIPLE
HOLD = 730
DELTA = 0.02
NAMES = ("pi0", "S", "tau", "pf", "a", "kappa", "d", "me")
LOWER = np.array([0.0, 0.5, 0.05, 0.0, 0.0, 0.05, 0.0, -1.0])
UPPER = np.array([0.5, 3.0, 1.0, 1.0, 2.0, 1.0, 1.0, 0.2])
A1 = [("A1", e, th) for e in ("effective_trials", "trials_with_sweeps") for th in (0.5, 0.9, 0.95)]
A2 = [("A2", td, th) for td in (None, 0.5, 0.95) for th in (0.5, 0.95)]
ARMS = [("A0",)] + A1 + A2
CELLS = [(s, d, v) for s in (0.0, 1.0, 1.5, 2.0, 2.5) for d in (0.3, 0.6, 1.0) for v in (0.15, 0.20, 0.25)]
CELL_LINES = 20000
POP_MIN_LINES = 40000


# ---------------------------------------------------------------- Sobol (Joe & Kuo direction numbers, 8 dimensions)

JOE_KUO = [(1, 0, [1]), (2, 1, [1, 3]), (3, 1, [1, 3, 1]), (3, 2, [1, 1, 1]), (4, 1, [1, 1, 3, 3]),
           (4, 4, [1, 3, 5, 13]), (5, 2, [1, 1, 5, 5, 17])]


def sobol(n, dims=8, bits=32):
    """The first n points of the unscrambled Sobol sequence, the all-zero first point skipped."""
    v = np.zeros((dims, bits + 1), dtype=np.uint64)
    v[0, 1:] = [1 << (bits - i) for i in range(1, bits + 1)]
    for d in range(1, dims):
        s, a, m = JOE_KUO[d - 1]
        for i in range(1, s + 1):
            v[d, i] = m[i - 1] << (bits - i)
        for i in range(s + 1, bits + 1):
            x = int(v[d, i - s]) ^ (int(v[d, i - s]) >> s)
            for k in range(1, s):
                x ^= ((a >> (s - 1 - k)) & 1) * int(v[d, i - k])
            v[d, i] = x
    out = np.zeros((n + 1, dims))
    x = np.zeros(dims, dtype=np.uint64)
    for i in range(1, n + 1):
        c = ((~(i - 1)) & i).bit_length()   # 1-based position of the rightmost zero bit of i - 1
        x ^= v[:, c]
        out[i] = x / 2.0 ** bits
    return out[1:]


# ---------------------------------------------------------------- fixed quantities (step 0)

def prepare():
    s0 = json.load(open(f"{W}/data/step0.json")); sd = json.load(open(f"{W}/data/step0_dsr.json"))
    runs = pickle.load(open(f"{W}/data/runs.pkl", "rb"))
    fixed = {}
    for g in ("v04", "v05"):
        lines = []
        for l in runs[g].values():
            pr = [r["peak_ratio"] / r["vol"] for r in l["runs"] if r["peak_ratio"]]
            info = s0[g]["lines"][l["name"]]
            lines.append({"n": info["runs"], "D": int(info["dev_days"]), "Y": info["veto_years"], "c": info["mean_pair_corr"],
                          "peak_c": float(st.median(pr)), "peak_sd": float(np.std(np.log(pr), ddof=1))})
        # cross-line correlation c_X that makes the generation's mean squared correlation the measured one
        pairs = sum(l["n"] * (l["n"] - 1) / 2 for l in lines)
        within = sum(l["n"] * (l["n"] - 1) / 2 * l["c"] ** 2 for l in lines)
        total = sum(l["n"] for l in lines); allpairs = total * (total - 1) / 2
        cx2 = (sd[g]["mean_squared_correlation"] * allpairs - within) / (allpairs - pairs)
        fixed[g] = {"lines": lines, "sigma": s0[g]["dev_vol_median"], "retune": s0[g]["retune_share"],
                    "cX": math.sqrt(max(cx2, 0.0)), "r_sweep": sd[g]["r_sweep"], "dsr": sd[g]}
    fixed["veto_pass_share"] = ((s0["v04"]["veto_pass_share_passers"][0] * s0["v04"]["veto_pass_share_passers"][1]
                                 + s0["v05"]["veto_pass_share_passers"][0] * s0["v05"]["veto_pass_share_passers"][1])
                                / (s0["v04"]["veto_pass_share_passers"][1] + s0["v05"]["veto_pass_share_passers"][1]))
    json.dump(fixed, open(f"{W}/fixed.json", "w"), indent=1)
    print(json.dumps(fixed, indent=1))


FIXED = None
POOL = None


def load():
    global FIXED, POOL
    if FIXED is None:
        FIXED = json.load(open(f"{W}/fixed.json"))
        POOL = np.load(f"{W}/data/pool.npy")


# ---------------------------------------------------------------- simulation of one batch of generations of one type

def log_equity(r):
    return np.cumsum(np.log1p(np.maximum(r, -0.999)), axis=-1)


def annual(r):
    return np.expm1(log_equity(r)[..., -1] * 365 / r.shape[-1])


def max_dd(r):
    le = log_equity(r)
    peak = np.maximum.accumulate(np.maximum(le, 0.0), axis=-1)
    return 1 - np.exp((le - peak).min(axis=-1))


def sharpe(r):
    s = r.std(axis=-1, ddof=1)
    return np.where(s > 0, r.mean(axis=-1) / np.where(s > 0, s, 1) * math.sqrt(365), 0.0)


def worst_year(r):
    n = r.shape[-1] // 365
    if n < 2:
        return annual(r)
    return np.min(np.stack([annual(r[..., 365 * i:365 * (i + 1)]) for i in range(n)]), axis=0)


def simulate(gtype, P, rng, climb="gap", sigma=None, edge=None):
    """G generations of type gtype. P: dict of per-generation parameter arrays (G,). edge: per-generation line cap s
    (cells; None = drawn from U(0, S) with noise probability pi0). Returns per-slot dicts of per-run arrays (G, n)."""
    fx = FIXED[gtype]
    G = len(P["tau"])
    sig = np.full(G, fx["sigma"]) if sigma is None else np.full(G, sigma)
    span = max(l["D"] + 365 * l["Y"] for l in fx["lines"]) + HOLD
    common = POOL[rng.integers(0, len(POOL), (G, span))]
    cX = fx["cX"]
    slots = []
    for l in fx["lines"]:
        n, D, Y, c = l["n"], l["D"], l["Y"], l["c"]
        local = POOL[rng.integers(0, len(POOL), (G, span))]
        if edge is None:
            noise = rng.random(G) < P["pi0"]
            cap = np.where(noise, 0.0, rng.random(G) * P["S"])
        else:
            cap = np.full(G, edge)
        start = span - HOLD - D - 365 * Y
        base = math.sqrt(cX) * common[:, start:] + math.sqrt(max(c - cX, 0.0)) * local[:, start:]
        theta = np.zeros((G, n)); out = {k: np.zeros((G, n)) for k in (
            "dev_sharpe", "dev_annual", "dev_mdd", "ho_annual", "ho_sharpe", "ho_mdd", "f", "dev_mdd_s", "ho_mdd_s",
            "veto_sharpe", "gap")}
        veto_a0 = np.ones((G, n), bool); veto_s = np.ones((G, n), bool)
        dev_series = np.zeros((G, n, D)); ho_series = np.zeros((G, n, HOLD))
        best = np.zeros(G, int); best_score = np.full(G, np.inf)
        peak = np.asarray(l["peak_c"]) * sig[:, None] * np.exp(l["peak_sd"] * rng.standard_normal((G, n)))
        for k in range(n):
            if k == 0:
                th = rng.random(G) * cap
            else:
                rule = rng.random(G) < (1 - fx["retune"])
                stepped = np.clip(theta[np.arange(G), best] + P["tau"] * rng.standard_normal(G), 0.0, cap)
                th = np.where(rule, stepped, theta[np.arange(G), best])
            theta[:, k] = th
            idio = POOL[rng.integers(0, len(POOL), (G, base.shape[1]))]
            eps = base + math.sqrt(1 - c) * idio
            vol = (sig / math.sqrt(365))[:, None]
            oos = (P["d"] * th + P["me"])[:, None] * (sig / 365)[:, None]
            r_all = oos + vol * eps
            dv = slice(365 * Y, 365 * Y + D)
            fitted = rng.random(G) < P["pf"]
            mask = rng.random((G, D)) < P["kappa"][:, None]
            fit = np.where(fitted, P["a"], 0.0)[:, None] * (sig / 365)[:, None] * mask / P["kappa"][:, None]
            dev = (th[:, None] * (sig / 365)[:, None]) + vol * eps[:, dv] + fit
            ho = r_all[:, 365 * Y + D:]
            dev_series[:, k] = dev; ho_series[:, k] = ho
            out["dev_sharpe"][:, k] = sharpe(dev); out["dev_annual"][:, k] = annual(dev); out["dev_mdd"][:, k] = dd = max_dd(dev)
            out["ho_annual"][:, k] = annual(ho); out["ho_sharpe"][:, k] = sharpe(ho); out["ho_mdd"][:, k] = max_dd(ho)
            f = np.minimum(BUDGET / np.maximum(dd, 1e-9), CAP / peak[:, k])
            out["f"][:, k] = f
            out["dev_mdd_s"][:, k] = max_dd(dev * f[:, None]); out["ho_mdd_s"][:, k] = max_dd(ho * f[:, None])
            if Y:
                years = [r_all[:, 365 * y:365 * (y + 1)] for y in range(Y)]
                ann = np.stack([annual(y) for y in years]); mdd = np.stack([max_dd(y) for y in years])
                mdd_s = np.stack([max_dd(y * f[:, None]) for y in years])
                veto_a0[:, k] = (mdd <= T_DD).all(0) & (np.median(ann, 0) >= T_ANNUAL)
                out["veto_sharpe"][:, k] = sharpe(r_all[:, :365 * Y])
                veto_s[:, k] = (mdd_s <= BUDGET).all(0) & (out["veto_sharpe"][:, k] >= 0)
            gap = np.maximum(0, T_ANNUAL - worst_year(dev)) + np.maximum(0, dd - T_DD)
            out["gap"][:, k] = gap
            score = gap if climb == "gap" else -out["dev_sharpe"][:, k]
            better = score <= best_score
            best = np.where(better, k, best); best_score = np.where(better, score, best_score)
        out.update(theta=theta, oos=P["d"][:, None] * theta + P["me"][:, None], noise=(cap == 0), veto_a0=veto_a0,
                   veto_s=veto_s, dev_series=dev_series, ho_series=ho_series, D=D, Y=Y, n=n,
                   start=span - HOLD - D)
        slots.append(out)
    return slots


# ---------------------------------------------------------------- product readings

def generation_testing(gtype, slots, g):
    """multiple_testing of generation g, the product's functions: research_trials, effective_trials,
    trials_with_sweeps, daily_sharpe_variance."""
    series, daily = [], []
    for sl in slots:
        for k in range(sl["n"]):
            r = sl["dev_series"][g, k]
            series.append(dict(zip(range(sl["start"], sl["start"] + sl["D"]), r.tolist())))
            sh = measures.sharpe_365(r.tolist())
            if sh is not None:
                daily.append(sh / math.sqrt(365))
    research = sum(sl["n"] for sl in slots)
    msc = correlation.mean_squared_correlation(series)
    return {"research_trials": research, "mean_squared_correlation": msc,
            "effective_trials": correlation.effective_trials(msc, research),
            "trials_with_sweeps": research * FIXED[gtype]["r_sweep"],
            "daily_sharpe_variance": st.variance(daily)}


def sr0(trials, variance):
    """Per-day SR0 of deflated_sharpe_of: a run whose per-day Sharpe is below it has a deflated Sharpe below 0.5."""
    if trials is None or trials <= 1:
        return 0.0
    nd = st.NormalDist()
    return max(0.0, math.sqrt(variance) * ((1 - measures.EULER_GAMMA) * nd.inv_cdf(1 - 1 / trials)
                                           + measures.EULER_GAMMA * nd.inv_cdf(1 - 1 / (trials * math.e))))


def dsr(series, trials, variance, floor):
    """The product's deflated Sharpe, called only when the run's per-day Sharpe reaches SR0 (exact for bars >= 0.5)."""
    s = np.std(series, ddof=1)
    if s == 0 or series.mean() / s < floor:
        return 0.0
    v = measures.deflated_sharpe(series.tolist(), trials, variance)
    return -1.0 if v is None else v


# ---------------------------------------------------------------- arms

def decisions(gtype, slots, climb_label="gap"):
    """Recommended run index per arm, line and generation: dict arm -> list over slots of (G,) int arrays (-1 none)."""
    G = slots[0]["theta"].shape[0]
    rec = {arm: [np.full(G, -1) for _ in slots] for arm in ARMS}
    for g in range(G):
        lazy = {}
        def testing():
            # the generation's multiple_testing, read only when a run reaches a development deflated-Sharpe check
            if not lazy:
                lazy["mt"] = mt = generation_testing(gtype, slots, g)
                lazy["floors"] = {e: sr0(mt[e], mt["daily_sharpe_variance"]) for e in ("effective_trials", "trials_with_sweeps")}
            return lazy["mt"], lazy["floors"]
        for j, sl in enumerate(slots):
            n = sl["n"]
            dev_ok = (sl["dev_annual"][g] >= T_ANNUAL) & (sl["dev_mdd"][g] <= T_DD)
            ho_ok = (sl["ho_annual"][g] >= T_ANNUAL) & (sl["ho_mdd"][g] <= T_DD)
            a0 = dev_ok & ho_ok & sl["veto_a0"][g]
            idx = np.flatnonzero(a0)
            rec[("A0",)][j][g] = idx[-1] if len(idx) else -1
            cache = {}
            def dev_dsr(k, e):
                if (k, e) not in cache:
                    mt, floors = testing()
                    cache[(k, e)] = dsr(sl["dev_series"][g, k], mt[e], mt["daily_sharpe_variance"], floors[e])
                return cache[(k, e)]
            for arm in A1:
                _, e, th = arm
                pick = -1
                for k in idx[::-1]:
                    if dev_dsr(k, e) >= th:
                        pick = k; break
                rec[arm][j][g] = pick
            # A2: holdout deflated Sharpe at the participant count, variance of participants' per-day holdout Sharpe
            ho = sl["ho_series"][g]
            hs = ho.mean(1) / ho.std(1, ddof=1)
            Vh = float(np.var(hs, ddof=1))
            fh = sr0(n, Vh)
            base = sl["veto_s"][g] & (sl["ho_mdd_s"][g] <= BUDGET)
            hcache = {}
            for arm in A2:
                _, td, th = arm
                pick = -1
                for k in np.flatnonzero(base)[::-1]:
                    if k not in hcache:
                        hcache[k] = dsr(ho[k], n, Vh, fh)
                    if hcache[k] < th:
                        continue
                    if td is not None and dev_dsr(k, "effective_trials") < td:
                        continue
                    pick = k; break
                rec[arm][j][g] = pick
    return rec


def score(slots, rec_slots, hurdle=0.5):
    """Per generation sums of U and P, and per line counts, for one arm."""
    G = slots[0]["theta"].shape[0]
    U = np.zeros(G); Pv = np.zeros(G); R = np.zeros(G); noise_rec = np.zeros(G); noise_n = np.zeros(G); bad = np.zeros(G)
    for sl, rec in zip(slots, rec_slots):
        has = rec >= 0
        o = np.where(has, sl["oos"][np.arange(G), np.maximum(rec, 0)], 0.0)
        U += np.where(has, o - hurdle, 0.0); Pv += has & (o >= 1.0); R += has
        noise_rec += has & sl["noise"]; noise_n += sl["noise"]; bad += has & (o <= 0)
    return {"U": U, "P": Pv, "R": R, "noise_rec": noise_rec, "noise_n": noise_n, "bad": bad}


# ---------------------------------------------------------------- calibration groups

def vector_params(x, G):
    return {k: np.full(G, v) for k, v in zip(NAMES, x)}


def fit_metrics(sims):
    """Groups 1-4 and 6 over a vector's lines (sims: list of slot lists), and A0-without-veto readings for section 4.4."""
    dev_pass = ho_pass = runs = 0
    pa_dev, pa_ho, xs, ys, wx, wy, pct, above, veto = [], [], [], [], [], [], [], [], []
    U = R = noise_rec = noise_n = bad = 0.0
    lines = 0
    for slots in sims:
        G = slots[0]["theta"].shape[0]
        for sl in slots:
            dp = (sl["dev_annual"] >= T_ANNUAL) & (sl["dev_mdd"] <= T_DD)
            hp = (sl["ho_annual"] >= T_ANNUAL) & (sl["ho_mdd"] <= T_DD)
            runs += dp.size; dev_pass += dp.sum(); ho_pass += (dp & hp).sum()
            pa_dev += sl["dev_annual"][dp].tolist(); pa_ho += sl["ho_annual"][dp].tolist()
            xs += sl["dev_sharpe"].ravel().tolist(); ys += sl["ho_sharpe"].ravel().tolist()
            wx += (sl["dev_sharpe"] - sl["dev_sharpe"].mean(1, keepdims=True)).ravel().tolist()
            wy += (sl["ho_sharpe"] - sl["ho_sharpe"].mean(1, keepdims=True)).ravel().tolist()
            b = sl["dev_sharpe"].argmax(1)
            hb = sl["ho_sharpe"][np.arange(G), b]
            pct += ((sl["ho_sharpe"] < hb[:, None]).mean(1)).tolist()
            above += (hb > np.median(sl["ho_sharpe"], 1)).tolist()
            if sl["Y"]:
                veto += sl["veto_a0"][dp].tolist()
            a0 = dp & hp
            last = np.where(a0.any(1), sl["n"] - 1 - np.argmax(a0[:, ::-1], 1), -1)
            has = last >= 0
            o = np.where(has, sl["oos"][np.arange(G), np.maximum(last, 0)], 0)
            U += np.where(has, o - 0.5, 0).sum(); R += has.sum(); noise_rec += (has & sl["noise"]).sum()
            noise_n += sl["noise"].sum(); bad += (has & (o <= 0)).sum(); lines += G
    slope, icpt = np.polyfit(xs, ys, 1)
    return {"dev_pass_share": dev_pass / runs, "ho_pass_given_dev": ho_pass / max(dev_pass, 1),
            "dev_annual_median": float(np.median(pa_dev)) if pa_dev else None,
            "ho_annual_median": float(np.median(pa_ho)) if pa_ho else None,
            "slope": float(slope), "intercept": float(icpt), "within_slope": float(np.polyfit(wx, wy, 1)[0]),
            "best_pct_median": float(np.median(pct)), "best_above_median": float(np.mean(above)),
            "veto_pass_share": float(np.mean(veto)) if veto else None,
            "a0_rec_rate": R / lines, "a0_noise_rec": noise_rec / max(noise_n, 1), "a0_bad_share": bad / max(R, 1),
            "a0_U": U / lines}


def groups_1_4(m):
    return (0.39 <= m["dev_pass_share"] <= 0.59 and m["ho_pass_given_dev"] <= 0.021
            and m["dev_annual_median"] is not None and 0.25 <= m["dev_annual_median"] <= 0.40
            and -0.08 <= m["ho_annual_median"] <= 0.05
            and 0.15 <= m["slope"] <= 0.45 and -0.8 <= m["intercept"] <= -0.15 and 0.25 <= m["within_slope"] <= 0.55
            and 0.45 <= m["best_pct_median"] <= 0.85 and 0.40 <= m["best_above_median"] <= 0.65)


def group_6(m):
    y = FIXED["veto_pass_share"]
    return m["veto_pass_share"] is not None and y - 0.10 <= m["veto_pass_share"] <= y + 0.10


def group_5(sims_by_type):
    """Per generation type: medians of the generations' msc, variance and effective trials within 0.67-1.5x of the
    measured; dev passers' deflated Sharpe medians at both ends within +-0.15 (strict end below 0.05 when x < 0.01)."""
    got = {}
    for gtype, sims in sims_by_type.items():
        x = FIXED[gtype]["dsr"]
        msc, V, eff, lo, hi = [], [], [], [], []
        for slots in sims:
            for g in range(slots[0]["theta"].shape[0]):
                mt = generation_testing(gtype, slots, g)
                msc.append(mt["mean_squared_correlation"]); V.append(mt["daily_sharpe_variance"]); eff.append(mt["effective_trials"])
                for sl in slots:
                    for k in np.flatnonzero((sl["dev_annual"][g] >= T_ANNUAL) & (sl["dev_mdd"][g] <= T_DD)):
                        a = measures.deflated_sharpe(sl["dev_series"][g, k].tolist(), mt["effective_trials"], mt["daily_sharpe_variance"])
                        b = measures.deflated_sharpe(sl["dev_series"][g, k].tolist(), mt["trials_with_sweeps"], mt["daily_sharpe_variance"])
                        if a is not None: lo.append(a)
                        if b is not None: hi.append(b)
        r = {"msc": float(np.median(msc)), "V": float(np.median(V)), "eff": float(np.median(eff)),
             "dsr_eff": float(np.median(lo)) if lo else None, "dsr_sweeps": float(np.median(hi)) if hi else None}
        ok = all(0.67 * x[k2] <= r[k1] <= 1.5 * x[k2] for k1, k2 in (("msc", "mean_squared_correlation"),
                                                                     ("V", "daily_sharpe_variance"), ("eff", "effective_trials")))
        ok &= r["dsr_eff"] is not None and abs(r["dsr_eff"] - x["passer_dsr_eff_median"]) <= 0.15
        xs = x["passer_dsr_sweeps_median"]
        ok &= r["dsr_sweeps"] is not None and (r["dsr_sweeps"] < 0.05 if xs < 0.01 else abs(r["dsr_sweeps"] - xs) <= 0.15)
        r["ok"] = bool(ok); got[gtype] = r
    return got


def fit_one(args):
    v, x = args
    load()
    res = {"v": v, "x": x.tolist()}
    for label, seed in (("s1", SEED_FIT), ("s2", SEED_FIT2)):
        rng = np.random.default_rng(np.random.SeedSequence([seed, v]))
        G = FIT_LINES // 6
        sims = {t: [simulate(t, vector_params(x, G), rng)] for t in ("v04", "v05")}
        m = fit_metrics(sims["v04"] + sims["v05"])
        m["g14"] = bool(groups_1_4(m)); m["g6"] = bool(group_6(m))
        if m["g14"] and m["g6"]:
            m["g5"] = group_5(sims)
        res[label] = m
        if not m["g14"]:
            break   # a vector fails on seed 1 before seed 2 is read; the accepted sets need both seeds
    return res


def fit():
    load()
    X = LOWER + sobol(FIT_VECTORS) * (UPPER - LOWER)
    t = time.time(); out = []
    with Pool(WORKERS) as p:
        for i, r in enumerate(p.imap_unordered(fit_one, list(enumerate(X)), chunksize=4)):
            out.append(r)
            if i % 200 == 0:
                print(i, round(time.time() - t), flush=True)
                json.dump(out, open(f"{W}/fit.json", "w"))
    json.dump(out, open(f"{W}/fit.json", "w"))


def accepted(fitres, with56):
    keep = []
    for r in fitres:
        ok = all(s in r and r[s]["g14"] for s in ("s1", "s2"))
        if with56:
            ok = ok and all(r[s]["g6"] and r[s].get("g5") and all(g["ok"] for g in r[s]["g5"].values()) for s in ("s1", "s2"))
        if ok:
            keep.append(r)
    return keep


def reproduction(fitres):
    """Section 4.4 on the groups 1-4 accepted set."""
    acc = accepted(fitres, False)
    X = np.array([r["x"] for r in acc]) if acc else np.zeros((0, 8))
    round4 = {"pi0": (0, 0.30), "S": (1.05, 1.85), "d": (0.37, 0.58), "me": (-0.52, -0.28), "a": (0.55, 1.08)}
    ranges = {}
    overlap = True
    for k, (lo, hi) in round4.items():
        i = NAMES.index(k)
        q = (float(np.quantile(X[:, i], 0.1)), float(np.quantile(X[:, i], 0.9))) if len(acc) else (None, None)
        ranges[k] = q
        overlap &= len(acc) > 0 and q[0] <= hi and q[1] >= lo
    med = lambda key: float(np.median([r["s1"][key] for r in acc])) if acc else None
    maxoos = [r["x"][NAMES.index("d")] * r["x"][NAMES.index("S")] + r["x"][NAMES.index("me")] for r in acc]
    checks = {"parameter_overlap": bool(overlap), "rec_rate": med("a0_rec_rate"), "noise_rec": med("a0_noise_rec"),
              "bad_share": med("a0_bad_share"), "U": med("a0_U"),
              "share_max_oos_below_0.5": float(np.mean([m < 0.5 for m in maxoos])) if acc else None, "accepted": len(acc),
              "ranges_10_90": ranges}
    ok = (overlap and acc and 0.02 <= checks["rec_rate"] <= 0.08 and checks["noise_rec"] <= 0.005
          and 0.10 <= checks["bad_share"] <= 0.35 and -0.04 <= checks["U"] <= 0
          and checks["share_max_oos_below_0.5"] >= 0.90 and len(acc) >= 50)
    checks["pass"] = bool(ok)
    return checks


# ---------------------------------------------------------------- comparison

def compare_job(job):
    """One batch: (label, gtype, params dict of arrays, seed tuple, sigma, edge, climb). Returns per-arm generation sums."""
    label, gtype, P, seed, sigma, edge, climb = job
    load()
    rng = np.random.default_rng(np.random.SeedSequence(list(seed)))
    slots = simulate(gtype, P, rng, climb=climb, sigma=sigma, edge=edge)
    rec = decisions(gtype, slots)
    out = {"label": label, "arms": {}}
    for arm in ARMS:
        s = score(slots, rec[arm])
        out["arms"][json.dumps(arm)] = {k: v.tolist() for k, v in s.items()}
        out["arms"][json.dumps(arm)]["U3"] = score(slots, rec[arm], 0.3)["U"].tolist()
        out["arms"][json.dumps(arm)]["U8"] = score(slots, rec[arm], 0.8)["U"].tolist()
        # arms that differ from A0 on a line
        out["arms"][json.dumps(arm)]["differs"] = sum((rec[arm][j] != rec[("A0",)][j]).astype(int) for j in range(len(slots))).tolist()
    f = np.concatenate([sl["f"].ravel() for sl in slots])
    out["f"] = [float(np.median(f)), float(np.mean(f >= 0.999 * f.max()))]
    return out


def jobs_for_population(acc, label, seed_base, edge_kind=None):
    per = max(360, math.ceil(POP_MIN_LINES / max(len(acc), 1) / 6) * 6)
    G = per // 6
    jobs = []
    for v, r in enumerate(acc):
        x = np.array(r["x"])
        for t in ("v04", "v05"):
            Ge = max(1, math.ceil(G * 0.1)) if edge_kind else 0
            P = vector_params(x, G - Ge)   # a sensitivity population: 10% of the generations replaced by edge lines
            jobs.append((label, t, P, (seed_base, v, 0 if t == "v04" else 1), None, None, "gap"))
            if edge_kind:
                s, d, sigma = edge_kind
                Pe = vector_params(x, Ge); Pe["d"] = np.full(Ge, d)
                jobs.append((label + "_edge", t, Pe, (seed_base, v, 10 + (0 if t == "v04" else 1)), sigma, s, "gap"))
    return jobs


def jobs_for_cell(acc, i, cell):
    s, d, sigma = cell
    rng = np.random.default_rng(SEED_CELL + 1_000_000 * i)
    G = CELL_LINES // 6
    jobs = []
    B = 100
    for b0 in range(0, G, B):
        Gb = min(B, G - b0)
        for t in ("v04", "v05"):
            pick = rng.integers(0, len(acc), Gb)
            X = np.array([acc[p]["x"] for p in pick])
            P = {k: X[:, NAMES.index(k)].copy() for k in NAMES}
            P["d"] = np.full(Gb, d)
            jobs.append((f"cell{i}", t, P, (SEED_CELL + 1_000_000 * i, b0, 0 if t == "v04" else 1), sigma, s, "gap"))
    return jobs


def compare():
    load()
    fitres = json.load(open(f"{W}/fit.json"))
    acc = accepted(fitres, True)
    jobs = jobs_for_population(acc, "pop", SEED_POP)
    jobs += jobs_for_population(acc, "sensA", SEED_POP + 7, (1.5, 0.6, None))
    jobs += jobs_for_population(acc, "sensB", SEED_POP + 8, (1.5, 1.0, 0.25))
    per = max(360, math.ceil(POP_MIN_LINES / max(len(acc), 1) / 6) * 6)
    jobs += [(lbl, t, P, seed, sg, e, "sharpe") for (lbl, t, P, seed, sg, e, c) in jobs_for_population(acc, "popSharpeClimb", SEED_POP)]
    for i, cell in enumerate(CELLS):
        jobs += jobs_for_cell(acc, i, cell)
    t = time.time(); results = []
    with Pool(WORKERS) as p:
        for i, r in enumerate(p.imap_unordered(compare_job, jobs)):
            results.append(r)
            if i % 50 == 0:
                print(i, len(jobs), round(time.time() - t), flush=True)
    pickle.dump(results, open(f"{W}/compare.pkl", "wb"))


# ---------------------------------------------------------------- judging (section 3)

def interval(dsum_by_gen, lines_per_gen=3):
    """Mean per line of a paired difference and its 95% half-width, clustered by generation."""
    d = np.asarray(dsum_by_gen, float)
    m = d.mean() / lines_per_gen
    hw = 1.96 * d.std(ddof=1) / math.sqrt(len(d)) / lines_per_gen
    return m, hw


def collect(results, label):
    by = {}
    for r in results:
        if r["label"] != label:
            continue
        for arm, s in r["arms"].items():
            a = by.setdefault(arm, {k: [] for k in s})
            for k, v in s.items():
                a[k] += v
    return by


def merged(results, label):
    a, b = collect(results, label), collect(results, label + "_edge")
    return {arm: {k: a[arm][k] + b.get(arm, {}).get(k, []) for k in a[arm]} for arm in a}


def judge(results, population="pop"):
    pop = merged(results, population)
    cells = {i: collect(results, f"cell{i}") for i in range(len(CELLS))}
    a0 = json.dumps(["A0"])
    verdicts = {}
    for arm in ARMS[1:]:
        key = json.dumps(list(arm))
        rows = {}
        def diff(blk, k):
            return np.asarray(blk[key][k]) - np.asarray(blk[a0][k])
        mu, hu = interval(diff(pop, "U")); mp, hp = interval(diff(pop, "P"))
        identical = int(np.sum(pop[key]["differs"])) == 0
        rows["pop"] = {"dU": mu, "hwU": hu, "dP": mp, "hwP": hp, "identical": identical}
        clauses = []   # (name, satisfied, half-width)
        if not identical:
            clauses.append(("pop_U_strict", mu - hu > 0, hu))
            clauses.append(("pop_P", mp >= 0 and mp - hp >= -DELTA, hp))
        cell_rows = []
        for i, blk in cells.items():
            cu, chu = interval(diff(blk, "U")); cp, chp = interval(diff(blk, "P"))
            cell_rows.append({"cell": CELLS[i], "dU": cu, "hwU": chu, "dP": cp, "hwP": chp,
                              "differs": int(np.sum(blk[key]["differs"]))})
            if identical:
                clauses.append((f"cell{i}_P", cp >= 0 and cp - chp >= -DELTA, chp))
            else:
                clauses.append((f"cell{i}_U", cu - chu >= -DELTA, chu))
                clauses.append((f"cell{i}_P", cp - chp >= -DELTA, chp))
        if identical:
            ok_strict = any(c["differs"] > 0 and c["dU"] - c["hwU"] > 0 for c in cell_rows)
            clauses.append(("exception_cell_U_strict", ok_strict, 0.0))
        failed = [c for c in clauses if not c[1]]
        verdict = "pass" if not failed else ("inconclusive" if all(c[2] > DELTA for c in failed) else "fail")
        verdicts[key] = {"verdict": verdict, "failed": [(c[0], round(c[2], 4)) for c in failed], "pop": rows["pop"],
                         "cells": cell_rows}
    return verdicts


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "prepare":
        prepare()
    elif cmd == "smoke":
        load()
        rng = np.random.default_rng(1)
        x = (LOWER + UPPER) / 2
        t = time.time()
        sims = simulate("v05", vector_params(x, 10), rng)
        t_sim = time.time() - t
        t = time.time(); rec = decisions("v05", sims); t_dec = time.time() - t
        sl = sims[0]
        r = sl["dev_series"][0, 0]
        own = measures.sharpe_365(r.tolist()) / math.sqrt(365)
        print("sharpe agrees", abs(own - r.mean() / r.std(ddof=1)) < 1e-12,
              "scaled sharpe equal", abs(measures.sharpe_365((2.3 * r).tolist()) - measures.sharpe_365(r.tolist())) < 1e-9)
        mt = generation_testing("v05", sims, 0)
        print("testing", mt)
        print("dsr(own floor path) == product", dsr(r, mt["effective_trials"], mt["daily_sharpe_variance"], -1e9),
              measures.deflated_sharpe(r.tolist(), mt["effective_trials"], mt["daily_sharpe_variance"]))
        print("seconds: simulate 10 v05 generations", round(t_sim, 2), "decisions", round(t_dec, 2))
        print("sobol first 3 (dims 1-3)", sobol(3)[:, :3].tolist())
    elif cmd == "fit":
        fit()
    elif cmd == "reproduce":
        load()
        fr = json.load(open(f"{W}/fit.json"))
        rep = reproduction(fr)
        rep["accepted_with_groups_5_6"] = len(accepted(fr, True))
        print(json.dumps(rep, indent=1))
        json.dump(rep, open(f"{W}/reproduction.json", "w"), indent=1)
    elif cmd == "compare":
        compare()
    elif cmd == "judge":
        res = pickle.load(open(f"{W}/compare.pkl", "rb"))
        v = judge(res)
        json.dump(v, open(f"{W}/verdicts.json", "w"), indent=1, default=float)
        for k, r in v.items():
            print(k, r["verdict"], r["pop"], r["failed"][:6])
```

## 13. 后继预注册：模型结构 B（2026-12-20，拟合前写定）

第 11.3 节的运行按停止规则判为不定。所有者经协调会话的决定（原话）：「换结构重新预注册」。本节是那次运行的后继，只换第 4.2 节的模型结构；其余一律不变：

- 三臂及其设置（第 2 节）、目标与规则 A（第 3 节，即 `experiment-acceptance.md`）、δ = 0.02；
- 拟合目标与容差（第 4.3 节）、复现检验和"两个种子都接受的向量 ≥ 50"的停止规则（第 4.4 节）；
- 格子（第 5 节）、功效（第 6 节）、只报告的读数（第 8 节），以及第 9 节的算力和时间上限（2 个进程；拟合超过 12 小时减到 4,000 个向量，超过 24 小时停止）。

第一次运行的拟合结果作废，不进入本节的任何读数。种子换成新的一组，免得与作废的那次共用随机数。

### 13.1 为什么换结构：上一次失败在哪里

12-12 第四轮能校准的那个脚本没有保存下来。第 9A 节只写了它比第一种结构多两个参数："拟合集中度"和"改规则步长"。第 4.2 节已经把这两个参数作为 κ 和 τ 写进模型，所以"从第四轮的结构出发"，就是从第 4.2 节出发，再加下面的改动。

第 11.3 节的 8,000 个向量（只作诊断，不作拟合）显示了失败的原因：

- 线内斜率与 d 相关 0.53，与 S 相关 0.42，与 τ 相关 0.38。线内斜率达到 0.25 的 360 个向量，参数中位数为 S 2.58、τ 0.78、d 0.85。也就是说，第 4.2 节的结构里，线内斜率只能靠"同一条线内真实优势差别大，而且大部分留到样本外"来产生。
- 但正是这些向量，留出期也通过得多：开发期达标者中留出期同时达标的比例，中位 22%，而历史是 0/141。
- 历史的形状是：**线内的差别部分延续到留出期（线内斜率 0.40，r = 0.65），线的整体水平不延续**（开发期达标者的夏普中位 2.26 / 1.86，到留出期是 −0.01 / −0.13）。在第 4.2 节的结构里，线的开发期水平只能来自 θ，而 θ 以 d 的比例带到留出期，所以"线内延续"和"水平塌掉"不能同时成立。

此外有两处结构，在压低线内差别：

- 只改常数的运行（占 37%–48%）直接复制当前最好运行的 θ，没有一点差别。12-12 #5177 的账本测量显示，只改常数与改规则时，运行之间的波动变化同一量级（每次的对数波动均方根变化：只改常数 0.10–0.48，改规则 0.23–0.45）。
- θ 被截在 0 以下，爬山又把 θ 推向上限 s_ℓ，于是步长两头都被截掉。

### 13.2 结构 B：三处改动

在第 4.2 节的基础上：

1. **线一级的开发期专属拟合 F_ℓ。** 每条线抽一个 F_ℓ ~ U(0, A_L)，加到这条线每个运行的开发期真实夏普上，不进入否决年、留出期，也不进入"真实样本外夏普"。它代表整条线的设计贴合了开发期，例如标的池、时段或市况的选择。纯噪声路线也抽 F_ℓ。它和第 4.2 节的单个运行拟合成分（p_f、a、κ）并存。
2. **只改常数也移动 θ。** 改规则时步长为 τ，只改常数时步长为 ρ·τ，ρ ∈ [0, 1]。ρ = 0 就是第 4.2 节原来的结构。
3. **真实夏普可以为负。** θ_k 截在 [−s_ℓ, s_ℓ]，不再截在 [0, s_ℓ]。改坏规则的运行可以有负的真实优势。纯噪声路线仍是 θ ≡ 0。

**为什么这应该能产生线内斜率，又不让留出期通过：**

- 线内斜率 ≈ d·Var_线内(θ) / [Var_线内(θ) + Var(运行拟合成分) + 线内运行专属的开发期噪声]。F_ℓ 对同一条线的运行都一样，减去线均值后消失，所以不影响线内斜率。
- 有了 F_ℓ，开发期达标所需的水平可以来自 F_ℓ，不必来自 θ。S 和 d 不必很大，留出期也就不会通过得多。这正对应历史上"水平塌掉、线内差别留下"的形状。
- ρ > 0 和负的 θ 增大线内的真实差别，而且差别主要在下面：改坏了的运行，开发期和留出期都差。这样线内斜率变大，却不让留出期的高端变多。
- F_ℓ 的线间差别只进开发期，会拉低合并斜率、压低截距。历史上合并斜率 0.30 低于线内的 0.40，与此相符。

**对三臂的含义（运行前写下）：** F_ℓ 对同一条线的运行都一样，开发期的紧缩夏普分不出它，只有留出期和否决年能识破。所以在结构 B 里，A1 的开发期门槛预计更弱；A2 的作用主要来自留出期的紧缩夏普门槛。

### 13.3 自由参数与种子

第 4.2 节的 8 个参数及其范围不变，另加两个：

| 参数 | 范围 |
|---|---|
| A_L | [0, 3] |
| ρ | [0, 1] |

- 用 10 维 Sobol 序列取 8,000 个向量。第 9、10 维用 Joe–Kuo 的方向数 (s, a, m) = (5, 4, [1, 1, 5, 5, 5]) 和 (5, 7, [1, 1, 7, 11, 19])；前 8 维与第 12 节的脚本相同。
- 种子：拟合 20261223 / 20261224，总体 20261225，格子 20261226，用法同第 9 节。
- 第 4.4 节复现检验里，与第四轮比较的参数区间（π₀、S、d、m_e、a）照原样使用。在结构 B 里，开发期水平有一部分来自 F_ℓ，所以 S 和 a 落在第四轮区间里的难度可能变大。这一点按预注册不调整。

### 13.4 第 0 步重跑（拟合前，2026-12-20）

- 用同两个克隆（头提交 `rah0i0u9ehq2besq95isujpun0lkqerm`、`fdui41v1djgecbfhd02k46me8knl99qr`）重跑了 `extract.sh`、`measure.py`、`measure_dsr.py` 和 `prepare`。
- `step0.json`、`step0_dsr.json`、残差池、`fixed.json` 与第 11.1 节那次逐字节相同。残差池数组的 SHA-256 仍是 `6999a260…f80b`。第 11.1 节的复现表照旧成立。
- 冒烟检查：
  - 产品的夏普与脚本一致；缩放不改夏普；
  - 产品的紧缩夏普与脚本相同（0.6424973960826513）；
  - 10 个 v0.5 型代的模拟耗时 0.18 秒，判定 0.63 秒，与第 11.2 节相同。

### 13.5 预测（运行前写下）

- **能否校准：**不确定，估计校准成功与失败的可能性相近。
  - 结构 B 直接针对第 11.3 节诊断出的冲突。
  - 但开发期通过率和留出期条件通过率还要同时落入容差。
  - 第 4.4 节还要求参数区间与第四轮重叠，而 F_ℓ 会分走一部分开发期水平。这两条都可能不过。
- **如果能校准：**第 7 节的预测不变：最可能没有设置通过规则 A；A1 的机会比第 7 节说的更小（见第 13.2 节）。
- **如果仍不能校准：**按第 4.4 节停止，结论为不定，现行规则不变，问题保持开放。不再换第三种结构，除非所有者另行批准。

### 13.6 脚本

`exp3armB.py`（SHA-256 `75c4c2b7850af624aea8c4b3c76b33165601b2f0870b425c17806287269d8e53`）是第 12 节 `exp3arm.py`（SHA-256 不变，`be607471…4770`）加上下面的差异。用法与第 12 节相同，输出文件名带 B：`fitB.json`、`reproductionB.json`、`compareB.pkl`、`verdictsB.json`。

```diff
--- exp3arm.py
+++ exp3armB.py
@@ -1,11 +1,12 @@
 """Three-arm closing-rule experiment: A0 (current), A1 (current + development deflated-Sharpe gate), A2 (institutional:
 runs scaled to a drawdown budget, deflated-Sharpe selection, no return target).
-Preregistration: docs/plans/dsr-closing-gate-experiment-20261219.zh.md (sections 2-6 are the specification).
+Preregistration: docs/plans/dsr-closing-gate-experiment-20261219.zh.md (sections 2-6 are the specification; the
+model is structure B of section 13: a line-level development-only fit, a retune step, true Sharpe allowed below 0).
 
 Usage (repository root, uv run --frozen python exp3arm.py CMD W):
   prepare W   fixed quantities from step 0 (W/data/step0.json, step0_dsr.json, runs.pkl, pool.npy) -> W/fixed.json
   smoke W     one generation per type: product readings agree, scaling keeps Sharpe, timing
-  fit W       8,000 Sobol vectors (FIT_VECTORS), two seeds, groups 1-6 -> W/fit.json
+  fit W       8,000 Sobol vectors (FIT_VECTORS), two seeds, groups 1-6 -> W/fitB.json
   compare W   calibrated population, 45 cells, sensitivity populations -> W/compare.json
 """
 import json, math, pickle, statistics as st, sys, time
@@ -17,13 +18,13 @@
 WORKERS = 2
 FIT_VECTORS = int(sys.argv[3]) if len(sys.argv) > 3 else 8000
 FIT_LINES = 360            # per vector and seed (120 generations, 60 of each type)
-SEED_FIT, SEED_FIT2, SEED_POP, SEED_CELL = 20261219, 20261220, 20261221, 20261222
+SEED_FIT, SEED_FIT2, SEED_POP, SEED_CELL = 20261223, 20261224, 20261225, 20261226
 T_ANNUAL, T_DD, BUDGET, CAP = 0.20, 0.15, 0.15, 3.0   # CAP: engine/order_rules.py ENTRY_EQUITY_MULTIPLE
 HOLD = 730
 DELTA = 0.02
-NAMES = ("pi0", "S", "tau", "pf", "a", "kappa", "d", "me")
-LOWER = np.array([0.0, 0.5, 0.05, 0.0, 0.0, 0.05, 0.0, -1.0])
-UPPER = np.array([0.5, 3.0, 1.0, 1.0, 2.0, 1.0, 1.0, 0.2])
+NAMES = ("pi0", "S", "tau", "pf", "a", "kappa", "d", "me", "AL", "rho")
+LOWER = np.array([0.0, 0.5, 0.05, 0.0, 0.0, 0.05, 0.0, -1.0, 0.0, 0.0])
+UPPER = np.array([0.5, 3.0, 1.0, 1.0, 2.0, 1.0, 1.0, 0.2, 3.0, 1.0])
 A1 = [("A1", e, th) for e in ("effective_trials", "trials_with_sweeps") for th in (0.5, 0.9, 0.95)]
 A2 = [("A2", td, th) for td in (None, 0.5, 0.95) for th in (0.5, 0.95)]
 ARMS = [("A0",)] + A1 + A2
@@ -32,13 +33,14 @@
 POP_MIN_LINES = 40000
 
 
-# ---------------------------------------------------------------- Sobol (Joe & Kuo direction numbers, 8 dimensions)
+# ---------------------------------------------------------------- Sobol (Joe & Kuo direction numbers, 10 dimensions)
 
 JOE_KUO = [(1, 0, [1]), (2, 1, [1, 3]), (3, 1, [1, 3, 1]), (3, 2, [1, 1, 1]), (4, 1, [1, 1, 3, 3]),
-           (4, 4, [1, 3, 5, 13]), (5, 2, [1, 1, 5, 5, 17])]
+           (4, 4, [1, 3, 5, 13]), (5, 2, [1, 1, 5, 5, 17]),
+           (5, 4, [1, 1, 5, 5, 5]), (5, 7, [1, 1, 7, 11, 19])]
 
 
-def sobol(n, dims=8, bits=32):
+def sobol(n, dims=10, bits=32):
     """The first n points of the unscrambled Sobol sequence, the all-zero first point skipped."""
     v = np.zeros((dims, bits + 1), dtype=np.uint64)
     v[0, 1:] = [1 << (bits - i) for i in range(1, bits + 1)]
@@ -144,6 +146,7 @@
             cap = np.where(noise, 0.0, rng.random(G) * P["S"])
         else:
             cap = np.full(G, edge)
+        fit_line = rng.random(G) * P["AL"]   # structure B: dev-only fit shared by every run of the line
         start = span - HOLD - D - 365 * Y
         base = math.sqrt(cX) * common[:, start:] + math.sqrt(max(c - cX, 0.0)) * local[:, start:]
         theta = np.zeros((G, n)); out = {k: np.zeros((G, n)) for k in (
@@ -158,8 +161,8 @@
                 th = rng.random(G) * cap
             else:
                 rule = rng.random(G) < (1 - fx["retune"])
-                stepped = np.clip(theta[np.arange(G), best] + P["tau"] * rng.standard_normal(G), 0.0, cap)
-                th = np.where(rule, stepped, theta[np.arange(G), best])
+                step = np.where(rule, P["tau"], P["rho"] * P["tau"])   # structure B: retunes move too
+                th = np.clip(theta[np.arange(G), best] + step * rng.standard_normal(G), -cap, cap)
             theta[:, k] = th
             idio = POOL[rng.integers(0, len(POOL), (G, base.shape[1]))]
             eps = base + math.sqrt(1 - c) * idio
@@ -170,7 +173,7 @@
             fitted = rng.random(G) < P["pf"]
             mask = rng.random((G, D)) < P["kappa"][:, None]
             fit = np.where(fitted, P["a"], 0.0)[:, None] * (sig / 365)[:, None] * mask / P["kappa"][:, None]
-            dev = (th[:, None] * (sig / 365)[:, None]) + vol * eps[:, dv] + fit
+            dev = ((th + fit_line)[:, None] * (sig / 365)[:, None]) + vol * eps[:, dv] + fit
             ho = r_all[:, 365 * Y + D:]
             dev_series[:, k] = dev; ho_series[:, k] = ho
             out["dev_sharpe"][:, k] = sharpe(dev); out["dev_annual"][:, k] = annual(dev); out["dev_mdd"][:, k] = dd = max_dd(dev)
@@ -417,8 +420,8 @@
             out.append(r)
             if i % 200 == 0:
                 print(i, round(time.time() - t), flush=True)
-                json.dump(out, open(f"{W}/fit.json", "w"))
-    json.dump(out, open(f"{W}/fit.json", "w"))
+                json.dump(out, open(f"{W}/fitB.json", "w"))
+    json.dump(out, open(f"{W}/fitB.json", "w"))
 
 
 def accepted(fitres, with56):
@@ -435,7 +438,7 @@
 def reproduction(fitres):
     """Section 4.4 on the groups 1-4 accepted set."""
     acc = accepted(fitres, False)
-    X = np.array([r["x"] for r in acc]) if acc else np.zeros((0, 8))
+    X = np.array([r["x"] for r in acc]) if acc else np.zeros((0, len(NAMES)))
     round4 = {"pi0": (0, 0.30), "S": (1.05, 1.85), "d": (0.37, 0.58), "me": (-0.52, -0.28), "a": (0.55, 1.08)}
     ranges = {}
     overlap = True
@@ -515,7 +518,7 @@
 
 def compare():
     load()
-    fitres = json.load(open(f"{W}/fit.json"))
+    fitres = json.load(open(f"{W}/fitB.json"))
     acc = accepted(fitres, True)
     jobs = jobs_for_population(acc, "pop", SEED_POP)
     jobs += jobs_for_population(acc, "sensA", SEED_POP + 7, (1.5, 0.6, None))
@@ -530,7 +533,7 @@
             results.append(r)
             if i % 50 == 0:
                 print(i, len(jobs), round(time.time() - t), flush=True)
-    pickle.dump(results, open(f"{W}/compare.pkl", "wb"))
+    pickle.dump(results, open(f"{W}/compareB.pkl", "wb"))
 
 
 # ---------------------------------------------------------------- judging (section 3)
@@ -624,16 +627,16 @@
         fit()
     elif cmd == "reproduce":
         load()
-        fr = json.load(open(f"{W}/fit.json"))
+        fr = json.load(open(f"{W}/fitB.json"))
         rep = reproduction(fr)
         rep["accepted_with_groups_5_6"] = len(accepted(fr, True))
         print(json.dumps(rep, indent=1))
-        json.dump(rep, open(f"{W}/reproduction.json", "w"), indent=1)
+        json.dump(rep, open(f"{W}/reproductionB.json", "w"), indent=1)
     elif cmd == "compare":
         compare()
     elif cmd == "judge":
-        res = pickle.load(open(f"{W}/compare.pkl", "rb"))
+        res = pickle.load(open(f"{W}/compareB.pkl", "rb"))
         v = judge(res)
-        json.dump(v, open(f"{W}/verdicts.json", "w"), indent=1, default=float)
+        json.dump(v, open(f"{W}/verdictsB.json", "w"), indent=1, default=float)
         for k, r in v.items():
             print(k, r["verdict"], r["pop"], r["failed"][:6])
```

### 13.7 结果：结构 B 也无法按历史校准（实验结论：不定）

8,000 个向量全部跑完，用的是第 13.6 节的脚本（SHA-256 `75c4c2b7…8e53`），2026-12-19 17:07 UTC 开始，约 1.6 小时，在上限之内。

- 在种子 1 上落入第 1–4 组容差的有 6 个；其中在种子 2 上仍落入的只有 1 个。再加第 5、6 组后为 0 个。
- 这远低于停止规则要求的 50 个。第 4.4 节的复现检验也不过：参数区间与第四轮不重叠（唯一的接受向量 a = 0.17，第四轮是 0.55–1.08）；纯噪声被推荐 1.6%，上限是 0.5%。
- 按第 4.4 节和第 13.5 节，三臂比较不运行，A1、A2 的每个设置都是**不定**。现行关线规则不变，问题保持开放。不再换第三种结构。

各条容差单独满足的向量数（共 8,000；括号里是第 11.3 节旧结构的数字）：

| 容差 | 满足 | 除它以外第 1–4 组全满足 |
| --- | ---: | ---: |
| 开发期通过率 0.39–0.59 | 2,615（1,465） | 15（1） |
| 留出期条件通过率 ≤ 0.021 | 4,016（3,619） | 45（6） |
| 开发期年化中位 0.25–0.40 | 5,845（7,690） | 6（0） |
| 留出期年化中位 −0.08–0.05 | 5,466（5,313） | 6（0） |
| 合并斜率 0.15–0.45 | 2,366（2,618） | 13（0） |
| 截距 −0.80 至 −0.15 | 4,267（4,245） | 18（0） |
| 线内斜率 0.25–0.55 | 1,133（360） | 36（20） |
| 最佳者分位两项 | 6,647（7,527） | 8（0） |

结构 B 让线内斜率落入容差的向量从 360 个增加到 1,133 个（10/50/90 分位 0.011 / 0.088 / 0.296）。但线内斜率、开发期通过率和"留出期几乎无人通过"三者仍很少能同时成立，也不能在两个独立种子上稳定成立。
