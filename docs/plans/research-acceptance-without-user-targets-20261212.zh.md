# 研究验收不再用用户目标：产品定标准，用户只给风险预算（2026-12-12）

状态：**设计稿，未实现**。第 9 节各项所有者均已批准（2026-12-12）；A1/A3 关卡、A2 停线和开发期切分要等第 9A 节的实验通过后才执行。实现分多个 PR 进 main，发版等所有者确认。伞形计划是 #5177。证据在 #5141 的三条分诊评论（2026-12-11）和 #4205；测量在 #5188、#5193、#5206；相关缺陷 #5210。本稿经两位独立审查者质疑后修订，异议与回答见第 11 节。

## 0. 所有者的决定（原话）

2026-12-12，针对 #5177 的目标期限问题，所有者说：

> 「现在这套年华和回撤要重新plan了 我一只觉得让用户给目标 结果用户总是给这个数据 先不说这两个值是否合适 现在围绕让用户提供这两个值的设计就感觉那些代码都冗余 更别说之前还有其他项目研究下来我们有个issue认为只用这两个来评估策略是不合理的问题 在诱导策略爬山耦合之类的问题」

问到主方向时，所有者选了：

> 「产品定标准，用户只给风险预算」

含义如下：

- 研究阶段没有用户目标。
- 验收标准由产品定：按搜索量折扣的 Sharpe 作关卡，另有选择过拟合度量（PBO/CSCV）、稳健性检查和前向序贯确认。
- 用户只在部署到 Paper/Live 时给一个可承受回撤，用来定仓位。
- 年化只报告，不作目标。

#5177 各步的批复：

- 第 6 步：「同意」。宣布 2024-10-01..2026-09-30 留出期已用掉，降为证伪过滤。这会放宽 `CANDIDATE_FALSIFIED` / `HISTORY_UNDECIDED`。
- 第 7 步：「同意」。确认只用选定之后的数据：冻结候选，用 2026-10 起的前向分段与 Paper，按序贯置信界判断。
- 第 2、3 步：「都同意」。
  - 开发期爬山统计量改为全窗口统计量的下界，最差年只显示；只有超出噪声带才算"缩小"。
  - 由产品计数、按搜索量折扣的 Sharpe 成为关卡。

AGENTS.md 规定，改变用户的两个研究目标、放宽已有拒绝，都要所有者授权；上面这些就是授权。本文件把它们落成可实现的标准。**文中具体数字都是建议，由所有者拍板**，见第 9 节。

## 1. 为什么换

现在两个用户目标同时承担四种角色：

1. 开发期的爬山方向：`report/iteration.py` 里的最差年缺口。
2. 关线判决的阈值：`report/history.py` 的 `_passes`。
3. Live 与验证登记的准入：`require_unfalsified`。
4. Live 回撤刹车的上限：`engine/live_stop.py` 的 `BRAKE_MAX`。

#5141 分诊测到的问题都来自这种耦合：

1. **点阈值不考虑功效。** 一个恰好达到 20% 年化的策略，在 2 年留出期里通过的概率只有 5%–50%（波动率 25% 时 5%，10% 时 50%）。45 个参与者里，至少一个弱优势策略碰巧通过的概率是 16%–33%。
2. **对一个绝对数爬山。** 目标是"最差年 ≥ 20%"，这会奖励给某一年打补丁，也会奖励加杠杆。结果：141 个开发期达标的运行，在留出期里 0 个达标。
3. **年化与回撤都随仓位缩放。** 同一条规则把仓位翻倍，年化翻倍，回撤也大约翻倍。用绝对年化验收，选出来的是杠杆，不是优势。

所以，优势要用与仓位无关的量来判（Sharpe 一类），仓位在部署时按用户的风险承受度另外定。这就是"产品定标准，用户只给风险预算"的统计含义。

两个限制必须同时守住，否则只看 Sharpe 会漏掉所有者在乎的东西：

- 杠杆有上限：每个合约的名义敞口 ≤ 3 倍权益（`engine/order_rules.py:61` `ENTRY_EQUITY_MULTIPLE`）。
- 尾部风险不进 Sharpe 的点估计。

第 3 节 A3 用"可行性"关卡补上这两点。

## 2. 新标准总览

候选从研究走到满额 Live，依次经过四道门：

| 门 | 用什么数据 | 判什么 | 结果 | 首版形态 |
|---|---|---|---|---|
| A 开发验收 | 开发期的可见段；隐藏检查段只供产品检查 | 是否超出"搜了这么多次也会碰巧出现"的水平；在杠杆上限内是否可行；双倍费用下是否仍成立；路线是否已在过拟合 | 可推荐 / 不可推荐；路线自动停线 | DSR、费用倍数、可行性三项是**硬关卡**；检查段上的过拟合、成功、停滞、预算四个条件**自动停线并关线**；PBO、平台、尾部指标**只显示** |
| B 历史证伪 | 否决年、留出期（只作过滤） | 是否被明显证伪；把回撤数据交给 D | 已证伪 / 未证伪 | 关卡（只能否决） |
| C 前向确认 | 候选冻结之后才有的行情 | 去掉市场 beta 后的优势是否为正 | 确认 / 否定 / 继续 | 读时推出；只影响 D 的阶段，不挡 Live |
| D 风险预算 | 上面各门的读数 | 把用户的可承受回撤换算成应注资多少 | 建议注资比例与刹车 | 只给建议，刹车由运行器执行 |

各门之间的关系：

- 前三道门里，A 和 B 只能**否决**。
- 只有 C 用的是真正的新数据，所以只有 C 能**确认**。
- 所有判定量都与仓位无关，或者在杠杆上限下算；年化和绝对回撤照常报告，但不进入任何判定。

## 3. 门 A：开发验收

### A1 按搜索量折扣的 Sharpe（硬关卡，#5177 第 3 步）

**统计量。** 用 Bailey 与 López de Prado（2014）的 deflated Sharpe（DSR），代码里已有 `report/measures.py` `deflated_sharpe`。它是一个概率性 Sharpe（PSR），比较基准 SR0 是"在 N 个试验、试验间 Sharpe 方差为 V 时，最大 Sharpe 的期望"。

**N 与 V 由产品从同一群体算出。**

- 群体包括：
  - 本路线开发窗口上所有有日收益的计数试验，即 research、precheck、explore（`status.counted_trials`）；
  - Agent 自报的 `Evaluated variants: K`（这些试验没有日收益）。
- 有日收益的试验先按日收益相关性聚类，每簇取一个代表。具体用有效秩还是层次聚类，等 #5193 测完再定。
- N 等于簇的个数加上 K。
- V 取簇代表的 Sharpe 方差，且不低于零假设下的抽样方差 1/T：V = max(V_簇, 1/T)。

这样，往路线里塞大量近似重复的运行，既压不低 N，也压不低 V。现在的做法是 N 用均值相关公式、V 用全部运行；两者来自不同群体，可以被这样操纵。

**前代搜索量不计入。** 两位审查者都指出：

- 前代约 3,100 次搜索只把门槛的期望最大值倍数从约 2.9 提到约 3.6。
- 计入它要从归档账本手工测量，并维护一张常量表。这违背"1.0 前不读前代"的原则。

**阈值：DSR ≥ 0.95**（所有者已定），即单侧 5%。在 3 年开发窗口上，这对应的年化 Sharpe 门槛大约是（A2 采用检查段后可见段只剩 2 年，门槛会再高约 20%）：

| 簇数 N | 簇间 Sharpe 标准差 0.3 | 0.58（纯噪声） | 1.0 |
|---|---|---|---|
| 300 | 1.8 | 2.6 | 3.8 |

