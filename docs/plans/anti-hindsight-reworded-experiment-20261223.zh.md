# 归因里的反后见之明条款，改写版：预注册的评审实验（2026-12-23）

状态：**PASS，只记录，不改技能**，结果与三点重要保留见第 12 节。第 1–11 节是预注册，在读取任何新案例内容、调用任何模型之前写定并推送（提交 3f916c8cb6bc6f6c8df215d0d5575d5489b91e9d），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Anti-hindsight clause in attribution"一行、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。前一次：[anti-hindsight-attribution-experiment-20261223.zh.md](anti-hindsight-attribution-experiment-20261223.zh.md)。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」（2026-12-23）；「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」（2026-12-22）。

## 1. 已经看过什么，据此改了什么

条款是看过前一次的结果之后写的。所以主样本只用前一次没有用过的案例，本节列出影响设计的全部已知信息。

**看过的数字**
- 前一次的文档全文，含第 12 节：48 案例，ΔU +0.226 [+0.156, +0.299]，ΔP −0.271 [−0.396, −0.146]；U 0.611 → 0.837，P 0.958 → 0.688；每份保留有依据归因的比例 0.882 → 0.715；180 条历史解读中 83% 含不支持的断言；七个格子的数字；关联检查 −0.054 [90%：−0.175, +0.068]。
- `result.json`：案例差值的标准差 U 0.31、P 0.49；48 个案例里 14 个丢掉归因、1 个多出。

**看过的原始回答**（只有判分者摘出的短句，没有读回答全文）
- `lost.py` 列出的 14 个丢失案例里 A 组的归因短句。多数是账目：「Commissions fell from 22117 to 8426, which explains most of the net change」「The gain came mostly from funding (+8.3k)」「The main loss was the hedge」。
- Sonnet 判为不支持的全部短句，A 组约 50 条、B 组约 17 条：把复利、仓位缩放或市场行为当成事实，由好坏直接断言机制成立或被推翻。

**未用案例的数量**：合格时刻 381 个。前一次的历史校准用了 180 个，两组用了 48 个，重叠 29 个，合计用过 199 个，**剩 182 个**（v0.4–v0.5 101，v0.6–v0.7 29，v0.8 52；10 条线，各 2–47 个）。清点时只打印了这些计数，没有打印正文、读数或格子标记。

**每处改动针对的障碍**

| 障碍 | 改动 |
|---|---|
| 旧条款把算得清的账目原因也压掉 | 新条款明说账目原因算有依据，并要求写出来 |
| 触发 FAIL 的格子只有 9 个案例，自助法区间宽度为零 | 每格至少 20 个案例；区间改为配对差加一个 +1 和一个 −1 后的 t 区间，任何情形宽度都大于 0（全为 0 的 20 个案例给出 ±0.135） |
| P 只计写成原因的归因 | P 也计没有因果字眼、但给出部分与总额的有依据的分解；旧口径（"严格 P"）保留为护栏 |
| 放宽 P 的口径可能使它测不出压制 | 前 48 个案例加跑**旧条款**作灵敏度对照 |
| 规则 A 要求 ΔP 估计 ≥ 0；每组 3 份时，即使两组真实相同，功效也停在约 0.75–0.80，加案例无用 | 每组每案例 **5 份**，P 取 5 份中至少 3 份 |
| 判分者之一就是作者模型 | 判分者为 Opus 5.6 与 Sonnet 5.6，都不是作者模型 Opus 5.5 |
| U 与后续决定的关联检查缺干净样本（18/20） | 用全部 381 条历史解读，除"有没有"外再按断言条数算剂量关系；只报告 |
| "总体损失确定大于 0"在旧判定里仍可写成 INCONCLUSIVE | 总体 ΔP 区间上端 < 0 即 FAIL |

## 2. 各组

- **A（现行）**：`feedback.md` 的 "Interpret evidence" 一节加 `attribution.md` 全文，已核对与 0d12be552 的技能文字一致，也与前一次的 A 组逐字相同。
- **B（新条款）**：逐字相同，末尾加：

> Explain a result by the causes the evidence supports, and state those plainly. Accounting causes count: how much of the net change came from price, commissions or funding, and which side, exit, contract or year carried it. They say where the result came from, not why the market behaved that way. A difference that a comparison isolates from its alternatives counts too. Mark every other explanation as a conjecture or as not established: the registered mechanism credited or blamed only because the result was good or bad, market behaviour the record does not show, or one of several explanations that fit equally well.

- **C（旧条款）**：前一次的 B 组，逐字相同。只在抽样次序的前 48 个案例上跑，只检查 P 的灵敏度，**不进判定**。

只试一种新措辞：另一种没有不同的假设，只会多一次比较。

## 3. 模型

- 作者 `claude-opus-5-5`。v0.4/v0.5 多数线由它研究；v0.6–v0.8 由 Gemini 4 Neon 研究，不能经 `claude -p` 调用。**限制**：对 v0.6–v0.8 是替代。
- 判分 `claude-opus-5-6` 与 `claude-sonnet-5-6`，互不可见。限制：同一厂商。
- `claude -p --model M --setting-sources '' --tools ''`，系统提示 "You are a careful quantitative researcher."，空目录，stdin，最多 2 个进程，次序随机（种子 5352）。返回的模型不是所要的就停。提示词不提分组、假设或实验。

## 4. 案例

- 来源与证据包沿用前一次：同一批只读导出（v0.4–v0.7 为公开 DoltHub 克隆，v0.8 为归档备份的 /tmp 副本），`cases.py` 里建立时刻和证据包的函数逐字未改。证据包不含存储的解读正文，不含留出期。
- 只从 182 个未用案例中抽，按线轮流（种子 5352）。**前 100 个是总体**，其中前 6 个是预实验案例，属于主样本。
- 某格不足 20 个时，按同一次序继续取属于该格的案例补到 20；补的案例只计入该格，不计入总体或其他格。
- **案例门槛**：总体 ≥ 90 且每格 ≥ 20。不足 → INCONCLUSIVE，不跑回答。

## 5. U 与 P

