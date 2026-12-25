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

[全文 49 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md?plain=1#L247-L295)

`cases.py`

[全文 115 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md?plain=1#L301-L415)

`history.py`

[全文 32 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md?plain=1#L421-L452)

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

[全文 51 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md?plain=1#L482-L532)

`secondary.py`

[全文 34 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md?plain=1#L538-L571)

`power.py`

[全文 31 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md?plain=1#L577-L607)

`selftest.py`

[全文 28 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-reworded-experiment-20261223.zh.md?plain=1#L613-L640)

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