**已知后果。** D-082 测过 11 条旧路线，它们的开发期 DSR 全部 ≤ 0.0033，所以这道关卡对过去的候选一个都不放行。这正是 141 比 0 那组数据要求的结果，不是缺陷。代价是：真实 Sharpe 在 1–1.5 左右的策略，几乎不可能在一条重度搜索的路线上过 A1。要让这类策略有机会，办法是少搜，而不是放低门槛。

**本关卡不覆盖的情况。** DSR 不覆盖"一直搜到有东西过关为止"（optional stopping）。所以 A1 只是一个严格的过滤器，真正的确认交给 C。

### A2 过拟合自动停线：一条路线从开到关全自动（#5177 第 4 步，所有者 2026-12-12 改定）

所有者没有接受"PBO 只显示"，原话：

> 「需要做成过拟合指标超过一定阈值就不继续研究当前line关闭这样的设计嘛 反正过拟合后也是调参 是浪费时间和token 停止研究后就是关线 相当于以前我们无限制研究然后自己发消息让关线 以后就是一条线全自动了」

**先说一个模拟出来的事实，它决定了用什么指标。** 开发窗口内部的统计量（PBO，以及"样本内选出者在样本外亏损的概率"，下称 P_loss；都按 CSCV，S = 16，T = 1,088 天，每种情形 150 次）只能识别"在一批给定变体里挑选"造成的过拟合，识别不了"看着全窗口结果一步步改"造成的过拟合，而后者正是 Agent 的工作方式：

| 情形 | PBO 中位 | P_loss 中位 | P_loss ≥ 0.35 的比例 |
|---|---|---|---|
| 20 个纯噪声变体 | 0.44 | 0.42 | 60% |
| 12 个纯噪声变体，加 30 个垃圾变体 | 0.08 | 0.58 | 72% |
| 12 个变体，共享真实 Sharpe 1（相关 0.9） | 0.47 | 0.04 | 10% |
| **纯噪声上自适应爬山 30 步** | **0.17** | **0.02** | **1%** |

- P_loss 比 PBO 好：加垃圾变体骗不了它，共享真实优势的路线也不会被它误判。
- 但两者对自适应爬山都完全失效：每一步都是按全窗口结果保留的，CSCV 的两半里都已经含有被选进来的噪声。
- 因此**停线不能只靠开发窗口内的指标**，必须用 Agent 没看过的数据。

**做法：开发期内留一段隐藏检查段（可重复使用的留出，Dwork 等 2015 年 Science 论文 "The reusable holdout" 的思路）。**

- **窗口。** 开发期的 12 个季度，前 8 个季度可见，后 4 个季度是检查段。
  - 研究回放只能在可见段里交易，检查段和现在的留出期一样受 `check_replay_window` 保护。
  - 检查段由已存的 `dev_end` 加常数推出，不加列；顺序是：可见开发段，然后检查段，然后留出期。
  - 覆盖不足 12 个季度的路线，检查段取整个开发期的 1/3，至少 2 个季度。
- **检查。** 路线每封存 `REVIEW_EVERY`（5）次研究运行，产品就把当前参照候选（第 3 节 A4 的爬山参照）在检查段上回放一次。
  - 这次回放是一个计数试验，用途 `check`。
  - **检查结果不显示给任何读者，**直到路线关闭。Agent 只会看到最后的"停线"这一位信息，泄露极少。
- **停线规则（过拟合）。** 连续 2 次检查，参照候选在检查段上的 Sharpe < 0，就停线。最早在第 10 次研究运行时触发。

模拟：可见 2 年、检查 1 年，路线跑到 40 次为止，每 5 次检查一次，各 600 次。

| 路线里各变体共享的真实 Sharpe | 0 | 0.5 | 1.0 | 1.5 | 2.0 |
|---|---|---|---|---|---|
| 被过拟合规则停下的比例 | 69%（中位第 10 次） | 39% | 28% | 11% | 2% |

被误停的主要是真实 Sharpe 1–1.5 的路线。但按 A1 的门槛（约 1.8–2.6），这些路线本来也过不了，停下它们正好省时间和 token。其他规则的对照：

- 阈值放宽到 Sharpe 0.5：噪声 79%，Sharpe 2 误停 10%；
- 改成连续 3 次：噪声 61%，Sharpe 1.5 误停 8%；
- 检查段延长到 1.5 年：判别更好，但可见段只剩 1.5 年，A1 的功效下降；
- 只看"可见 Sharpe − 检查 Sharpe"的差距：对真优势也停 70%–85%，不能用。

**路线自动结束的全部条件，先到者生效：**

| 条件 | 规则 | 结局 |
|---|---|---|
| 过拟合 | 上面的检查规则 | 停线，原因 `overfit` |
| 成功 | 出现第一个"可推荐"的候选（A1、可行性、成本全过），而且它在最近一次检查里的检查段 Sharpe > 0 | 停线，原因 `accepted`；它进入 B 和 C。继续搜只会抬高 A1 的 N |
| 停滞 | 连续 3 个换思路周期（15 次研究运行）没有超出噪声带的改进 | 停线，原因 `stalled` |
| 预算 | 研究运行满 40 次 | 停线，原因 `budget` |

**怎么"全自动"。**

- 停线条件由产品在每次登记时读出。条件满足后，再登记就拒绝（`LINE_STOPPED`），原因写在拒绝里。
- 第 5 次运行封存后，下一次登记前必须先检查，否则拒绝（`CHECK_DUE`）。检查由 `line check` 执行。
- `line check` 判出停线时，不再需要谁发消息：同一条命令接着跑关线历史检验（B），再执行 `line close`；关线摘要由产品按停线原因生成。技能只要求 Agent 在 `CHECK_DUE` 时运行 `line check`。
- 研究运行次数和检查次数都在 IDE 的路线页显示。

**PBO 和 P_loss** 照常计算，只显示（在开发可见段上），作为诊断读数。它们不进停线规则，原因是上面那张表。

**检查泄露的边界。** 检查回放是封存的试验，`run_return` 在公开账本里，技术上读得到。

- 产品的所有读取入口在路线关闭前屏蔽检查试验；技能禁止读取。
- 这与"Agent 也能直接看市场数据"是同一类残余风险。检查段的作用是挡住"按结果选择"，挡不住模型先验。

### A3 可行性、成本与稳健性

| 检查 | 规则 | 形态 |
|---|---|---|
| 可行性（新增，回应"只看 Sharpe 会漏掉杠杆与尾部"） | 把候选放到允许的最大仓位（每合约名义 ≤ 3 倍权益，并留清算缓冲），计入费用、资金费和滑点后，年化 ≥ 产品下限 r_min；同一仓位下的最差单日亏损在维持保证金以内 | 硬关卡。r_min 是产品常数，不是用户目标，用来回答"在杠杆上限内能不能赚到值得做的钱"。**数值由所有者定**（建议 10%）。它是唯一一个与仓位有关的关卡，而且按产品允许的最大仓位算，因此 Agent 无法靠加杠杆过关 |
| 成本 | 费用倍数 `breakeven_fee_multiple` ≥ 2，计入资金费和滑点 | 硬关卡（已有读数，要补口径） |
| 尾部 | 偏度、1% CVaR、按偏度与峰度调整的 Sharpe、容量（名义敞口与 Binance 盘口深度之比） | 只显示 |
| 平台 | 网格邻居的 Sharpe 与**折扣后**中心值的比 | 只显示；规则仍写在技能里。代码判不了：登记网格里是 1–5 个已发布的候选版本，不是结构化参数，代码分不出哪个常数变了多少（`registration/register.py:113, 261`）。要做成代码关卡，就得新存结构化常数或解析源码差异，所有者想要的正是更少的机制 |
| 分段一致 | 各开发年、各合约的收益方向 | 只显示。逐年作关卡会回到"给某一年打补丁" |

