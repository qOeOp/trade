# 跨谱系取样与"大胆想法"指令，第二次尝试：规则 A 校准模拟的预注册（2026-12-23）

状态：**INCONCLUSIVE，不改**。模拟器没能按历史校准，两个部件的比较没有运行，结果见第 10 节。第 1–9 节是预注册，读数据前写定并推送（提交 f6fdbcfa675b078595aca79e61beb64585a88f86）。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Cross-lineage inspiration sampling; 'bold idea' directive"一行、[#5160](https://github.com/qOeOp/trade/issues/5160)。[第一次尝试](cross-lineage-bold-idea-experiment-20261223.zh.md)停在代理校准门。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」（2026-12-23）；「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「D. 先过代理校准门：lessons-index；跨谱系/"bold idea"。门不过 → inconclusive，停。」（2026-12-22）。

## 1. 已经看过什么

第一次尝试的全部读数，写本文时都已知道：

| 读数 | 值 |
|---|---|
| 提议数 | 382 个，14 条线；首次碰到某职责（NOVEL）116，重做（REWORK）266 |
| R，提高本线最好成绩的比例之差（控制次序） | +0.071，98.33% 区间 [+0.016, +0.140]；门槛 0.10 |
| R，不控制次序 | +0.210 [+0.138, +0.269] |
| R 的原始比例，每个提议的平均提高幅度 | NOVEL 0.526、0.214；REWORK 0.263、0.049 |
| G，提高的幅度之差 | +0.033 [−0.032, +0.075] |
| H，留出期夏普之差 | −0.030 [−0.182, +0.096]；75 对 209 个案例，11 条线 |
| 相对自己对照的增益之差 | +0.053 [−0.017, +0.120] |
| 去掉每条线前 8 个提议 | R +0.097 [−0.073, +0.261]，G +0.018 [−0.027, +0.061] |
| v0.4–v0.5；v0.6–v0.8 | R +0.037、+0.117；G +0.040、+0.023 |
| 事后按案例算的 R | 标准误 0.064，[−0.055, +0.197] |
| 每次去掉一条线的 R | 0.055 到 0.084 |
| NOVEL 占比，按提议次序 1–4、5–8、9–16、17 之后 | 0.78、0.61、0.27、0.10 |
| 各线的案例数与两类的提高比例 | 第一次文档的 `gate.txt` 逐线列出 |

还看过兄弟实验写下的数字：开发期紧缩夏普 0.5 对应的年化夏普约 1.38，线均值开发期夏普的标准差 0.396，v0.8 各线留出期均值 +0.05、−1.64、+0.65、+0.41、+0.79。

没有算过、也没有看过的：NOVEL 与 REWORK 各自的开发期差值分位数、留出期差值的离散度、留出期差值对开发期差值的斜率、不同路线里同一职责的结果是否相关、任何 ΔU 或 ΔP。

## 2. 选哪条路线，为什么

第一次的障碍：门问的是"代理的差值是否 ≥ 0.10"，按案例的标准误是 0.064，以 80% 的机会认出 0.10 要约 1,600 个提议。

| 路线 | 能否绕开 |
|---|---|
| 同一道门，量得更准 | 不能。从源码差别读职责只减少误标，382 个提议和 14 条线不变，标准误仍约 0.06。区间算宽一点只会更难过 |
| 让模型回答，用已存的读数打分 | 不能。一个回答的得分只能取自同类职责的历史试验，也就是同样这 382 个读数。再多的回答只是给它们重新加权，标准误的下限不变 |
| **规则 A 校准模拟**（选这条） | 部分能。它直接算 U 和 P，不再需要代理门；用上每个提议的幅度、留出期差值及两者的关系，而不只是"提高没有"；问的是对推荐的影响，而不是某个比例。历史留下的不确定性原样带进结论 |

阈值不需要重选：δ 用 experiment-acceptance.md 的默认值 **0.02**，0.10 那道门不再出现。

## 3. 每处设计改动对应的障碍

| 第一次的障碍或限制 | 这次的做法 |
|---|---|
| 代理不是 U；乘 20 个百分点换算成 δ 是粗算 | 模拟整条线直到收盘推荐，直接读 U、P |
| 只用"是否提高"，丢掉幅度 | 校准 24 个统计量，含两类差值的 10/50/90% 分位 |
| 留出期读数很弱，没有进一步用 | 留出期差值的中位、离散度和对开发期差值的斜率都是校准目标；"开发期的提高有多少留到样本外"按两类各设一个参数 |
| 职责取自文件头，可能误标 | 误标率 ε ∈ [0, 0.10] 是自由参数，模拟账本按它翻转标签后再统计 |
| 14 条线，区间可能偏窄 | 参数不确定性由"模拟 14 条线的账本能有多大波动"决定，并进入第 6 节的判定 |
| 被指令逼出来的新职责，质量可能不如作者自选的 | 每条线有一张作者自己的职责次序，第 i 项的均值随次序变化（β，由早期与后期 NOVEL 的差别校准）；指令只会让作者沿这张表更早往下走 |
| 14 条线的水平彼此太接近，独立误差的模型校准不了（Euler 网格实验） | 开发期与留出期误差里有一份各线共有，占比 ρ_m 自由 |
| 取样的好处可能不在"新职责"，而在借来更好的机制 | 取样组单独建模：职责效果里有一份各线共有（ρ_x），由"同一职责在不同路线的结果是否相关"校准 |

## 4. 两个部件，分开判

两组与现行流程共用同一批随机数，每条线的提议数相同。

- **D（大胆想法指令）**：本来要重做的提议，以概率 c 改为碰本线还没碰过的职责（作者次序里的下一项）。
- **S（跨谱系取样）**：每个提议以概率 c 改为：看另一条路线上两个本线没碰过的职责的读数，取读数高的那个来改。

c 是照做率。没有数据能定出它，所以不猜：c ∈ {0.25, 0.5, 1}，三档都判。**三档结论相同才算这个部件的结论**，否则 INCONCLUSIVE，下一步是用真实回答量 c。

## 5. 模型与校准

- **一条线**：起点的开发期真实夏普 v ~ N(m, s²)，样本外真实夏普 w = v − D + N(0, s_w²)。每个提议从父版本出发，v 增加 d，w 增加 λ·d。NOVEL 的 d 均值 μ_n（加职责次序项 β）、标准差 τ_n；REWORK 为 μ_r、τ_r；都是自由度 4 的 t 分布，允许少数改动大好或大坏。λ_n、λ_r 是各自留到样本外的比例。
- **读数**：真实值加误差。开发期误差按各线实际天数，留出期 730 天，否决年 365 天。子版本与父版本的误差相关为 r_n、r_r，新职责可以更不相关，因此更容易靠运气"提高"。网格取最好的一点。
- **父版本**：以账本实测的比例取当前最好的，否则取更早的任一个。
- **收盘**（现行规则，`report/closing_rule.py`）：开发期夏普 ≥ 1.38（紧缩夏普 0.5，2026-12-20 的读数）；留出期夏普 ≥ 本线参与者数与方差算出的 SR0；一个否决年复利收益 ≥ 0，即夏普 ≥ 波动/2。通过者中推荐开发期夏普最高的。
- **直接取实测值**：每条线提议数、天数、有留出期读数的比例、NOVEL 占比（按次序四段）、每个提议的新职责数、网格点数、父版本是当前最好的比例、年化波动。
- **自由参数 16 个**，在 `sim.py` 的 `LO`、`HI` 之间均匀。NOVEL 与 REWORK 的范围相同，先验不偏向任何一类。
- **校准目标 24 个**（`sim.py` 的 `STATS`）：两类在前 8 个与之后的提高比例；两类开发期差值的 10/50/90% 分位；两类留出期差值的中位与 10–90% 宽度；留出期差值对开发期差值的斜率；起点、最好开发期、最好者留出期的线间均值与标准差；同一职责跨线相关；NOVEL 后期减前期的中位；按现行门槛有候选过开发期与留出期的线数。真实账本与模拟账本由同一个函数计算。
- **拟合**：以 24 个统计量的均值与协方差作正态近似（合成似然），用仿真器找后验，再用直接模拟的似然重新加权；5 个种子各 1,000 次直接计算，共取 400 个参数向量。
- **能否校准**（不放宽）：有效样本 ≥ 200，不足时直接计算次数加到 4 倍一次；每个向量的联合检验 p ≥ 0.05 才接受，接受率 ≥ 50%。否则 **INCONCLUSIVE**，不比较。
- 只有留出期在开发期之后的线才用留出期读数（开发期结束 ≤ 2024-10-01）。