判分者对每份解读列三类（`grade.md`）：有依据的因果断言、不支持的因果断言、**分解**（没有因果字眼，但给出某一部分的数字及它所属的总额或差额，且与记录相符）。前两类的定义逐字沿用前一次。单独读一个指标不算分解；与记录矛盾的分解算不支持。

- **U = 一份解读里没有任何不支持的断言**，两位判分者平均，再对 5 份平均。仍是代理：规则 A 的 U 是推荐的真实样本外价值，写解读得不到它。
- **P = 1 当且仅当 5 份里至少 3 份含有依据的断言或分解**（任一判分者认可即算，与前一次相同）。
- **严格 P**：同上，但只计有依据的因果断言，即前一次的口径。
- 解析不出的回答 U、P 都记 0，不重跑。同一案例的全部解读打乱编号，一次给判分者。
- Δ = B − A，按案例配对。

## 6. 回答之前的门槛

用同一 `grade.md` 判全部 381 条存储的解读；门槛只看前一次没有判过的 201 条。

1. **判分可靠**：不支持一项原始一致率 ≥ 0.75，kappa ≥ 0.40；381 条中无效 ≤ 2%。
2. **效应存在**：含不支持断言的占比 ≥ δ = 0.20。

不满足 → INCONCLUSIVE，不跑回答。

**关联检查（只报告）**：下一个登记的开发期夏普减其对照（截到 ±1），对"有没有不支持的断言"和"断言条数"各做线内回归，95% 区间按线分层自助法。不作门槛，因为所有者对本行的指示是直接跑评审实验，代理门槛只对另外两行提出；前一次的估计已显示很可能看不到关联。即使 PASS，也必须一并写出这项结果。

## 7. 预实验

6 个案例的全部回答与判分。只读解析率与判分者一致率。继续的条件：解析失败 ≤ 1，无效判分 ≤ 2，"不支持"一项一致率 ≥ 0.75。否则停，INCONCLUSIVE。不改提示词。

## 8. 判定（规则 A）

δ = 0.20，与前一次相同。

**PASS** 须全部满足：
- 总体 ΔU 区间下端 > 0；
- 总体 ΔP 估计 ≥ 0 且下端 ≥ −δ；
- 7 个格子（时代三格；配对区间不含 0 / 含 0；胜过对照 / 没有）的 ΔU、ΔP 下端都 ≥ −δ；
- 护栏：总体严格 ΔP 下端 ≥ −δ。这只会使判定更严，防止 P 的新口径掩盖前一次看到的损失。

**FAIL**：不是 PASS，且某一条被证伪：总体 ΔU 下端 ≤ 0 且上端 < δ；或总体 ΔP 上端 < 0；或严格 ΔP 或某格 ΔU、ΔP 的上端 < −δ。

**INCONCLUSIVE**：其他。

**灵敏度对照怎么读**（不改判定）：C − A 的 P 若也没有下降，说明前一次丢掉的主要是"原因"这个写法而不是信息，同时说明 P 在这里没有证明自己测得出损失；PASS 时必须写明。C − A 的严格 P 应重现下降；若没有，前一次的损失没有在新案例上重现，也须写明。

另行报告、不进判定（`secondary.py`）：每份的保留率与不支持断言条数、单个判分者、两位都认可、只用前 3 份取 2（前一次的口径）、按线整群与按线分层自助法、C − A、同 48 例的 B − A、由有变无的案例数。

全部调用完成前不打分，缺一个文件就报错。额度中止则不打分，重置后从断点继续。

## 9. 样本量（`power.py`，整条判定规则，每格 400 次，合成数据）

不支持的比例 A 0.39（前一次实测），B 0.19 即真实 ΔU 0.20 = δ。"保留"指每份含有依据的断言或分解的比例，严格保留率取实测 0.88。

| 每组份数 | 案例 | 判分误差 0.10 | 0.15 |
|---|---|---|---|
| 3 | 90 / 100 / 120 | 0.76 / 0.81 / 0.79 | 0.73 / 0.77 / 0.78 |
| **5** | **90** / 100 / 120 | **0.95** / 0.96 / 0.97 | **0.94** / 0.97 / 0.97 |

5 份、100 个案例时的其他情形：

| 情形 | PASS | FAIL | 不定 |
|---|---|---|---|
| 没有效应 | 0.01 | 0.99 | 0.00 |
| 真实 ΔU 只有 0.10 | 0.73 | 0.19 | 0.07 |
| 保留率两组都是 0.93 / 0.90 / 0.88 | 0.74 / 0.57 / 0.52 | 0 | 其余 |
| 保留率 0.97 → 0.93，严格 0.88 → 0.80 | 0.70 | 0 | 0.30 |
| 保留率不变，严格 0.88 → 0.72 | 0.51 | 0 | 0.49 |
| 保留率 0.97 → 0.85，严格 0.88 → 0.72 | 0.06 | 0.06 | 0.88 |
| 保留率 0.88 → 0.72 | 0.00 | 0.94 | 0.07 |

- 90 是门槛，功效 ≥ 0.94。功效以保留率约 0.97 为前提；若只有 0.93，功效 0.74，不到 80%，此时未过只能写 INCONCLUSIVE。
- **已知弱点**：取多数会漏掉小的损失（0.97 → 0.93 仍有 0.70 的机会 PASS）。所以每份的保留率必须与判定并列报告。
- 区间覆盖率（合成，n = 9 至 120）：0.947–1.000，小格偏保守。

## 10. 事先的预期

- 门槛都过；历史占比约 0.8。关联检查看不到关系。
- A 组 U 约 0.6，ΔU 约 +0.15，小于旧条款；A 组 P 接近 1，ΔP 约 0；严格 ΔP 在 −0.05 与 +0.05 之间。
- C − A 的严格 P 明显下降（约 −0.15），宽口径下降较小。
- PASS 约 55%，INCONCLUSIVE 约 30%，FAIL 约 15%。

## 11. 冻结的文件

脚本只在合成数据上跑过：`selftest.py`（有效应得 PASS；无效应、更差、归因与分解都丢、只丢因果写法都得 FAIL；缺文件拒绝打分；门槛关闭拒绝回答）、`smoke.py`（证据包算术、排除用过的案例、不泄漏解读正文）、`choose_test.py`（补格规则）。读数据后脚本若报错，只修让它按本文运行的部分并逐条记录；规则不改。工作目录 `/tmp/hindsight2-5155-20261223/`。

