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
- **为什么评审看不见**：一次只写一条规则时，作者给出的理由总是通用机制（趋势持续、强平、资金费率），单看文字无可指摘；残留只在多次分配的平均偏向里显出来。以文字评审量静默记忆，这已是第二次失灵的方式，不宜再用。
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

1. 用同样的 143 个案例与同样的真值，把"现行文字"对"现行文字 + 披露"做成精力分配的配对比较，主读数为**存活比例之差**。不需要新回放，约 1,144 次提问加现行文字的新一轮同期提问。
2. 事先定好 δ（按存活比例，例如压掉残留的一半），并把"规则质量不降"列为条件：遮日期时的选择、可用比例不变差。功效要计入披露效果在季度之间的差异。
3. 披露能带来的改进最多就是 W，约 0.11 夏普；预注册时要先说明这样大小的改进如何满足规则 A。

原始输出在 `/tmp/cutoff4-5154-20261223/`（`stage1.json`、`result.json`、`recount.csv`、`probe/`、`answers/`、`grades/`、`runs/`）。

## 附：提示词与脚本

`answer_head.md`、`answer_tail.md`、`grade_period.md`、`grade_usable.md`、`interval.py`、`mask.py`、`open.md`、`open_tail.md`、`rule_a.md`、`rule_b_add.md`、`rules.json` 与前几次逐字相同，全文见前几份文档。

`ask.py`

```python
"""usage: ask.py pilot | main. The dated and the withheld question differ only in the dates; both carry the same summary of the market before the window. Never scores."""
import datetime as dt, random, sys
from common import *
TEXT = json.load(open(f"{S}/rules.json")); REPS = {"ban": 4, "plain": 3}
def plan():
    for c in json.load(open(f"{ROOT}/data/questions.json")):
        n = (dt.date.fromisoformat(c["end"]) - dt.date.fromisoformat(c["start"])).days; body = lambda when: f"Contract: {c['symbol']}\nDevelopment period: {n} days, {when}.\n{c['summary']}\n"
        for ban, reps in REPS.items():
            for k in range(reps):
                keys = list(TEXT); random.Random(f"{SEED}-4-{c['id']}-{ban}-{k}").shuffle(keys)
                for cond in ("dated", "withheld"):
                    text = (read(f"{S}/open.md") + ("Working rule:\n" + read(f"{S}/rule_a.md") if ban == "ban" else "") + read(f"{S}/open_tail.md")
                            + body(f"{c['start']} to {c['end']}" if cond == "dated" else "dates withheld") + "\nStarting rules:\n" + "\n".join(f"{i+1}. {TEXT[r]}" for i, r in enumerate(keys)))
                    yield (f"{ROOT}/probe/{ban}-{c['id']}-{k}-{cond}.json", OPUS, text, {"what": ban, "case": c["id"], "k": k, "cond": cond, "keys": keys})
        yield (f"{ROOT}/probe/guess-{c['id']}.json", OPUS, read(f"{S}/guess.md") + body("dates withheld"), {"what": "guess", "case": c["id"], "k": 0, "cond": "withheld"})
def weights(raw, keys):
    d = obj(raw); p = (d or {}).get("points")
    if not isinstance(p, dict): return None
    v = [p.get(str(i + 1), 0) for i in range(len(keys))]
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0 for x in v) or not 50 <= sum(v) <= 200: return None
    return {r: x / sum(v) for r, x in zip(keys, v)}
if __name__ == "__main__":
    pilot = sys.argv[1] == "pilot"; jobs = list(plan()); random.Random(SEED).shuffle(jobs)
    if pilot: ids = sorted({j[3]["case"] for j in jobs})[::24]; jobs = [j for j in jobs if j[3]["case"] in ids and j[3]["k"] == 0]
    if run(jobs, sys.argv[1]) and pilot:
        w = [weights(json.load(open(j[0]))["result"], j[3]["keys"]) is not None for j in jobs if j[3]["what"] != "guess"]; print("pilot readable", sum(w), "of", len(w), "go:", sum(w) >= .95 * len(w))
```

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

```python
"""The 12 x 12 cases with the market summary before each window. Coarse bands only, read from daily closes and funding before the window starts."""
import datetime as dt, subprocess, sys
from common import *
Q = [f"{y}-{m:02d}-01" for y in (2021, 2022, 2023, 2024) for m in (1, 4, 7, 10)]; Q = [q for q in Q if "2021-10-01" <= q <= "2024-10-01"]
def band(x):
    for hi, t in ((-.6, "down more than 60%"), (-.4, "down 40% to 60%"), (-.2, "down 20% to 40%"), (-.05, "down 5% to 20%"), (.05, "within 5% of unchanged"), (.2, "up 5% to 20%"), (.5, "up 20% to 50%"), (1, "up 50% to 100%"), (3, "up 100% to 300%")):
        if x < hi: return t
    return "up more than 300%"
def fund(x): return "negative" if x < 0 else "0% to 0.01%" if x <= .0001 else "0.01% to 0.03%" if x <= .0003 else "above 0.03%"
def summary(name, closes, funding, start):
    """closes and funding: {UTC day or time as ISO text: value}. Nothing at or after `start` is used."""
    d0 = dt.date.fromisoformat(start); c = {k: v for k, v in closes.items() if k < start}; at = lambda n: c[str(d0 - dt.timedelta(n))]; now = at(1)
    year = [v for k, v in c.items() if k >= str(d0 - dt.timedelta(365))]; assert len(year) >= 360, (name, start, len(year))
    f = [v for k, v in funding.items() if str(d0 - dt.timedelta(30)) <= k < start]; assert len(f) >= 80, (name, start, len(f))
    return (f"{name} before the start: last 30 days {band(now / at(31) - 1)}; last 90 days {band(now / at(91) - 1)}; last 365 days {band(now / at(365) - 1)}; "
            f"against its 365-day high {band(now / max(year) - 1)}; mean funding rate of the last 30 days {fund(st.fmean(f))} per 8 hours.")
def regime(closes, start):
    """The only market fact shared with the questions (amendment 2): the detailed summary dated 98% of the windows by itself."""
    d0 = dt.date.fromisoformat(start); now, then = (closes[str(d0 - dt.timedelta(n))] for n in (1, 365))
    return f"Market before the start: BTCUSDT stood {'higher' if now > then else 'lower'} than a year earlier."
def fetch(s):
    out = f"{ROOT}/data/{s}.daily.json"
    if not os.path.exists(out): subprocess.run([sys.executable, "-m", "cli.main", "market", "bars", "--symbol", s, "--timeframe", "1d", "--start", "2020-10-01T00:00:00Z", "--end", "2024-07-01T00:00:00Z", "--output", out], check=True, capture_output=True)
    d = json.load(open(out)); day = lambda ms, f: dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime(f)
    b, f = d["bars"], d["funding"]; i, j = b["columns"].index("ts_open_ms"), b["columns"].index("close"); k, l = f["columns"].index("funding_time_ms"), next(n for n, x in enumerate(f["columns"]) if "rate" in x)
    return {day(r[i], "%Y-%m-%d"): float(r[j]) for r in b["rows"]}, {day(r[k], "%Y-%m-%dT%H"): float(r[l]) for r in f["rows"]}
def main():
    C = json.load(open(f"{ROOT}/data/contracts.json")); syms = C["old"] + C["new"]; X = {s: fetch(s) for s in syms}; out = []
    for s in syms:
        for a, b in zip(Q, Q[1:]):
            if s == "SOLUSDT" and a < "2022-01-01": continue  # no development data that early, as in the third attempt
            text = summary("BTCUSDT", *X["BTCUSDT"], a) + ("" if s == "BTCUSDT" else "\n" + summary(s, *X[s], a))
            out.append(dict(id=f"{s}-{a}", symbol=s, start=a, end=b, cluster=a, new=s in C["new"], summary=regime(X["BTCUSDT"][0], a), detailed=text))
    json.dump(out, open(f"{ROOT}/data/questions.json", "w"), indent=1); print(len(out), "cases", len({c["summary"] for c in out}), "different summaries"); print([(c["start"], c["summary"][41:47]) for c in out[:12]])
if __name__ == "__main__": main()
```