### A4 开发期爬山统计量（#5177 第 2 步）

**爬山量用全开发窗口的 Sharpe。** 原稿用"Sharpe 区间下端"。统计审查者指出：所有变体的 T 相同，自助法标准误几乎相同，所以下端的排序和 Sharpe 本身一样，"下界"只是名字。

**不用年化下界。** #5177 原文举的例子是年化下界，但年化随仓位缩放，爬它仍是在爬杠杆。**所有者需确认改用 Sharpe。**

**"缩小"改为"改进"。** 新运行的 Sharpe 要比参照高出噪声带，才算改进，并成为新参照。

- 噪声带取**非配对**的可检测差。配对可检测差在高度相关的变体之间极小，小调参就能越过。
- 若 #5188 的测量显示"在 CSCV 留出折上也要改进"更稳，就换成那种规则。
- 噪声带在驱动 `REVIEW_EVERY` 之前，先用 E1 校准，避免"无改进"过于频繁、过早逼出换思路。

**配套规则：**

- `runs_without_narrowing` 改名为 `runs_without_improvement`；满 `REVIEW_EVERY`（5）次照旧要求换思路。
- 每一次改进尝试都计入 A1 的 N。
- 爬山量不进入关卡，也不进入定仓。
- 最差年、去掉最好一年后的收益、年中位数照常显示，但不驱动任何东西。

### A 的结果与准入

候选"可推荐"，当且仅当 A1、可行性、成本三项都通过。

- 这是硬结果：推荐判断引用不可推荐的候选时拒绝（`NOT_RECOMMENDABLE`）。
- Live 准入也读这个结果（第 6 节）。

## 4. 门 B：历史证伪（#5177 第 6 步）

关线历史检验的流程不变：冻结参与者名单，回放否决年、开发期复现对照、留出期。判决改为**只能证伪**。

**两条证伪规则，满足任一即判"已证伪"：**

1. **Sharpe 上界规则。** 把所有整否决年和留出期的日收益合起来，用块自助法求 Sharpe 的单侧 95% 上界；上界 < 0 即证伪。
2. **回撤意外规则。** 某段的最大回撤，高于"候选开发期去均值日收益块自助"在同样长度上的回撤分布的 99% 分位。
   - 去均值是为了避免赢家诅咒：开发期均值被选择抬高，直接用会低估回撤、误报意外。
   - 每段都检验一次会累积误判，所以报告给出各段合并后的误判率。

**功效写在判决旁。** 按模拟，2 年数据上：

- 真实 Sharpe 为 1 的策略被误判证伪的概率约 0.1%；
- 真实 Sharpe 为 0 的策略被证伪的概率只有 5%。

所以 B 是弱筛，这是有意的：分辨真假优势是 A 和 C 的事，B 只挡住明显崩掉的。

**判决文字的说明。** 对于在留出期已被看过之后才设计的候选（包括 #5210 那种由会话上下文带进来的情况），B 几乎检验不了什么，判决文字要写明这一点。

**修否决年污染（#5177 第 9 步）。** 如果本线的推荐或融合登记的 `rationale` 引用了已关路线落在本线否决年里的格子，那些年不进判决。技能文本已经这样写了，但 `_veto` 还没这样做。

**B 的数据还要交给 D。** 否决年、开发期和留出期里观测到的最差回撤，是 D 中回撤估计 q 的下限。这样即使 B 很少否决，历史回撤也会在定仓时起作用，弥补"旧判决要求留出期回撤 ≤ 15%，新判决不再要求"的空缺。

**结果只有三种：** 已证伪 / 未证伪 / 未判（读数缺失）。旧的"达标"不再存在。

**另一种选择（需所有者决定）。** 把留出期并入开发期，A1 和 A4 就有 5 年数据、功效更高，B 只剩否决年。这会改变所有者定下的三段法，所以本稿不采用，只列为选项。

## 5. 门 C：前向确认（#5177 第 7 步）

**哪段数据算前向数据。** 候选源码第一次封存进账本（`candidate.created_at`）的次日起，并且晚于本线留出期结束。

- 当前这一代账本，就是 2026-10 起。
- **换代会让确认从头开始**：新账本里候选要重新封存，`created_at` 也是新的。确认动辄要几年，0.x 版本又频繁换代，所以确认几乎只能在 1.0 之后的稳定账本上完成。所有者需要知道这一点（第 9 节）。

**数据来源。**

- 前向分段**按自然月回放**：每个完整的月份是一次历史试验，各月首尾相接，复利合成整条前向序列。
- 这样每天的收益只存一次。原稿是每次重放整段增长中的前向段，存储量随天数平方增长，审查者指出了这个问题。
- 冻结候选的前向回放不涉及选择，所以**不计入 A1 的 N**。
- Paper 只作为"实盘执行与回放一致"的证据（每日对照，#4896），不作收益证据；两者不一致时，前向读数标"执行不一致"。

**统计量。**

- 对象：前向日收益对等权篮子回归、去掉 beta 后的超额收益。否则多头偏向的规则在涨市里也会被"确认"。
- 方法：用随时有效（anytime-valid）的置信序列，可以每天查看而不累积错误率。
  - 用经验 Bernstein 或下注式（betting）的置信序列（Waudby-Smith 与 Ramdas 2023），收益按杠杆上限截断。
  - 不用正态混合边界：它要求次高斯、方差已知，而加密收益厚尾、波动率随时间变化。
- 判定：
  - 确认：下界 > 0；
  - 否定：上界 < 0.5（年化 Sharpe，产品常数）；否定不需要多重比较调整；
  - 其他情况：继续跑。
- 原稿的"最短 90 天"删掉：随时有效的方法本身不需要它。

**多重比较用在线 α 分配。**

- 一个候选的第一个前向月度试验封存时，它就"冻结"了，并按全产品的冻结顺序 k 获得一个固定的 α_k = α·6/(π²k²)，之后不再改变。
- 所有冻结候选的 α_k 之和不超过 α。所以 Agent 冻结十个候选、谁先过线选谁，也不会放大错误率。
- 原稿的 α/m 有两个问题：后来的候选会让 m 变大，已确认的结论可能被推翻；总错误率也会随候选不断加入而失控。

**现实。** 模拟条件：波动率 20%，t(5) 厚尾，6 年视野。随时有效的方法比只看一次的固定样本检验大约多花 1.2–1.5 倍时间。

| 真实年化 Sharpe | α = 0.05（k = 1）：6 年内确认概率 / 中位用时 | α ≈ 0.005（约第 3–4 个冻结者）：6 年内确认概率 / 中位用时 |
|---|---|---|
| 1.0 | 39% / 3.7 年 | — |
| 1.5 | 83% / 3.1 年 | 51% / 4.3 年 |
| 2.0 | 98% / 2.3 年 | 87% / 3.6 年 |
| 3.0 | 100% / 1.3 年 | — |

**结论：** 确认很慢，多数候选会长期停在"未确认"。所以 C **不挡 Live**，只决定 D 用哪种回撤估计。

**取代验证登记。** 现有的一次性"样本外验证登记"做法是：用户指定窗口，加 RFC 3161 时间戳，只回放一次。它的目的被 C 覆盖，而且 C 做得更好：可以反复看，窗口不由人挑，功效可见。验证登记从未被用过（#4205）。

建议**整套删除**，包括外部时间见证（`ledger/witness.py`），因为它只为验证登记服务。要不要删由所有者确认。冻结由候选源码哈希和在线 α 顺序给出，没有需要预先登记的选择。

## 6. 门 D：风险预算与分阶段放大（#5177 第 8 步）

### 用户的输入

用户只在 Live 启动页填一个数：**可承受亏损 D**，即"投入这个策略的这笔钱，最多亏多少比例"。Paper 不问：它没有真钱，问了只是多一道手续。