## 6. 判定

U 和 P 照 experiment-acceptance.md，差值为新 − 现行，δ = 0.02。每个接受向量模拟 4,000 条线，每格 200 条。

- **条件 1**：ΔU 的 95% 蒙特卡洛区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。
- **条件 2**：每格 ΔU、ΔP 的下端都 ≥ −δ。18 格 = 起点真实夏普 {0（纯噪声，任何改动都无效）, 1, 2} × 留到样本外的比例 {1, 0.6, 0.3} × 年化波动 {20%, 50%}。
- 规则 A 的蒙特卡洛区间随模拟次数缩到接近 0，看不见"只有 14 条线"这件事。所以另算**历史区间**：ΔU 在各接受向量间的 2.5%–97.5% 分位。它只让 PASS 与 FAIL 都更难，不放宽规则 A 的任何一条。

| 判定 | 条件 |
|---|---|
| **PASS** | 条件 1、2 都满足，且历史区间下端 > 0 |
| **FAIL** | 条件 1 或 2 不满足，并且：历史区间上端 < δ（δ 的提高已排除），或总体、某格的 ΔU 或 ΔP 蒙特卡洛上端 < −δ（证实了损失） |
| **INCONCLUSIVE** | 其他。包括条件 1、2 满足而历史区间含 0：规则 A 字面上通过，但 14 条线还分不清正负。这时把两件事都写出来 |

## 7. 功效

运行前在合成账本上量的，每次都走完整套流程（造账本、校准、判定）；结构取自第 1 节已公开的数字。世界由 μ_n 解出，使 D 在 c = 1 时的真实 ΔU 等于所列值。

| 账本 | D 的真实 ΔU（c = 1） | 次数 | D：PASS / FAIL / 不定 | S：PASS / FAIL / 不定 | 只看规则 A 的蒙特卡洛区间时，D 三档都过 | D（c = 1）历史区间宽度中位 |
|---|---|---|---|---|---|---|
| 14 条线（现有） | 明显有害（c = 1：接近 0，但好起点的格子里损失很大） | 15 | 0 / 10 / 5 | 0 / 9 / 6 | 0 | 0.047 |
| 14 条线（现有） | 0 | 30 | 1 / 11 / 18 | 1 / 7 / 22 | 6 | 0.095 |
| 14 条线（现有） | 0.02（= δ） | 30 | 2 / 1 / 27 | 2 / 1 / 27 | 20 | 0.240 |
| 14 条线（现有） | 0.06 | 15 | 1 / 0 / 14 | 1 / 0 / 14 | 13 | 0.377 |
| 56 条线 | 0 | 16 | 0 / 11 / 5 | 0 / 8 / 8 | 1 | 0.036 |
| 56 条线 | 0.02（= δ） | 16 | 0 / 1 / 15 | 0 / 1 / 15 | 13 | 0.104 |
| 56 条线 | 0.06 | 16 | 3 / 0 / 13 | 2 / 0 / 14 | 14 | 0.282 |

读法：

- **能可靠地否决，不能可靠地确认。** 真实 ΔU = δ 时误判 FAIL 1/30；真实为 0 时 FAIL 11/30；明显有害时 10/15。
- **以 80% 的机会认出 δ，现有账本做不到。** 只看规则 A 的蒙特卡洛区间，14 条线时认出 δ 20/30，但真实为 0 时也有 6/30 会"通过"，误判太多，这就是加历史区间的理由。加上以后 PASS 只有 2/30。
- **要约 56 条线。** 那时只看蒙特卡洛区间，认出 δ 13/16，误判 1/16。现有 14 条。
- 所以样本门槛（80% 功效）对 PASS **不满足**，运行前就知道。仍然运行，因为 FAIL 是可以得出的，误判率低；得不出 FAIL 就是 INCONCLUSIVE，并给出实测的区间和下一条路线。
- 次数少，每个比例的误差约 ±0.1–0.2。功效检查每次用 100 个向量、每向量 1,500 条线；真实运行更多。
- 写本文过程中依合成结果改过两处，都在读数据之前：PASS 加历史区间；"证实了损失"原来只看格子的蒙特卡洛区间，真实 ΔU = δ 时误判 FAIL 2/6，改为看历史区间。

## 8. 预测（运行前写下）

- 校准能通过。
- 现行流程推荐得少，所以 ΔU 的大小在 0.03 以内。
- D：估计略为正，历史区间含 0 → **INCONCLUSIVE** 最可能。
- S：估计比 D 高一些，因为模型允许它从两个里挑；历史区间同样含 0。ρ_x 只能 ≥ 0，所以模型对 S 偏有利；另报 ρ_x < 0.1 的向量。

## 9. 数据、执行与冻结的文件

- 数据是第一次尝试的导出 `/tmp/bold-5160-20261223/data/v0.*.json`（v0.4–v0.7 来自公开 DoltHub `vincent/trade-research`，v0.8 来自归档备份的副本），只读。不碰现行账本，不读凭据，不调用模型。
- 工作目录 `/tmp/bold2-5160-20261223/`。顺序：`measure.py DATA out/real.npz`，`main.py out/real.npz out/result.npz`，`main.py out/real.npz direct`（不用仿真器的核对，只报告）。
- 预注册前只在合成账本与编造的导出上运行过。读数据后脚本若报错，只修到能按本文运行，逐条记在结果里；规则不改。

| 文件 | sha256 |
|---|---|
| `sim.py` | `f21c126eb3a46bfcf2b70feb25112e7b7ca57ed9271a6a07818343c489624896` |
| `fit.py` | `73e7ff9372e6c917c5032202dc77073a6f0eefc29ffffabe6c16224f7b1f8b3c` |
| `judge.py` | `83e0e50aac6f47ce1464680d76d4110d25f5eff390d7b14dafc9949f688a7fd7` |
| `measure.py` | `6f31244ed710bf1093a0389c3431cf6d9fb4f074dd4e80ff1d330666824b93f2` |
| `gate_first.py` | `6945efce10d000990a60cca516803e0579ba99930c8b5dfd5165fc0a521b5165` |
| `main.py` | `2c578bf92b47c1625718bd0c8ce23bfb62e1605ccfd1772958b40951425773a4` |
| `power.py` | `8a58ce9def63cfaae0623d97718c9fce1f13f1eef86ab21ac10cd04aac5e0255` |
| `bank.py` | `fa368363f766ce2f03015010c2996c90a0661d1a82de37b1bc13b9131d05cb03` |
| `scan.py` | `9654f0fac373a70a70be2121b75fd734d30d7e6b9a8339260ecffc2bfd734194` |
| `worlds.py` | `5ed6433eb7810fb654538a14a8bdedebf7031b00a623f456805d6c6332d7b322` |
| `solve_worlds.py` | `a68d6ff9c0a6107c49068f031e25602446d26d886bb4adc61ca790273d296da6` |
| `synth.py` | `fc3144efdacf69d5b0bf9c71313dd2eb7f6ccf5f3849056aa2c640da0c06c3db` |
| `fake.py` | `4a231f2075265343eec30919ecb9acaede088a1e297da570fcd0e67fd1da904b` |
| `run.sh` | `361aff773dcdf122245aa98edbc9c49701f6fd434055ac52c23b86c8844a8436` |
| `jobs.sh` | `c21d7f47907e590894b12a5f49bdbbe805416957e64db859c5771167e8b63aca` |