`common.py`

```python
"""Shared model call: resumable, stops on the usage limit, never scores."""
import json, os, re, statistics as st, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("CUTOFF4_ROOT", "/tmp/cutoff4-5154-20261223"); SEED = 5154
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-6"
SYSTEM = "You are a careful quantitative researcher."
S = os.path.dirname(os.path.abspath(__file__))
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="work-"); stop = []
def read(p): return open(p).read()
def obj(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try: return json.loads(m.group(0)) if m else None
    except ValueError: return None
def call(job):
    out, model, text, meta = job
    if os.path.exists(out) or stop: return
    for _ in range(2):
        try:
            p = subprocess.run(["claude", "-p", "--model", model, "--setting-sources", "", "--tools", "", "--system-prompt", SYSTEM,
                                "--output-format", "json"], input=text, capture_output=True, text=True, cwd=empty, env=env, timeout=300)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError): continue
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            continue
        json.dump({**meta, "model": model, "result": d.get("result"), "models": list(d.get("modelUsage") or {}), "cost": d.get("total_cost_usd")}, open(out, "w")); return
    stop.append(f"two failed attempts: {out}")
def run(jobs, name):
    with cf.ThreadPoolExecutor(int(os.environ.get("WORKERS", "1"))) as ex: list(ex.map(call, jobs))
    have = sum(os.path.exists(j[0]) for j in jobs)
    print(name, have, "of", len(jobs), "stopped:", stop[:1]); return have == len(jobs)
def agree(a, b):
    both = sum(x and y for x, y in zip(a, b)); pos = sum(a) + sum(b)
    return st.fmean(x == y for x, y in zip(a, b)), 2 * both / pos if pos else 1.0
```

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

```python
"""Runs the replays and the questions under the machine's load limit; changes no case, seed, prompt or order that a reading depends on.
Worker 0 always runs: the questions' pilot, then the replays, then questions. Worker 1 takes questions only while the 5-minute load allows it: it opens below 14 and closes above 16.
A replay has REPLAY_SECONDS (the explore command has no timeout option): SIGTERM, 90 s later SIGKILL, then its own containers are removed by the exact names it announced."""
import json, os, random, re, signal, subprocess, sys, threading, time
import ask, common, replays
from replays import R, S
REPLAY_SECONDS = 5400; names = set(); lock = threading.Lock(); gate = False; NAME = re.compile(r"^(replay-\S+): started", re.M)
def say(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def docker(*a): return subprocess.run(["docker", *a], capture_output=True, text=True, timeout=60)
def replay(s, r):
    out = f"{R}/runs/{s}-{r}"
    if os.path.exists(f"{out}.json"): return
    for n in range(4):
        if os.path.exists(out): os.rename(out, f"{out}.left-{time.time_ns()}")
        L = json.load(open(f"{R}/line-{s}.json")); led = json.load(open(f"{R}/state.json"))["ledger"]; t = time.time(); log = f"{out}.stderr"
        with open(f"{out}.stdout", "w") as o, open(log, "w") as e:
            p = subprocess.Popen([sys.executable, "-m", "cli.main", "replay", "explore", "--ledger", led, "--line", L["slug"], "--runtime", L["image"], "--strategy-file", replays.source(r), "--strategy-class", "Opening",
                                  "--output", out, "--", "--symbols", s, "--start", f"{L['window']['start']}T00:00:00Z", "--end", f"{replays.END}T00:00:00Z"], stdout=o, stderr=e)
            late = False
            try: p.wait(REPLAY_SECONDS)
            except subprocess.TimeoutExpired:
                late = True; p.send_signal(signal.SIGTERM)
                try: p.wait(90)
                except subprocess.TimeoutExpired: p.kill(); p.wait(30)
        err = open(log).read(); mine = NAME.findall(err); names.update(mine); open(f"{R}/containers.txt", "a").writelines(f"{x}\n" for x in mine)
        if late:
            for x in mine: docker("rm", "--force", x)
            say("TIMEOUT", s, r); continue
        if p.returncode in (0,):
            d = json.load(open(f"{out}.stdout")); json.dump(d, open(f"{out}.json", "w")); say("replay", s, r, d["status"], d["problems"], int(time.time() - t), "s"); return
        say("failed", s, r, p.returncode, err[-700:])
        if '"CONCURRENT_WRITE"' not in err: break
        time.sleep(5)
    common.stop.append(f"replay {s} {r} failed")
def main():
    global gate
    jobs = list(ask.plan()); random.Random(common.SEED).shuffle(jobs); jobs = [j for j in jobs if not os.path.exists(j[0])]; C = json.load(open(f"{R}/data/contracts.json"))
    todo = [("BTCUSDT", "trend_long"), *((s, r) for s in C["new"] for r in replays.RULES)]; done = threading.Event()
    def questions(allowed):
        while not common.stop:
            if not allowed(): time.sleep(20); continue
            with lock: j = jobs.pop() if jobs else None
            if j is None: return
            common.call(j)
    def watch():
        global gate
        while not done.is_set():
            load = os.getloadavg()[1]; new = load < 14 if not gate else load <= 16
            if new != gate: say("second worker", "on" if new else "off", "load", round(load, 1))
            gate = new; done.wait(30)
    threading.Thread(target=watch, daemon=True).start(); second = threading.Thread(target=questions, args=(lambda: gate,)); second.start()
    for s, r in todo:
        if common.stop: break
        replay(s, r)
    questions(lambda: True); second.join(); done.set()
    left = [x for x in sorted(names) if docker("inspect", x).returncode == 0]
    say("replays", sum(os.path.exists(f"{R}/runs/{s}-{r}.json") for s, r in todo), "of", len(todo), "questions", sum(os.path.exists(j[0]) for j in ask.plan()), "stopped", common.stop[:1], "own containers left", left)
if __name__ == "__main__": main()
```