### 产品算出的回撤估计 q

q 是原生仓位下、运行 H 年内回撤超过某水平的概率不超过 p 时对应的回撤水平。默认 H = 3 年、p = 5%。用 H 年而不是 1 年，是因为 Live 是一个永不结束的运行；按 1 年 95% 分位定仓，真实 Sharpe 为 1 的策略 3 年内越线的概率是 21%。

q 的算法：

- 用开发期、否决年、留出期和已有前向数据的**去均值**日收益做块自助，再加回一个收缩后的均值：
  - 阶段 1（C 未确认）加回 0；
  - 阶段 2（C 已确认）加回 C 的下界。
- 波动率略微上调，因为按 Sharpe 选会偏好实现波动偏低的运行。
- q 不低于 B 交来的历史最差标记价回撤（含日内低点和资金费）。

审查者的模拟（300 个变体中选出的最佳者）说明了去均值的必要：直接用开发期收益得到的回撤分位是 0.22；按真实均值是 0.375；按零均值是 0.43。原稿的做法会让仓位大约偏大 1.7 倍。

### 把 D 落到仓位：调钱包注资，不加字段

策略按钱包权益下单。Live 本来就在真实钱包余额上做重放来核对证据（`live/wallet_replay.py`，余额偏差 10% 以内）。所以：

- 启动页提示：**往这个账户注入不超过 f = min(1, D/q) 的资金**（相对于用户愿意为这个策略承担 D 亏损的那笔总钱）。
- 账户的回撤刹车取 b = min(上限, q)。
- 如果 b 会在 q 之前触发，启动页显示刹车在 H 年内触发的概率。

这样做的好处：

- 不加 `size_scale` 字段，不用为改仓位出新版本，确认链也不会因此中断。
- 与回放的一致性自动成立，因为钱包重放本身就按起始余额缩放。

代价：产品无法强制用户注多少钱。但 Live 用的是用户自己的钱，替用户强制他自己的仓位只是手续。

实现前要先测一件事：运行中追加入金，会不会触发刹车或现金下限逻辑。若会，补仓就按"同一源码重启"处理，确认链仍保留。

### 阶段

- 阶段 1：C 未确认，q 按零均值算。
- 阶段 2：C 已确认，q 按 C 的下界均值算。

原稿里的"阶段 1 取 1/4"删掉：零均值的 q 已经足够保守，不需要再叠一个任意系数。

### 刹车上限

`BRAKE_MAX = 0.15` 原先注释为"用户的最大回撤目标"。现在注释改为"产品上限"，**数值保持 0.15 不变**。调高它就是放宽一项已有检查，要所有者另行决定。原稿建议改成 0.5，已撤回。

### Live 准入

准入条件：A 可推荐，且 B 未证伪，且 C 未否定。

与旧准入相比，"留出期回撤 ≤ 15%"这一硬条件没有了，由三样东西接替：

- q 的历史最差回撤下限；
- 0.15 的刹车上限；
- 可行性关卡。

这一点作为放宽项列入第 9 节，由所有者确认。

## 7. 现有路线与账本

**路线窗口变化。** 新路线的开发期分成可见段和检查段（A2），留出期顺延。所以已开的路线无法套用新规则，这也是需要换代的原因之一。

**需要换代。** 1.0 之前不保留兼容（AGENTS.md）。删 `line_target` 表、删验证登记与见证表、删 `validation` 用途枚举，都是 schema 层面的删除，要**随下一个小版本（0.8.0）换代，从新账本开始**。所有者启动该版本的 `release` 工作流，就是换代授权（AGENTS.md 已有的例外）。新关卡都是读时推出，本身不需要换代，但随同一版本一起发布。市场目录不换代。

**旧路线怎么处理。**

- 0.7 账本上还开着的路线随换代结束并归档。
- 它们的候选可以作为新路线的起点，按 research-start 读前代分支的现有规则进行。
- 按 #5210，运行过或读过旧路线前向、留出读数的会话，不得设计新路线。
- 新路线的前向确认从新候选首次封存起算（第 5 节：换代会让确认从头开始）。

## 8. 新存储字段

**新增的一个存储值：**`trial.purpose` 枚举新增 `check`（A2 的检查回放），所有者 2026-12-12 已批准（「批准」）。

- 它不是新列，但改变了已存列的取值域，所以按存储字段对待。
- 实现前先由独立子代理审阅，看能否用已有用途表达：
  - `history` 不行：第一个 history 试验会冻结参与者名单；
  - `precheck` 不行：它是 Agent 发起、结果可见的。
- 审阅结论记入 `stored-fields.zh.md`，再请所有者批准。
- 不批准时的退路：检查回放不入账本，只在路线关闭时由 `line close` 作为历史试验一次性补记。这样停线前的检查不可复核，不推荐。

**独立审阅结论（2026-12-12，新开子代理，只读）：建议新增 `check`。**

- 消费者：停线规则；`CHECK_DUE`、`LINE_STOPPED`；自动关线；IDE 的检查次数；计数试验（`report/status.py:151-197, 342-362`）。
- 记录的独立事实：产品在路线的某个时点，回放了当时的参照候选，结果封存并隐藏。回放给不回这三点（何时、哪个参照、结果）。
- 为什么已有用途都不行：
  - `history`：第一个历史试验会冻结参与者并结束登记（`ledger/lines.py:406-424`）。要区分只能按窗口，而 `purpose='history'` 散在约 8 处，漏一处就会提前关线。
  - `research`：必须有登记，而且网格点唯一（`schema.sql:236, 248`）；登记窗口必须等于开发期（`registration/register.py:254-258`）；它还会进入 `REVIEW_DUE`、停滞、预算与参与者计数。
  - `precheck`、`explore`：由 Agent 发起，且不封存运行（`ledger/trials.py:33, 137, 211`）。
  - 纯推导：做不到，没有任何关系记下"产品跑了检查"这件事。
- 退路（关线时补记成历史试验）：停线前的决定无法复核，补跑也可能复现不出，等于留下一道信任缺口。审阅者不推荐。
- 实现要点：
  - 两处枚举都要改：`schema.sql:208`，以及 `:270` 的生成列（`:287` 的外键要求一致）；`trials.py` 的 `PURPOSES`、`RUN_PURPOSES` 也要加。
  - 加一个只供产品用的绑定器，要求设 `line_id`，并把窗口钉在检查段上。
  - `check_replay_window` 只允许 `check` 进入检查段。
  - **跨线泄露也要屏蔽**：`overlapping_trials` 和 `all_purpose_trials`（`status.py:277, 328-331`）会让同合约同期的其他路线看到检查试验存在，关线前要过滤掉。
  - 补跑一次无效的检查，按复现计算，与历史试验相同。

已记入 `stored-fields.zh.md` 的研究账本节。

检查段边界由已存的 `dev_end` 加常数推出，不加列。

除此以外**不新增存储字段**：

- 风险预算用的是现有的 `drawdown_brake` 运行设置和钱包注资，不加 `size_scale`。
- PBO、聚类后的有效试验数、DSR 关卡、可行性、证伪判决、前向置信序列、在线 α、q 与阶段，全部读时推出。
- 冻结顺序 k 由各候选第一个前向月度试验的封存时间排出，也是推出的。

原稿曾提出、修订后不存的字段：`size_scale`（按系数缩放仓位的运行设置）。理由见第 6 节：钱包注资不需要它，也不会让确认重新开始。

## 9. 所有者的决定（2026-12-12，经协调会话转达）与仍待定的数字