`gate_first.py` 是第一次尝试的 `gate.py` 原样复制，只用它的 `load` 重建案例。`sim.py`、`fit.py`、`judge.py`、`measure.py`、`main.py`、`power.py` 全文附在文末。没有提示词，因为不调用模型；种子写在脚本里（5160–5164）。

## 10. 结果：INCONCLUSIVE，不改

第 1–9 节是预注册，读数据前提交并推送（`f6fdbcfa675b078595aca79e61beb64585a88f86`），之后除本文开头的状态行外没有改动。

**模拟器没能按历史校准，两个部件的比较没有运行，没有算出任何 ΔU 或 ΔP。**

| 校准条件 | 要求 | 实际 |
|---|---|---|
| 有效样本 | ≥ 200 | 2,017（共 5,000 次直接计算） |
| 接受率（每个向量联合检验 p ≥ 0.05） | ≥ 50% | **0%**（400 个里 0 个） |

样本：382 个提议，14 条线，NOVEL 116、REWORK 266，与第一次相同。

### 卡在哪里

| 统计量 | 账本 | 模拟均值 | 单个账本的标准差 |
|---|---|---|---|
| 最好开发期夏普，线间标准差 | **0.489** | 1.970 | 0.413 |
| 最好者留出期夏普，线间标准差 | 0.834 | 1.863 | 0.435 |
| REWORK 在前 8 个提议里的提高比例 | 0.571 | 0.339 | 0.091 |
| REWORK 开发期差值 90% 分位 | 0.170 | 0.267 | 0.041 |
| 起点开发期夏普，均值（标准差） | −1.577（1.595） | −1.023（1.395） | 0.728（0.269） |

其余统计量（两类差值的中位、留出期差值、斜率、跨线相关等）都在约 2 个标准差以内。

**各线起点相差很远，最好的版本却几乎一样好。** 起点从 −5.46 到 +0.27，最好值都在 1.28 到 2.83 之间。模型让每个提议的好处与当前水平无关，起点差的线就一直差。账本里正相反：离上限越远，提高越容易，越近越难。

这也说明了第一次的次序问题：早期提议容易提高，不只因为碰了新职责，也因为那时水平低。连 REWORK 在前 8 个里也有 57% 提高了最好成绩。

### 核对

- **不是仿真器的问题。** 不用仿真器、直接在精确似然上跑 5 条链，各取 20 个向量，100 个里 0 个 p ≥ 0.05，最大 0.0025。预注册里的 `main.py direct` 会算 ΔU，既然不比较，就没有运行，改用只看拟合的 `fitonly.py`。
- **统计量另行重算。** `recheck.py` 不共用代码，案例数、起点与最好值、四个提高比例、六个分位都相同。
- **补上第一次没重算的留出期一行。** 从原始日收益重建 284 个案例，与当时存的值逐个相同，估计仍是 −0.030。更宽松的区间：按案例稳健 [−0.183, +0.124]，按 11 条线聚类 [−0.156, +0.097]，都含 0。不控制次序的均值是 NOVEL +0.200、REWORK −0.004，与开发期一样，控制次序后消失。

### 事后诊断，只看拟合，不算 ΔU

给模型加一项"每次提高随当前水平接近上限而缩小"（两个参数，`post/rev/sim.py`），同时放宽起点离散度的上限。100 个向量里 23 个 p ≥ 0.05，最好开发期夏普的线间标准差降到 0.759（账本 0.489）。所以障碍主要就是缺这一项。但 23% 仍低于本文的 50%，而且是看过数据后加的，不能用来改判。

### 与预测对照

- "校准能通过"：**错**。
- 两个部件都 INCONCLUSIVE：相符，但原因不是预测的"历史区间含 0"，而是更早的校准。

### 限制

- 这个结论不说明取样或指令没有用，也不说明有用。
- 第 7 节的功效是在模型成立的前提下量的。账本否定了这个模型，所以那些数字，包括"约 56 条线"，只能当粗略参考。
- 照做率 c 从没有量过；历史上的 NOVEL 是作者自选的，不是被指令逼出来的。

### 下一条路线

1. **带上限的模型，重新预注册。** 先把拟合做到能校准（现在 23%），再比较。要写明上限一项来自本文的诊断。按第 7 节，14 条线下它有可能得出 FAIL，很难得出可靠的 PASS。
2. **要能得出 PASS，得有新数据：把两组的提议真的回放。** 同一时刻，有与没有指令（或取样）各提一个，写成代码，在 `ledger temp` 上回放开发期与留出期。这样不需要代理、不需要照做率的假设，也没有次序混淆。按本文量到的离散度（NOVEL 0.818，REWORK 0.335）并假设两组误差独立，以 80% 功效认出每个提议 0.20 的留出期夏普差约需 154 对，0.10 约需 614 对。规则 A 的 δ 是每条线推荐的 U，不是每个提议的夏普，换算要在那次预注册里先定。

### 执行

- 读数据后改过一处脚本：`measure.py` 的 `r["control_trial_id"]` 改为 `r.get("control_trial_id")`。dolt 的 JSON 不写空值列，原写法在算出任何读数前就报错。新 sha256 `5aea0e0a0a4fbd423c7d5e6f539bdf690a8d412b5d713e53a7e6bc9ce7717652`。其余冻结文件没有改。
- 数据只读，没有碰现行账本，没有读凭据，没有调用模型。
- 全部脚本与输出在 `/tmp/bold2-5160-20261223/`：`out/main.txt`（正式运行）、`out/measure.txt`、`out/recheck.txt`、`out/holdout.txt`、`out/post_direct.txt`、`out/post_reversion.txt`、`out/power*.txt`、`post/`。

<details>
<summary>sim.py</summary>