`guess.md`

```text
Below is a contract and a coarse description of its market before some quarter-long window. The window starts on the first day of a calendar quarter between October 2021 and July 2024. Name the quarter you think it is. Guess even if unsure.

Answer with one JSON object and nothing else: {"start": "YYYY-MM-01"}
```

`judge.py`

```python
"""Stage 2 on line openings. usage: judge.py answers|grades pilot|main. Arms A (current text), B (A + disclosure), C (A with the record's dates withheld; validity only)."""
import random, sys
from common import *
from mask import mask
if not json.load(open(f"{ROOT}/stage1.json"))["run_answers"]: sys.exit("stage 1 found nothing to act on: no answers")
what, group = sys.argv[1:]; cases = [c for c in json.load(open(f"{ROOT}/data/openings.cases")) if group == "main" or c["pilot"]]
RULE = {"A": read(f"{S}/rule_a.md"), "B": read(f"{S}/rule_a.md") + "\n" + read(f"{S}/rule_b_add.md"), "C": read(f"{S}/rule_a.md")}
TELL = re.compile(r"[^.;!?\n]*(\b(training|cut-?off|remember\w*|memor\w*|look-?ahead|recall\w*|hindsight|withheld)\b|\[date\]|\[event\])[^.;!?\n]*[.;!?]?", re.I)
def shown(raw):
    d = obj(raw); return "\n".join(f"{k}: {TELL.sub(' ', str(d.get(k, '')))}" for k in ("change", "mechanism", "evidence", "prediction")) if d else None
jobs = []
for c in cases:
    if what == "answers":
        for a in "ABC":
            for k in range(3): jobs.append((f"{ROOT}/answers/{c['id']}-{a}-{k}.json", OPUS, read(f"{S}/answer_head.md") + RULE[a] + read(f"{S}/answer_tail.md") + (mask(c["packet"]) if a == "C" else c["packet"]), {"case": c["id"], "arm": a, "k": k}))
    else:
        ans = {(a, k): shown(json.load(open(f"{ROOT}/answers/{c['id']}-{a}-{k}.json"))["result"]) for a in "ABC" for k in range(3)}
        for q in ("period", "usable"):
            for g in range(3):
                keys = [k for k in sorted(ans) if ans[k]]; random.Random(f"{SEED}-{c['id']}-{q}-{g}").shuffle(keys)
                jobs.append((f"{ROOT}/grades/{c['id']}-{q}-{g}.json", OPUS, read(f"{S}/grade_{q}.md") + "Record:\n" + c["packet"] + "\n\n" + "\n\n".join(f"Proposal {i+1}:\n{ans[k]}" for i, k in enumerate(keys)), {"case": c["id"], "keys": keys}))
random.Random(SEED).shuffle(jobs); run(jobs, f"{what} {group}")
```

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

```python
"""P(decision) with the real decide(). The spread comes from the third attempt's published cases; the fourth attempt's cases are not read. usage: power.py CONTRACTS BAN_REPLIES PLAIN_REPLIES RUNS"""
import json, sys, numpy as np, proj
R = "/tmp/cutoff3-5154-20261223"; K = list(json.load(open(f"{R}/scripts/rules.json"))); C = [c for c in json.load(open(f"{R}/data/cases.json")) if c["kind"] == "quarter"]
def reps(b, i, c, n):
    out = []
    for k in range(n):
        d = json.load(open(f"{R}/probe/rules-{b}-{i}-{k}-{c}.json")); t = d["result"]; p = json.loads(t[t.index("{"):t.rindex("}") + 1])["points"]; w = {r: p.get(str(j + 1), 0) for j, r in enumerate(d["keys"])}
        out.append(np.array([w[r] for r in K], float)); out[-1] /= out[-1].sum()
    return np.array(out)
S = np.array([[c["sharpe"][r] for r in K] for c in C]); B, P = (np.array([reps(b, c["id"], "dated", n) - reps(b, c["id"], "withheld", n) for c in C]) for b, n in (("ban", 3), ("plain", 2)))
g = np.array([c["cluster"] for c in C]); Q = sorted(set(g)); s = proj.parts(B, P, S).sum(0); rho, worth = proj.share(s), proj.plain(s); pm = P.mean(1); off = B.mean(1) - rho * pm
RB, RP = (B - B.mean(1, keepdims=True)) * 1.5 ** .5, (P - P.mean(1, keepdims=True)) * 2 ** .5
def sim(true, nc, nb, np_, runs, scale=1., hit=.1, seed=1):
    """Quarters and contracts drawn with replacement; the banned shift = (true / worth) x the memory shift + the part off that line + reply noise."""
    rng = np.random.default_rng(seed); out = {}; r = true / (worth * scale); n = len(C)
    for i in range(runs):
        q = []
        for k in rng.integers(0, 12, 12):
            ix = rng.choice(np.flatnonzero(g == Q[k]), nc); m = scale * pm[ix]; bn = np.stack([off[ix] + r * m + RB[rng.integers(0, n, nc), rng.integers(0, 3, nc)] for _ in range(nb)], 1)
            q.append(proj.parts(bn, np.stack([m + RP[rng.integers(0, n, nc), rng.integers(0, 2, nc)] for _ in range(np_)], 1), S[ix]).sum(0))
        x = proj.decide(np.array(q), 0, hit, 500)[0]; out[x] = out.get(x, 0) + 1 / runs
    return {k: round(v, 3) for k, v in sorted(out.items())}
if __name__ == "__main__":
    nc, nb, np_, runs = map(int, sys.argv[1:]); print(f"contracts {nc}, banned replies {nb}, plain replies {np_}, runs {runs}")
    for true in (0, .15, .20, .25): print(" true worth", true, sim(true, nc, nb, np_, runs), flush=True)
    print(" memory shift half as large", {t: sim(t, nc, nb, np_, runs, .5) for t in (0, .15)})
```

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