| # | 事项 | 所有者原话 | 结果 |
|---|---|---|---|
| 1 | A1 | 「0.95，前代不计」 | DSR ≥ 0.95；前代搜索量不计入 N |
| 2 | A2 | 见 A2 节引文 | 改为过拟合自动停线、全自动关线；**数字待定（下表）** |
| 3 | A3 | 「按方案」 | 杠杆上限下年化 ≥ 10%；费用倍数 ≥ 2；平台留在技能、只显示 |
| 4 | A4 | 「用夏普比」 | 爬山量用 Sharpe，噪声带用非配对可检测差 |
| 5 | B | 「按方案」 | 单侧 95% 上界 < 0；回撤意外 99%；留出期不并入开发期 |
| 6 | C | 「按方案，删验证登记」 | 总 α 0.05 在线分配；Sharpe 上界 < 0.5 否定；去 beta；换代重来；删验证登记与 RFC 3161 见证 |
| 7 | D | 「按方案」 | H = 3 年、p = 5%；注资只建议不强制；`BRAKE_MAX` 0.15；去掉 Live 准入的"留出期回撤 ≤ 15%"（所有者批准此项放宽） |
| 8 | 换代 | 「同意」 | 随 0.8.0 换新账本 |

所有者另有指示：

> 「注意ide也要同步修改 发版要等我确认后 因为0.8.0这个版本还得带上产品分发形态变更这个需求」

- IDE 同步修改，见 10.6 节。
- 本计划的实现 PR 都不打标签、不准备发布。0.8.0 还要带上产品分发形态变更（#5027），发版等所有者确认。

**第 2 项的数字**：所有者于 2026-12-12 经协调会话答复：

| 数字 | 定为 | 所有者原话 |
|---|---|---|
| 检查段、频率、过拟合停线 | 开发期 12 个季度中的后 4 个季度作检查段；每 5 次研究运行检查一次，结果不显示；连续 2 次检查段 Sharpe < 0 就停线，最早在第 10 次触发 | 「按建议」 |
| 停滞停线 | 连续 3 个换思路周期（15 次运行）没有超出噪声带的改进 | 「保留」 |
| 预算与成功停线；自动关线 | 每条路线最多 40 次研究运行；第一个可推荐且检查段 Sharpe > 0 的候选出现就停线；任何停线都自动跑 `line history` 和关线，摘要由产品写 | 「按建议」 |
| `trial.purpose` 新增 `check` | 只批准这一个取值；记入 `stored-fields.zh.md` | 「批准」 |

至此方案全部定稿。

## 9A. 研究能力不下降：强制执行前的验收门

所有者 2026-12-12 经协调会话补充：

> 「另外刚刚那套东西一定要保重不能还有有情况是明明继续研发还有策略的 新机制会导致提前让line关闭而到了实际生产研发策略时常研发不出策略走关线 现在的机制work 更新后反而研发策略能力变弱了 这个得做实验保证住」

因此下面几样只先计算、显示，不生效，直到本节的实验通过、所有者确认：

- A1 关卡与 A3 关卡（可行性、成本）；
- A2 的过拟合、停滞、预算、成功四种停线与自动关线；
- 开发期的可见段/检查段切分。

不受影响、可以先生效的部分：删除用户目标、B、C、D 和删除验证登记。它们不会让路线提前关闭。

需要说明的一点：按第 1 节的诊断，旧机制在 v0.4/v0.5 里没有产出过一个留出期达标的候选（141 比 0）。"现在的机制 work"能比较的，是它找到并推荐候选的能力。所以下面的比较对象是"找到被后续证据判为好的候选的概率"，而不是"推荐了多少个"。

### 实验 1：历史重演（只读，各代归档账本）

把每条历史路线实际发生的试验序列，按顺序喂给新规则：A1、A3、停滞、预算、成功停线，以及在能重建时的检查段规则。重建办法：路线的参照候选若有覆盖后 4 个季度的回放（关线历史检验的对照段，或该段内的研究运行），就用它的日收益在相应时点读出检查段 Sharpe。重建不了的路线标"检查段不可重建"，只按其余规则重演。

每条路线报告以下几项：

- 新规则会在第几次运行停线，原因是什么；
- 旧过程里，最终最好的候选（推荐过的候选，以及 v0.6 唯一一个留出期通过者）出现在第几次运行；
- 新规则停线时，这些候选是否已经出现。

"后来被判为好"的定义：被推荐过且关线历史检验未被证伪，或者在任何后续数据（留出期、前向段）上 Sharpe 下界 > 0。新规则若在这样的候选出现之前就停线，即为**失败**，必须解释或修正。

数据只用 SELECT 从归档账本的临时克隆读取，脚本放在 `/tmp`，不读当前账本。

### 实验 2：植入优势的模拟

**路线模型**（参数按账本测出的真实情况校准：每条路线的运行数、改规则与调参的比例、变体之间日收益的相关性、日收益厚尾）：

- 路线的真实（去 beta）Sharpe 为 0、1.0、1.5、2.0、2.5，各 2,000 次；
- Agent 只按可见数据爬山，调参与改规则交替进行；
- 改规则时真实 Sharpe 随机上下移动，调参时只加噪声。

**旧过程的成功：**开发期达到目标（20%/15%，波动 20% 时），关线历史检验达标；推荐时取最好的一个。**新过程的成功：**A 可推荐，B 未证伪。

**报告：**

- 找到可推荐候选的概率（新、旧）；
- 误停率：停下时，路线里已经存在、或继续下去本会找到的真优势候选的比例；
- 用掉的运行次数；
- 纯噪声路线被错误推荐的概率（新、旧）。

**同时比较三种检查段方案：**

- (a) 开发期后 4 季度隐藏，即已批准的方案；
- (b) 不切分开发期，检查段改用留出期的前 4 个季度。路线开着时，留出期本来就受保护，Agent 碰不到；
- (c) 不做检查段，只用停滞与预算。

(b) 不缩短可见数据。如果它在功效上明显优于 (a)，再请所有者在 (a)、(b) 之间重新选择。

### 实验 3：0.8.0 上的影子模式

- 前 **N = 3 条路线**（且至少 60 天）只算不执行：`research state` 与 IDE 路线页显示"新规则会在第 X 次运行因 Y 停线 / 这个候选会被 A1、A3 拒绝"，但不拒绝、不关线。
- 影子期内，开发期不切分，影子检查段用留出期的前 4 个季度，即方案 (b)。这样不会因为切分减少可见数据，检查结果也没有被 Agent 的选择污染。
- 影子判定全部读时推出，不新增存储；只是 `check` 试验照常封存。
- **转为执行的条件，同时满足：**
  1. 影子期内，没有一条路线出现"影子规则停线之后，Agent 又找到了一个通过 A 且 B 未证伪的候选"；
  2. 实验 1、2 已通过；
  3. 所有者确认。

  转为执行由一个改常数的 PR 完成。

### 通过标准（待所有者确认）

| 标准 | 建议值 |
|---|---|
| 历史重演中被新规则提前停线而丢掉的"后来被判为好"的候选 | **0 个**；有一个就修规则，再重演 |
| 真实 Sharpe ≥ 1.5 时，新过程找到可推荐候选的概率不低于旧过程 | 差距不超过 **5 个百分点**，对 1.5、2.0、2.5 分别检验 |
| 真实 Sharpe 1.0 时的找到概率 | 只报告。按 A1 的设计本来就会降低：这类策略过不了按搜索量折扣的门槛 |
| 真优势路线的误停率（真实 Sharpe ≥ 1.5） | ≤ **10%** |
| 纯噪声路线被错误推荐的概率 | 新过程 ≤ 旧过程，且 ≤ **5%** |
| 影子期 | N = 3 条路线且 ≥ 60 天；"停线后又找到好候选"出现 0 次 |

任何一条不过，对应规则就停在影子模式，并把实验结果交给所有者决定：改参数、换方案 (b) 或 (c)，或者放弃这条规则。