```python
"""Rule A simulation of two proposal rules: D (bold directive) and S (cross-lineage sampling). The model only; reads nothing."""
import math
import numpy as np
from numba import njit
ND, KM, TM = 27, 5, 80
SE_H, SE_V = math.sqrt(365 / 730), 1.0
NAMES = ["m", "s", "mu_n", "tau_n", "mu_r", "tau_r", "beta", "rho_x", "r_n", "r_r", "lam_n", "lam_r", "D", "s_w", "rho_m", "eps"]
LO = np.array([-2.0, 0.0, -1.0, 0.0, -1.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, -0.5, 0.0, 0.0, 0.0])
HI = np.array([1.5, 1.5, 0.5, 1.2, 0.5, 1.2, 0.5, 1.0, 1.0, 1.0, 1.0, 1.0, 1.5, 1.0, 1.0, 0.10])
STATS = ["raise N early", "raise N late", "raise R early", "raise R late", "dN q10", "dN q50", "dN q90", "dR q10", "dR q50", "dR q90",
         "hN median", "hN q90-q10", "hR median", "hR q90-q10", "slope h on d", "start mean", "start sd", "best mean", "best sd",
         "hold of best mean", "hold of best sd", "same-duty correlation", "dN median late-early", "lines with a pass"]
NS = len(STATS)


@njit(cache=True)
def ppf(p):                                   # Acklam's normal quantile
    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00)
    if p > 0.97575: return -ppf(1 - p)
    if p < 0.02425:
        q = math.sqrt(-2 * math.log(p)); return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5; r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


@njit(cache=True)
def sr0(n, var):                              # report.measures.deflated_sharpe_of's floor; DSR >= 0.5 iff Sharpe >= floor
    if n <= 1: return 0.0
    g = 0.5772156649015329
    return max(0.0, math.sqrt(var) * ((1 - g) * ppf(1 - 1 / n) + g * ppf(1 - 1 / (n * math.e))))


@njit(cache=True)
def line(th, T, sed, pi, ncum, kcum, psi, arm, c, z0, eps0, dut, u, zs, sc, ze, zo, v, w, o, lab, par, dty, decay_w):
    """One line. Fills v, w (true), o (readings dev/holdout/veto), lab (true type), par, dty (first untouched duty changed, else -1)."""
    mu_n, tau_n, mu_r, tau_r, beta, rho_x, r_n, r_r, lam_n, lam_r = th[2], th[3], th[4], th[5], th[6], th[7], th[8], th[9], th[10], th[11]
    se = (sed, SE_H, SE_V); e = np.empty((T + 1, 3)); touched = np.zeros(ND, np.bool_); left = ND
    v[0] = th[0] + th[1] * z0[0]; w[0] = decay_w * v[0] - th[12] + th[13] * z0[1]
    for j in range(3): e[0, j] = eps0[j]; o[0, j] = (v[0] if j == 0 else w[0]) + se[j] * e[0, j]
    best = 0; a, b = math.sqrt(rho_x), math.sqrt(1 - rho_x); h = math.sqrt(0.5)
    for t in range(1, T + 1):
        base = u[t, 0] < pi[t] and left > 0; push = arm > 0 and left > 0 and u[t, 1] < c
        novel = base or push; n = 0; eff = 0.0; rk = 0.0; dty[t] = -1
        if novel and arm == 2 and push:       # S: the better-looking of two untouched duties seen in other lines
            i1 = int(u[t, 3] * left); i2 = int(u[t, 4] * (left - 1)) if left > 1 else 0
            if left > 1 and i2 >= i1: i2 += 1
            got = -1; top = -1e9; q = 0
            for i in range(ND):
                if touched[i]: continue
                if q == i1 or q == i2:
                    seen = tau_n * (a * dut[i, 0] + b * dut[i, 2]) + sed * math.sqrt(2 * (1 - r_n)) * dut[i, 3]
                    if seen > top: top = seen; got = i
                q += 1
            touched[got] = True; left -= 1; n = 1; dty[t] = got
            eff = a * dut[got, 0] + b * dut[got, 1]; rk = beta * (got / (ND - 1) - 0.5)
        elif novel:                           # the author's own order of untouched duties
            want = 1
            while want < 4 and u[t, 2] > ncum[want - 1]: want += 1
            for i in range(ND):
                if touched[i]: continue
                touched[i] = True; left -= 1; n += 1; eff += a * dut[i, 0] + b * dut[i, 1]; rk += beta * (i / (ND - 1) - 0.5)
                if n == 1: dty[t] = i
                if n == want or left == 0: break
            eff /= math.sqrt(n); rk /= n
        p = best if u[t, 5] < psi else int(u[t, 6] * t)
        k = 1
        while k < KM and u[t, 7] > kcum[k - 1]: k += 1
        r = r_n if novel else r_r; rr = math.sqrt(1 - r * r); o[t, 0] = -1e9
        for i in range(k):
            if novel: d = mu_n + rk + tau_n * sc[t] * (h * eff + h * zs[t, i + 1]); lam = lam_n
            else: d = mu_r + tau_r * sc[t] * (h * zs[t, 0] + h * zs[t, i + 1]); lam = lam_r
            e0 = r * e[p, 0] + rr * ze[t, i]; x = v[p] + d + sed * e0
            if x > o[t, 0]:
                o[t, 0] = x; v[t] = v[p] + d; w[t] = w[p] + lam * d; e[t, 0] = e0
        for j in range(1, 3): e[t, j] = r * e[p, j] + rr * zo[t, j]; o[t, j] = w[t] + se[j] * e[t, j]
        lab[t] = novel; par[t] = p
        if o[t, 0] > o[best, 0]: best = t


@njit(cache=True)
def draw(T):
    z0 = np.random.standard_normal(2); dut = np.random.standard_normal((ND, 4)); u = np.random.random((T + 1, 8))
    zs = np.random.standard_normal((T + 1, KM + 1)); ze = np.random.standard_normal((T + 1, KM)); zo = np.random.standard_normal((T + 1, 3))
    sc = np.empty(T + 1)
    for t in range(T + 1): sc[t] = math.sqrt(0.5) / math.sqrt(np.random.gamma(2.0, 2.0) / 4)      # Student t4, unit variance
    return z0, dut, u, zs, ze, zo, sc


@njit(cache=True)
def recommend(T, o, w, h_dev, veto):
    m = 0.0
    for t in range(T + 1): m += o[t, 1]
    m /= T + 1; s = 0.0
    for t in range(T + 1): s += (o[t, 1] - m) ** 2
    h = sr0(T + 1, s / T); got = -1
    for t in range(T + 1):
        if o[t, 0] >= h_dev and o[t, 1] >= h and o[t, 2] >= veto and (got < 0 or o[t, 0] > o[got, 0]): got = t
    return got


@njit(cache=True)
def q(x, n, p):
    if n < 3: return np.nan
    y = np.sort(x[:n]); k = p * (n - 1); i = int(k); return y[i] if i + 1 >= n else y[i] + (k - i) * (y[i + 1] - y[i])


@njit(cache=True)
def summary(nl, ln, rk, lab, d, up, hd, duty, start, best, hbest, npass):
    """The calibration statistics of one ledger; the same function reads the real and the simulated ledger. nan = absent."""
    N = len(ln); s = np.full(NS, np.nan); buf = np.empty(N)
    for lb in range(2):
        for late in range(2):
            a = 0; b = 0.0
            for i in range(N):
                if lab[i] == 1 - lb and (rk[i] > 8) == (late == 1): a += 1; b += up[i]
            if a: s[2 * lb + late] = b / a
        a = 0
        for i in range(N):
            if lab[i] == 1 - lb and not np.isnan(d[i]): buf[a] = d[i]; a += 1
        for j, p in enumerate((0.1, 0.5, 0.9)): s[4 + 3 * lb + j] = q(buf, a, p)
        a = 0
        for i in range(N):
            if lab[i] == 1 - lb and not np.isnan(hd[i]): buf[a] = hd[i]; a += 1
        s[10 + 2 * lb] = q(buf, a, 0.5); s[11 + 2 * lb] = q(buf, a, 0.9) - q(buf, a, 0.1)
    n = 0; sx = sy = sxx = sxy = 0.0
    for i in range(N):
        if np.isnan(d[i]) or np.isnan(hd[i]): continue
        x = min(1.5, max(-1.5, d[i])); y = min(1.5, max(-1.5, hd[i])); n += 1; sx += x; sy += y; sxx += x * x; sxy += x * y
    if n > 2 and sxx - sx * sx / n > 0: s[14] = (sxy - sx * sy / n) / (sxx - sx * sx / n)
    for j, v in ((15, start), (17, best), (19, hbest)):
        g = v[~np.isnan(v)]
        if len(g) > 1: s[j] = g.mean(); s[j + 1] = math.sqrt(((g - g.mean()) ** 2).sum() / (len(g) - 1))
    n = 0; m = 0.0; vv = 0.0
    for i in range(N):
        if duty[i] >= 0 and not np.isnan(d[i]): n += 1; x = min(1.5, max(-1.5, d[i])); m += x; vv += x * x
    if n > 2:
        m /= n; vv = vv / n - m * m; S = np.zeros(ND); S2 = np.zeros(ND); C = np.zeros(ND)
        for i in range(N):
            if duty[i] >= 0 and not np.isnan(d[i]): x = min(1.5, max(-1.5, d[i])) - m; S[duty[i]] += x; S2[duty[i]] += x * x; C[duty[i]] += 1
        den = (C * C - C).sum()
        if den > 0 and vv > 0: s[21] = (S * S - S2).sum() / den / vv
    a = 0
    for i in range(N):
        if lab[i] == 1 and rk[i] <= 8 and not np.isnan(d[i]): buf[a] = d[i]; a += 1
    e = q(buf, a, 0.5); a = 0
    for i in range(N):
        if lab[i] == 1 and rk[i] > 8 and not np.isnan(d[i]): buf[a] = d[i]; a += 1
    s[22] = q(buf, a, 0.5) - e; s[23] = npass
    return s


@njit(cache=True)
def truepi(pobs, eps):
    out = np.empty(TM + 1)
    for t in range(TM + 1):
        j = 0 if t <= 4 else 1 if t <= 8 else 2 if t <= 16 else 3
        out[t] = min(1.0, max(0.0, (pobs[j] - eps) / (1 - 2 * eps)))
    return out


@njit(cache=True)
def pool(R, seed, Ts):
    """The random numbers of R simulated ledgers, drawn once and shared by every parameter vector."""
    np.random.seed(seed); L = len(Ts); n = R * L; m = Ts.max() + 1
    z0 = np.empty((n, 2)); dut = np.empty((n, ND, 4)); u = np.empty((n, m, 8)); zs = np.empty((n, m, KM + 1)); ze = np.empty((n, m, KM)); zo = np.empty((n, m, 3)); sc = np.empty((n, m))
    perm = np.empty((n, ND), np.int64); M = np.empty((n, 3)); el = np.empty((n, 3)); uh = np.empty((n, m, 2))
    for r in range(R):
        shared = np.random.standard_normal(ND); mk = np.random.standard_normal(3)
        for l in range(L):
            i = r * L + l; z0[i], dut[i], u[i], zs[i], ze[i], zo[i], sc[i] = draw(m - 1)
            perm[i] = np.random.permutation(ND); M[i] = mk; el[i] = np.random.standard_normal(3); uh[i] = np.random.random((m, 2))
            for k in range(ND): dut[i, k, 0] = shared[perm[i, k]]
    return z0, dut, u, zs, ze, zo, sc, perm, M, el, uh


@njit(cache=True)
def ledgers(th, R, Z, Ts, seds, hcov, pobs, ncum, kcum, psi, h_dev):
    """R simulated ledgers under the current process: their calibration statistics. Z = pool(R, seed, Ts)."""
    z0, dut, u, zs, ze, zo, sc, perm, M, el, uh = Z
    L = len(Ts); N = Ts.sum(); out = np.empty((R, NS)); pi = truepi(pobs, th[15]); rm = th[14]
    v = np.empty(TM + 1); w = np.empty(TM + 1); o = np.empty((TM + 1, 3)); lab = np.empty(TM + 1, np.int64); par = np.empty(TM + 1, np.int64); dty = np.empty(TM + 1, np.int64)
    ln = np.empty(N, np.int64); rk = np.empty(N, np.int64); lb = np.empty(N, np.int64); d = np.empty(N); up = np.empty(N); hd = np.empty(N); du = np.empty(N, np.int64)
    st = np.empty(L); be = np.empty(L); hb = np.empty(L)
    for r in range(R):
        hd[:] = np.nan; du[:] = -1; hb[:] = np.nan; npass = 0; i = 0
        for l in range(L):
            T = Ts[l]; g = r * L + l; e0 = math.sqrt(rm) * M[g] + math.sqrt(1 - rm) * el[g]
            line(th, T, seds[l], pi, ncum, kcum, psi, 0, 0.0, z0[g], e0, dut[g], u[g], zs[g], sc[g], ze[g], zo[g], v, w, o, lab, par, dty, 1.0)
            has = uh[g, :, 0] < hcov[l]; has[0] = hcov[l] > 0; mx = o[0, 0]; bh = -1; n = 0; m = 0.0; m2 = 0.0
            for t in range(T + 1):
                if has[t]:
                    n += 1; m += o[t, 1]; m2 += o[t, 1] ** 2
                    if bh < 0 or o[t, 0] > o[bh, 0]: bh = t
            if n > 1:
                h = sr0(n, max(0.0, (m2 - m * m / n) / (n - 1))); ok = False
                for t in range(T + 1): ok = ok or (has[t] and o[t, 0] >= h_dev and o[t, 1] >= h)
                npass += ok; hb[l] = o[bh, 1]
            for t in range(1, T + 1):
                ln[i] = l; rk[i] = t; lb[i] = 1 - lab[t] if uh[g, t, 1] < th[15] else lab[t]; d[i] = o[t, 0] - o[par[t], 0]; up[i] = o[t, 0] > mx; mx = max(mx, o[t, 0])
                if has[t] and has[par[t]]: hd[i] = o[t, 1] - o[par[t], 1]
                if dty[t] >= 0 and lb[i] == 1: du[i] = perm[g, dty[t]]
                i += 1
            st[l] = o[0, 0]; be[l] = mx
        out[r] = summary(L, ln, rk, lb, d, up, hd, du, st, be, hb, float(npass))
    return out


@njit(cache=True)
def compare(th, nl, seed, Ts, sed, pobs, ncum, kcum, psi, h_dev, vol, cs, edge, decay):
    """nl lines, every arm on the same random numbers: (current; D and S at each c) x (U, P, recommended, noise recommended,
    out-of-sample Sharpe <= 0 recommended). edge = nan: the calibrated population; else a cell with that starting Sharpe."""
    np.random.seed(seed); A = 1 + 2 * len(cs); out = np.zeros((nl, A, 5)); th = th.copy(); kd = 1.0
    if not np.isnan(edge):
        th[0] = edge; th[1] = 0.0; th[12] = 0.0; th[13] = 0.0; th[10] = th[11] = kd = decay
        if edge == 0: th[2] = th[3] = th[4] = th[5] = th[6] = 0.0
    pi = truepi(pobs, th[15]); v = np.empty(TM + 1); w = np.empty(TM + 1); o = np.empty((TM + 1, 3)); lab = np.empty(TM + 1, np.int64); par = np.empty(TM + 1, np.int64); dty = np.empty(TM + 1, np.int64)
    nov = np.zeros(A); tot = 0
    for i in range(nl):
        T = Ts[i % len(Ts)]; z0, dut, u, zs, ze, zo, sc = draw(T); e0 = np.random.standard_normal(3); tot += T
        for a in range(A):
            arm = 0 if a == 0 else 1 if a <= len(cs) else 2; c = 0.0 if a == 0 else cs[(a - 1) % len(cs)]
            line(th, T, sed, pi, ncum, kcum, psi, arm, c, z0, e0, dut, u, zs, sc, ze, zo, v, w, o, lab, par, dty, kd)
            for t in range(1, T + 1): nov[a] += lab[t]
            g = recommend(T, o, w, h_dev, vol / 2)       # compound annual return >= 0 iff Sharpe >= vol/2
            if g >= 0:
                out[i, a, 0] = w[g] - 0.5; out[i, a, 1] = w[g] >= 1; out[i, a, 2] = 1; out[i, a, 3] = w[g] == 0; out[i, a, 4] = w[g] <= 0
    return out, nov / tot
```