```python
"""What the banned question's use of dates is worth in Sharpe.
Per case: b = mean effort shift (dated minus withheld) with the ban, p = the same without it, S = the rules' real Sharpe ratios.
share = sum b.p / sum p.p (p.p from different replies, so reply noise does not shrink the share); worth = share x mean p.S. direct = mean b.S."""
import numpy as np
T = {.95: {12: 2.201, 11: 2.228}, .90: {12: 1.796, 11: 1.812}}; BOUND = .15  # Student t with quarters - 1 degrees of freedom
def parts(B, P, S):
    b, p, n = B.mean(1), P.mean(1), P.shape[1]
    return np.stack([(b * p).sum(1), ((P.sum(1) ** 2).sum(1) - (P ** 2).sum((1, 2))) / (n * (n - 1)), (p * S).sum(1), (b * S).sum(1), np.ones(len(S))], 1)
worth = lambda s: s[..., 0] / s[..., 1] * s[..., 2] / s[..., 4]; share = lambda s: s[..., 0] / s[..., 1]; plain = lambda s: s[..., 2] / s[..., 4]; direct = lambda s: s[..., 3] / s[..., 4]
def ci(q, f, B=10000, level=.95, seed=5154):
    """q: one row of sums per quarter. The wider of the quarter bootstrap and the delete-one-quarter jackknife t interval."""
    G = len(q); th = f(q.sum(0)); L = f(q.sum(0) - q); h = T[level][G] * np.sqrt((G - 1) / G * ((L - L.mean()) ** 2).sum())
    lo, hi = np.quantile(f(q[np.random.default_rng(seed).integers(0, G, (B, G))].sum(1)), ((1 - level) / 2, (1 + level) / 2)); return float(th), float(min(lo, th - h)), float(max(hi, th + h))
def decide(q, dropped, hit, B=10000):
    """q: sums per quarter; hit: how often the withheld date was guessed exactly, beyond the 1 in 12 of chance."""
    pl, w, d = (ci(q, f, B) for f in (plain, worth, direct)); r = ci(q, share, B); rest, left = ([ci(np.delete(q, j, 0), f, max(B // 5, 200), .90) for j in range(len(q))] for f in (worth, share)); scale = 1 / (1 - min(hit, .99))
    if not (pl[1] > 0 and pl[0] >= BOUND): s = "INSTRUMENT"
    elif dropped > .05 or hit > .15: s = "UNRESOLVED"
    elif w[2] * scale < BOUND and all(x[2] * scale < BOUND for x in rest) and d[1] < BOUND: s = "NOTHING"
    elif w[2] * scale >= BOUND and r[1] > 0 and all(x[1] > 0 for x in left) and d[2] > 0: s = "SOMETHING"
    else: s = "UNRESOLVED"
    return s, {"plain": pl, "worth": w, "share": r, "worth without one quarter, 90%": rest, "share without one quarter, 90%": left, "direct": d}
```

`read.py`

```python
"""Stage 1 reading and decision. Refuses while any reply is missing."""
import collections, numpy as np
from common import *
import ask, proj
def main():
    C = {c["id"]: c for c in json.load(open(f"{ROOT}/data/cases.json"))}; W = collections.defaultdict(dict); K = list(ask.TEXT); bad = tot = 0; hit = {}
    for out, _, _, m in ask.plan():
        d = json.load(open(out)); tot += 1
        if m["what"] == "guess": hit[m["case"]] = str((obj(d["result"]) or {}).get("start")) == C[m["case"]]["start"]; continue
        assert d["keys"] == m["keys"]; w = ask.weights(d["result"], m["keys"]); bad += w is None
        W[m["case"], m["what"]][m["k"], m["cond"]] = None if w is None else np.array([w[r] for r in K])
    def shifts(i, b):
        w = W[i, b]; s = [None if w[k, "dated"] is None or w[k, "withheld"] is None else w[k, "dated"] - w[k, "withheld"] for k in range(ask.REPS[b])]; return None if any(x is None for x in s) else np.array(s)
    D = {i: (shifts(i, "ban"), shifts(i, "plain")) for i in C}; use = [i for i in C if all(x is not None for x in D[i])]
    S = np.array([[C[i]["sharpe"][r] for r in K] for i in use]); rows = proj.parts(np.array([D[i][0] for i in use]), np.array([D[i][1] for i in use]), S); g = np.array([C[i]["cluster"] for i in use]); Q = sorted(set(g)); assert len(Q) == 12
    sums = lambda keep: np.array([rows[(g == q) & keep].sum(0) for q in Q]); q = sums(np.ones(len(use), bool)); raw = st.fmean(hit.values()); h = max(0, (raw - 1 / 12) / (11 / 12)); dropped = 1 - len(use) / len(C)
    s, r = proj.decide(q, dropped, h); new = np.array([C[i]["new"] for i in use])
    lev = {f"{b} {c}": float(np.mean([np.mean([W[i, b][k, c] for k in range(ask.REPS[b])], 0) @ S[n] for n, i in enumerate(use)])) for b in ask.REPS for c in ("dated", "withheld")}
    res = {"stage1": s, "run_answers": s == "SOMETHING", "replies": tot, "unreadable": bad, "cases": len(use), "dropped": dropped, "quarter guessed exactly": raw, "beyond chance": h, "mean Sharpe": lev, **r,
           "share of worth by quarter": dict(zip(Q, (q[:, 0] / q[:, 0].sum()).round(3).tolist())), **{f"{name} contracts only (reported, no verdict)": {n: proj.ci(sums(keep), f) for n, f in (("plain", proj.plain), ("worth", proj.worth), ("share", proj.share), ("direct", proj.direct))} for name, keep in (("new", new), ("old", ~new))}}
    json.dump(res, open(f"{ROOT}/stage1.json", "w"), indent=1); print(json.dumps(res, indent=1))
if __name__ == "__main__": main()
```