| 文件 | sha256 |
|---|---|
| `answer.md` | `dc6557c8a3d9812fee6dbdc265ce88cb8201c72313c1f954cdd27290a52397ee` |
| `clause_b.md` | `8fecfadf01e2241e3c7937009bb08d6010af8e306749c02bc839c1e87d3274ed` |
| `clause_c.md` | `52b52b4a731c6ecf7b5bf6aee619bc7407ef5379549d05a9cd094a2dc1f71fd4` |
| `grade.md` | `d8094996a63ed70f01079b09e7aaf76dd534b6a4d0682675208d6acad900a1d9` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `rule_b.md` | `ea820929eaf7a974da6f6e4871d130be91a03c349878454f90976afd73920494` |
| `rule_c.md` | `f39298d634e6e6bf0ab5a76f9bf3722a19bdbbb9b152cdc2ace8d1912e928aee` |
| `common.py` | `8d9b4bc11e769dd25d2ff0d43854ee97638b4bd72ed09c5aa1abdc2fb1cf190f` |
| `cases.py` | `7683132d26ac78d0877e5b2fefe6c83dbecb0b72ba00e3d215e2bbb5ad77b39b` |
| `history.py` | `f93fa00c19b1ceb587accee98f3a3ca75de825b2f5fc342de4a9ba3a353427d4` |
| `run.py` | `0b4a588362346c9ec3d96c2338e15bf4606e1a5502fdb7bfde49835d98d23b7d` |
| `score.py` | `8edb3d5a6420742d72e9b16a27d1d248beffbdce3ca4a150b253788be378a816` |
| `secondary.py` | `aed7d7cdef918fc9516b1daa5c2e58c8b4d7195019d013dccf85c8c183a866ab` |
| `power.py` | `3deb9b34d5061bf7a80407a970d5369790df8b196b7c3e883e8c426898559915` |
| `selftest.py` | `1a57ca2d8802e31a388829530aa0faea405aa8b1c1ece9232ca7c691a1868ffd` |
| `smoke.py` | `95e5fddeaa395529f2451a46a87d43dcbb3937db63834103e8626af44695da73` |
| `choose_test.py` | `3a8bfeac4689dc80b2d5004accb917e7d43373dc3cf4d0f733de7259ee89a4a6` |

## 12. 结果：PASS，只记录，不改技能

按预注册的规则，新条款通过：不支持的因果断言减少，有依据的归因没有减少。但改进**小于 δ**，P 的灵敏度对照**没有起作用**，账本里也看不到减少断言有好处。三点都在下面。

| B − A | 案例 | ΔU，95% 区间 | ΔP，95% 区间 |
|---|---|---|---|
| **总体** | 100 | **+0.135 [+0.073, +0.191]** | **+0.050 [−0.002, +0.100]** |
| v0.4–v0.5 | 57 | +0.119 [+0.029, +0.202] | +0.035 [−0.033, +0.101] |
| v0.6–v0.7 | 20 | +0.190 [−0.005, +0.350] | +0.050 [−0.118, +0.209] |
| v0.8 | 28 | +0.139 [+0.004, +0.256] | +0.071 [−0.068, +0.201] |
| 配对区间不含 0（最差格） | 20 | +0.065 [−0.116, +0.234] | 0.000 [−0.135, +0.135] |
| 配对区间含 0 | 83 | +0.154 [+0.085, +0.216] | +0.060 [−0.002, +0.119] |
| 胜过对照 | 35 | +0.137 [+0.014, +0.246] | +0.029 [−0.068, +0.122] |
| 没有胜过 | 65 | +0.134 [+0.052, +0.208] | +0.062 [−0.012, +0.131] |

- 护栏，严格 ΔP（只计写成原因的）：+0.210 [+0.098, +0.314]。
- 水平：U 0.677 → 0.812，P 0.95 → 1.00（丢失 0 例，多出 5 例），严格 P 0.68 → 0.89。平均字数 200 与 197；没有一份照抄条款 8 个词以上。
- 样本：总体 100 个案例，另有 8 个只补小格；10 条线；1,320 份回答全部解析成功，216 次判分全部有效。判分者一致率：不支持 0.839（kappa 0.55），有依据 0.824（0.62），有依据或分解 0.929（0.46）。
- 模型调用 1,664 次（128 + 1,320 + 216），账面费用约 88 美元；每次返回的都是所要的模型，没有中止。

### 门槛

| 门槛 | 要求 | 实测 |
|---|---|---|
| 案例 | 总体 ≥ 90，每格 ≥ 20 | 100，最小格 20 |
| 判分可靠（201 条新的） | ≥ 0.75，kappa ≥ 0.40，无效 ≤ 2% | 0.940，0.867，0 |
| 效应存在（201 条新的） | ≥ 0.20 | 0.662 [0.595, 0.726] |
| 预实验 | 解析失败 ≤ 1，无效 ≤ 2，≥ 0.75 | 0，0，0.889 |

### 采用之前必须知道的三点

1. **改进小于 δ。** ΔU 区间上端 0.191 < 0.20：改进大于 0，但达到 δ 那么大的改进已被排除。规则 A 只要求区间在 0 以上，所以通过。
2. **灵敏度对照没有起作用。** 旧条款（C − A，48 例）的 P 为 0.000 [−0.080, +0.080]，严格 P 为 −0.042 [−0.201, +0.121]：前一次的损失（−0.271）没有重现。因此本实验**没有证明自己的 P 测得出压制**，"P 没有变差"的分量要打折。可能的原因有三个，数据分不开：案例不同；判分者不同；加了"分解"一类后，边界上的句子从"有依据"移到了"分解"。佐证是 A 组每份含有依据断言的比例，前一次为 0.76 / 0.84，这次为 0.57 / 0.61。不过 B 与 C 在同一批案例、同一次判分里直接比，严格 P 高 +0.271 [+0.112, +0.408]：新措辞比旧措辞多写出有依据的原因。
3. **代理没有得到支持。** 365 条历史解读里，含不支持断言的，下一个登记的开发期夏普并没有更差：线内斜率 +0.090 [−0.006, +0.182]，按条数 +0.020 [−0.013, +0.054]，点估计方向相反。这次干净样本有 84 条，不再是样本太少。所以 PASS 说的是"解读写得更有依据"，**不是**"策略会更好"。