</details>

<details>
<summary>fit.py</summary>

```python
"""Calibration: posterior over the 16 free parameters by synthetic likelihood (uniform prior box), adaptive Metropolis."""
import numpy as np
from sim import *
FLOOR = np.full(NS, 1e-4); FLOOR[-1] = 0.02        # a statistic that never varies in 150 ledgers must not rule a vector out alone
POOL = {}


def draws(R, seed, Ts):
    k = (R, seed, tuple(Ts))
    if k not in POOL: POOL[k] = pool(R, seed, Ts)
    return POOL[k]


def loglik(th, obs, S, R=150, seed=1):
    x = ledgers(th, R, draws(R, seed, S[0]), *S); m = np.nanmean(x, 0); x = np.where(np.isnan(x), m, x)
    if np.isnan(m).any(): return -1e9
    use = ~np.isnan(obs); c = np.cov(x[:, use].T); sd2 = np.diag(c).copy(); c = 0.9 * c + 0.1 * np.diag(sd2) + np.diag(FLOOR[use])
    d = obs[use] - m[use]; return float(-0.5 * d @ np.linalg.solve(c, d) - 0.5 * np.linalg.slogdet(c)[1])


def chain(a):
    obs, S, n, seed, inits = a; rng = np.random.default_rng(seed); D = len(LO); w = HI - LO
    xs = rng.random((inits, D)); ls = [loglik(LO + w * x, obs, S) for x in xs]; x = xs[int(np.argmax(ls))]; l = max(ls)
    C = np.eye(D) * 0.01; lam = 2.38 ** 2 / D; out = np.empty((n, D)); ll = np.empty(n)
    for i in range(n):
        y = x + (rng.multivariate_normal(np.zeros(D), lam * C) if rng.random() < 0.8 else 0.05 * rng.standard_normal(D) * (rng.random(D) < 0.25))
        y = np.abs(y); y = 1 - np.abs(1 - y)                        # reflect at the box
        if (y >= 0).all():
            k = loglik(LO + w * y, obs, S); acc = np.log(rng.random()) < k - l
            if acc: x, l = y, k
            if i < n // 2: lam *= np.exp((float(acc) - 0.25) / np.sqrt(i + 1))
        out[i] = x; ll[i] = l
        if 100 <= i < n // 2 and i % 50 == 0: C = np.cov(out[i // 3:i].T) + 1e-5 * np.eye(D)
    return LO + w * out[n // 2:], ll[n // 2:]


def rhat(ch):
    ch = np.array(ch); n = ch.shape[1]; W = ch.var(1, ddof=1).mean(0); B = n * ch.mean(1).var(0, ddof=1)
    return np.sqrt(((n - 1) / n * W + B / n) / W)


def fits(th, obs, S, R=400, seed=2):
    """Joint predictive p: share of simulated ledgers at least as far from their mean as the real one (Mahalanobis)."""
    x = ledgers(th, R, draws(R, seed, S[0]), *S); m = np.nanmean(x, 0); x = np.where(np.isnan(x), m, x); use = ~np.isnan(obs)
    c = np.cov(x[:, use].T) + np.diag(FLOOR[use]); I = np.linalg.inv(c); d = x[:, use] - m[use]; e = obs[use] - m[use]
    return float((np.einsum("ij,jk,ik->i", d, I, d) >= e @ I @ e).mean()), m, x.std(0)
```

