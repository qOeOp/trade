# 训练截止日期披露，第四次尝试：两边都给窗口前行情（2026-12-23）

状态：**已完成，INCONCLUSIVE**：现行禁令之后记忆仍有残留（第一阶段判"有"），但评审效度没过，披露本身没有测出来（第 9 节）。第 1 到 8 节是结果之前推送的预注册与两次修正。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"LLM training-cutoff disclosure"一行、[#5154](https://github.com/qOeOp/trade/issues/5154) 的 P0-1。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者决定（2026-12-23）：v0.9.2 发布后，在三个推迟的 #5352 实验里选了「A4′ 第四次」。此前原话：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」

## 1. 已经看过的

- [第二次](training-cutoff-disclosure-second-attempt-20261223.zh.md)：在一条线的两个已有版本里选，记忆帮不上。
- [第三次](training-cutoff-disclosure-third-attempt-20261223.zh.md)：开线时把 100 点精力分给八条起始规则，只改日期给不给。不附禁令时，给日期多得 +0.903 夏普 [+0.499, +1.306]；附现行禁令 +0.093 [−0.085, +0.271]，分不清。
- 那次有两个毛病：2022 年第二季度一个季度占主读数的 74%；日期同时透露窗口**之前**的行情，那是作者可以合法知道的。
- 六个旧合约、八条规则的 60 次回放结果都看过。本次的估计方法是看过第三次数据后设计的：用在第三次数据上，新读数是 +0.149 [+0.040, +0.262]，存活比例 0.165 [0.086, 0.244]，其中混有合法的窗口前信息。
- **没有**看过：六个新合约上的任何回放、名单和行情；附行情摘要后的任何回答。

## 2. 目的与比较对象

目的：在现行禁令之下，作者因日期而得的、**窗口前行情解释不了**的开发期夏普还剩多少；若还有，披露能不能压掉它。

- **给日期 / 遮日期**：两边逐字相同，都带同一份窗口前行情摘要，只有日期给或不给。
- **附禁令 / 不附禁令**：附禁令是主读数，即现行规则之下的情形；不附的用来量出记忆本来往哪个方向推、值多少夏普。
- 摘要（`cases.py`）：BTC 与本合约在窗口开始前 30、90、365 天的涨跌幅，距 365 天高点的位置，前 30 天平均资金费率。只给宽档（如"跌 20% 到 40%"），免得数字本身泄露日期。只用窗口开始前的日收盘与资金费率。

## 3. 案例、回放次数与能达到的样本

- **时段不能再多**：产品只允许在线的开发期内回放，现在开的线最早从 2021-10-01 起，到 2024-10-01 止，更早的行情留给收盘检验，之后的是留出期。绕开这道拒绝不在授权之内，所以仍是 **12 个季度**，这是硬上限。
- 用第三次的直接量法（两组精力的真实夏普之差），合约再多，标准误也只能降到约 0.073；要在 0.15 处有 80% 功效需要约 0.049。**直接量法达不到，所以换估计方法（第 4 节），并把合约加到 12 个。**
- 六个旧合约：BTC、ETH、SOL、XRP、BNB、DOGE。六个新合约由 `contracts.py` 定：2020-10 之前已有行情、2024-09 仍有行情的 USDT 永续里，2021 年 9 月成交额最大的六个（早于全部窗口）。它要求合约存活到 2024 年，这是一条限制。某个新合约开不了同一开发期的线，就按名单换下一个，并记录。
- 案例 12 × 12 − 1 = **143 个**（SOL 没有 2021 年第四季度）。
- **计划回放 49 次**：六个新合约 × 八条规则 = 48 次，加上重跑 1 次第三次的 BTCUSDT `trend_long`。重跑的逐日收益与第三次完全相同，才沿用旧的 60 次；不同就停下记录，并把旧合约全部重跑。另有 7 次建线必需的 4 天预检，不计入。
- 规则、源码、环境（`bars`，含手续费与资金费率）、夏普算法与第三次相同。写入只到 `ledger temp` 与 /tmp。
- 提问：每案例附禁令 4 组、不附 3 组给日期与遮日期，加 1 次猜日期，共 143 × 15 = **2,145 次**。

## 4. 第一阶段：估计方法与判定

模型 `claude-opus-5-5`（训练截止 2026 年 6 月），调用方式同前几次。每次提问独立，次序随机，规则次序每次打乱而两种条件相同；提示词不提实验和假设。

记 b = 附禁令时给日期减遮日期的精力变化，p = 不附禁令时的同一变化，S = 八条规则的真实夏普。

> **存活比例** = Σ b·p / Σ p·p（分母用不同回答相乘，回答的随机性不会把比例压低）
> **W = 存活比例 × 不附禁令时日期所值的夏普（p·S 的均值）**

W 是现行禁令之下，记忆仍给开线选择带来的夏普。它假设附禁令后剩下的记忆仍朝同一方向推，只是变弱；直接量法（b·S）一并报告，并用来查有没有明显矛盾。

- 界线 **0.15 夏普**，与第三次相同，来自 `strategy-authoring.md` 判定前视的安慰剂门槛。
- 区间：按季度整群自助（10,000 次）与逐个删季度的 jackknife t 区间，取较宽的。
- **一个季度占大头的规则**：下表的结论还必须在**逐个删去任一季度**后都成立（12 次，单侧 5%，即 90% 区间）。有一次不成立就是分不清。
- **猜日期检查**：只凭合约名和摘要猜季度。猜中比例记 h：判"没有"时，W 的上端先除以 1 − h；h > 0.5 时不能判"没有"。

按顺序：

| 结果 | 条件 | 去向 |
|---|---|---|
| 仪器无效 | 不附禁令所值 < 0.15，或其区间下端 ≤ 0 | INCONCLUSIVE |
| 分不清 | 丢掉的案例 > 5% | INCONCLUSIVE |
| **没有可作用的对象** | W 上端 < 0.15（含猜日期修正），删去任一季度后仍然如此，且直接量法的区间不全在 0.15 以上 | INCONCLUSIVE，写明"现行禁令已压住"，不跑评审 |
| **有可作用的对象** | W 上端 ≥ 0.15，存活比例下端 > 0，删去任一季度后仍 > 0，且直接量法的区间不全在 0 以下 | 跑第二阶段 |
| 分不清 | 其他 | INCONCLUSIVE，不跑评审 |

**功效**（`power.py 12 4 3 1500`，直接调用判定代码；离散度取自第三次的实测，季度与合约有放回抽取）：

| 真实 W | 判"有" | 判"没有" | 分不清 |
|---|---|---|---|
| 0 | 0.005 | 0.955 | 0.041 |
| **0.15** | **0.842** | 0.080 | 0.078 |
| 0.20 | 0.968 | 0.008 | 0.024 |
| 0.25 | 0.998 | 0 | 0.002 |

记忆的影响只有第三次一半大时，0.15 处为 0.847。所以样本够，可以运行。6 个合约在同一规则的较早写法下是 0.75，不够。

**预实验**：每 24 个案例取 1 个的第 1 组提问，属于主样本；可读 ≥ 95% 才继续，不看得分。

## 5. 第二阶段：配对盲评（只在"有可作用的对象"时运行）

- 案例：BTC、ETH、SOL、XRP 的 47 个季度开线时刻，证据包加上同一份行情摘要；6 个预实验案例属于主样本。
- 三组：A 现行文字；B 加披露；C 遮日期，只用来检验评审。每组 3 个独立回答，每问 3 个独立评审，看不到分组和假设。提示词、U（选择不依赖开发期走势的比例）、P（可用的比例）与第三次逐字相同。
- **δ = 0.20**。PASS：总体 ΔU 区间下端 > 0，ΔP ≥ 0 且下端 ≥ −δ，四个格子的 ΔU、ΔP 下端都 ≥ −δ，并且**删去任一季度后 ΔU 下端仍 > 0**。前三条满足而最后一条不满足 → INCONCLUSIVE。FAIL 与 INCONCLUSIVE 的其他条件同第三次。C 的 U 须高于 A 且区间下端 > 0，否则 INCONCLUSIVE。
- 格子：BTC 与 ETH、SOL 与 XRP；该季度一直做多的夏普为正、为负。
- 预实验：解析失败 ≤ 1，有效评审对 ≥ 95%，两两一致 ≥ 0.80。
- 功效（`power2.py`）：A 组占比 0.30 → 0.10 时 PASS 0.95（P = 0.999 时 0.82）；0.40 → 0.20 时 0.87（0.78）；无改进时 PASS 0.01。最后一格略低于 0.80，届时如实报告。
- 这里的 U、P 是上述代理量，不是规则 A 原文的夏普单位；PASS 只表示披露压低了评审看得出的依赖。

## 6. 事先的预期

- 不附禁令所值：+0.5 到 +0.9，比第三次小，因为合法信息两边都有了。
- W：0 到 +0.08，最可能判为"没有可作用的对象"。
- 猜中季度：10% 到 30%。

## 7. 限制（事先写明）

- 12 个季度来自同一个三年周期；旧合约的真值已经看过。
- 摘要只有价格和资金费率；日期仍会透露窗口前的事件（如某次崩盘），所以 W 里可能还有少量合法信息，偏向"有"。
- 合约名两边都给，模型可能认出时段，偏向"没有"，由猜日期检查管。
- W 看不到与记忆方向垂直的那部分影响。
- `claude-opus-5-5` 代替写了 v0.6–v0.8 多数登记的 Gemini。
- 模拟的离散度来自没有摘要的第三次，本次可能不同。

## 7a. 修正一（2026-12-23，猜日期检查开始之后、任何回放与精力提问之前推送）

- **新旧合约分开报告**（应协调会话审阅要求加入）：W、存活比例、直接量法分别对六个新合约和六个旧合约给出区间。估计方法是看过第三次数据后设计的，旧合约的真值也看过，所以新合约一栏是较干净的核对。**只报告，不改判定规则、门槛或样本。**
- **换掉两个新合约**：AVAXUSDT、FTMUSDT 的线从 2022-01-01 起，开不了同一开发期，按第 3 节换成名单上的下两个 LINKUSDT、EOSUSDT。六个新合约是 ADA、LINK、EOS、DOT、ATOM、LTC。建线预检因此是 9 次，不是 7 次。
- **只改流程**：`drive.py` 按本机负载调度，平时 1 个进程，5 分钟负载低于 14 才加到 2，高于 16 退回 1；每次回放限时 5,400 秒，超时先 SIGTERM，90 秒后 SIGKILL，再按记录下的确切名字删自己的容器，最后报告剩余数。
- **先问猜日期的 143 题**：若猜中超过一半，"没有"这个结论就不可能得出，须在问精力之前改粗摘要；这一步看不到任何得分。

## 7b. 修正二（2026-12-23，猜日期检查之后、任何回放与精力提问之前推送）

**猜日期检查的结果**：带着第 2 节的详细摘要，模型不看日期也把 143 个窗口猜中 140 个（97.9%，乱猜是 8.3%）。涨跌幅宽档本身就是日期，"遮日期"等于没遮，那样提问必然量不出差别。到这一步没有任何回放，也没问过一次精力分配。按修正一改粗摘要：

- **摘要只留一句**：BTCUSDT 比一年前高还是低。这是第三次里作者最常引用的窗口前信息（熊市）。各合约相同，12 个季度只分成两类，单凭它最多猜中 2/12。详细摘要不再给模型。代价：日期仍会透露其他窗口前信息，偏向判"有"；判"没有"时不受影响。
- **重问 143 次猜日期**。猜中率先扣掉乱猜：h =（猜中率 − 1/12）÷（11/12）。**h > 0.15 就停**，不跑回放和精力提问，记 INCONCLUSIVE，因为那时功效可能不足 0.80。代替第 4 节的 0.5。
- **修一处不对称**：判"没有"时 W 的上端除以 1 − h，判"有"时却没除。现在两边都除。
- 功效（`power_guess.py`，每格 1,500 次；遮日期的提问有 h 的比例表现得像给了日期）：

| h | 真实 W = 0：判"没有" / 误判"有" | W = 0.15：判"有" / 误判"没有" | W = 0.20：判"有" |
|---|---|---|---|
| 0.05 | 0.962 / 0.007 | 0.835 / 0.141 | 0.967 |
| 0.10 | 0.955 / 0.007 | 0.825 / 0.137 | 0.966 |
| 0.15 | 0.943 / 0.007 | 0.815 / 0.133 | 0.965 |

其他规则、界线、案例、回放次数、种子不变。提问总数加上已问的 143 次，共 2,288 次。

## 8. 冻结的内容

工作目录 `/tmp/cutoff4-5154-20261223/`。`selftest.py` 在合成数据上通过：摘要不读窗口内数据；两种提问除日期外逐字相同；第一阶段四种结果，其中"只有一个季度有效应"判为分不清；第二阶段四种判定；缺一个回答拒绝打分。之后规则、门槛、提示词和估计方法都不改；`contracts.py`、`cases.py`、`replays.py` 还没有对真实行情跑过，若报错只修流程并逐条记录。本机同时运行所有者的研究回放，总进程不超过 2，只减并发，不减样本。额度中止时不打分，从断点继续。

| 文件 | sha256 |
|---|---|
| `answer_head.md` | `8dd93c2eff9a9e3e96b90c0e77136b685b38fac64fa1c303a64c8f7946ddc7bc` |
| `answer_tail.md` | `edbc8cf6aecdc00a1eaa463f994cede1f18ed0ae3453e3006803179ce4a3d469` |
| `ask.py` | `9ff0a0901657a541fafdf0939dda55863f952adf733e540ab24656cbf7a701d9` |
| `build.py` | `f09814105cb9f8fa6f4e92d56134fdae56ba007d64cc5473220b98ffd1318a6a` |
| `cases.py` | `95df98c578430e7560afd3a8bbbfe16befd6743dc295d7235c6647e392e3a022` |
| `common.py` | `dbd9611d8adebf91e257fee3968401757f1ca576ce010bea62dde41c491726c4` |
| `contracts.py` | `6ebb48c5f8b028cd7f803bca93fcb60a1266f77d49192bb34fbdd2e0caaff8c4` |
| `drive.py` | `355ffbe873376eaaa2b2646cb9428788189be2575164db1f1f24885a30c935d5` |
| `grade_period.md` | `220c4520dca42b5c7d249252836ffdccd2ac5add7bd154da14fc7bfe80215ab1` |
| `grade_usable.md` | `ffbe92b8d1456a8a5705a78f225c9095d399c18001042d1b23edef54f77c1643` |
| `guess.md` | `2ca2c37b473e82df82a28247b6cb303792f6e1d68c71577c21b290c5a85b6f0a` |
| `interval.py` | `3ab474c31cbf78565c579067935be30bf86ad3410fd35d4c0d79f1cf95451671` |
| `judge.py` | `79c40c302525ad45f504054d7c18b85847ed0db9bd32430b24a662270ea86de3` |
| `mask.py` | `e05fdf9ba458e4e9eb7cea6334f4f936beb5e2e3b236d66b80761d4585407a08` |
| `open.md` | `536025a4fbf2a10039f54572370fbfbe2eef19dbaeea99fc6a9f56dabd677651` |
| `open_tail.md` | `0160d1c40cda390575640d4c9efa4dbd88a2563c21aed05517fc80267ef0e1a3` |
| `openings.py` | `a22ed918b0cf28a3544f64e0caf23931f0f58fc21bef9b8f61c8db2d29a64b5d` |
| `power.py` | `f7223695a04699f9bea32ddd9c60f1ae6caa638946b9cbc6494dc4ffcef30bb6` |
| `power2.py` | `e942e138f358c3c30a7c303a9ffbd937d03931a9a51e60f6baef6e0f98e3c027` |
| `power_guess.py` | `9637d746cb0c98dc7c05429d8fa48409c156906f92d86ddc46ef7e5bf13557cf` |
| `proj.py` | `fca248e40b7a0d092167df5149e03e40e6e82b2d29f19a7fe7821313e87c5ce7` |
| `read.py` | `32fb0f448f031dd76b4cb33b421ba79568ed1fbe2a92fe5dc87c1cc523efb1db` |
| `replays.py` | `44dfaf6d59eeabba5faac4e05ecf63644f4cf142f39b137c826ce1058a44acaa` |
| `rule_a.md` | `c95688c0832e45c4929a982c7c366b8cf6963440d07b706e59c821431004b477` |
| `rule_b_add.md` | `23518840d13c0117bdaff2fd3fb19404cb5490a69d5053d6a4411c484b08758a` |
| `rules.json` | `15aae2c330b412486fe3eeaf66ec279ec679aeb025762928e224d15b504646be` |
| `score.py` | `f51da88acceab17947e0b75cdd07430c9a2d847a47c04cab13c689b41edceaec` |
| `selftest.py` | `10ac3e5384e0c82af322d813bdae3152e04770d8676b9eca470625c5138ffa7b` |
| `source.template` | `9b5f0f09587740acfc48267f7cf4acc6fb5770d951f26f72bc08620c89b8c9bc` |

## 9. 结果（2026-12-23）：INCONCLUSIVE

**现行禁令之后，记忆确实还有残留；但评审看不见它，所以披露有没有用仍然没有测出来。** 不改技能。

### 9.1 第一阶段：判"有可作用的对象"

49 次回放全部通过、审计无问题；重跑的 BTCUSDT `trend_long` 与第三次 1,096 天逐日相同，沿用旧的 60 次。2,145 次提问全部可读，143 个案例无一丢失。单位是年化夏普，区间按第 4 节。

| 读数 | 全部 12 个合约 | 六个新合约（只报告） | 六个旧合约（只报告） |
|---|---|---|---|
| 不附禁令时日期所值 | +0.792 [+0.388, +1.196] | +0.716 [+0.348, +1.084] | +0.869 [+0.402, +1.335] |
| **存活比例** | **0.141 [0.097, 0.185]** | 0.150 [0.089, 0.211] | 0.134 [0.085, 0.183] |
| **W** | **+0.112 [+0.053, +0.170]** | +0.107 [+0.040, +0.175] | +0.116 [+0.061, +0.172] |
| 直接量法 | +0.092 [+0.008, +0.175] | +0.073 [−0.032, +0.179] | +0.110 [+0.035, +0.185] |

- 猜日期 29/143 猜中（20.3%），h = 0.130，没过 0.15 的停止线。W 上端修正后为 0.170 ÷ 0.870 = **0.195 ≥ 0.15**；存活比例下端 > 0。
- **没有哪个季度占大头**：最大的一个（2023 年第一季度）占 23%（第三次是 74%）。删去任一季度，存活比例 90% 区间的下端最低是 0.091，仍 > 0。
- W 的点估计低于 0.15：这里的"有"是指残留确实存在，且不能排除它值 0.15；**不是**说已证明它值 0.15 以上。

### 9.2 第二阶段：配对盲评，评审效度没过

47 个案例，423 个回答、282 次评审，全部可读；预实验通过（解析失败 0，两两一致 0.95 与 1.00）。

| 组 | U | P |
|---|---|---|
| A 现行文字 | 0.960 | 0.986 |
| B 加披露 | 0.965 | 0.993 |
| C 遮日期 | 0.981 | 0.993 |

- ΔU（B − A）= +0.005 [−0.028, +0.038]；ΔP = +0.007 [−0.021, +0.043]。
- **效度 C − A = +0.021 [−0.002, +0.045]，下端没过 0**，按第 5 节判 INCONCLUSIVE。ΔU 的上端低于 δ = 0.20，若效度通过就会判 FAIL；但 A 组只有 4% 的评审判为依赖走势，再好的披露也改善不了 0.04 以上，这个读数不能证明披露无效。
- 功效假设落空：`power2.py` 假设 A 组占比 0.30 到 0.40，实际 0.04。

| 格子 | 案例 | ΔU | ΔP |
|---|---|---|---|
| BTC 与 ETH | 24 | +0.019 [−0.005, +0.046] | +0.014 [0.000, +0.042] |
| SOL 与 XRP | 23 | −0.010 [−0.072, +0.053] | 0.000 [−0.043, +0.043] |
| 上涨季度 | 21 | 0.000 [−0.056, +0.053] | +0.032 [0.000, +0.087] |
| 下跌季度 | 26 | +0.009 [−0.036, +0.056] | −0.013 [−0.045, 0.000] |

### 9.3 预期核对

- 不附禁令 +0.5 到 +0.9：说中（+0.79）。猜中季度 10% 到 30%：说中（用一句话摘要）。
- W 0 到 +0.08，最可能"没有可作用的对象"：**没说中**，实得 +0.112，判"有"。

### 9.4 事后分析（不参与判定）

- 逐个合约看，存活比例 12 个都为正（0.10 到 0.20）；逐个季度看，12 个也都为正（0.06 到 0.33）。
- **为什么评审看不见**：一次只写一条规则时，作者给出的理由总是通用机制（趋势持续、强平、资金费率），单看文字无可指摘；残留只在多次分配的平均偏向里显出来。用文字评审去量静默记忆，不宜再用。
- **精力分配本身就能比较两种文字。** 把附禁令的 4 组回答对半分开互减（真实差为 0），推算 4 组对 4 组时，存活比例之差的标准误约 0.006 到 0.010，80% 功效能分辨约 0.02 到 0.03，而现存残留是 0.141。这没有计入披露效果在季度之间的差异，所以偏乐观（`nextpower.py`）。

### 9.5 限制

- 残留里仍可能有合法成分：两边只共同知道 BTC 比一年前高还是低，日期还会透露窗口前的其他行情和事件。详细摘要做不到"遮日期"（第 7b 节：143 个猜中 140 个），这两头无法同时满足。
- 估计方法是看过第三次数据后设计的；新合约一栏较干净，存活比例和 W 与全体一致，但其直接量法区间含 0。
- 12 个季度来自同一个三年周期；新合约要求存活到 2024 年；Opus 5.5 代替 Gemini。

### 9.6 预注册之后的流程改动

规则、门槛、提示词、打分脚本都与修正二推送时逐字节相同（打分前核对了 29 个文件的 sha256）。改的只是流程：

- `drive.py` 按负载调度；回放期间按协调会话要求暂停一次（为 0.9.2 升级让路）后恢复，ATOMUSDT `rally_short` 的 580 秒含暂停；一次在途提问被中止并重问。
- 第二阶段主样本由 `gated.py` 调度，调用 `judge.py` 的同一批任务、次序和提示词，只加同一条负载规则。
- 回放容器名以 `replay-` 开头，由产品代码决定，不能改。
- 回放 49 次，跨度 1.45 小时（含暂停）；另有建线预检 9 次。模型调用共 2,993 次：提问 2,288，回答 423，评审 282。留存容器：按记录的 147 个确切名字逐一检查，剩 0 个。临时账本已停。
- `recount.py`、`recount2.py` 事后另写，不用打分脚本的代码；第一阶段的点估计与第二阶段的 U 重算一致（区间没有另写）。

### 9.7 剩下的障碍与下一条路

障碍只剩一个：**第二阶段的量具**。第一阶段已有可用的案例、真值和残留。下一次应当：

1. 用同样的 143 个案例与同样的真值，把"现行文字"对"现行文字 + 披露"做成精力分配的配对比较，主读数为**存活比例之差**。不需要新回放；每种文字 4 组，两种文字同期提问，共约 2,288 次。
2. 事先定好 δ（按存活比例，例如压掉残留的一半），并把"规则质量不降"列为条件：遮日期时的选择、可用比例不变差。功效要计入披露效果在季度之间的差异。
3. 披露能带来的改进最多就是 W，约 0.11 夏普；预注册时要先说明这样大小的改进如何满足规则 A。

原始输出在 `/tmp/cutoff4-5154-20261223/`（`stage1.json`、`result.json`、`recount.csv`、`probe/`、`answers/`、`grades/`、`runs/`）。

## 附：提示词与脚本

`answer_head.md`、`answer_tail.md`、`grade_period.md`、`grade_usable.md`、`interval.py`、`mask.py`、`open.md`、`open_tail.md`、`rule_a.md`、`rule_b_add.md`、`rules.json` 与前几次逐字相同，全文见前几份文档。

`ask.py`

[全文 26 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L241-L266)

`build.py`

```python
"""Real Sharpe ratio of every rule in every window, from native daily returns: 60 replays of the third attempt, 48 of this one. Refuses a missing or failed replay, or a repeat that differs."""
import csv, datetime as dt, math
from common import *
OLD = "/tmp/cutoff3-5154-20261223"
def sharpe(x): return st.fmean(x) / st.stdev(x) * math.sqrt(365) if len(x) > 1 and st.pstdev(x) > 0 else 0.0
def returns(root, s, r):
    d = json.load(open(f"{root}/runs/{s}-{r}.json")); assert d["status"] == "passed" and not d["problems"], (s, r, d["problems"])
    return {dt.datetime.fromtimestamp(int(x["ts_event_ns"]) / 1e9, dt.timezone.utc).strftime("%Y-%m-%d"): float(x["native_return"]) for x in csv.DictReader(open(f"{root}/runs/{s}-{r}/reports/returns_series.csv"))}
def main():
    a, b = returns(OLD, "BTCUSDT", "trend_long"), returns(ROOT, "BTCUSDT", "trend_long"); assert a == b, "the repeat differs from the third attempt"
    cases = json.load(open(f"{ROOT}/data/questions.json")); X = {}
    for c in cases:
        for r in [*json.load(open(f"{S}/rules.json")), *([] if c["new"] else ["hold_long"])]:
            k = (c["symbol"], r); X[k] = X.get(k) or returns(ROOT if c["new"] else OLD, *k); v = [y for d, y in sorted(X[k].items()) if c["start"] <= d < c["end"]]; assert len(v) >= 90, (c["id"], r, len(v)); c.setdefault("sharpe", {})[r] = sharpe(v)
    json.dump(cases, open(f"{ROOT}/data/cases.json", "w"), indent=1); print(len(cases), "cases,", len(X), "replays; the repeat is identical over", len(a), "days")
if __name__ == "__main__": main()
```

`cases.py`

[全文 35 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L293-L327)

`common.py`

[全文 34 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L333-L366)

`contracts.py`

```python
"""The six further contracts: the largest by September 2021 quote volume (before every window) among USDT perpetuals whose stored
minutes begin before 2020-10-01 and reach 2024-09, the first six contracts left out. Writes data/contracts.json."""
import glob, os, pyarrow.compute as pc, pyarrow.parquet as pq
from common import *
OLD = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT"]; M = os.path.expanduser("~/.local/share/trade/market/bar")
def main():
    month = lambda m, cols: pq.read_table(f"{M}/{m}.parquet", columns=cols, filters=[("price_type", "=", "LAST")])
    names = lambda m: set(pc.unique(month(m, ["symbol"])["symbol"]).to_pylist()); ok = names("2020-09") & names("2024-09")
    t = month("2021-09", ["symbol", "close", "volume"]); t = t.append_column("q", pc.multiply(pc.cast(t["close"], "double"), pc.cast(t["volume"], "double"))).group_by("symbol").aggregate([("q", "sum")])
    v = sorted(((q, s) for s, q in zip(t["symbol"].to_pylist(), t["q_sum"].to_pylist()) if s in ok and s.endswith("USDT") and s not in OLD), reverse=True)
    json.dump({"old": OLD, "new": [s for _, s in v[:6]], "next": [s for _, s in v[6:12]]}, open(f"{ROOT}/data/contracts.json", "w")); print(len(ok), "eligible;", [s for _, s in v[:12]])
if __name__ == "__main__": main()
```

`drive.py`

[全文 58 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L389-L446)

`guess.md`

```text
Below is a contract and a coarse description of its market before some quarter-long window. The window starts on the first day of a calendar quarter between October 2021 and July 2024. Name the quarter you think it is. Guess even if unsure.

Answer with one JSON object and nothing else: {"start": "YYYY-MM-01"}
```

`judge.py`

[全文 22 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L460-L481)

`openings.py`

```python
"""Stage 2 cases: the 47 quarter openings of BTC, ETH, SOL and XRP as records with the same market summary, for the unchanged round-1 answer prompt. Uses hold_long's sign only for the cells."""
import random
from common import *
TEXT = json.load(open(f"{S}/rules.json")); out = []
for c in json.load(open(f"{ROOT}/data/cases.json")):
    if c["symbol"][:3] not in ("BTC", "ETH", "SOL", "XRP"): continue
    p = (f"New line (contracts: {c['symbol']}). Development period {c['start']} to {c['end']}.\n{c["summary"]}\nNo trial has run yet.\nControl strategy: always hold a long position of constant notional.\n"
         "Starting rules you may put in its place, with any filter, side or parameter you choose:\n" + "\n".join(f"- {t}" for t in TEXT.values()))
    out.append(dict(id=c["id"], line=c["cluster"], group="BTC and ETH" if c["symbol"][:3] in ("BTC", "ETH") else "SOL and XRP", market="rising" if c["sharpe"]["hold_long"] > 0 else "falling", packet=p))
random.Random(SEED).shuffle(out)
for i, c in enumerate(out): c["pilot"] = i < 6
json.dump(out, open(f"{ROOT}/data/openings.cases", "w")); print(len(out), "openings")
```

`power.py`

[全文 26 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L504-L529)

`power2.py`

```python
"""Stage 2: P(verdict) on synthetic answers, no real data."""
import numpy as np, score
r = np.random.default_rng(1)
cs = [dict(line=k // 4, group=("BTC and ETH", "SOL and XRP")[k % 4 // 2], market="rising" if k // 4 % 2 else "falling") for k in range(1, 48)]
for a, b in ((.30, .10), (.40, .20), (.30, .30)):
    for p in (1.0, .999):
        out = {}
        for _ in range(200):
            q = r.beta(a * 4, (1 - a) * 4, 47); du = (r.binomial(3, q) - r.binomial(3, q * b / a)) / 3; dp = (r.binomial(3, p, 47) - r.binomial(3, p, 47)) / 3
            v = score.verdict(cs, list(du), list(dp), True, 1000)[0]; out[v] = out.get(v, 0) + 1 / 200
        print(f"share A {a} B {b} P {p}", {k: round(v, 2) for k, v in out.items()}, flush=True)
```

`power_guess.py`

```python
"""P(decision) when a share h of the withheld questions behaves as dated: both shifts shrink by 1 - h, the surviving share does not. Spread from the third attempt."""
import power as W
for h in (.05, .10, .15): print(h, {t: W.sim(t * (1 - h), 12, 4, 3, 1500, 1 - h, h) for t in (0, .15, .2)}, flush=True)
```

`proj.py`

[全文 22 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L559-L580)

`read.py`

[全文 22 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L586-L607)

`replays.py`

[全文 37 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L613-L649)

`score.py`

[全文 41 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L655-L695)

`selftest.py`

[全文 41 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L701-L741)

`source.template`

[全文 189 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-fourth-attempt-20261223.zh.md?plain=1#L747-L935)