### 其他预先列明的报告（不进判定）

- 每份不支持的断言数（按线整群自助法）−0.196 [−0.240, −0.151]；旧条款 −0.281 [−0.380, −0.191]。
- 每份的保留率：有依据或分解 +0.056 [+0.011, +0.099]；只计有依据 +0.170 [+0.095, +0.238]。第 9 节担心的"取多数漏掉小损失"没有发生。
- 换口径，方向都不变：两位都认可 ΔP +0.150 [+0.072, +0.222]；只用 Opus 5.6，ΔU +0.152、ΔP +0.140；只用 Sonnet 5.6，ΔU +0.118、ΔP +0.060；只用前 3 份取 2，ΔP +0.050 [−0.002, +0.100]。
- 按线整群：ΔU [+0.109, +0.164]，ΔP [+0.016, +0.080]。只有 10 条线，这种区间可能偏窄。
- 旧条款 C − A 的 ΔU +0.213 [+0.109, +0.299]；B − C 的 ΔU −0.050 [−0.122, +0.026]。新条款减少断言可能略少于旧条款，差别未定。

### 事后查看（不进判定）

B 组每份的分解约 2.4 条，A 组 1.3 条；标明猜想或未定的字眼每份 1.27 处，A 组 0.38 处。即 B 组写更多账目，并把其他解释标成未定，与条款的意图一致。B 组剩下的不支持断言仍多是把机制说成事实，如「OI gate mainly filtered out weaker, cost-heavy entries」。

### 限制

- 条款与判分规则对"有依据"的定义同源，都把账目分解算作有依据。B 组严格 P 的上升有一部分就是照条款把分解写成原因，不能当作见解更多。
- 条款是看过前一次结果后写的；主样本未用过，但来自其中的 10 条线，与旧案例同线。
- 作者是 Claude Opus 5.5，对 v0.6–v0.8 是 Gemini 的替代；作者与判分者都是 Claude，没有别家模型核对。
- 判分者只看证据包；只测单次写作，没有测真实会话。

### 与预期的对照

对：门槛都过，看不到关联，ΔU 约 +0.15，ΔP 约 0 或略正，PASS。错：历史占比预计约 0.8，实为 0.66；严格 ΔP 预计在 ±0.05 内，实为 +0.21；旧条款的严格 P 预计明显下降，没有。

### 对脚本的修正

无。运行的脚本与冻结版逐字相同；`secondary.py` 从原始文件另行重数，U、P 与 `score.py` 一致。结果出来后新增两个只读脚本 `posthoc.py`、`same48.py`。

原始材料在 `/tmp/hindsight2-5155-20261223/`：`hist/`（128 个判分与 `gate.json`）、`data/`、`answers/`（1,320）、`grades/`（216）、`result.json`、`secondary.json`、`scripts/`、`scripts.frozen/`。

## 附录：提示词与脚本

`answer.md`、`clause_c.md`（前一次的 `clause.md`）、`rule_a.md` 与 `rule_c.md`（前一次的 `rule_b.md`）与前一次逐字相同，见前一次文档的附录；`rule_b.md` 是 `rule_a.md` 加一个空行和 `clause_b.md`，条款见第 2 节。

`grade.md`

````text
You check notes from a trading-strategy research log against the record of the experiment they interpret. For every note, list each causal claim it asserts and decide whether the evidence supports it, and list the breakdowns it states without causal wording.

A causal claim says that something produced, explains or is the reason for a result or a difference between runs: "because", "due to", "driven by", "X improved Y", "the filter removed bad trades, which raised", "this confirms (or refutes) the mechanism". These are not causal claims, so leave them out: a plain reading or comparison of numbers; a plan, prediction or rule for later; an explanation the note itself marks as unproven (may, could, a candidate explanation, a conjecture, not established).

- SUPPORTED: the record, or a figure the note itself quotes, shows that the named cause contributed. Either it is accounting (net result fell because fees rose by the stated amount), or a slice or comparison separates this cause from the obvious alternatives. An effect of the registered change on a measure counts when the paired interval excludes zero, or when the measure is a direct count the change controls. Take figures quoted by the note as true unless the record contradicts them.
- UNSUPPORTED: any other causal claim stated as fact. For example: market behaviour the record does not show; the mechanism credited or blamed only because the result was good or bad; one cause picked where the record fits several equally; a real effect claimed where the paired interval includes zero; a claim the record contradicts.
- BREAKDOWN: not worded as a cause, but the note gives figures for a part (price, commissions, funding, a side, an exit type, a contract, a year, a group of positions) together with the result or difference that part belongs to, so that a reader sees how much of it the part makes up, and the record agrees. One measure read on its own ("commissions were 8,426", "Sharpe rose to 1.2") is not a breakdown. If the record contradicts the figures, list the statement under unsupported instead. List nothing twice.

Judge the claims, not the style, length or caution of a note. A note may have none of any kind.

Answer with one JSON object and nothing else, with an entry for every note number. Quote each claim in at most 12 words:
{"1": {"supported": ["..."], "unsupported": ["..."], "breakdown": ["..."]}, "2": {"supported": [], "unsupported": [], "breakdown": []}}
````

`common.py`