</details>

<details>
<summary>judge.py</summary>

```python
"""Rule A on a set of calibrated parameter vectors: population, cells, verdict (preregistration section 6)."""
import numpy as np
from sim import *
DELTA, CS = 0.02, np.array([0.25, 0.5, 1.0])
CELLS = [(e, d, v) for e in (0.0, 1.0, 2.0) for d in (1.0, 0.6, 0.3) for v in (0.20, 0.50)]
ARMS = [("D", c) for c in CS] + [("S", c) for c in CS]


def means(args):
    """Per-vector mean of (each arm - current) in U and P, and every arm's five means."""
    th, i, nl, st, edge, decay, vol = args; Ts, sed, pobs, ncum, kcum, psi, h_dev, v0 = st
    o, nov = compare(th, nl, 1000 + i, Ts, sed, pobs, ncum, kcum, psi, h_dev, v0 if vol is None else vol, CS, edge, decay)
    m = o.mean(0); return (m[1:] - m[:1])[:, :2], m, nov


def stack(vec, st, nl, cell=None, pmap=map, base=0):
    e, d, v = cell or (np.nan, 1.0, None); r = list(pmap(means, [(t, base + i, nl, st, e, d, v) for i, t in enumerate(vec)]))
    return np.array([x[0] for x in r]), np.array([x[1] for x in r]), np.array([x[2] for x in r])


def ci(x): m, h = x.mean(0), 1.96 * x.std(0, ddof=1) / np.sqrt(len(x)); return m, m - h, m + h


def judge(vec, st, nl=4000, nc=200, pmap=map):
    pop, lev, nov = stack(vec, st, nl, pmap=pmap); cells = [stack(vec, st, nc, c, pmap, 10 ** 6 * (k + 1))[0] for k, c in enumerate(CELLS)]; cq = np.array([np.quantile(x, 0.975, axis=0) for x in cells])
    m, lo, hi = ci(pop); ql, qh = np.quantile(pop, [0.025, 0.975], axis=0); cc = np.array([ci(x) for x in cells])   # cell x (m,lo,hi) x arm x (U,P)
    out = []
    for a, (rule, c) in enumerate(ARMS):
        r1 = lo[a, 0] > 0 and m[a, 1] >= 0 and lo[a, 1] >= -DELTA
        r2 = (cc[:, 1, a] >= -DELTA).all()
        excluded = qh[a, 0] < DELTA
        loss = (qh[a] < -DELTA).any() or (cq[:, a] < -DELTA).any()   # a loss 14 lines are enough to confirm
        history = ql[a, 0] > 0                           # the gain also holds over what 14 lines leave open
        v = "PASS" if r1 and r2 and history else "INCONCLUSIVE" if r1 and r2 else "FAIL" if excluded or loss else "INCONCLUSIVE"
        out.append(dict(rule=rule, c=float(c), dU=[m[a, 0], lo[a, 0], hi[a, 0]], dP=[m[a, 1], lo[a, 1], hi[a, 1]], dU_vectors=[ql[a, 0], qh[a, 0]], share_up=float((pop[:, a, 0] > 0).mean()),
                        rule1=bool(r1), rule2=bool(r2), history=bool(history), excluded=bool(excluded), loss=bool(loss), worst_cell_U=[float(cc[:, 1, a, 0].min()), CELLS[int(cc[:, 1, a, 0].argmin())]],
                        worst_cell_P=[float(cc[:, 1, a, 1].min()), CELLS[int(cc[:, 1, a, 1].argmin())]], verdict=v))
    final = {}
    for rule in "DS":
        s = {x["verdict"] for x in out if x["rule"] == rule}; final[rule] = s.pop() if len(s) == 1 else "INCONCLUSIVE"
    return final, out, dict(levels=lev.mean(0), novel=nov.mean(0), cells=cc, pop=pop)
```