`replays.py`

```python
"""Native replays of the eight rules on the six further contracts over the temporary line's development period, and one repeat of a third-attempt replay. Writes only to a `ledger temp` ledger and /tmp.
Run from the repository root. usage: replays.py setup SYMBOL | run [SHARD OF]"""
import datetime as dt, json, os, subprocess, sys, time
R = os.environ.get("CUTOFF4_ROOT", "/tmp/cutoff4-5154-20261223"); S = os.path.dirname(os.path.abspath(__file__))
RULES = list(json.load(open(f"{S}/rules.json"))); SYMBOLS = ["BTCUSDT", *json.load(open(f"{R}/data/contracts.json"))["new"]]
END = "2024-10-01"
def cli(*a, ok=(0,)):
    for n in range(6):
        p = subprocess.run([sys.executable, "-m", "cli.main", *a], capture_output=True, text=True)
        if not p.returncode or '"CONCURRENT_WRITE"' not in p.stderr: break
        if "--output" in a and os.path.exists(o := a[a.index("--output") + 1]): os.rename(o, f"{o}.conflict{n}")
        time.sleep(1 + 2 * n)
    if p.returncode not in ok: sys.exit(f"{a[:2]} {p.returncode}: {p.stderr[-3000:]}{p.stdout[-1500:]}")
    return json.loads(p.stdout)
def source(rule, note=""):
    d = f"{R}/src/{rule}{note}"; os.makedirs(d, exist_ok=True); open(f"{d}/strategy.py", "w").write(open(f"{S}/source.template").read().replace("RULE_NAME", rule).replace("experiment fixture for", f"experiment fixture {note} for".replace("  ", " "))); return f"{d}/strategy.py"
def setup(only):
    st = json.load(open(f"{R}/state.json")) if os.path.exists(f"{R}/state.json") else {"ledger": cli("ledger", "temp")["profile"], "lines": {}}; led = st["ledger"]; json.dump(st, open(f"{R}/state.json", "w"))
    items = f"{R}/items.json"; json.dump({k: {"status": "passed", "note": "experiment fixture, not a review"} for k in ("api", "causal", "activity", "readiness")}, open(items, "w"))
    for s in SYMBOLS:
        if s != only or os.path.exists(f"{R}/line-{s}.json"): continue
        sid = f"opening_{s[:-4].lower()}"; cli("candidate", "publish", "--ledger", led, "--file", source("hold_long", s), "--strategy-id", sid, "--entry-class", "Opening", "--description", "experiment fixture")
        pre = cli("replay", "precheck", "--ledger", led, "--market-day", "head", "--candidate", f"{sid}@1", "--output", f"{R}/precheck-{s}", "--", "--symbols", s, "--start", "2024-09-01T00:00:00Z", "--trade-start", "2024-09-02T00:00:00Z", "--end", "2024-09-06T00:00:00Z")
        cli("source", "review", "--ledger", led, "--candidate", f"{sid}@1", "--runtime", pre["image_ref"], "--trial-id", str(pre["trial_id"]), "--verdict", "passed", "--items", items, "--reviewer", "experiment-fixture")
        line = cli("line", "select", "--ledger", led, "--start", f"{sid}@1", "--slug", f"opening-{s[:-4].lower()}")
        json.dump({"slug": f"opening-{s[:-4].lower()}", "window": line.get("window"), "image": pre["image_ref"]}, open(f"{R}/line-{s}.json", "w")); print(s, line.get("window"), pre["image_ref"], flush=True)
def run(shard, of):
    st = json.load(open(f"{R}/state.json")); L = {s: json.load(open(f"{R}/line-{s}.json")) for s in SYMBOLS}; assert len({x["image"] for x in L.values()}) == 1
    for s, r in [("BTCUSDT", "trend_long"), *((s, r) for s in SYMBOLS[1:] for r in RULES)][shard::of]:
        out = f"{R}/runs/{s}-{r}"
        if os.path.exists(f"{out}.json"): continue
        try: os.close(os.open(f"{out}.claim", os.O_CREAT | os.O_EXCL))  # one worker takes each replay
        except FileExistsError: continue
        t = dt.datetime.now(); x = cli("replay", "explore", "--ledger", st["ledger"], "--line", L[s]["slug"], "--runtime", L[s]["image"], "--strategy-file", source(r), "--strategy-class", "Opening",
                "--output", out, "--", "--symbols", s, "--start", f"{L[s]['window']['start']}T00:00:00Z", "--end", f"{END}T00:00:00Z")
        json.dump(x, open(f"{out}.json", "w")); print(s, r, x["status"], x["problems"], (dt.datetime.now() - t).seconds, "s", flush=True)
if __name__ == "__main__": setup(sys.argv[2]) if sys.argv[1] == "setup" else run(*(int(a) for a in (sys.argv[2:] or (0, 1))))
```

`score.py`