## 10. 删除与改动清单

基线 origin/main f3a208c90。行号是基线的，实现时以符号为准。"删"＝整段去掉；"改"＝保留结构、换判定。

### 10.1 账本

- 删 `ledger/schema.sql:81-102` 表 `line_target`（含键、外键、CHECK）、`:453` 触发器 `line_target_created`；`ledger/db.py:49` `SCHEMA_VERSION` 升版。
- 删 `ledger/targets.py` 整个文件。
- 删 `ledger/lines.py` `set_targets`（`:81-103`）、`list_lines` 的 `targets`（`:113-115`）、`select_line(targets=...)` 参数与写入（`:263-268, 280-281, 329-336, 346`）、模块说明与导入（`:1, 23`）。
- 改 `report/graph.py:322-346` `_changed` 的已知表列表（去掉 `line_target` 相关的说明）。
- 删验证登记与外部时间见证（第 5 节，所有者确认）：
  - schema：`validation_registration` 表、`trial.validation_registration_id` 列及其键、外键、CHECK、触发器（`schema.sql:182-198, 214, 237, 244-249, 456`）；`witness` 表（`:438-444`）；`trial.purpose` 与相关枚举里的 `validation`（`:208, 270`）。`comparison_design`（`:103`）研究登记也用，保留，改注释。
  - 代码：`ledger/witness.py`（整个文件）与 `ledger/__init__.py` 的导出；`registration/validation.py`；`ledger/trials.py:32, 113-120, 211`（`PURPOSES`、`RUN_PURPOSES`、验证分支）；`replay/entry.py:572, 620`；`registration/reproduction.py:99` `ANCHORS`；`registration/comparability.py:19`；`report/status.py:59, 262`（验证计数）、`report/review.py`、`report/graph.py` 中的验证部分；`report/comparison.py` `single`（只有验证报告用时删）。
  - 拒绝码 `OUT_OF_SAMPLE_RESERVED`（`shared/refusals.py:127`，`cli/replay_commands.py:117, 142, 245`）及验证专属拒绝。
  - CLI：`validation register`、`validation report`（`cli/research_commands.py:21, 220-226, 606-607, 624`）、`ledger witness`（`cli/ledger_commands.py:247-251, 375`）。
  - 测试：`tests/ledger/test_witness.py`、`tests/cli/test_validation_registration.py`、`tests/registration/test_validation.py`、`tests/replay/test_validation_ingest.py`。
  - 文档：`docs/rd/validation.zh.mdx` 重写为前向确认。

### 10.2 CLI

- 删 `cli/research_commands.py` `_target_options`（`:26-30`）、`_targets`（`:33-41`）、`line targets` 命令（`:77-80, 285-297`）、`line select` 的两个旗标与说明（`:263-276`）。
- 改帮助文字：`line list`（`:245, 249`）、`research state`（`:428-439`，gap → improvement）、`research runs`（`:460, 465`）、`research history`（`:481-512`，判决改为证伪＋前向确认）、`research graph`（`:570-571`）、`validation register`（`:220-226, 606-607`）、`cli/replay_commands.py:199-206`（`dev_years` 不再对目标读）、`cli/live_commands.py:129`。

### 10.3 report

- 改 `report/iteration.py`：删 `shortfalls`/`narrows`（`:74-94`），`_gap_reading`（`:97-140`）改为按 Sharpe 与非配对噪声带的 `improvement` 读数，`iteration(..., targets)` 去掉参数（`:143, 150, 215`）。
- 改 `report/history.py`：删 `_passes`（`:182-183`）、`_veto`/`_holdout`/`_summary` 里的目标判定（`:192-266`），换成 B 节的证伪判决和功效读数；`decision`/`verdict`/`require_unfalsified`（`:397-464`）改为读 A＋B＋C 状态；模块说明（`:1-45`）重写。`_discount`、`_prior_trials` 保留。
- 改 `report/splits.py:79-106` `dev_years`：删 `annual_target` 参数与 `at_target`、`short_by`、`annual_target`、`years_at_target`。
- 改 `report/runs.py:27, 140-144`：不再传目标。
- 改 `report/status.py`：删 `research_runs`/`research_state` 里的 `targets`（`:554-559, 730-783`）；`multiple_testing`（`:342-383`）改用产品计数的 N（聚类有效试验，#5193）；N 与 V 改由同一聚类群体算出（`report/correlation.py`，替换均值相关公式）；加 A1、可行性、成本三项关卡与"可推荐"结果；加只显示的 PBO/退化斜率（新函数，放 `report/correlation.py`）、尾部与容量读数。
- 改 `report/graph.py:18, 284, 428, 577, 582`：研究图文档去掉 `line.targets`（`research-graph` 格式升版）。
- 改 `ledger/lines.py` 窗口：`development_period` 之后由 `dev_end` 推出检查段（`CHECK_QUARTERS`），留出期顺延到检查段之后；`check_replay_window` 把检查段当作留出期保护。新命令 `line check`（`cli/research_commands.py`）：回放参照候选，判定停线；停线时接着跑 `line history` 与 `line close`，摘要由产品生成。`registration/register.py` 在登记时读停线条件（`CHECK_DUE`、`LINE_STOPPED`）。
- 改 `ledger/lines.py` 前向分段：按自然月切分（每月一次历史试验），冻结候选的前向试验不计入 A1 的 N。
- 新：去 beta 前向超额收益的置信序列与在线 α_k（`report/history.py` 前向段读数旁）；q、注资比例 f、刹车建议与阶段（Live 启动页读）。

### 10.4 拒绝码

- 删 `TARGETS_INVALID`（`shared/refusals.py:119`）；改 `LINE_ENDED` 提示（`:118`，不再提 `line targets --default`）。
- 改 `CANDIDATE_FALSIFIED`（`:267-269`）：含义变为"B 证伪或 C 否定"；`HISTORY_UNDECIDED`（`:270-273`）：只在读数缺失时；提示去掉"the line's targets"。同步 `engine/live_errors.py:14`、`live/control.py:44-45` 的 `LIVE_*` 文字。
- 新：`NOT_RECOMMENDABLE`（推荐判断引用未过 A 的候选时拒绝）；Live 侧对应 `LIVE_NOT_RECOMMENDABLE`。
- 新：`CHECK_DUE`（该做检查却登记）、`LINE_STOPPED`（停线后登记，附原因）。

### 10.5 Live / Paper

- 改 `live/admission.py:48-68`：准入读 A 可推荐 ∧ B 未证伪 ∧ C 未否定；`history` 返回阶段（1/2）、q、建议注资比例 f 与刹车建议。调用方 `live/runs.py:468`、`live/control.py:191-196, 422-424`、`live/serve.py:179`。
- 改 `engine/live_stop.py:12-13` `BRAKE_MAX` 的注释（"用户的最大回撤目标" → 产品上限，数值 0.15 不变）与 `live/configuration.py:18-26` 刹车说明；`engine/live.py:86-87` 复核不变。
- 实现前探测：运行中追加入金是否触发刹车或现金下限（`engine/live_brake.py`）。
- 文档：`live/README.md:36-39, 412, 451`。
- Paper 无改动（不读目标、不读判决）。

### 10.6 IDE