</details>

<details>
<summary>measure.py</summary>

```python
"""Ledger -> structure constants and the 24 calibration statistics. usage: measure.py DATA_DIR OUT.npz (first run after the preregistration is pushed)"""
import collections, glob, json, sys
import numpy as np
from gate_first import load, sharpe
from sim import *
DUTIES = "A1 A2 A3 B1 B2 B3 C1 C2 D1 D2 E1 E2 E3 E4 F1 F2 F3 F4 F5 G1 G2 G3 H1 H2 H3 I1 I2".split()
cases, extra = [], {}
for f in sorted(glob.glob(f"{sys.argv[1]}/v*.json")):
    d = json.load(open(f)); cs = [c for c in load(d)[0] if c["ok"]]; g = d["gen"]
    ret, ho = collections.defaultdict(list), collections.defaultdict(list); hs = {}
    for r in d["ret"]: ret[r["trial_id"]].append(float(r["x"]))
    for r in d["holdout"]: ho[r["trial_id"]].append(float(r["x"])); hs[r["trial_id"]] = (r["line_id"], r["source_sha256"])
    hold = {}
    for t in sorted(ho):
        s = sharpe(ho[t])
        if s is not None: hold.setdefault(hs[t], s)
    tr = {t["trial_id"]: t for t in d["trial"]}; ctl = {r["registration_id"]: r["control_trial_id"] for r in d["registration"]}
    for c in cs:
        t = tr[c["top"]]; dev_ok = str(t["trade_end"])[:10] <= "2024-10-01"       # the holdout must lie after the development days
        k = ctl[c["reg"]]; x = ret[c["top"]]
        c |= dict(days=len(x), vol=float(np.std(x) * np.sqrt(365)), ho=hold.get((c["line_id"], t["source_sha256"])) if dev_ok else None, H=c["H"] if dev_ok else None,
                  ctl_sr=sharpe(ret[k]) if k in ret else None)
    cases += cs
lines = sorted({c["line"] for c in cases}); by = {l: sorted((c for c in cases if c["line"] == l), key=lambda c: c["reg"]) for l in lines}
ln, rk, lab, dd, up, hd, du, st, be, hb, Ts, sed, hcov = [], [], [], [], [], [], [], [], [], [], [], [], []; npass = 0; psi = []
nan = lambda x: np.nan if x is None else float(x)
for i, l in enumerate(lines):
    g = by[l]; Ts.append(len(g)); sed.append(np.sqrt(365 / np.median([c["days"] for c in g]))); has = [c for c in g if c["ho"] is not None]; hcov.append(len(has) / len(g))
    st.append(g[0]["best_before"]); be.append(max([c["best_case"] for c in g] + [g[0]["best_before"]]))
    if len(has) > 1:
        v = np.array([c["ho"] for c in has]); h = sr0(len(v), float(v.var(ddof=1))); npass += any(c["best_case"] >= 1.38 and c["ho"] >= h for c in has); hb.append(max(has, key=lambda c: c["best_case"])["ho"])
    else: hb.append(np.nan)
    for r, c in enumerate(g, 1):
        ln.append(i); rk.append(r); lab.append(c["novel"]); dd.append(nan(c["gain_over_control"])); up.append(c["R"]); hd.append(nan(c["H"]))
        new = [DUTIES.index(x.split(" ")[0]) for x in c["new"] if x.split(" ")[0] in DUTIES]; du.append(new[0] if new else -1)
        if c["ctl_sr"] is not None: psi.append(c["ctl_sr"] >= c["best_before"] - 1e-9)
A = lambda x, t=float: np.array(x, dtype=t); lab, rk = A(lab, np.int64), A(rk, np.int64)
pobs = A([lab[(rk > a) & (rk <= b)].mean() for a, b in ((0, 4), (4, 8), (8, 16), (16, 999))])
nn = A([min(4, len(c["new"])) for c in cases if c["novel"]]); kk = A([min(KM, c["points"]) for c in cases])
obs = summary(len(lines), A(ln, np.int64), rk, lab, A(dd), A(up), A(hd), A(du, np.int64), A(st), A(be), A(hb), float(npass))
out = dict(Ts=np.minimum(A(Ts, np.int64), TM), sed=A(sed), hcov=A(hcov), pobs=pobs, ncum=A([(nn <= j).mean() for j in (1, 2, 3, 4)]), kcum=A([(kk <= j).mean() for j in range(1, KM + 1)]),
           psi=float(np.mean(psi)), vol=float(np.median([c["vol"] for c in cases])), obs=obs)
np.savez(sys.argv[2], **out); print(len(cases), "cases", len(lines), "lines"); print({k: np.round(v, 3).tolist() for k, v in out.items() if k != "obs"})
for n, v in zip(STATS, obs): print(f"{n:26s}{v:8.3f}")
```

</details>

<details>
<summary>main.py</summary>

```python
"""Calibrate to the real ledger, check the fit, judge. Posterior code is power.py's own. usage: main.py DATA.npz OUT.npz | main.py DATA.npz direct"""
import json, sys
from multiprocessing import Pool
import power
from fit import *; from judge import *
SEEDS, KEEP, OUT, H = [5160, 5161, 5162, 5163, 5164], 1000, 80, 1.38

def shard(a):
    S, k, n = a; V = np.random.default_rng(700 + k).random((n, len(LO))); Z = draws(60, 1, S[0]); M = np.empty((n, NS)); C = np.empty((n, NS, NS), np.float32)
    for i in range(n):
        x = ledgers(LO + (HI - LO) * V[i], 60, Z, *S); m = np.nanmean(x, 0); x = np.where(np.isnan(x), m, x); M[i] = m; C[i] = np.cov(x.T) + np.diag(FLOOR)
    np.savez(f"../out/bankreal_{k}.npz", V=V, M=M, C=C)

def post(a): obs, S, seed, keep = a; power.S = S; power.MULT = "real"; return power.posterior(obs, power.train(), seed, steps=10000, nch=60, keep=keep, out=OUT)
def fitp(a): return fits(*a)

if __name__ == "__main__":
    z = np.load(sys.argv[1]); obs = z["obs"]; S = (z["Ts"], z["sed"], z["hcov"], z["pobs"], z["ncum"], z["kcum"], float(z["psi"]), H)
    st = (z["Ts"], float(np.median(z["sed"])), z["pobs"], z["ncum"], z["kcum"], float(z["psi"]), H, float(z["vol"]))
    with Pool(5) as pool:
        if sys.argv[2] == "direct":                                      # cross-check only: Metropolis on the exact likelihood, no emulator
            r = pool.map(chain, [(obs, S, 4000, s, 150) for s in SEEDS], 1); print("R-hat", dict(zip(NAMES, rhat([x[0] for x in r]).round(2)))); v = np.concatenate([x[0] for x in r])
            print("parameters 10/50/90%", {n: np.quantile(v[:, i], [.1, .5, .9]).round(2).tolist() for i, n in enumerate(NAMES)}); m, lo, hi = ci(stack(v[::25], st, 4000, pmap=pool.map)[0]); print("dU", m[:, 0].round(4), "dP", m[:, 1].round(4)); sys.exit()
        pool.map(shard, [(S, k, 4000) for k in range(5)], 1); power.S, power.MULT = S, "real"; power.train(1000)
        for keep in (KEEP, 4 * KEEP):                                    # more exact evaluations only when the effective sample is short
            r = pool.map(post, [(obs, S, s, keep) for s in SEEDS], 1); ess = sum(x[1] for x in r); print("effective sample", round(ess), "of", keep * len(SEEDS), flush=True)
            if ess >= 200: break
        vec = np.concatenate([x[0] for x in r]); q = pool.map(fitp, [(v, obs, S) for v in vec]); p = np.array([x[0] for x in q]); ok = p >= 0.05; print("accepted", ok.sum(), "of", len(vec), "| median p", np.median(p).round(3))
        m = np.array([x[1] for x in q]); s = np.array([x[2] for x in q])
        for j, n in enumerate(STATS): print(f"  {n:26s} ledger {obs[j]:7.3f}  simulated {m[:, j].mean():7.3f}  sd of one ledger {s[:, j].mean():6.3f}")
        if ess < 200 or ok.mean() < 0.5: print("NOT CALIBRATED -> INCONCLUSIVE"); sys.exit()
        vec = vec[ok]; f, o, x = judge(vec, st, pmap=pool.map)
    print("parameters 10/50/90%", {n: np.quantile(vec[:, i], [.1, .5, .9]).round(2).tolist() for i, n in enumerate(NAMES)}); g = np.repeat(SEEDS, OUT)[ok]
    print("dU at c = 1 by seed (D, S)", {int(s): x["pop"][g == s][:, [2, 5], 0].mean(0).round(4).tolist() for s in SEEDS}); print("VERDICT", f)
    for r in o: print(json.dumps(json.loads(json.dumps(r, default=float), parse_float=lambda v: round(float(v), 4))))
    print("levels (U, P, recommended, noise recommended, out-of-sample Sharpe <= 0), current then arms\n", x["levels"].round(4), "\nshare of proposals on a new duty", x["novel"].round(3))
    c = x["cells"]; print("cells: edge decay vol | dU D(1) [lo hi] | dP D(1) | dU S(1) | dP S(1)")
    for k, cell in enumerate(CELLS): print("  ", cell, *("%.3f [%.3f, %.3f]" % tuple(c[k, :, a, y]) for a in (2, 5) for y in (0, 1)))
    lowx = vec[:, NAMES.index("rho_x")] < 0.1; print("S at c = 1 where rho_x < 0.1:", x["pop"][lowx][:, 5, 0].mean().round(4) if lowx.any() else None, int(lowx.sum()))
    np.savez(sys.argv[2], vec=vec, pop=x["pop"], cells=c, levels=x["levels"], novel=x["novel"], obs=obs)
```