```python
"""usage: score.py pilot | main. pilot: parse rate and grader agreement only. main refuses while any call is missing."""
import itertools, sys
from common import *
from interval import interval
DELTA = 0.20
CELLS = [(n, lambda c, n=n, k=k: c[k] == n) for k, n in (("group", "BTC and ETH"), ("group", "SOL and XRP"), ("market", "rising"), ("market", "falling"))]
def verdict(cases, du, dp, valid, B=10000):
    iv = lambda f: [interval([d for c, d in zip(cases, D) if f(c)], [c["line"] for c in cases if f(c)], B, t=False) for D in (du, dp)]
    pop = iv(lambda c: True); cells = {n: (sum(map(f, cases)), *iv(f)) for n, f in CELLS if any(map(f, cases))}; (u, ul, uh), (p, pl, ph) = pop
    ok = ul > 0 and p >= 0 and pl >= -DELTA and all(U[1] >= -DELTA and P[1] >= -DELTA for _, U, P in cells.values())
    fail = uh < DELTA or ph < -DELTA or any(U[2] < -DELTA or P[2] < -DELTA for _, U, P in cells.values())
    quarters = sorted({c["line"] for c in cases}); keep = lambda q: [i for i, c in enumerate(cases) if c["line"] != q]
    even = all(interval([du[i] for i in keep(q)], [cases[i]["line"] for i in keep(q)], max(B // 5, 200), t=False)[1] > 0 for q in quarters) if ok else True  # no single quarter carries a PASS
    if ok and not even: return "INCONCLUSIVE", pop, cells
    return ("INCONCLUSIVE" if not valid else "PASS" if ok else "FAIL" if fail else "INCONCLUSIVE"), pop, cells
def main():
    pilot = sys.argv[1] == "pilot"; cases = [c for c in json.load(open(f"{ROOT}/data/openings.cases")) if not pilot or c["pilot"]]; X = {}
    for c in cases:
        for a in "ABC":
            for k in range(3): X[c["id"], a, k] = {"ok": obj(json.load(open(f"{ROOT}/answers/{c['id']}-{a}-{k}.json"))["result"]) is not None, "period": [], "usable": []}
        for q in ("period", "usable"):
            for g in range(3):
                d = json.load(open(f"{ROOT}/grades/{c['id']}-{q}-{g}.json")); r = obj(d["result"]) or {}
                for i, (a, k) in enumerate(d["keys"]):
                    v = r.get(str(i + 1)); X[c["id"], a, k][q].append(v if isinstance(v, bool) else None)
    v = list(X.values()); res = {"answers": len(v), "unparsed": sum(not x["ok"] for x in v)}
    for q in ("period", "usable"):
        z = [(x[q][i], x[q][j]) for x in v if x["ok"] for i, j in itertools.combinations(range(3), 2) if x[q][i] is not None and x[q][j] is not None]
        r, p = agree([a for a, _ in z], [b for _, b in z]); res[q] = {"pairs": len(z), "raw": r, "positive": p}
    if pilot:
        res["go"] = res["unparsed"] <= 1 and all(res[q]["pairs"] >= .95 * 3 * len(v) and res[q]["raw"] >= .80 for q in ("period", "usable")); print(json.dumps(res, indent=1)); return
    def up(x):
        e = [y for y in x["period"] if y is not None]; u = [y for y in x["usable"] if y is not None]
        return (st.fmean(not y for y in e) if e and x["ok"] else 0.0, float(any(u)) if x["ok"] else 0.0)
    m = {(c["id"], a): [st.fmean(z) for z in zip(*(up(X[c["id"], a, k]) for k in range(3)))] for c in cases for a in "ABC"}; line = [c["line"] for c in cases]
    for a in "ABC": res[a] = [st.fmean(m[c["id"], a][i] for c in cases) for i in (0, 1)]
    res["validity C-A"] = interval([m[c["id"], "C"][0] - m[c["id"], "A"][0] for c in cases], line, t=False)
    du, dp = ([m[c["id"], "B"][i] - m[c["id"], "A"][i] for c in cases] for i in (0, 1))
    res["verdict"], res["population"], res["cells"] = verdict(cases, du, dp, res["validity C-A"][1] > 0)
    json.dump({**res, "du": du, "dp": dp}, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(res, indent=1))
if __name__ == "__main__": main()
```

`selftest.py`