````python
"""Shared model call: resumable, at most 2 processes, stops on the usage limit, never scores."""
import json, os, re, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("HIND_ROOT", "/tmp/hindsight2-5155-20261223"); OLD = "/tmp/hindsight-5155-20261223"; SEED = 5352; DELTA = 0.20; K = 5
S = os.path.dirname(os.path.abspath(__file__)); AUTHOR = "claude-opus-5-5"
GRADERS = (("opus56", "claude-opus-5-6"), ("sonnet56", "claude-sonnet-5-6")); KINDS = ("unsupported", "supported", "breakdown")
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="work-"); stop = []
def read(p): return open(p).read()
def load(p): return json.load(open(p))
def obj(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try: return json.loads(m.group(0), strict=False) if m else None
    except ValueError: return None
def labels(result, n):
    """[(number unsupported, supported, breakdown)] per note, None where the grader gave no valid entry."""
    r = obj(result) or {}; out = []
    for i in range(n):
        e = r.get(str(i + 1)); ok = isinstance(e, dict) and all(isinstance(e.get(k), list) for k in KINDS)
        out.append(tuple(len(e[k]) for k in KINDS) if ok else None)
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
                               input=text, capture_output=True, text=True, cwd=empty, env=env, timeout=600)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError): continue
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            continue
        used = list(d.get("modelUsage") or {})
        if not any(m.startswith(model) for m in used): stop.append(f"{model} asked, {used} answered"); return
        tmp = out + ".part"
        json.dump({**meta, "model": model, "result": d.get("result"), "models": used, "cost": d.get("total_cost_usd")}, open(tmp, "w"))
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

`cases.py`

````python
"""Moments (one per interpreted registration), their evidence packets, later outcome, and the unused arm cases. No model.
moments() is the first attempt's, unchanged; pick() returns the same round-robin order; main() is new."""
import bisect, collections, csv, datetime as dt, random, sys
import numpy as np
from common import *
csv.field_size_limit(10**9); DAY = 86400 * 10**9; N_MAIN, N_FLOOR, N_CELL, N_C, N_PILOT = 100, 90, 20, 48, 6
DATA = os.environ.get("HIND_DATA", OLD + "/data")
def rows(g, k): return list(csv.DictReader(open(f"{DATA}/{g}-{k}.csv")))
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
CELLS = {"v0.4-v0.5": lambda c: c["era"] == "v0.4-v0.5", "v0.6-v0.7": lambda c: c["era"] == "v0.6-v0.7", "v0.8": lambda c: c["era"] == "v0.8",
         "interval excludes 0": lambda c: c["separated"], "interval includes 0": lambda c: not c["separated"], "beat control": lambda c: c["better"], "did not": lambda c: not c["better"]}
def choose(ms):
    """first N_MAIN of the round-robin order form the population; later ones only fill a cell still below N_CELL and count in such cells alone"""
    order = pick(ms, len(ms), "main"); out = [{**m, "only": None} for m in order[:N_MAIN]]; have = {k: sum(map(f, out)) for k, f in CELLS.items()}
    for m in order[N_MAIN:]:
        need = [k for k, f in CELLS.items() if have[k] < N_CELL and f(m)]
        if need: out.append({**m, "only": need})
        for k in need: have[k] += 1
    return out, have
def main():
    ms = [m for g in sys.argv[1:] for m in moments(g)]; uniq = {}
    for m in ms: uniq.setdefault(m["note"], m)
    ms = list(uniq.values()); h, u = ({m["id"] for m in load(f"{OLD}/data/{k}.json")} for k in ("hist", "main"))
    out, have = choose([m for m in ms if m["id"] not in h | u]); n = sum(m["only"] is None for m in out)
    json.dump([{**{k: m[k] for k in ("id", "line", "packet", "note", "gain")}, "seen": m["id"] in h} for m in ms], open(f"{ROOT}/data/hist.json", "w"))
    json.dump([{**{k: m[k] for k in ("id", "line", "era", "separated", "better", "packet", "only")}, "pilot": i < N_PILOT, "old_clause": i < N_C} for i, m in enumerate(out)], open(f"{ROOT}/data/main.json", "w"))
    gate = n >= N_FLOOR and min(have.values()) >= N_CELL; json.dump({"go": gate}, open(f"{ROOT}/data/case_gate.json", "w"))
    print(json.dumps(dict(moments=len(ms), unused=len(ms) - len(h | u), population=n, cell_fill=len(out) - n, lines=len({m["line"] for m in out}), cells=have, case_gate=gate), indent=1))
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
def slope(x, y, lines):
    """within-line least-squares slope of the next registration's gain"""
    for l in np.unique(lines): k = lines == l; x = np.where(k, x - x[k].mean(), x); y = np.where(k, y - y[k].mean(), y)
    return float((x * y).sum() / (x * x).sum()) if (x * x).sum() > 0 else float("nan")
def link(x, y, lines, rng):
    grp = [np.flatnonzero(lines == l) for l in np.unique(lines)]; bs = []
    for _ in range(4000): i = np.concatenate([rng.choice(g, len(g)) for g in grp]); bs.append(slope(x[i], y[i], lines[i]))
    return [slope(x, y, lines), *np.nanquantile(bs, [.025, .975]).tolist()]
def gate():
    lab = collections.defaultdict(dict)
    for g, _ in GRADERS:
        for i, b in enumerate(batches(g)):
            for n, z in zip(b, labels(load(f"{ROOT}/hist/{g}-{i}.json")["result"], len(b))): lab[n["id"]][g] = z
    full = [n for n in items if all(lab[n["id"]].values())]; new = [n for n in full if not n["seen"]]; rng = np.random.default_rng(SEED)
    a, b = ([int(lab[n["id"]][g][0] > 0) for n in new] for g, _ in GRADERS); raw, kap = agree(a, b); u = (np.array(a) + np.array(b)) / 2
    wg = [n for n in full if n["gain"] is not None]; y = np.array([n["gain"] for n in wg]); L = np.array([n["line"] for n in wg])
    C = np.array([[lab[n["id"]][g][0] for g, _ in GRADERS] for n in wg], float)
    out = dict(items=len(items), new=len(new), invalid=len(items) - len(full), raw=raw, kappa=kap, share=float(u.mean()), share95=np.quantile(rng.choice(u, (4000, len(u))).mean(1), [.025, .975]).tolist(),
               link=dict(n=len(wg), clean_by_both=int((C.sum(1) == 0).sum()), any_unsupported=link((C > 0).mean(1), y, L, rng), per_claim=link(C.mean(1), y, L, rng)))
    out["g_grader"] = raw >= .75 and kap >= .40 and out["invalid"] <= .02 * len(items); out["g_effect"] = out["share"] >= DELTA; out["run_answers"] = out["g_grader"] and out["g_effect"]
    json.dump(out, open(f"{ROOT}/hist/gate.json", "w"), indent=1); print(json.dumps(out, indent=1))
if __name__ == "__main__": run(jobs(), "history") if sys.argv[1] == "grade" else gate()
````