- 删 `ide/research_graph/layout.py:63-79` 的 `meets_targets`/`below_targets` 状态及 `:163, 218-260` 各组件里的 targets；`ide/schema/graph.schema.json:118`；`ide/README.md:186-210, 240-247, 274`；`ide/agent/src/chat.ts:23, 32`、`tools.ts:29`。
- `ide/web/src`：类型与工具 `model/types.ts`（`Targets`、meets/below）、`model/semantics.ts:23-30`、`lib/lines.ts:50`、`state/shown.ts:16-20`、`state/liveRun.ts:42-48, 83-85`、`model/view.tsx:5`。
- 组件中的目标线、达标标记与"Targets"区：`widgets/Progress.tsx`、`ProgressLayout.ts`、`Scatter.tsx`、`VersionTable.tsx`、`Recommendation.tsx`、`ReadingBadge.tsx`、`VersionLine.tsx`、`VersionTree.tsx`、`lineage/Lineage.tsx`、`lineage/VersionNode.tsx`、`detail/Detail.tsx`、`detail/Readings.tsx`、`detail/ReadingsBoard.tsx`、`detail/ReplayTable.tsx`、`paper/ChartCard.tsx`、`paper/RunsPage.tsx`、`charts/EquityChart.tsx`（年化节奏线、回撤底线）、`live/LiveSwitches.tsx`、`shell/phone/ResearchTab.tsx`、`shell/phone/PaperPage.tsx`、`shell/toolbar/ResearchLines.tsx`、`RecommendationWidget.tsx`、`CommandPalette.tsx`、`StatusBar.tsx`、`model/lineageTree.ts`。进度图改画 Sharpe 与噪声带。
- 关线历史页：`lib/historyApi.ts:21-39`、`model/history.ts`（`meetsBoth`、`noEdge`、按达标排序、`validationAsk`）、`widgets/history/HistoryPage.tsx`（Meeting/Verdict 列与星标改为 证伪/前向确认 列）、`LineHeader.tsx:50, 62`、`LinePanels.tsx:42-60`、`ui/HistoryTile.tsx:10-31`。
- Live 启动：`model/liveLaunch.ts`（`targetRow`、刹车行文字、`historyBlocker`）、`model/liveLaunchRows.ts`、`model/liveLaunchText.ts:27-28`、`lib/liveTradingDto.ts:19`、`model/liveTrading.ts:30`；加阶段、q、建议注资比例与刹车行。
- 新增读数（停线与新判定）：
  - 路线页显示研究运行数与预算、下一次检查的时机、停线原因（`overfit` / `accepted` / `stalled` / `budget`）；**不显示检查段的任何数值**，直到关线。
  - 候选与推荐区显示 A1（DSR 与 N）、可行性、成本三项关卡的通过情况，PBO、P_loss、平台、尾部、容量作为只读诊断。
  - 关线历史页显示 B 的证伪判决与功效说明、C 的前向置信序列（下界、上界与 α_k）和阶段。
  - Live 启动页：可承受亏损 D 输入、q、建议注资比例 f、刹车 b、阶段，以及 b 在 3 年内触发的概率。
  - 删除所有目标输入与"达标"标记，包括 `line select` 与 `line targets` 在 IDE 中对应的入口（`ide/agent/src/tools.ts`）。
- 界面改动的验收：每个改动的页面提交亮色与暗色截图，由一位新开的设计审查者审过才合并；**不改字体**（PP Supply Mono 及其族序与回退保持不变）。
- 网页测试随之改：`ide/web/scripts/history.test.mjs`、`liveTradingMap.test.mjs`、`liveLaunch.test.mjs`、`researchReadings.test.mjs`、`detail.test.mjs`、`lineageTree.test.mjs`、`model.test.mjs` 等。

### 10.7 技能与评测

- `research-round/SKILL.md`：平台规则（`:115-118`，"meets the targets" → 邻居与折扣后中心比较，仍是技能规则）、达标提示（`:127-131`，删"每个开发年达标就去 line history"）、换思路（`:132-141`，gap → improvement）、验证（`:198-209`，改为前向确认，删验证登记段落）；加一句：遇到 `CHECK_DUE` 运行 `line check`，遇到 `LINE_STOPPED` 停止本线（关线由产品完成），不再由 Agent 判断何时关线或向用户提议关线。
- `research-round/references/`：`review.md:10-14`、`feedback.md:24-26, 51, 68-71`（按目标缺口排序 → 按 Sharpe；修否决年污染）、`validation.md`（重写或删）、`duty-directory.md:85`、`diagnosis.md:26-28`。
- `research-start/SKILL.md`：`:30-35`、`:58-67`、`:97`、`:113-115`、`:121-130`（删"向用户要两个目标"与 `line targets`）、`:140-143`（Goal 目标不再带两个数，改为"产出可推荐候选"）。`references/earlier-generations.md` 加 #5210 的"知道即不设计"一句（另由 #5210 处理）。
- `nautilus-report-analysis/references/ratios.md:12-17`：DSR 来源说明。
- 评测（按 `.agents/README.md` 改或删，每个改动单独核对）：research-round 16 个（accepted-candidate-no-validation-question、capital-allocation-ranked-by-target-gap、change-names-bottleneck-first、closed-line-pick-validates-only-unfalsified、due-change-decides-and-continues、due-stop-states-line-iterations、exposed-window-no-generalization、fusion-same-inputs-derives-in-line、gap-narrowed-not-due、line-change-reads-review-every、line-change-state-list-discounts-choice、losing-line-not-due-keeps-iterating、peak-neighbour-misses-retune-cap、plateau-every-year-met-hints-history、repeated-change-reads-earlier-changes、targets-met-raises-no-validation-question）；research-start 13 个（closed-line-read-bounded-new-start、earlier-generation-read-bounded、goal-objective-names-line-not-start、line-change-designs-new-starts、line-close-runs-history-first、line-select-period-differs-tells-user、new-session-asks-continue-or-switch、no-candidate-offers-templates、no-targets-asks-user（删）、open-line-choice-writes-no-line-record、recommendation-lists-dev-years、route-change-delegated-skips-open-lines、start-sets-goal）；product-doctor 2 个（gate-partial-state、research-outcomes）。

### 10.8 文档

- `docs/rd`：`concepts.zh.mdx:107`（研究目标定义 → 验收标准与风险预算）、`principles.zh.mdx:15, 125`、`design-ledger.zh.mdx:23, 138-160, 219-243`、`ledger-runtime.zh.mdx:139`、`entry.zh.mdx:33, 323, 371, 391-409`、`feedback.zh.mdx:108, 138, 204, 228-254`、`validation.zh.mdx`（重写为前向确认）、`tour.zh.mdx:29-35`、`design-code-ide.zh.mdx:7`、`report.zh.mdx:282, 313, 456, 507, 629`、`comparison.zh.mdx:239, 421`、`replay-environment.zh.mdx:499`。
- 顶层：`README.md:20`、`docs/operator/faq.md:21`、`docs/operator/README.md:36`、`changelog.d/` 写明破坏性改动与新账本。
- `AGENTS.md:39`："changing either of the user's two research targets (maximum drawdown and minimum annual return)" 改为"changing the product's acceptance standard (its statistics or thresholds) or how the user's risk budget sizes Live"——放宽仍需所有者授权的含义不变。

### 10.9 测试

删或改：`tests/ledger/test_lines.py`（`test_a_line_reads_its_own_targets_else_the_default_and_the_latest_change`、`test_selection_refusals` 的 TARGETS_INVALID 部分、LISTED）；`tests/replay/test_history.py`（`VerdictTests`、`UnfalsifiedTests` 改为证伪/确认用例，各处 `set_targets` 准备）；`tests/report/test_status.py:437`；`tests/report/test_numerics.py:490, 520`；`tests/report/test_graph_unchanged.py:204`；`tests/report/test_graph.py:113, 160`；`tests/research_graph/test_research_graph.py:98-102`；`tests/registration/test_validation.py`；`tests/live/test_replay_evidence.py:124-132`、`test_web_control.py:285-288`、`test_runs.py:164`；`tests/engine/test_live.py:141`；替身 `tests/cli/standin.py`、`tests/cli/test_commands.py:418`、`tests/replay/test_validation_ingest.py:63`、`tests/report/test_review.py:56-57`。保留并改写所有拒绝路径的测试（新证伪判决、新准入）。