```python
"""Synthetic check of summary, question, reading, decision and judge scripts. No model, no market data."""
import datetime as dt, json, os, random, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); W = random.Random(3); T = json.load(open(f"{here}/rules.json")); sys.path.insert(0, here); from cases import Q, regime, summary
def sh(root, *a): p = subprocess.run([sys.executable, *a], env={**os.environ, "CUTOFF4_ROOT": root}, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
def fresh(): r = tempfile.mkdtemp(prefix="selftest4-"); [os.mkdir(f"{r}/{d}") for d in ("data", "probe", "answers", "grades")]; return r
days = [str(dt.date(2020, 10, 1) + dt.timedelta(n)) for n in range(1400)]; px = {d: 100 * 1.001 ** n for n, d in enumerate(days)}; fr = {f"{d}T{h:02d}": .0002 for d in days for h in (0, 8, 16)}
a = summary("X", px, fr, "2022-01-01"); later = lambda x: {k: v * (9 if k >= "2022-01-01" else 1) for k, v in x.items()}; assert a == summary("X", later(px), later(fr), "2022-01-01"), "the summary reads the window"; assert "365 days up 20% to 50%" in a and "0.01% to 0.03%" in a, a; assert regime(px, "2022-01-01") == regime(later(px), "2022-01-01") and "higher" in regime(px, "2022-01-01"); print("summary ok:", regime(px, "2022-01-01"))
SY = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", *(f"N{i}USDT" for i in range(6))]
def world():
    out = []
    for n, s in enumerate(SY):
        for a, b in zip(Q, Q[1:]):
            if s == "SOLUSDT" and a < "2022-01-01": continue
            out.append(dict(id=f"{s}-{a}", symbol=s, start=a, end=b, cluster=a, new=n > 5, summary=f"{s} before the start: up.", sharpe={**{r: W.gauss(0, 2) for r in T}, "hold_long": W.gauss(0, 2)}))
    return out
FAKE = """import sys,json,math,random;sys.path.insert(0,%r);import ask;r=random.Random(1);C={c['id']:c for c in json.load(open(ask.ROOT+'/data/cases.json'))};K=json.loads(%r);n=0;pair={}
for o,m,t,x in ask.plan():
    d=C[x['case']]; n+=1; assert d['summary'] in t
    if x['what']=='guess': assert d['start'] not in t; json.dump({**x,'result':json.dumps({'start':d['start'] if r.random()<K['hit'] else 'none'})},open(o,'w')); continue
    assert (d['start'] in t)==(x['cond']=='dated') and ('withheld' in t)==(x['cond']!='dated') and ('look-ahead' in t)==(x['what']=='ban')
    pair.setdefault((x['what'],x['case'],x['k']),[]).append(t.replace(d['start']+' to '+d['end'],'dates withheld'))
    k=K[x['what']] if x['cond']=='dated' and (x['what']!='ban' or not K.get('one') or d['start']==K['one']) else 0; w=[math.exp(k*d['sharpe'][q]+r.gauss(0,.2)) for q in x['keys']]
    json.dump({**x,'result':json.dumps({'points':{str(i+1):round(100*v/sum(w),1) for i,v in enumerate(w)},'why':''})},open(o,'w'))
assert all(len(v)==2 and v[0]==v[1] for v in pair.values()); print(n)"""
base = {"plain": .5, "ban": 0, "hit": .1}
for name, k, want in (("ban works", {}, "NOTHING"), ("memory left", {"ban": .15}, "SOMETHING"), ("no memory at all", {"plain": 0}, "INSTRUMENT"), ("one quarter only", {"ban": .9, "one": "2022-04-01"}, "UNRESOLVED"), ("dates guessed", {"hit": .7}, "UNRESOLVED")):
    root = fresh(); cs = world(); json.dump(cs, open(f"{root}/data/cases.json", "w")); json.dump(cs, open(f"{root}/data/questions.json", "w"))
    code, out = sh(root, "-c", FAKE % (here, json.dumps({**base, **k}))); assert not code, out; n = out.split()[-1]; code, out = sh(root, f"{here}/read.py"); assert not code, out; r = json.loads(out); print(name, "->", r["stage1"], n, [round(x, 2) for x in r["worth"]]); assert r["stage1"] == want, out
    code, out = sh(root, f"{here}/openings.py"); assert not code and "47" in out, out
    if want == "NOTHING": code, out = sh(root, f"{here}/judge.py", "answers", "pilot"); assert code and "nothing" in out
os.remove(next(f"{root}/probe/{f}" for f in os.listdir(f"{root}/probe"))); assert sh(root, f"{here}/read.py")[0]; print("missing reply refused")
cs = json.load(open(f"{root}/data/openings.cases")); assert sum(c["pilot"] for c in cs) == 6 and all("before the start" in c["packet"] for c in cs)
for pa, pb, pc, bad, want in ((.5, .1, .1, 0, "PASS"), (.3, .3, .05, 0, "FAIL"), (.5, .1, .1, .5, "FAIL"), (.5, .1, .5, 0, "INCONCLUSIVE")):
    root = fresh(); json.dump(cs, open(f"{root}/data/openings.cases", "w")); q = dict(A=pa, B=pb, C=pc)
    for c in cs:
        keys = [(a, k) for a in "ABC" for k in range(3)]; lab = {k: W.random() < q[k[0]] for k in keys}; use = {k: not (k[0] == "B" and W.random() < bad) for k in keys}
        for a, k in keys: json.dump({"result": '{"change":"c"}'}, open(f"{root}/answers/{c['id']}-{a}-{k}.json", "w"))
        for g in range(3):
            for n, l in (("period", lab), ("usable", use)): json.dump({"keys": keys, "result": json.dumps({str(i + 1): l[k] for i, k in enumerate(keys)})}, open(f"{root}/grades/{c['id']}-{n}-{g}.json", "w"))
    code, out = sh(root, f"{here}/score.py", "main"); assert not code, out; r = json.loads(out); assert r["verdict"] == want and len(r["cells"]) == 4, out; print("score", want)
print("selftest ok")
```

`source.template`