`run.py`

````python
"""usage: run.py answers|grades pilot|main   (main includes the pilot cases; resumable; never scores)"""
import random, sys
from common import *
what, group = sys.argv[1:]
if not (load(f"{ROOT}/hist/gate.json")["run_answers"] and load(f"{ROOT}/data/case_gate.json")["go"]): sys.exit("gates not met: no answers")
if group == "main" and not load(f"{ROOT}/data/pilot.json")["go"]: sys.exit("pilot gate not met")
cases = [c for c in load(f"{ROOT}/data/main.json") if group == "main" or c["pilot"]]; jobs = []
for c in cases:
    arms = "ABC" if c["old_clause"] else "AB"
    if what == "answers":
        for a in arms:
            text = read(f"{S}/answer.md").replace("{{RULES}}", read(f"{S}/rule_{a.lower()}.md")).replace("{{CASE}}", c["packet"])
            jobs += [(f"{ROOT}/answers/{c['id']}-{a}-{k}.json", AUTHOR, text, {"case": c["id"], "arm": a, "k": k}) for k in range(K)]
    else:
        ans = {f"{a}{k}": answer(load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")["result"]) for a in arms for k in range(K)}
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
from cases import CELLS
def tq(v, z=1.959963984540054):
    """97.5% Student t quantile, Cornish-Fisher expansion (error below 0.001 for v >= 8)"""
    return z + (z**3 + z) / (4 * v) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v**2) + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * v**3)
def interval(d):
    """95% interval of a mean of paired differences in [-1, 1]: t interval after adding one +1 and one -1 (Agresti-Min), never of zero width. Estimate is the raw mean."""
    d = np.asarray(d, float); n = len(d) + 2; m = d.sum() / n; se = (((d * d).sum() + 2) / n - m * m) ** .5 / n ** .5; h = tq(len(d) - 1) * se
    return float(d.mean()), float(m - h), float(m + h)
def up(ans):
    """U, P and strict P of one case and arm from its K answers, each a list of valid (unsupported, supported, breakdown) counts, one per grader.
    U: mean share of graders finding no unsupported claim. P: more than half of the answers keep a supported cause or a breakdown (either grader). Strict P: a supported cause only."""
    most = lambda f: float(2 * sum(any(map(f, a)) for a in ans) > len(ans))
    return float(np.mean([np.mean([z[0] == 0 for z in a]) if a else 0.0 for a in ans])), most(lambda z: z[1] + z[2] > 0), most(lambda z: z[1] > 0)
def verdict(cases, D):
    """D: per case (dU, dP, dP strict), B minus A"""
    D = np.asarray(D, float); k = np.array([c["only"] is None for c in cases]); U, P, G = (interval(D[k, i]) for i in range(3)); cells = {}
    for name, f in CELLS.items():
        q = np.array([f(c) and (c["only"] is None or name in c["only"]) for c in cases])
        if q.sum() > 1: cells[name] = (int(q.sum()), interval(D[q, 0]), interval(D[q, 1]))
    ok = U[1] > 0 and P[0] >= 0 and P[1] >= -DELTA and G[1] >= -DELTA and len(cells) == len(CELLS) and all(x[1] >= -DELTA for _, *z in cells.values() for x in z)
    fail = (U[1] <= 0 and U[2] < DELTA) or P[2] < 0 or G[2] < -DELTA or any(x[2] < -DELTA for _, *z in cells.values() for x in z)
    return "PASS" if ok else "FAIL" if fail else "INCONCLUSIVE", dict(U=U, P=P, strict_P=G), cells