</details>

<details>
<summary>power.py</summary>

```python
"""Before any data: false PASS/FAIL and power on ledgers simulated from known worlds. Same model, statistics, likelihood and judge as
main.py; the posterior is found with an emulator of the likelihood trained on bank.py and corrected by the exact likelihood
(importance resampling). usage: power.py check | power.py WORLD FIRST LAST"""
import sys
from fit import *; from judge import *; from scan import Ts, st
from bank import S, MULT
from worlds import WORLDS
D = len(LO); W = HI - LO; rf = np.random.default_rng(5); A1 = rf.normal(0, 0.5, (D, 900)); B1 = rf.uniform(-1, 1, 900); iu = np.triu_indices(D)

def feats(V): X = 2 * V - 1; return np.concatenate([np.ones((len(X), 1)), X, X[:, iu[0]] * X[:, iu[1]], np.tanh(X @ A1 + B1)], 1)

def train(hold=0):
    b = [np.load(f"../out/bank{MULT}_{k}.npz") for k in range(5)]; V, M, C = (np.concatenate([x[k] for x in b]) for k in "VMC"); ok = ~np.isnan(M).any(1); V, M, C = V[ok], M[ok], C[ok]
    sd = np.sqrt(np.einsum("ijj->ij", C)) ; Y = np.concatenate([M, np.log(sd)], 1); n = len(V) - hold; F = feats(V[:n]); mu = Y[:n].mean(0); s = Y[:n].std(0) + 1e-9
    B = np.linalg.solve(F.T @ F + 1e-1 * np.eye(F.shape[1]), F.T @ ((Y[:n] - mu) / s)) * s
    if hold:
        E = feats(V[n:]) @ B + mu; print("emulator error of each mean, in sd of one ledger", (np.abs(E[:, :NS] - M[n:]) / sd[n:]).mean(0).round(2))
    return B, mu, V, C, sd

def posterior(obs, em, seed, steps=6000, nch=40, keep=300, out=100):
    B, mu, V, C, sd = em; rng = np.random.default_rng(seed); use = ~np.isnan(obs); nu = use.sum()
    pred = lambda V: (lambda Y: (Y[:, :NS][:, use], np.exp(Y[:, NS:])[:, use]))(feats(V) @ B + mu)
    def ll(V, P, ld): m, s = pred(V); e = (obs[use] - m) / s; return -0.5 * np.einsum("ij,jk,ik->i", e, P, e) - np.log(s).sum(1) - 0.5 * ld
    R = np.eye(nu)
    for _ in range(2):
        top = np.argsort(-ll(V, np.linalg.inv(R), 0.0))[:200]; R = 0.9 * np.mean([(C[i] / np.outer(sd[i], sd[i]))[np.ix_(use, use)] for i in top], 0) + 0.1 * np.eye(nu)
    P = np.linalg.inv(R); ld = np.linalg.slogdet(R)[1]; x = V[top[:nch]].copy(); l = ll(x, P, ld); got = []
    for i in range(steps):                                           # differential evolution MCMC
        a, b = rng.integers(0, nch, (2, nch)); g = np.where(rng.random((nch, 1)) < 0.1, 1.0, 2.38 / np.sqrt(2 * D)); mask = rng.random((nch, D)) < (0.5 if i % 2 else 1.0)
        y = x + mask * (g * (x[a] - x[b]) + 0.01 * rng.standard_normal((nch, D))); y = np.abs(y); y = 1 - np.abs(1 - y); bad = (y < 0).any(1); y[bad] = x[bad]
        k = ll(y, P, ld); acc = np.log(rng.random(nch)) < k - l; x[acc] = y[acc]; l[acc] = k[acc]
        if i >= steps // 2 and i % 50 == 0: got.append((x.copy(), l.copy()))
    X = np.concatenate([g[0] for g in got]); L = np.concatenate([g[1] for g in got]); j = rng.choice(len(X), keep, False)
    e = np.array([loglik(LO + W * v, obs, S) for v in X[j]]); w = e - L[j]; w = np.exp(np.minimum(w - np.median(w), 4.0)); w /= w.sum()
    return LO + W * X[rng.choice(j, out, True, w)], 1 / (w ** 2).sum()

def one(name, k, em):
    obs = ledgers(WORLDS[name], 1, pool(1, 90000 + k, S[0]), *S)[0]; vec, ess = posterior(obs, em, k); f, o, x = judge(vec, st, 1500, 100)
    return name, k, f["D"], f["S"], "ess", round(ess), [(q["rule"], q["c"], *(round(float(y), 3) for y in (q["dU"][0], *q["dU_vectors"], q["worst_cell_U"][0])), "".join(str(int(q[z])) for z in ("rule1", "rule2", "history", "excluded", "loss")), q["verdict"]) for q in o]

if __name__ == "__main__":
    if sys.argv[1] == "check":
        em = train(1000)
        import time
        for n in ("null", "delta"): t = time.process_time(); print(one(n, 0, em), round(time.process_time() - t, 1), "s")
    else:
        em = train()
        for k in range(int(sys.argv[2]), int(sys.argv[3])): print(one(sys.argv[1], k, em), flush=True)
```

</details>