## 11. 独立审查的异议与回答

两位审查者都是新开的子代理，只拿到本稿和代码，没有看到作者的推理过程。一位从统计与过拟合角度审查，自己做了模拟；另一位从产品简洁性角度审查，核对了文中引用的文件和行号。下面先按原稿各节列出每条异议和处理方式，再在末尾说明净代码量。

### 统计与过拟合

| # | 异议 | 回答 |
|---|---|---|
| S1 | 原始 PBO 可能方向反：12 个真实 Sharpe 都为 1、彼此高度相关的变体，PBO 是 0.65；在纯噪声里加 30 个垃圾变体，PBO 降到 0.15。它度量的是变体之间水平差多少，Agent 也能操纵它 | **采纳。** A2 首版只显示；先按聚类去重、去掉两半都亏的运行，并加退化斜率；用这两个情形做测试样例，再做 E1 校准，之后才谈关卡 |
| S2 | 候选陆续加入时，α/m 无效：m 一变大，已确认的结论可能被推翻，总错误率也不受控 | **采纳。** 改为冻结时按顺序固定 α_k = α·6/(π²k²)（在线 α 分配），否定线不做调整 |
| S3 | A1：门槛受 V 控制，塞近似重复的运行能压低 V；N 和 V 来自不同群体；期望最大值倍数写成 sqrt(2 ln N) 是错的 | **采纳。** N 和 V 改由同一聚类群体算出，V 不低于 1/T；更正倍数；补门槛表，并写明旧路线全部过不了 |
| S4 | D 的回撤分位有赢家诅咒（低估约 1.7 倍）；Live 永不结束，按 1 年分位定仓不对 | **采纳。** 改用去均值块自助加回收缩均值、H 年越线概率、波动率上调，并以历史最差标记价回撤为下限 |
| S5 | 只看 Sharpe 会漏掉三件事：3 倍杠杆上限下的可行性、负偏度隐藏的清算风险、容量 | **采纳。** 新增可行性关卡（按产品允许的最大仓位算年化下限和最差单日亏损）；偏度、CVaR、调整后 Sharpe、容量只显示 |
| S6 | 正态混合置信序列要求次高斯、方差已知，加密收益不满足；而且确认"均值 > 0"会把涨市里的 beta 当成优势 | **采纳。** 改用经验 Bernstein 或下注式置信序列，检验对象改为去 beta 后的超额收益 |
| S7 | 确认表没有展示多重比较之后确认有多慢 | **采纳。** 表里补上 α ≈ 0.005 的列；删掉 90 天最短期 |
| S8 | 爬 Sharpe 下界和爬 Sharpe 几乎一样；配对噪声带太窄，小调参就能越过 | **采纳。** 直接用 Sharpe；噪声带改为非配对可检测差；每次改进尝试计入 N；等 #5188 测完再看是否改成留出折规则 |
| S9 | 平台检查可以靠挑网格来满足 | **部分采纳。** 平台检查本来就做不成代码关卡（见 P1），改为只显示，且与折扣后的中心值比较；"先登记网格、再看结果"沿用现有登记流程 |
| S10 | 回撤意外检验用了有赢家诅咒的分布，而且多段检验会累积误判；对看过留出期之后才设计的候选，B 检验不了什么 | **采纳。** 改用去均值分布，报告合并误判率，判决文字写明局限 |
| S11 | DSR 的措辞不准；HLZ 的 t > 3 和 DSR 是二选一的关系 | **采纳。** 措辞已改，关卡只用 DSR，HLZ 只作背景 |

### 产品简洁性

| # | 异议 | 回答 |
|---|---|---|
| P1 | 平台关卡用账本数据算不出来：登记网格是候选版本，不是结构化参数 | **采纳。** 平台检查只显示，规则仍写在技能里 |
| P2 | 前向确认加分阶段是最贵的新增部分，却很少下结论；换代会让确认从头开始；整段重放让存储量随天数平方增长 | **部分采纳。** 前向分段改为按月回放、不计入 N；C 不挡 Live；正文明写"换代让确认从头开始"。所有者批准了第 7 步，所以 C 保留为读数，只用来区分阶段 |
| P3 | Live 准入实际上变弱了；把刹车上限调到 0.5 是放宽 | **采纳。** `BRAKE_MAX` 保持 0.15；B 的历史最差回撤作为 q 的下限；去掉"留出期回撤 ≤ 15%"一条列为放宽项，请所有者确认 |
| P4 | 验证登记的删除清单不全（漏了见证、`validation` 用途、`OUT_OF_SAMPLE_RESERVED` 等） | **采纳。** 10.1 节已补全 |
| P5 | 第三种做法：用钱包注资落实风险预算，不加字段，确认链也不中断 | **采纳。** 取代原方案甲和方案乙 |
| P6 | PBO 与 A1 重叠，而且容易绕开 | **采纳。** 只显示（同 S1） |
| P7 | 留出期只作弱筛，不值得保留它的那套手续；可以并入开发期，或只交出回撤数据 | **部分采纳。** 留出期交出回撤数据给 D（P3）；Sharpe 上界规则保留，因为统计审查者认为它成立，而且自助法已有、几乎不增加代码。并入开发期改变了所有者定的三段法，列为选项 |
| P8 | 前代搜索量常量违背"不读前代"的原则；配对噪声带会让"无改进"过于频繁；`NOT_RECOMMENDABLE` 若只显示就等于没有 | **采纳。** 前代搜索量不计入；噪声带见 S8；`NOT_RECOMMENDABLE` 改为硬拒绝，Live 准入也读它 |
| P9 | 只有 schema 删除需要换代，新关卡不需要 | **同意。** 第 7 节已按此改写 |

### 净代码量

简洁性审查者估计：原稿删掉约 400 行，新增 800–1,100 行，是净增长。修订后的变化：

- PBO、平台、尾部指标只显示；
- 不加 `size_scale`；
- 不计前代搜索量；
- 整套删除验证登记与见证：仅 `ledger/witness.py` 就有 268 行，再加 `registration/validation.py`、验证摄入、`validation report`、`OUT_OF_SAMPLE_RESERVED` 及相关测试。

据此估计 Python 部分大致持平到净减少。确切数字在实现 PR 里由 product-doctor 的变更检查报告。

## 12. 参考

- Bailey, D. H., & López de Prado, M. (2014). The Deflated Sharpe Ratio. *Journal of Portfolio Management*, 40(5).
- Bailey, D. H., Borwein, J., López de Prado, M., & Zhu, Q. J. (2016/2017). The Probability of Backtest Overfitting. *Journal of Computational Finance*, 20(4). doi:10.21314/JCF.2016.322.
- Harvey, C. R., Liu, Y., & Zhu, H. (2016). … and the Cross-Section of Expected Returns. *Review of Financial Studies*, 29(1).（仅作背景）
- Arnott, R., Harvey, C. R., & Markowitz, H. (2019). A Backtesting Protocol in the Era of Machine Learning. *Journal of Financial Data Science*, 1(1).
- Howard, S. R., Ramdas, A., McAuliffe, J., & Sekhon, J. (2021). Time-uniform, nonparametric, nonasymptotic confidence sequences. *Annals of Statistics*, 49(2).
- Waudby-Smith, I., & Ramdas, A. (2023). Estimating means of bounded random variables by betting. *JRSS-B*, 86(1).
- 在线 α 分配：Foster & Stine (2008) alpha-investing；Javanmard & Montanari (2018) LORD。
- 模拟脚本不入库，属于 Agent 工作副本；方法与参数写在对应表格旁。