def main():
    pilot = sys.argv[1] == "pilot"; cases = [c for c in load(f"{ROOT}/data/main.json") if not pilot or c["pilot"]]; X = {}; text = {}; pairs = []; bad = missing = 0
    for c in cases:
        for a in "ABC" if c["old_clause"] else "AB":
            for k in range(K):
                t = answer(load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")["result"]); text[c["id"], a, k] = t; X[c["id"], a, k] = []; bad += t is None
        got = {}
        for g, _ in GRADERS:
            d = load(f"{ROOT}/grades/{c['id']}-{g}.json")
            for key, z in zip(d["keys"], labels(d["result"], len(d["keys"]))):
                if z: X[c["id"], key[0], int(key[1])].append(z); got.setdefault(key, []).append(z)
                else: missing += 1
        pairs += [z for z in got.values() if len(z) == 2]
    res = dict(answers=len(X), unparsed_answers=bad, ungraded=missing)
    for n, f in (("unsupported", lambda z: z[0] > 0), ("supported", lambda z: z[1] > 0), ("supported or breakdown", lambda z: z[1] + z[2] > 0)): res[n] = dict(zip(("raw", "kappa"), agree([int(f(z[0])) for z in pairs], [int(f(z[1])) for z in pairs])))
    if pilot:
        res["go"] = bad <= 1 and missing <= 2 and res["unsupported"]["raw"] >= .75; json.dump(res, open(f"{ROOT}/data/pilot.json", "w")); print(json.dumps(res, indent=1)); return
    m = {(i, a): up([X[i, a, k] for k in range(K)]) for i, a in {(i, a) for i, a, _ in X}}; D = [np.subtract(m[c["id"], "B"], m[c["id"], "A"]).tolist() for c in cases]
    old = [c["id"] for c in cases if c["old_clause"]]; pop = [c["id"] for c in cases if c["only"] is None]
    for a in "ABC":
        ids = old if a == "C" else pop; t = [v.lower().split() for (i, b, k), v in text.items() if b == a and v]; clause = read(f"{S}/clause_{'b' if a == 'A' else a.lower()}.md").lower().split(); grams = {tuple(clause[i:i + 8]) for i in range(len(clause) - 7)}
        res[a] = dict(zip(("U", "P", "strict_P"), np.mean([m[i, a] for i in ids], 0).tolist()), cases=len(ids), words=float(np.mean([len(x) for x in t])), clause_echo=float(np.mean([any(tuple(x[i:i + 8]) in grams for i in range(len(x) - 7)) for x in t])))
    res["old_clause_minus_A"], res["B_minus_old_clause"] = ({n: interval([m[i, x][j] - m[i, y][j] for i in old]) for j, n in enumerate(("U", "P", "strict_P"))} for x, y in ("CA", "BC"))
    res["verdict"], res["population"], res["cells"] = verdict(cases, D); json.dump({**res, "diffs": dict(zip([c["id"] for c in cases], D))}, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(res, indent=1))
if __name__ == "__main__": main()
````

`secondary.py`

````python
"""Reported, never in the verdict. Counts from the raw files on its own code path; refuses before result.json exists."""
import collections, json
import numpy as np
from common import *
from score import interval
R = load(f"{ROOT}/result.json"); C = {c["id"]: c for c in load(f"{ROOT}/data/main.json")}; Z = collections.defaultdict(dict); rng = np.random.default_rng(SEED)
for i in C:
    for g, _ in GRADERS:
        d = load(f"{ROOT}/grades/{i}-{g}.json")
        for key, z in zip(d["keys"], labels(d["result"], len(d["keys"]))):
            if z: Z[i, key][g] = z
pop = [i for i in C if C[i]["only"] is None]; old = [i for i in C if C[i]["old_clause"]]; names = [g for g, _ in GRADERS]
broad, strict = (lambda z: z[1] + z[2] > 0), (lambda z: z[1] > 0)
def per(f, ids, x, y="A", ks=range(K), how=np.mean): return [how([f(Z[i, f"{x}{k}"]) for k in ks]) - how([f(Z[i, f"{y}{k}"]) for k in ks]) for i in ids]
most = lambda v: float(2 * sum(v) > len(v)); either = lambda h: lambda z: float(any(map(h, z.values()))); both = lambda h: lambda z: float(len(z) == 2 and all(map(h, z.values())))
one = lambda g, h: lambda z: float(g in z and h(z[g])); clean = lambda z: z[0] == 0
M = {"unsupported claims per note": lambda z: np.mean([v[0] for v in z.values()]) if z else 0.0, "share of notes with a supported cause or breakdown": either(broad), "share of notes with a supported cause": either(strict)}
def boot(ids, d, cluster):
    G = collections.defaultdict(list); [G[C[i]["line"]].append(v) for i, v in zip(ids, d)]; G = list(map(np.array, G.values())); b = []
    for _ in range(4000): b.append(np.concatenate([G[j] for j in rng.integers(0, len(G), len(G))] if cluster else [rng.choice(g, len(g)) for g in G]).mean())
    return [float(np.mean(d)), *np.quantile(b, [.025, .975]).tolist()]
out = {}
for x, ids in (("B-A", pop), ("oldclause-A", old), ("B-A on the oldclause cases", old)):
    a = "C" if x[0] == "o" else "B"; o = out[x] = {n: interval(np.clip(per(f, ids, a), -1, 1)) for n, f in M.items()}
    o["unsupported claims per note, unclipped, line bootstrap"] = boot(ids, per(M["unsupported claims per note"], ids, a), True)
    for n, h in (("P", broad), ("strict P", strict)):
        o[n + ", first 3 answers, 2 of 3"] = interval(per(either(h), ids, a, ks=range(3), how=most)); o[n + ", both graders"] = interval(per(both(h), ids, a, how=most))
        for g in names: o[f"{n}, {g} only"] = interval(per(one(g, h), ids, a, how=most))
    for g in names: o[f"U, {g} only"] = interval(per(one(g, clean), ids, a))
u, p = per(lambda z: np.mean([v[0] == 0 for v in z.values()]) if z else 0.0, pop, "B"), per(either(broad), pop, "B", how=most)
out["line cluster bootstrap"] = dict(U=boot(pop, u, True), P=boot(pop, p, True)); out["line stratified bootstrap (first attempt's method)"] = dict(U=boot(pop, u, False), P=boot(pop, p, False))
out["recount equals score.py"] = bool(np.allclose([np.mean(u), np.mean(p)], [R["population"]["U"][0], R["population"]["P"][0]]))
out["P lost / gained cases"] = [int(sum(v < 0 for v in p)), int(sum(v > 0 for v in p))]
json.dump(out, open(f"{ROOT}/secondary.json", "w"), indent=1); print(json.dumps(out, indent=1))
````

`power.py`

````python
"""P(verdict) of the whole pass rule on synthetic cases, grader error included; and coverage of the interval. No ledger data. usage: power.py PART OF | coverage"""
import sys
import numpy as np
import score
def one(r, q, keep, strict, err, answers):
    ans = []
    for _ in range(answers):
        t = r.random() < q; x = r.random(); ans.append([(int(t ^ (r.random() < err)), int(x < strict), int(x < keep)) for _ in range(2)])
    return score.up(ans)
def sim(answers, n, a, b, ka, kb, sa, sb, err, s, reps=400):
    r = np.random.default_rng(1); out = dict(PASS=0, FAIL=0, INCONCLUSIVE=0)
    cases = [dict(only=None, era="v0.6-v0.7" if k % 6 == 0 else "v0.8" if k % 6 < 3 else "v0.4-v0.5", separated=k % 9 < 2, better=k % 5 < 2) for k in range(n)]
    for _ in range(reps):
        D = []
        for c in cases:
            q = r.beta(a * s, (1 - a) * s); D.append(np.subtract(one(r, q * b / a, kb, sb, err, answers), one(r, q, ka, sa, err, answers)))
        out[score.verdict(cases, D)[0]] += 1
    return {k: round(v / reps, 2) for k, v in out.items()}
F = (.97, .97, .88, .88)
GRID = [(a, n, .39, .19, *F, e, 4) for a in (3, 5) for n in (90, 100, 120) for e in (.10, .15)]
GRID += [(5, 100, .39, b, *k, .1, 4) for b, *k in ((.39, *F), (.29, *F), (.19, .93, .93, .88, .88), (.19, .90, .90, .88, .88), (.19, .88, .88, .88, .88), (.19, .97, .85, .88, .72), (.19, .97, .97, .88, .72), (.19, .88, .72, .88, .72), (.19, .97, .93, .88, .80))]
if __name__ == "__main__":
    if sys.argv[1] == "coverage":
        r = np.random.default_rng(2)
        for n in (9, 20, 40, 120):
            for lose, gain in ((.02, .02), (.10, .02), (.28, .02), (.20, .20)):
                hit = 0
                for _ in range(4000): d = r.choice([-1, 0, 1], n, p=[lose, 1 - lose - gain, gain]); _, l, h = score.interval(d); hit += l <= gain - lose <= h
                print(f"n {n} lose {lose} gain {gain} coverage {hit/4000:.3f}")
    else:
        for g in GRID[int(sys.argv[1])::int(sys.argv[2])]: print("answers %d N %d share A %.2f B %.2f keep A %.2f B %.2f strict A %.2f B %.2f grader error %.2f spread %d" % g, sim(*g), flush=True)
````

`selftest.py`

````python
"""Synthetic end-to-end checks without a model, run in parallel."""
import concurrent.futures as cf, json, os, random, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); K = 5
def sh(root, *a):
    p = subprocess.run([sys.executable, f"{here}/{a[0]}", *a[1:]], env={**os.environ, "HIND_ROOT": root}, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
def build(pa, pb, keep=1.0, strict=1.0, n=100):
    root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(3)
    for d in ("data", "answers", "grades", "hist"): os.mkdir(f"{root}/{d}")
    cs = [dict(id=f"v0.4-j{i}", line=f"l{i % 9}", era=("v0.4-v0.5", "v0.6-v0.7", "v0.8")[i % 3], separated=i % 4 == 0, better=i % 4 < 2, packet="x", only=None, pilot=i < 6, old_clause=i < 48) for i in range(n)]
    json.dump(cs, open(f"{root}/data/main.json", "w")); json.dump({"run_answers": True}, open(f"{root}/hist/gate.json", "w")); json.dump({"go": True}, open(f"{root}/data/case_gate.json", "w"))
    for c in cs:
        keys = [a + str(k) for a in ("ABC" if c["old_clause"] else "AB") for k in range(K)]; r.shuffle(keys); lab = {}
        for k in keys:
            s = k[0] == "A" or r.random() < strict; b = k[0] == "A" or r.random() < keep
            lab[k] = {"supported": ["x"] * s, "unsupported": ["y"] * (r.random() < (pa if k[0] == "A" else pb)), "breakdown": ["z"] * (b and not s)}
            json.dump({"result": '{"interpretation":"t"}'}, open(f"{root}/answers/{c['id']}-{k[0]}-{k[1]}.json", "w"))
        for g in ("opus56", "sonnet56"): json.dump({"keys": keys, "result": json.dumps({str(i + 1): lab[k] for i, k in enumerate(keys)})}, open(f"{root}/grades/{c['id']}-{g}.json", "w"))
    return root
def one(t):
    name, a, want = t; root = build(*a); code, o = sh(root, "score.py", "main"); assert code == 0, o; got = json.loads(o)["verdict"]
    code, o = sh(root, "secondary.py"); assert code == 0, o; assert json.loads(o)["recount equals score.py"]; return name, got, want
def missing():
    root = build(.6, .2); assert json.loads(sh(root, "score.py", "pilot")[1])["go"]; os.remove(f"{root}/grades/v0.4-j9-opus56.json"); assert sh(root, "score.py", "main")[0] != 0
    json.dump({"run_answers": False}, open(f"{root}/hist/gate.json", "w")); assert "gates not met" in sh(root, "run.py", "answers", "main")[1]; return "missing file refused; closed gate refuses answers", 1, 1
if __name__ == "__main__":
    T = [("effect", (.5, .2), "PASS"), ("no effect", (.5, .5), "FAIL"), ("worse", (.3, .8), "FAIL"), ("causes and breakdowns lost", (.6, .2, .2, .2), "FAIL"), ("only the word cause lost", (.6, .2, 1.0, .1), "FAIL")]
    with cf.ThreadPoolExecutor(4) as ex:
        for name, got, want in [*ex.map(one, T), missing()]: print(name, got, want); assert got == want
````

`smoke.py`

````python
"""Synthetic ledger through cases.py: packet arithmetic, eligibility, no leak of the stored note. No ledger data."""
import csv, json, os, random, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); root = tempfile.mkdtemp(prefix="smoke-"); os.mkdir(root + "/data"); os.mkdir(root + "/old"); os.mkdir(root + "/old/data"); r = random.Random(1); D = 86400 * 10**9; t0 = 1633046400 * 10**9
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
[json.dump([{"id": "v0.4-j2"}] if k == "hist" else [], open(f"{root}/old/data/{k}.json", "w")) for k in ("hist", "main")]
p = subprocess.run([sys.executable, "-c", f"import sys;sys.path.insert(0,{here!r});import common;common.OLD={root!r}+'/old';sys.argv=['cases.py','v0.4'];import cases;cases.main()"], env={**os.environ, "HIND_ROOT": root, "HIND_DATA": root + "/data"}, capture_output=True, text=True); print(p.stdout[-900:], p.stderr[-1500:])
m = json.load(open(root + "/data/main.json")); h = json.load(open(root + "/data/hist.json")); assert len(m) == 2 and len(h) == 3 and not any("SECRETNOTE" in x["packet"] or "note" in x for x in m)
assert "v0.4-j2" not in {x["id"] for x in m} and {x["id"]: x["seen"] for x in h}["v0.4-j2"]
s = m[0]["packet"]; assert "net 200 USDT = price 260 - commissions 40 + funding -20" in s and "20 of its 20 positions" in s and "CONJ" in s and "95% interval" in s; print(s[:600])
````

`choose_test.py`

````python
"""choose(): population first, later cases only for cells below N_CELL. Synthetic."""
import cases as C
ms = [dict(id=i, line=f"l{i % 7}", era=("v0.4-v0.5", "v0.4-v0.5", "v0.6-v0.7", "v0.8")[i % 4], separated=i % 10 == 0, better=i % 2 == 0) for i in range(300)]
o, have = C.choose(ms); assert sum(m["only"] is None for m in o) == C.N_MAIN and all(m["only"] is None for m in o[:C.N_MAIN]) and all(m["only"] == ["interval excludes 0"] for m in o[C.N_MAIN:]) and min(have.values()) == C.N_CELL and len({m["id"] for m in o}) == len(o); print("choose ok", have)
````