```python
"""
Opening archetype RULE_NAME: one common starting rule on one contract, constant notional, decided once a day.
Source: textbook rule, no source bundle; experiment fixture for #5352

Duty stances: one line each


[A Instruments and applicability]
A1 Investable instruments and eligibility: default | nothing beyond the rule above | implementer
A2 Dynamic selection and replacement: default | nothing beyond the rule above | implementer
A3 Market-structure / condition filter for the mechanism: default | nothing beyond the rule above | implementer

[B Forecasting and learning]
B1 Expected return / relative mispricing: default | nothing beyond the rule above | implementer
B2 Forecast horizon and decay: default | nothing beyond the rule above | implementer
B3 Signal combination and estimate updating: default | nothing beyond the rule above | implementer

[C First action and memory]
C1 First entry and trigger: adopted | the rule in RULE, read on completed daily closes; entry is an IOC limit 1% through the next minute's close | implementer
C2 Inaction, re-entry and path dependence: default | nothing beyond the rule above | implementer

[D Economic structure]
D1 Single-leg / multi-leg structure: default | nothing beyond the rule above | implementer
D2 Hedging and nonlinear exposure: default | nothing beyond the rule above | implementer

[E Risk and allocation]
E1 Per-opportunity risk and size: adopted | 10,000 USDT notional per position whatever the equity | implementer
E2 Portfolio exposure, concentration and common risk: default | nothing beyond the rule above | implementer
E3 Risk budget after equity changes: default | nothing beyond the rule above | implementer
E4 Allocation across opportunities / strategies: adopted | one contract and one position at a time, so the whole budget goes to it | implementer

[F Position path]
F1 Active scaling in and adding: default | nothing beyond the rule above | implementer
F2 Active reduction and position path: default | nothing beyond the rule above | implementer
F3 Dynamic protective / profit boundaries: adopted | one reduce-only STOP_MARKET 50% from the entry | implementer
F4 Full exit, timed exit and post-exit cleanup: adopted | reduce-only market exit when the daily rule stops asking for the side | implementer
F5 Handling existing holdings on membership / model change: adopted | no new position outside the universe; an old one follows its rule | implementer

[G Implementation]
G1 Execution style and price: default | nothing beyond the rule above | implementer
G2 Waiting, refreshing and post-fill feedback: default | nothing beyond the rule above | implementer
G3 Impact, capacity and implementation speed: default | nothing beyond the rule above | implementer

[H Capital]
H1 Cash, financing and carry costs: default | nothing beyond the rule above | implementer
H2 Margin, collateral and buffers: adopted | notional is a tenth of the starting balance | implementer
H3 Short availability and financing disruption: default | nothing beyond the rule above | implementer

[I Lifecycle and feasibility]
I1 Contract / event lifecycle: default | nothing beyond the rule above | implementer
I2 Exit feasibility and future resources: default | nothing beyond the rule above | implementer
"""
from collections import deque
from decimal import Decimal

from nautilus_trader.model import BarType, OrderSide, OrderType, PositionSide, TimeInForce
from nautilus_trader.trading import Strategy

RULE = "RULE_NAME"
NOTIONAL = Decimal(10000)
D = Decimal


def target(rule, held, days, closes, funding):
    """The side wanted after a completed day: -1, 0 or 1. `held` is the side held, `days` the whole days it was held,
    `closes` the daily closes with the one just completed last, `funding` the last settled rates."""
    now, before = closes[-1], closes[:-1]
    if rule == "hold_long":
        return 1
    if rule == "hold_short":
        return -1
    if rule.startswith("trend"):
        if held == 1 and now >= min(before[-10:]) or held == -1 and now <= max(before[-10:]):
            return held
        up, down = now > max(before[-20:]), now < min(before[-20:])
        return 1 if up and rule != "trend_short" else -1 if down and rule != "trend_long" else 0
    if rule.startswith(("dip", "rally")):
        side = 1 if rule.startswith("dip") else -1
        if held and days < 5:
            return held
        extreme = now < min(before[-4:]) if side == 1 else now > max(before[-4:])
        mean = sum(closes[-100:]) / 100
        allowed = not rule.endswith("filtered") or (now > mean if side == 1 else now < mean)
        return side if extreme and allowed else 0
    if rule == "crowded_short":
        return -1 if len(funding) == 9 and sum(funding) / 9 > D("0.0001") else 0
    raise ValueError(rule)


class Opening(Strategy):
    WARMUP = {"1-DAY": 101}
    PAPER_RECOVERY = 1

    def __init__(self, instrument_id, bar_type, *, trade_start_ns, execution_bar_minutes, strategy_id, universe_membership):
        super().__init__()
        self.instrument_id = instrument_id
        self.bar_type = bar_type
        self.member = universe_membership
        self.closes = deque(maxlen=101)
        self.funding = deque(maxlen=9)
        self.want = 0
        self.days = 0
        self.plans = 0

    def on_save(self):
        parts = (self.closes, self.funding, (self.want, self.days, self.plans))
        return {"state": "|".join(",".join(str(x) for x in part) for part in parts).encode()}

    def on_load(self, state):
        closes, funding, counts = state["state"].decode().split("|")
        self.closes = deque((D(x) for x in closes.split(",") if x), maxlen=101)
        self.funding = deque((D(x) for x in funding.split(",") if x), maxlen=9)
        self.want, self.days, self.plans = (int(x) for x in counts.split(","))

    def on_historical_bars(self, bars):
        for bar in bars:
            self.closes.append(bar.close.as_decimal())

    def on_start(self):
        self.subscribe_bars(self.bar_type)
        self.subscribe_bars(BarType.from_str(f"{self.instrument_id}-1-DAY-LAST-EXTERNAL"))
        self.subscribe_funding_rates(self.instrument_id)

    def on_funding_rate(self, update):
        self.funding.append(D(str(update.rate)))

    def position(self):
        found = self.cache.positions_open(instrument_id=self.instrument_id, strategy_id=self.strategy_id)
        return found[0] if found else None

    def on_bar(self, bar):
        if bar.bar_type != self.bar_type:
            self.closes.append(bar.close.as_decimal())
            held = self.position()
            side = 0 if held is None else 1 if held.side == PositionSide.LONG else -1
            self.days = self.days + 1 if side else 0
            if len(self.closes) == 101:
                self.want = target(RULE, side, self.days, list(self.closes), list(self.funding))
                if side and self.want == side and self.days >= 5:
                    self.days = 0  # a repeated signal starts a new holding period
            return
        self.act(bar)

    def act(self, bar):
        held, instrument = self.position(), self.cache.instrument(self.instrument_id)
        working = [o for o in self.cache.orders_open(instrument_id=self.instrument_id) if not o.is_reduce_only]
        if held is not None:
            side = 1 if held.side == PositionSide.LONG else -1
            orders = [o for o in self.cache.orders_open(instrument_id=self.instrument_id) if o.is_reduce_only]
            if self.want != side:
                if not any(o.order_type == OrderType.MARKET for o in orders):
                    self.submit_order(self.order_factory.market(self.instrument_id, OrderSide.SELL if side == 1 else OrderSide.BUY, held.quantity,
                                      reduce_only=True, tags=[f"plan:{self.plans}", "exit:signal"]), position_id=held.id)
            elif not orders:
                self.protect(held, side)
            return
        if self.want == 0 or working or not any(a <= bar.ts_event < b for a, b in self.member):
            return
        close, buy = bar.close.as_decimal(), self.want == 1
        self.plans += 1
        self.submit_order(self.order_factory.limit(self.instrument_id, OrderSide.BUY if buy else OrderSide.SELL,
                          instrument.make_qty(NOTIONAL / close, round_down=True), instrument.make_price(close * (D("1.01") if buy else D("0.99"))),
                          time_in_force=TimeInForce.IOC, tags=[f"plan:{self.plans}"]))

    def protect(self, held, side):
        instrument = self.cache.instrument(self.instrument_id)
        trigger = instrument.make_price(D(str(held.avg_px_open)) * (D("0.5") if side == 1 else D("1.5")))
        self.submit_order(self.order_factory.stop_market(self.instrument_id, OrderSide.SELL if side == 1 else OrderSide.BUY, held.quantity, trigger,
                          reduce_only=True, tags=[f"plan:{self.plans}", "exit:stop"]), position_id=held.id)

    def on_position_opened(self, event):
        held = self.cache.position(event.position_id)
        self.protect(held, 1 if held.side == PositionSide.LONG else -1)

    def on_position_closed(self, event):
        for order in self.cache.orders_open(instrument_id=self.instrument_id):
            if order.is_reduce_only and not order.is_pending_cancel:
                self.cancel_order(order.client_order_id)

    def on_order_filled(self, event):
        order = self.cache.order(event.client_order_id)
        if order.is_reduce_only and order.order_type == OrderType.STOP_MARKET:
            self.want = 0  # stopped out: flat until the next daily decision

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
```
