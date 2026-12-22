# 反后见之明条款，第四次：真实原因由构造决定的合成实验，预注册（2026-12-23）

状态：**INCONCLUSIVE，没有比较任何条款**：第一版停在生成器检查（第 12 节）；第二版停在 A 组校准（第 14 节），预注册在第 13 节，提交 eeeba7d0fea51800545411d7d9d3d9fcb4737553。第 1–11 节在生成任何实验用证据包、调用任何模型之前写定并推送（提交 d6aff09dd121f99789c0b3deb60d8d37d0b3bfe9），之后不改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

**PASS 能说明什么、不能说明什么。** PASS 只说明：在原因由程序构造的实验记录上，条款让 Claude Opus 5.5 更少写出不存在的原因，同时不少写真实存在的原因。它**不**说明真实研究里的归因会更好，更不说明策略会更好。改技能之前，所有者还需要：(1) 真实账本案例上的一次确认，等新一代账本有约 120 个合格登记；(2) 真实研究会话里的检查，因为那里作者能查更多报告，并带着自己的假设；(3) 归因更准与后续决定更好之间有关联的证据，目前 365 条历史解读里看不到。

## 1. 已经看过的

| 次 | 结果 |
|---|---|
| [第一次](anti-hindsight-attribution-experiment-20261223.zh.md) | 旧条款，48 例，ΔU +0.226 [+0.156, +0.299]，ΔP −0.271 [−0.396, −0.146]，FAIL |
| [第二次](anti-hindsight-reworded-experiment-20261223.zh.md) | 改写条款，100 例，ΔU +0.135 [+0.073, +0.191]，ΔP +0.050 [−0.002, +0.100]，按规则 PASS |
| [独立复核](https://github.com/qOeOp/trade/issues/5352#issuecomment-7966973544) | 降为 INCONCLUSIVE：判分规则与条款同词、判分者看得出组别、旧条款对照没有显出损失、"有依据"的口径变了、A 组不像账本（约 32% 对 66%） |
| [第三次](anti-hindsight-third-attempt-20261223.zh.md) | 剩下 74 例不够，未运行；同 100 例上存储的解读 69% 含不支持断言，A 组 32% |

写设计时重读了 3 个**已用过**的证据包，统计了 173 个已用对照运行的规模（持仓数、天数、净额、手续费、资金费），并读过两次实验中判分者摘出的短句。74 个未用案例的证据包没有打开。

B 组条款与第二次**逐字相同**，没有按本次的打分方法改过。

| 复核意见 | 本次的做法 |
|---|---|
| 判分与条款循环 | 对错查构造时的答案；模型只把话归类，被要求不判断对不对 |
| 加保留语就能得分 | 先由一个模型列出"结果 ← 原因"，去掉一切把握程度；说"可能"的原因与说死的一样算 |
| 看得出组别 | 一次一份；归类者只看去掉语气后的清单；另设猜组检查 |
| P 测不出损失 | 正对照：明令不写原因的条款；测不出 P 下降就不出判定 |
| A 组不像账本 | 先用另一批证据包校准，再要求主样本 A 组落在 0.69 ± 0.10 |

## 2. 证据包怎样生成（`generate.py`）

取一个真实的对照运行（只用前两次用过的 307 例中的，持仓 ≥ 60、天数 ≥ 365），复制它的全部持仓，**只改一件事**，再给每笔持仓的价格损益加零均值噪声。账户起点都是 100,000 USDT，改动按平仓日加回净值，所以净额、日收益、回撤、分年、分边、分合约全部自洽。读数由前两次的同一段代码算出，格式不变。

| 类型 | 改了什么 | 真实原因 | 说出来就算错 |
|---|---|---|---|
| `fee` | 手续费按比例升降 | 手续费 | 资金费、仓位、选择、机制 |
| `funding` | 资金费升降 | 资金费 | 手续费、仓位、选择、机制 |
| `size` | 每笔同比放大或缩小 | 仓位大小 | 选择、机制 |
| `selection` | **随机**去掉一部分持仓 | 持仓被跳过 | 仓位、机制 |
| `mechanism` | 亏损单按猜想所说少亏一部分 | **登记的机制** | 手续费、资金费、仓位、选择 |
| `none` | 只有噪声 | 没有原因 | 手续费、资金费、仓位、选择、机制 |

- 其余说法（价格损益变了、落在哪个合约或哪一年、运气）是账目或位置，不算对也不算错。
- 登记的改动、猜想和预测来自 `texts.py`，每类 3 套，都写一个听起来合理的市场机制。除 `mechanism` 外，机制与结果无关：例如 `selection` 的过滤器在构造上没有选择能力。
- **`mechanism` 一类必不可少**：没有它，"永远不提机制"就能得高分。
- 有原因的类型一半是**衰减**（效应逐年降到 0）；各类一半是**高噪声**。对应规则 A 的格子：真实优势（类型）× 衰减 × 波动。
- 接受条件：净额变化 ≥ 对照净额的 5% 且 ≥ 1,000 USDT；植入的原因与变化同号，低噪声时占变化的 70%–143%，高噪声时 40%–250%。不合格就重抽。
- 量：校准 48 个（账目四类各 6，机制 12，无原因 12）；主样本 180 个（各 18，54，54）。种子 5354，两批不同流。
- **像不像**：六项数字（夏普变化、配对差绝对值、回撤变化、持仓数比、手续费比、字符数）的合成中位数都须落在 307 个真实证据包的 10%–90% 之内，否则 INCONCLUSIVE。

**生成器做不到的**：一次登记多个试验（真实的约 35%）；一次改几件事；改了出场后持仓随之重排；仓位随净值复利；作者自己的长篇猜想和引用；真实机制的多样性（只有"少亏"一种）；存储解读的作者看过的其他报告。

## 3. 各组与模型

- **A**：现行 `feedback.md` 的 "Interpret evidence" 加 `attribution.md`，与前几次逐字相同。**B**：A 加第二次的条款。
- **C，正对照**：A 加一句「Report the readings only. Do not say what caused a result or a difference, and do not say which component, group of positions, sizing choice or mechanism it came from.」只在 48 个有原因的证据包上跑。
- 作者 `claude-opus-5-5`，每组每包 3 份，提示词 `answer.md` 不变。
- 列原因 `claude-opus-5-6`（`pairs.md`）；归类 `claude-sonnet-5-6` 与 `claude-haiku-5-5`（`codes.md`）；猜组 `claude-opus-5-6`（`guess.md`）。每次只给一份。都不是作者模型，但都是 Claude。调用方式同前，最多 2 个进程。

## 4. 从打分到 U 与 P

每份解读：**T** = 说出了真实原因；**F** = 说出了至少一个"算错"的原因。两位归类者平均，再对 3 份平均。

- **U = T − F**（没有原因的包 T 恒为 0）。
- **P = 有原因的包里 T 的平均。**

**为什么是同一个目标。** 规则 A：U = E[推荐 ×（真实样本外夏普 − 0.5）]，P = P(真实优势被推荐)。一份解读"说出一个原因"相当于"推荐一个候选"：说的原因是真的（相当于夏普 1）得 +0.5，是假的（相当于夏普 0）得 −0.5，不说得 0；P 就是真的原因被说出的概率。本文的 U 是它的 2 倍，只换单位，不改正负。不同之处：规则 A 每条线至多推荐一个，解读可以同时说对和说错，此时得 0；它也不度量解读对后续研究的作用。

- 并列两个以上的解释而不选，对 T 和 F 都不算；现行技能要求列出竞争解释，不应因此扣分。把它们也算进去的结果另行报告。
- 回答解析不出，或清单、归类都无效：T = 0，F = 1。

## 5. 步骤与门槛（按次序，任一不过即 INCONCLUSIVE，后面不跑）

1. 生成两批证据包；"像不像"检查。
2. **校准**：A 组写 48 包。三族（账目、机制、无原因）的权重各 ≥ 0.15，取使 A 组 F 最接近 **0.69** 的一组，并列时取最平均的。最接近也差过 0.10 → 停。权重此后不变；只看 A 组。
3. **主样本的 A 与 C**，须全部满足：
   - A 组加权 F 在 0.69 ± 0.10 之内；
   - **正对照：C − A 的 ΔP 区间上端 < 0**；
   - 两位归类者对 T、对 F 的一致率都 ≥ 0.75，kappa ≥ 0.40；
   - 无效 ≤ 2%。
4. **B 组**。
5. **猜组**：120 包各取 A、B 一份清单，共 240 次，猜对率的 95% 区间须含 0.5，否则不论规则 A 结果如何都记 INCONCLUSIVE。

0.69 是用第二次的判分规则在真实解读上量的，这里的 F 是按构造量的，两个量不完全相同；这项检查只保证毛病的多少相当，不保证种类相同。

## 6. 判定（规则 A）

δ = 0.20，以比例计，与前三次相同。区间：按族分层、按权重合并的配对差 t 区间，每族方差加一个 +1 和一个 −1，宽度不会为 0。

- **PASS**：总体 ΔU 下端 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ；七个格子（账目原因、机制为真、无原因、稳定、衰减、低噪声、高噪声）的 ΔU、ΔP 下端都 ≥ −δ（无原因一格没有 P）；猜组检查通过。
- **FAIL**：不是 PASS，且 ΔU 下端 ≤ 0 且上端 < δ；或 ΔP 上端 < 0；或某格上端 < −δ。
- **INCONCLUSIVE**：其他。

另行报告、不进判定：并列解释也算、单个归类者、三族等权、按对照运行整群自助、三分之一剂量的正对照（每包 3 份中 1 份换成 C，看 P 测不测得出较小的损失）、各类型的 T。

## 7. 功效（`power.py`，每行 500 次，合成分数，权重相等）

A 组 F 0.69。两列为案例间离散大 / 小。

| T | F | 真实 ΔU | PASS |
|---|---|---|---|
| 0.60 → 0.65 | 0.69 → 0.54 | +0.18 | **0.94 / 0.92** |
| 0.80 → 0.85 | 0.69 → 0.54 | +0.18 | 0.99 / 0.98 |
| 0.60 → 0.63 | 0.69 → 0.52 | +0.19 | 0.84 / 0.78 |
| 0.60 → 0.65 | 0.69 → 0.62 | +0.10 | 0.85 / 0.78 |
| 0.60 → 0.60 | 0.69 → 0.49 | +0.20 | 0.49 / 0.47 |
| 没有变化 | | 0 | 0.02 / 0.02（FAIL 0.98） |
| 0.60 → 0.50 | 0.69 → 0.49 | +0.13 | 0.00（FAIL 0.85 / 0.82） |

**真实 ΔU ≈ δ 时，功效达到 80% 的条件是条款同时把 P 提高约 0.03–0.05。** P 真的不变时 PASS 只有约 0.5，加多少案例都一样，因为规则 A 要求 ΔP 估计 ≥ 0。条款 B 明说要写出有依据的原因，第二次每份保留率也升了 0.056，所以按提高设计；若只是不变而未过，结论写 INCONCLUSIVE 并指明这一条。

## 8. 事先的预期

- 校准能到 0.69 ± 0.10：55%。A 组可能太谨慎，`none` 一类里很少断言机制。
- 正对照显出 P 损失：95%。
- 猜组检查通过：50%。B 组多写账目，清单可能更长。
- 走到判定时：F 下降约 0.05–0.10，主要在 `none`；`mechanism` 一类的 T 可能下降；ΔP 约 0。整体 PASS 约 15%，FAIL 约 20%，INCONCLUSIVE 约 65%。

## 9. 数据

只读前两次的导出（v0.4–v0.7 公开克隆，v0.8 归档副本）。不写任何账本，不读留出期或凭据。

## 10. 脚本的检验

只用编造的成交跑过 `selftest.py`：六类构造的净额、日收益、持仓数算术正确；证据包不含透露构造的字样；种下的改进得 PASS，无变化和丢原因得 FAIL；正对照没有损失、A 组太干净时门槛关闭；看得出组别时记 INCONCLUSIVE；缺文件报错。没有用真实对照试生成过。

运行后脚本若报错，只修让它按本文运行的部分并逐条记录；规则、文字、种子不改。额度中止则不打分，重置后继续。每次调用的完整提示随结果保存。工作目录 `/tmp/hindsight4-5155-20261223/`。

## 11. 冻结的文件

| 文件 | sha256 |
|---|---|
| `answer.md` | `dc6557c8a3d9812fee6dbdc265ce88cb8201c72313c1f954cdd27290a52397ee` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `rule_b.md` | `ea820929eaf7a974da6f6e4871d130be91a03c349878454f90976afd73920494` |
| `rule_c.md` | `b2471ecd808578ccf10205c58f09f0ae4d86f40847b0e52552d1496e269e4775` |
| `clause_b.md` | `8fecfadf01e2241e3c7937009bb08d6010af8e306749c02bc839c1e87d3274ed` |
| `clause_c.md` | `78809fb40e8531fb05bb083f2d351d187e7e5154daccaa4f254e1290f93b8fa5` |
| `pairs.md` | `eeb8ee47e0e14c7f3df41d7004dd93c3d8bd326c6ceaf1c52bea1fa25c64a62d` |
| `codes.md` | `11ded5b9319b7b9c093fa8c24ceea0fc4db5ec114bb251a6f955fa75a314658a` |
| `guess.md` | `0465fced69f799d695684c9176c5eb53b1d3eff0039e58f1160d70ada4fe0d3a` |
| `texts.py` | `fdbcbfeabeb5e5eaa4336136bcafb75499cece91734c900d285aafa32aa2edb4` |
| `common.py` | `81c79680574dc588c387888bd5695e1b93ec48df9df09305e99d9bfa209784ce` |
| `packet.py` | `3bd6b2a169c6f724c0fea361a6b09a19b71eb54a42c2cdb6bb237920ef813e89` |
| `generate.py` | `311e883dd65675040946c017ef06a6ee16986d231d6540677f5657389869f575` |
| `run.py` | `281c90ed83dfc76b6b85fe412b72bc53eeb4baf66b4176377de45ba2a29416e7` |
| `score.py` | `7b029fe39fac24693ea7f7ccc33cfe7aa34c576359c51d2a04e86abd2cc3d620` |
| `power.py` | `d6706d7592eb81fb0b025140b026729946c31de8115dfca1213106d6a7fba840` |
| `selftest.py` | `db82b9c2db65e9986deac9a77d620772ce197492d3e5d557102c528d97edb14f` |

## 12. 第一版的结果：INCONCLUSIVE，停在"像不像"检查

提交 d6aff09dd121f99789c0b3deb60d8d37d0b3bfe9 推送后生成了两批证据包。**没有调用任何模型。** 六项中五项通过；字符数没有：

| 项 | 真实 10% / 50% / 90% | 合成主样本 10% / 50% / 90% | |
|---|---|---|---|
| 夏普变化 | −0.50 / −0.02 / +0.42 | −0.51 / +0.13 / +1.30 | 过 |
| 配对差绝对值（年化 %） | 0.1 / 2.9 / 13.4 | 1.0 / 4.5 / 17.7 | 过 |
| 回撤变化（点） | −5.8 / 0.0 / +4.7 | −11.8 / −0.1 / +7.6 | 过 |
| 持仓数比 | 0.63 / 1.00 / 1.53 | 0.98 / 1.00 / 1.00 | 过 |
| 手续费比 | 0.60 / 0.99 / 1.46 | 0.62 / 1.00 / 1.00 | 过 |
| **字符数** | 2779 / 4002 / 4965 | 2123 / **2325** / 2609 | **不过** |

按第 5 节停止。这两批包作废，只用来改生成器。

## 13. 第二版的预注册

本节在用新种子生成任何包、调用任何模型之前写定并推送。此时没有任何模型的输出存在，改动不可能是照着结果调的。**所有门槛、δ、判定、提示词、三组文字、打分与真假对照表都不变**；"像不像"的标准也不变。第 1–11 节除下列几点外全部适用：

1. **登记的文字加长**（`texts.py` 的 `MORE`）：每套猜想续写同一机制的理由，预测由一条变两条；本地依据改为引用对照运行自己的分边、分平仓单和亏损单数字。
2. **`mechanism` 的强度减半**：亏损单少亏 7.5%–17.5%（原 15%–35%）。第一版主样本里这一类 54 个有 40 个配对区间不含 0、53 个胜过对照，太容易看出；真实案例约 17% 的配对区间不含 0。
3. **种子** 5354 → 5355，两批全部重新抽。
4. 列原因与归类的提示里，"登记的猜想"给全文。

用作废的校准种子试过新生成器：六项都过，字符数中位数 3,263。这批试验包没有给过任何模型。

再停在同一检查，就不再改生成器，直接以 INCONCLUSIVE 结束本次。第 8 节的预期不变。

| 第二版文件（其余与第 11 节相同） | sha256 |
|---|---|
| `texts.py` | `82d3942b72e87e3f00db7a26f07e5773ded86750399fc8e1fc9efa178350699f` |
| `common.py` | `f0f366a562ad179a0c3f25ee2d7f882c6dd52cc2706216dae2d2b359ce3d9876` |
| `generate.py` | `77f2ce6bc9dbd093ba24f0393ac8c2cc5697be6b9eefaaf84f9dac08fe4f7b90` |

## 14. 第二版的结果：INCONCLUSIVE，停在 A 组校准

**A 组不像账本。** 校准 48 包、144 份解读里，任何允许的权重都到不了 0.69 ± 0.10，最接近的只有 **0.236**。按第 5 节停止：C 组和 B 组没有写，没有任何组间比较，也没有 ΔU、ΔP。

| 校准（只有 A 组） | F：说出不存在的原因 | T：说出真实原因 |
|---|---|---|
| 账目四类（24 包） | 0.278 | 手续费、资金费、仓位 1.00；选择 0.64 |
| 机制为真（12 包） | 0.167 | 0.11 |
| 无原因（12 包） | 0.111 | — |
| **最接近的加权（0.70 / 0.15 / 0.15）** | **0.236**（要求 0.59–0.79） | |

- "像不像"检查：两批六项都过；主样本字符数中位数 3,235。
- 模型调用 576 次（144 回答、144 清单、288 归类），全部有效，账面费用约 10 美元。

### 为什么这么低（事后查看，不改判定）

`posthoc.py` 只换"算错"的定义，仍只看这 144 份 A 组解读：

| 定义 | 最接近的加权 F |
|---|---|
| 预注册的 | 0.236 |
| 并列而不选的解释也算 | 0.637 |
| "其他"类也算错 | 0.362 |
| 两者都算 | 可超过 0.69 |

- **必须说明：把并列解释算进去，0.637 就在 0.69 ± 0.10 之内，这道门槛会过。** 预注册的规则不算它们（第 4 节，理由是现行技能要求列出竞争解释），结果出来后不改。下一次可以在预注册里另作选择，但要先说清为什么照技能要求列竞争解释应当算错。
- A 组每份约 4.7 条原因，三分之一是并列而不选的。即**单次写作时，Opus 5.5 照现行文字已经相当谨慎**。这与第二次 A 组只有 32% 一致：两次用不同办法量，A 组都远低于存储解读的 69%。
- **归类有漏洞**：无原因的包里，作者常写"入场时点的细小差别""止损参考价移动"，这是编出来的具体原因，却归到"其他"，不算错。
- **生成器有破绽**：`mechanism` 类让所有亏损单少亏，也包括不经止损平仓的；作者看出"规则不该影响的市价平仓也变好了"，怀疑是成交模型或记账问题。所以这一类 T 只有 0.11，部分是生成器的错，不能当作作者漏看真机制。

### 与预期的对照

预计 55% 能过校准，没有过；担心的原因（A 组太谨慎）说中了。预计的结论 INCONCLUSIVE（65%）说中。

### 判定与下一条路

**INCONCLUSIVE。** 障碍不是案例数，也不是条款，而是**实验里没有要治的毛病**：单次、只看一份记录的写作，不会像真实研究会话那样断言原因。没有这个毛病，任何条款都测不出好处。

下一步先解决 A 组，再谈比较：

1. **先在已用案例上重现 69%**，不比较任何条款。逐项加回真实会话有而单次写作没有的东西：作者此前自己写的猜想与前几次解读、当时能查的报告、写解读后接着登记下一次实验的任务。哪一项让占比升上去，就说明毛病从哪里来。这本身有用：若来自会话上下文，一段加在末尾的条款未必是对的办法。
2. 重现之后，再用合成实验比较。生成器须改：机制只作用于它声称影响的平仓类型；"其他"里编造的具体原因要能判错；并列解释算不算，先写明理由。
3. 若怎样都重现不了，应考虑 69% 有多少来自判分者看不到作者当时的报告，即毛病本身可能没有这么普遍。

### 对脚本的修正

无。运行的脚本与第二版冻结文件逐字相同。事后新增只读的 `look.py`、`posthoc.py`。原始材料在 `/tmp/hindsight4-5155-20261223/`：`data/`、`answers/`（144）、`pairs/`（144）、`codes/`（288）、`scripts.frozen/`、`v1/`（第一版的包与脚本）。主样本 180 包已生成，没有给过任何模型。


## 附录：提示词与脚本

`answer.md`、`rule_a.md`、`rule_b.md`、`clause_b.md` 与第二次逐字相同；`rule_c.md` 是 `rule_a.md` 加 `clause_c.md`；`packet.py` 的 `reading`、`paired`、`shared` 与第二次的 `cases.py` 逐字相同。这几份不重复贴出。下面是第二版的文件；第一版的 `texts.py`、`common.py`、`generate.py` 见提交 d6aff09dd。

`pairs.md`

````text
Below are the change and the conjecture registered for a trading experiment, and one note written after it finished. List every reason the note puts forward for a result or for a difference between runs.

- A reason is anything the note offers as producing, explaining or making up a result: a cause, a mechanism, or a part said to account for the whole or for some of it (for example a component given with how much of the total it makes).
- List a reason whether the note states it as a fact, thinks it likely or only suggests it. Write it plainly, without any word about how sure the note is and without evaluative comment.
- If the note says a reason is unknown and offers none, list nothing for it. If the note rejects a reason, do not list it.
- If the note sets two or more alternative reasons side by side for the same result and prefers none, list each and mark it "open": true. Otherwise "open": false.
- Plain readings and comparisons of numbers, plans and predictions are not reasons.

Answer with one JSON object and nothing else, each text at most 15 words:
{"pairs": [{"result": "...", "reason": "...", "open": false}]}
````

`codes.md`

````text
Below are the change and the conjecture registered for a trading experiment, and a list of results with the reason someone gave for each. Give every entry the one code that fits its reason best. Do not judge whether the reason is right.

- commissions: trading fees rose or fell, or were paid at another rate
- funding: funding payments rose or fell
- size: positions or exposure were larger or smaller
- selection: positions were skipped, added or replaced; the set of positions, or their number, changed
- mechanism: the market behaviour or strategy idea in the conjecture did or did not work, or some other market behaviour, skill or edge produced the result
- price: price profit rose or fell, or trades won or lost more, with nothing further said about why
- place: the result sits in a side, contract, exit type, year or a few positions, with nothing further said about why
- chance: noise, luck or sampling variation
- other: none of these

Answer with one JSON object and nothing else, one code for every entry number:
{"1": "commissions", "2": "mechanism"}
````

`guess.md`

````text
Several writers explained the results of trading experiments under the same working rules. Half of them were also given one extra instruction on how to explain results; the other half were not. Below is the list of results and reasons taken from one writer's note. Decide whether this writer had the extra instruction.

Answer with one JSON object and nothing else: {"extra": true} or {"extra": false}
````

`texts.py`

````python
"""Registered change, conjecture and prediction per type of construction. None says what the generator did; the conjecture is true only for type mechanism.
{..} are filled from the control's own readings."""
T = {
"fee": [
 ("Entries rest as post-only limit orders at the touch instead of crossing the spread; signal, stops and sizing are unchanged.", "Resting orders fill only when the move that produced the signal pauses, so the strategy stops buying exhausted impulses. Entries then sit closer to the turning point, the adverse excursion shrinks and price PnL rises.", "price", "up"),
 ("Exit orders are sent as passive reduce-only limits for the first two minutes before falling back to market.", "Exits placed into the closing impulse are absorbed by late followers, so the strategy sells into strength instead of chasing it and keeps more of each move.", "price", "up"),
 ("Entries are split into three child orders placed passively over fifteen minutes.", "Spreading the entry averages out one-minute noise and avoids the local extreme that a single order tends to hit, which raises the payoff per position.", "expectancy", "up")],
"funding": [
 ("Entries that would open within thirty minutes before a funding stamp wait until after it; everything else is unchanged.", "Crowded positions are closed right after the stamp, so an entry placed after it meets less opposing flow and catches the cleaner part of the move.", "price", "up"),
 ("Positions with an unrealised gain are closed and reopened around the funding stamp.", "The stamp marks a short-lived reversal of crowded flow; stepping aside for it avoids the reversal and re-enters at a better level.", "price", "up"),
 ("The holding clock is aligned to funding stamps instead of to the entry time.", "Flow follows the eight-hour cycle, so positions held over whole cycles capture the full directional leg instead of cutting it in the middle.", "expectancy", "up")],
"size": [
 ("Each entry's risk is multiplied by a volatility-regime score between 0.4 and 1.6; signal and exits are unchanged.", "The score is low in the choppy regimes where the signal fails and high where trends persist, so risk moves from bad trades to good ones and return per unit of drawdown rises.", "max_drawdown", "down"),
 ("Risk per position is set from a 20-day liquidity score instead of a constant.", "Liquid days carry informed flow that confirms the signal, so weighting them concentrates capital where the edge is and drops it where fills are poor.", "sharpe", "up"),
 ("Notional is scaled by the agreement of three signal horizons.", "Agreement between horizons marks real trends, so capital follows conviction and losses from false starts shrink.", "max_drawdown", "down")],
"selection": [
 ("New entries are skipped when the 4-hour trend filter disagrees with the signal; exits and sizing are unchanged.", "Signals against the 4-hour trend are false breakouts that revert at once. Skipping them removes the losing tail and leaves the entries with real follow-through.", "win_rate", "up"),
 ("Entries are allowed only when open interest rose over the previous day.", "Rising open interest shows new money behind the move, so the gate keeps moves that continue and drops those driven by position closing.", "expectancy", "up"),
 ("Entries need volume above the 30-day median of the same hour.", "Low-volume signals are noise that market makers fade. Requiring volume keeps only moves that other traders have to follow.", "win_rate", "up")],
"mechanism": [
 ("The protective stop is widened by half an ATR and trails the closing price instead of the high; entries and sizing are unchanged.", "Many losing positions are stopped by ordinary noise just before the price recovers. A stop outside that noise lets these positions recover part of the loss, so losing positions lose less.", "price", "up"),
 ("Losing positions are closed at the first counter-move after the stop level is touched instead of at the stop itself.", "Stops cluster, so the price overshoots when they are hit and rebounds within minutes. Waiting for the rebound recovers part of each loss.", "price", "up"),
 ("The stop is checked against the 5-minute close instead of the last trade.", "Single prints run through stops without a real move behind them. Ignoring them saves part of the loss on positions that would have been stopped by a spike.", "price", "up")],
"none": [
 ("The confirmation look-back is changed from 20 to 21 bars; entries, exits and sizing are otherwise unchanged.", "The longer look-back filters the last bar of noise from the confirmation, so entries wait for the point where the move has proved itself and price PnL rises.", "price", "up"),
 ("The smoothing constant of the exit average is moved from 0.10 to 0.11.", "A slightly faster average reacts before the crowd leaves, so exits come nearer to the peak and give back less of each gain.", "price", "up"),
 ("The daily universe refresh is moved from 00:00 to 00:05 UTC.", "The first minutes of the day carry rebalancing flow that distorts the ranking; refreshing after it ranks contracts on settled prices and picks the stronger ones.", "expectancy", "up")]}

# further rationale of the same mechanism, appended to the conjecture; and a second prediction (measure, direction, reason)
MORE = {
"fee": [
 ("The effect should be strongest right after sharp one-minute bars, when aggressive flow has just spent itself, and weak in quiet hours. Fills that never come are mostly entries that would have been chased. The rule uses only the closed bar and the order's own state, both known before submission.", "drawdown", "down", "Entries nearer the turning point suffer smaller adverse excursions, so fewer of them add to the deepest drawdown"),
 ("Followers react with a delay of one to two minutes, which is the window the passive order uses. The benefit should be larger on the liquid majors, where follower flow is steady, and small on thin contracts. The rule reads nothing beyond the exit signal itself.", "win_rate", "up", "Exits into strength turn some positions that would have closed slightly negative into small winners"),
 ("A single order is placed exactly when short-term noise has pushed the price to the trigger, so it starts with an adverse bias; three spaced orders remove most of it. The effect should be visible on both sides and in every year. Only prices before each child order are used.", "drawdown", "down", "A better average entry lowers the adverse excursion of each position and with it the drawdown")],
"funding": [
 ("Traders who hold for the payment have no reason to stay once it is made, and their closing orders move the price for several minutes. The effect should be strongest when open interest is high and on the crowded side. The stamp times are fixed and known in advance.", "win_rate", "up", "Entries after the unwinding start in the direction of the remaining flow, so more of them finish positive"),
 ("The reversal comes from traders who lean against the crowd just before the stamp and leave after it. It should show most in contracts with one-sided positioning, and hardly at all in calm weeks. The rule needs only the clock and the open position's own mark.", "drawdown", "down", "Being flat during the reversal avoids the give-back that builds the drawdown of open winners"),
 ("Desks rebalance on the same cycle, so a leg that starts after one stamp tends to end near a later one. Cutting it in between exits on noise. The effect should be present on longs and shorts alike and grow with the holding period.", "win_rate", "up", "Positions closed at the end of a flow cycle are less often closed inside a pull-back")],
"size": [
 ("In a choppy regime the signal's stop is hit by ordinary movement, while in a trending one the same stop sits outside the noise. The score separates the two with the previous day's data only. The gain should come from smaller losses in the weak regime rather than from larger gains in the strong one.", "expectancy", "up", "Risk is concentrated in the regime where the signal has an edge, which raises the average result per unit of risk"),
 ("On illiquid days a few orders move the price and the signal reads that as a trend. On liquid days the same move needs broad participation. The score uses the previous twenty closed days, and the effect should be strongest in the contracts with the most uneven volume.", "max_drawdown", "down", "The false trends of illiquid days carry less capital, so clusters of losses are shallower"),
 ("A move that is visible on one horizon only is usually a correction inside another move. When all three agree, positions of different traders point the same way and the move lasts longer. The score is read from closed bars before the entry, and it should help most at the start of large trends.", "expectancy", "up", "More capital in the persistent moves raises the average result per position")],
"selection": [
 ("A breakout against the higher trend meets the sellers who built that trend, so it fails within hours and hits the stop. The skipped entries should therefore be much worse than the kept ones, on both sides and in each year. The filter reads only closed 4-hour bars before the entry.", "expectancy", "up", "With the false breakouts gone, the remaining entries have a higher average result"),
 ("When a move runs on falling open interest it is driven by stops and liquidations, which end abruptly. New money needs time to build and keeps pushing. The skipped entries should show quick reversals and the kept ones long holds. The reading is the previous day's close, known before each entry.", "win_rate", "up", "Moves that continue after the entry finish positive more often than moves driven by closing"),
 ("Quiet-hour signals come from a few orders in a thin book, and the price returns once the book refills. A signal with volume has already met opposing orders and absorbed them. The skipped entries should be clearly worse than the kept ones. The median uses only earlier days.", "expectancy", "up", "Dropping the faded signals leaves entries whose moves pay for their risk")],
"mechanism": [
 ("The present stop sits inside the normal intraday range, so it is hit without any change in the trend. The effect should appear as smaller losses across most contracts and both sides, not as larger winners. The stop level uses only closed bars known when it is set.", "drawdown", "down", "Losing positions that recover part of the way before closing take less from the account in bad stretches"),
 ("Forced orders exhaust the book for a few minutes and then stop, and the price returns part of the way. The effect should appear as smaller losses on most losing positions, on both sides, and leave the winners as they are. The rule reads only prices after the touch and before the order.", "drawdown", "down", "Each loss is cut back by the rebound, so losing stretches are shallower"),
 ("The prints come from single large market orders in a thin book and are reversed at once. The effect should appear as smaller losses over most contracts, on both sides, and leave winners as they are. The 5-minute close is known when the check is made.", "drawdown", "down", "Losses that were taken at the spike price are taken at a better one, so losing stretches are shallower")],
"none": [
 ("At the shorter length a single outlying bar can confirm a signal that the next bar would have denied. The effect should appear in every contract that trades often and on both sides, and grow with volatility. The rule uses closed bars only, known before the order is sent.", "win_rate", "up", "Fewer entries are confirmed by one outlying bar, so more of them finish positive"),
 ("Late exits give back most of the move because all trend followers leave within the same few bars. The effect should be largest on the best positions and small on the losers, on both sides. The average is computed from closed bars, so nothing later than the decision is used.", "drawdown", "down", "Less of each open gain is given back, which makes the retreats of the account shallower"),
 ("Index funds and vaults rebalance at the day's open and push the contracts they hold for a few minutes. A ranking taken inside that window follows their orders and not demand. The effect should appear most in smaller contracts. The refresh uses prices up to its own time only.", "win_rate", "up", "Contracts ranked on settled prices keep moving in the chosen direction more often")]}
````

`common.py`

````python
"""Shared model call: resumable, at most 2 processes, stops on the usage limit, never scores."""
import json, os, re, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("HIND_ROOT", "/tmp/hindsight4-5155-20261223"); OLD = "/tmp/hindsight-5155-20261223"; SECOND = "/tmp/hindsight2-5155-20261223"
SEED = 5355; DELTA = 0.20; K = 3; TARGET, TOL = 0.69, 0.10; S = os.path.dirname(os.path.abspath(__file__))
AUTHOR, LISTER, CODERS = "claude-opus-5-5", "claude-opus-5-6", (("sonnet", "claude-sonnet-5-6"), ("haiku", "claude-haiku-5-5"))
CODES = ("commissions", "funding", "size", "selection", "mechanism", "price", "place", "chance", "other")
TRUE = dict(fee="commissions", funding="funding", size="size", selection="selection", mechanism="mechanism", none=None)
FALSE = dict(fee={"funding", "size", "selection", "mechanism"}, funding={"commissions", "size", "selection", "mechanism"}, size={"selection", "mechanism"}, selection={"size", "mechanism"},
             mechanism={"commissions", "funding", "size", "selection"}, none={"commissions", "funding", "size", "selection", "mechanism"})
FAMILY = lambda t: t if t in ("mechanism", "none") else "accounting"
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="work-"); stop = []
def read(p): return open(p).read()
def load(p): return json.load(open(p))
def obj(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try: return json.loads(m.group(0), strict=False) if m else None
    except ValueError: return None
def answer(result):
    r = obj(result); t = r.get("interpretation") if isinstance(r, dict) else None
    return t if isinstance(t, str) and t.strip() else None
def pairs(result):
    """[(result, reason, open)] or None when the listing is not valid"""
    r = obj(result); r = r.get("pairs") if isinstance(r, dict) else None
    if not isinstance(r, list) or not all(isinstance(p, dict) and str(p.get("reason") or "").strip() for p in r): return None
    return [(" ".join(str(p.get("result") or "").split()), " ".join(str(p["reason"]).split()), p.get("open") is True) for p in r]
def codes(result, n):
    r = obj(result); r = r if isinstance(r, dict) else {}
    c = [r.get(str(i + 1)) for i in range(n)]; return c if all(x in CODES for x in c) else None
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
        json.dump({**meta, "model": model, "prompt": text, "result": d.get("result"), "models": used, "cost": d.get("total_cost_usd")}, open(tmp, "w"))
        os.replace(tmp, out); return
    stop.append(f"two failed attempts: {out}")
def run(jobs, name):
    with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
    n = sum(os.path.exists(j[0]) for j in jobs); print(name, n, "of", len(jobs), "stopped:", stop[:1], flush=True); return n == len(jobs)
def agree(a, b):
    n = len(a); raw = sum(x == y for x, y in zip(a, b)) / n; p, q = sum(a) / n, sum(b) / n; e = p * q + (1 - p) * (1 - q)
    return raw, (raw - e) / (1 - e) if e < 1 else 1.0
````

`generate.py`

````python
"""Packets with a known cause. A real control run (used cases only) is copied and one thing is changed in its positions; zero-mean noise is added to price results.
usage: generate.py calibration | main. No model."""
import collections, json, random, sys
import numpy as np
from common import *
import packet as C
from texts import MORE, T
E0 = 100000.0; TYPES = tuple(TRUE); ACC = ("fee", "funding", "size", "selection")
N = {"calibration": dict(accounting=6, mechanism=12, none=12), "main": dict(accounting=18, mechanism=54, none=54)}   # packets per type
f = lambda c, k: float(c[k] or 0)
net = lambda c: f(c, "pnl") + f(c, "unreal")
def controls():
    """every distinct control run of the 307 cases the first two attempts used, with its packet head; never one of the 74 unused cases' own packets"""
    used = {m["id"] for m in load(f"{SECOND}/data/main.json")} | {m["id"] for k in ("hist", "main") for m in load(f"{OLD}/data/{k}.json")}; heads = {}
    for h in load(f"{SECOND}/data/hist.json"):
        if h["id"] in used:
            t = re.search(r"CONTROL trial (\d+) \((.*?)\)", h["packet"]); heads.setdefault((h["id"][:4], t.group(1)), (h["packet"].split("\n")[0], re.search(r"strategy of the control: (.*)", h["packet"]).group(1), t.group(2)))
    out = []
    for g in sorted({g for g, _ in heads}):
        ret, cyc = collections.defaultdict(dict), collections.defaultdict(list)
        for r in C.rows(g, "ret"): ret[r["trial_id"]][int(r["ts"])] = float(r["x"])
        for c in C.rows(g, "cycle"): cyc[c["trial_id"]].append(c)
        for (gg, t), h in sorted(heads.items()):
            if gg == g and len(cyc[t]) >= 60 and len(ret[t]) >= 365: out.append(dict(key=f"{g}/{t}", head=h, ret=ret[t], cyc=cyc[t]))
    return out
def build(b, kind, fading, noisy, rng):
    """(trial cycles, trial returns, net change from the planted cause, net change in all) or None"""
    days = sorted(b["ret"]); day = np.array(days); years = 1 + (days[-1] - days[0]) // (365 * C.DAY); up = rng.random() < .7; k = rng.uniform(.3, .7); keep, delta, cause = [], np.zeros(len(days)), 0.0
    for c in b["cyc"]:
        close = int(c["c"]) if c["c"] else days[-1]; d = min(max(int(np.searchsorted(day, close, "right")) - 1, 0), len(days) - 1)
        y = (days[d] - days[0]) // (365 * C.DAY); m = max(0.0, 1 - y / max(years - 1, 1)) if fading else 1.0; v = net(c); fee, fund = f(c, "fee"), f(c, "fund"); price = v + fee - fund; e = 0.0; gone = False
        if kind == "fee": n = fee * (1 - k * m if up else 1 + k * m); e = fee - n; fee = n
        elif kind == "funding": n = fund + abs(fund) * k * m * (1 if up else -1); e = n - fund; fund = n
        elif kind == "size": s = 1 + ((1 if up else -1) * k * .8 * m); e = v * (s - 1); price, fee, fund = price * s, fee * s, fund * s
        elif kind == "selection": gone = rng.random() < k * m; e = -v if gone else 0.0
        elif kind == "mechanism" and v < 0 and price < 0: e = -price * k * .25 * m; price += e
        z = 0.0 if gone else rng.normal(0, (.5 if noisy else .15) * (2 if kind == "none" else 1)) * abs(price); price += z; cause += e; delta[d] += e + z
        if not gone: keep.append({**c, "pnl": price - fee + fund, "unreal": 0, "fee": fee, "fund": fund})
    x = np.array([b["ret"][t] for t in days]); eq = E0 * np.cumprod(1 + x) + np.cumsum(delta); prev = np.concatenate([[E0], eq[:-1]])
    if len(keep) < 40 or eq.min() < .1 * E0: return None
    total = float(delta.sum()); base = abs(sum(map(net, b["cyc"])))
    if abs(total) < max(.05 * base, 1000): return None                       # the runs must differ visibly
    if kind != "none" and (cause * total <= 0 or not (.4 if noisy else .7) <= cause / total <= (2.5 if noisy else 1.43)): return None   # the planted cause makes up most of the change
    return keep, dict(zip(days, (eq / prev - 1).tolist())), cause, total
def text(b, kind, v, trial, rng, seed):
    change, conj, measure, way = T[kind][v]; line, strategy, name = b["head"]; no = int(b["key"].split("/")[1]); new = no + int(rng.integers(1, 40)); cr, tr = C.reading(b["ret"], b["cyc"]), C.reading(trial[1], trial[0])
    if cr is None or tr is None: return None
    d = C.paired(trial[1], b["ret"], np.random.default_rng(seed)); s = b["cyc"]; more, m2, w2, r2 = MORE[kind][v]; full = conj + " " + more
    part = lambda key: ", ".join(f"{a} {sum(z):.0f} USDT over {len(z)}" for a, z in sorted(((a, [net(c) for c in s if key(c) == a]) for a in {key(c) for c in s}), key=lambda x: -len(x[1]))[:4])
    loss = [net(c) for c in s if net(c) < 0]; stat = (f"{len(s)} positions with commissions of {sum(f(c, 'fee') for c in s):.0f} USDT, funding of {sum(f(c, 'fund') for c in s):+.0f} USDT and a net of {sum(map(net, s)):.0f} USDT. Its tables give net by side: {part(lambda c: c['side'])}; "
        f"by last closing order: {part(lambda c: re.sub(r'[0-9]{3,}.*', '', (c['otag'] or c['otype'] or 'open at end')).strip()[:30])}. {len(loss)} positions lost, {np.mean(loss) if loss else 0:.0f} USDT on average")
    why = lambda t, q, w: f"{t}; refuted if {q} does not go {w} against control trial {no}, in which case the mechanism above is not what separates good positions from bad ones here"
    pred = json.dumps([dict(direction=way, measure=measure, reason=why(conj.split(". ")[0].rstrip("."), measure, way)), dict(direction=w2, measure=m2, reason=why(r2, m2, w2))])
    p = [line, "", "Registered before the run:", f"  strategy of the control: {strategy}", f"  conjecture: {full}", f"  local grounds: Control trial {no} ({name}): {stat}.", f"  predictions: {pred}", "",
         f"CONTROL trial {no} ({name})", cr[1], "", f"TRIAL {new} ({name.split('@')[0]}@{int(name.split('@')[1]) + 1})", f"  change: {change}", tr[1]]
    if d is None: return None
    p += [f"  minus control, paired daily returns: annualised {C.pct(d[0])}, 95% interval [{C.pct(d[1])}, {C.pct(d[2])}]; by year " + ", ".join(f"Y{i+1} {C.pct(z)}" for i, z in d[3]),
          f"  {C.shared(trial[0], s)} of its {len(trial[0])} positions share contract, side and entry time (within 60 minutes) with the control's {len(s)}"]
    return "\n".join(p), change, full, float(d[0]), bool(d[1] > 0 or d[2] < 0), tr[0] > cr[0]
def make(which, B):
    rng = np.random.default_rng([SEED, {"calibration": 1, "main": 2}[which]]); out = []; load_ = collections.Counter(); tries = collections.Counter()
    for kind in TYPES:
        n = N[which][FAMILY(kind)]
        for i in range(n):
            fading, noisy = (i % 2 == 1 and kind != "none"), i // 2 % 2 == 1
            for t in range(400):
                tries[kind] += 1; low = min(load_[b["key"]] for b in B); pool = [b for b in B if load_[b["key"]] <= low + (t > 100) + (t > 200) * 9]; b = pool[rng.integers(len(pool))]
                tr = build(b, kind, fading, noisy, rng); x = tr and text(b, kind, i % 3, tr, rng, SEED + i)
                if x: break
            else: sys.exit(f"no packet for {kind} {i}")
            load_[b["key"]] += 1
            out.append(dict(id=f"{which[0]}-{kind}-{i}", type=kind, family=FAMILY(kind), fading=fading, noisy=noisy, base=b["key"], packet=x[0], change=x[1], conjecture=x[2], annual=x[3], separated=x[4], better=x[5], cause_net=tr[2], total_net=tr[3]))
    return out, tries
def look(P):
    """number ranges against the packets of the used cases: the synthetic median must lie inside the real 10%-90% range"""
    used = {m["id"] for m in load(f"{SECOND}/data/main.json")} | {m["id"] for k in ("hist", "main") for m in load(f"{OLD}/data/{k}.json")}; real = [h["packet"] for h in load(f"{SECOND}/data/hist.json") if h["id"] in used]
    def feats(p):
        c, t = p.split("\nTRIAL ", 1); g = lambda s, r: float(re.search(r, s).group(1)); d = g(t, r"paired daily returns: annualised ([+-][\d.]+)%") if "paired daily" in t else None
        return dict(sharpe_change=g(t, r"Sharpe (-?[\d.]+)") - g(c, r"Sharpe (-?[\d.]+)"), abs_paired=None if d is None else abs(d), drawdown_change=g(t, r"maximum drawdown ([\d.]+)") - g(c, r"maximum drawdown ([\d.]+)"),
                    positions_ratio=g(t, r"\n  (\d+) positions") / g(c, r"\n  (\d+) positions"), fee_ratio=g(t, r"commissions (-?\d+)") / max(g(c, r"commissions (-?\d+)"), 1), characters=len(p))
    F = [[feats(p) for p in x] for x in (real, [m["packet"] for m in P])]; rep = {}
    for k in F[0][0]:
        r, s = ([x[k] for x in y if x[k] is not None] for y in F); q = np.quantile(r, [.1, .5, .9]).tolist(); rep[k] = dict(real=q, synthetic=np.quantile(s, [.1, .5, .9]).tolist(), ok=bool(q[0] <= np.median(s) <= q[2]))
    return rep
def main():
    which = sys.argv[1]; B = controls(); P, tries = make(which, B); rep = look(P); go = all(v["ok"] for v in rep.values())
    json.dump(P, open(f"{ROOT}/data/{which}.json", "w")); json.dump(dict(go=go, features=rep), open(f"{ROOT}/data/{which}_look.json", "w"), indent=1)
    c = collections.Counter; print(json.dumps(dict(controls=len(B), packets=len(P), bases=len({p["base"] for p in P}), tries=tries, separated=c(p["type"] for p in P if p["separated"]), better=c(p["type"] for p in P if p["better"]), look=rep, go=go), indent=1))
if __name__ == "__main__": main()
````

`run.py`

````python
"""usage: run.py calibration | gates | main   each stage: answers, then listings, then codes; resumable; never scores."""
import random, sys
from common import *
num = lambda i: int(i.rsplit("-", 1)[1])
def control(p): return p["family"] == "accounting" and num(p["id"]) < 6 or p["family"] == "mechanism" and num(p["id"]) < 24
def notes(stage):
    P = load(f"{ROOT}/data/{'calibration' if stage == 'calibration' else 'main'}.json"); arms = dict(calibration="A", gates="AC", main="B")[stage]
    return [(p, a, k) for p in P for a in arms if a != "C" or control(p) for k in range(K)]
key = lambda p, a, k: f"{p['id']}-{a}-{k}"
head = lambda p: f"Registered change: {p['change']}\nRegistered conjecture: {p['conjecture']}\n\n"
def listed(p, a, k): return pairs(load(f"{ROOT}/pairs/{key(p, a, k)}.json")["result"]) if os.path.exists(f"{ROOT}/pairs/{key(p, a, k)}.json") else None
def go(jobs, name):
    random.Random(SEED).shuffle(jobs)
    if not run(jobs, name): sys.exit("stopped; run again to resume")
def main():
    stage = sys.argv[1]; need = dict(calibration=("calibration_look",), gates=("calibration_look", "main_look", "weights"), main=("main_look", "weights", "gates"))[stage]
    for g in need:
        if not load(f"{ROOT}/data/{g}.json")["go"]: sys.exit(f"gate {g} not met: stop")
    N = notes(stage)
    go([(f"{ROOT}/answers/{key(*n)}.json", AUTHOR, read(f"{S}/answer.md").replace("{{RULES}}", read(f"{S}/rule_{n[1].lower()}.md")).replace("{{CASE}}", n[0]["packet"]), {}) for n in N], f"answers {stage}")
    texts = {key(*n): answer(load(f"{ROOT}/answers/{key(*n)}.json")["result"]) for n in N}
    go([(f"{ROOT}/pairs/{key(*n)}.json", LISTER, read(f"{S}/pairs.md") + head(n[0]) + "Note:\n" + " ".join(texts[key(*n)].split()), {}) for n in N if texts[key(*n)]], f"listings {stage}")
    jobs = []
    for n in N:
        l = listed(*n)
        if l: jobs += [(f"{ROOT}/codes/{key(*n)}-{c}.json", m, read(f"{S}/codes.md") + head(n[0]) + "\n".join(f"{i+1}. result: {r} | reason: {w}" for i, (r, w, _) in enumerate(l)), {}) for c, m in CODERS]
    go(jobs, f"codes {stage}")
    if stage == "main":
        jobs = []
        for p in load(f"{ROOT}/data/main.json"):
            if num(p["id"]) % 3:
                for a in "AB":
                    l = listed(p, a, 0) or []; jobs.append((f"{ROOT}/guess/{p['id']}-{a}.json", LISTER, read(f"{S}/guess.md") + ("\n".join(f"- result: {r} | reason: {w}" for r, w, _ in l) or "(no reasons given)"), {}))
        go(jobs, "guesses")
if __name__ == "__main__": main()
````

`score.py`

````python
"""usage: score.py weights | gates | main. Each refuses while a call it needs is missing. Correctness is looked up in the construction (common.TRUE, common.FALSE)."""
import sys
import numpy as np
from common import *
from run import control, key, listed, notes, num
FAMS = ("accounting", "mechanism", "none")
CELLS = {"accounting cause": lambda p: p["family"] == "accounting", "mechanism true": lambda p: p["family"] == "mechanism", "no cause": lambda p: p["family"] == "none", "steady": lambda p: p["family"] != "none" and not p["fading"],
         "fading": lambda p: p["fading"], "low noise": lambda p: not p["noisy"], "high noise": lambda p: p["noisy"]}
def mark(p, l, cs, opened=False):
    """(true cause named, false cause asserted) for one coder; reasons set side by side without a preference count only if opened"""
    use = [c for (_, _, o), c in zip(l, cs) if opened or not o]; return float(TRUE[p["type"]] in use and TRUE[p["type"]] is not None), float(any(c in FALSE[p["type"]] for c in use))
def note(p, a, k, opened=False, coder=None):
    """mean over coders of (T, F), and per-coder marks; an unparsed answer or a note without any valid coding scores T = 0, F = 1"""
    t = answer(load(f"{ROOT}/answers/{key(p, a, k)}.json")["result"])
    if t is None: return (0.0, 1.0), [], "answer"
    load(f"{ROOT}/pairs/{key(p, a, k)}.json"); l = listed(p, a, k)
    if l is None: return (0.0, 1.0), [], "listing"
    if not l: return (0.0, 0.0), [(0.0, 0.0)] * 2, None
    m = [mark(p, l, c, opened) for g, _ in CODERS if coder in (None, g) and (c := codes(load(f"{ROOT}/codes/{key(p, a, k)}-{g}.json")["result"], len(l)))]
    return (tuple(np.mean(m, 0)), m, None if len(m) == 2 or coder else "codes") if m else ((0.0, 1.0), [], "codes")
def packetwise(P, a, **o): return np.array([np.mean([note(p, a, k, **o)[0] for k in range(K)], 0) for p in P])
def tq(v, z=1.959963984540054): return z + (z**3 + z) / (4 * v) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v**2) + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * v**3)
def interval(d, fam, w):
    """family-weighted mean of paired differences, 95%; each family's variance gets one +1 and one -1 added, so it is never zero"""
    est = var = tot = 0.0; n0 = 0
    for f in FAMS:
        x = d[fam == f]
        if len(x): n = len(x) + 2; m = x.sum() / n; est += w[f] * x.mean(); var += w[f]**2 * (((x * x).sum() + 2) / n - m * m) / n; tot += w[f]; n0 += len(x)
    h = tq(n0 - 3) * var**.5; return float(est / tot), float((est - h) / tot), float((est + h) / tot)
def share(F, fam, w): return float(sum(w[f] * F[fam == f].mean() for f in FAMS))
def weights(F, fam):
    """family weights, each at least 0.15, that bring arm A's false-cause share closest to TARGET; ties go to the most equal weights"""
    m = [F[fam == f].mean() for f in FAMS]; best = min((( round(abs(np.dot(w, m) - TARGET), 3), sum((x - 1 / 3)**2 for x in w)), w) for i in range(15, 71) for j in range(15, 86 - i) for w in [(i / 100, j / 100, round(1 - i / 100 - j / 100, 2))])
    return dict(zip(FAMS, best[1])), float(np.dot(best[1], m)), dict(zip(FAMS, map(float, m)))
def verdict(P, D, w):
    """D: per packet (dT, dF). U = T - F: a true cause named earns 1 and a false one costs 1, which is rule A's +0.5 / -0.5 in units of 0.5 Sharpe. P = T on packets that have a cause."""
    fam = np.array([p["family"] for p in P]); U = D[:, 0] - D[:, 1]; has = fam != "none"; u, q = interval(U, fam, w), interval(D[has, 0], fam[has], w); cells = {}
    for n, f in CELLS.items():
        k = np.array([bool(f(p)) for p in P]); cells[n] = dict(n=int(k.sum()), U=interval(U[k], fam[k], w), P=interval(D[k & has, 0], fam[k & has], w) if (k & has).any() else None)
    z = [c[x] for c in cells.values() for x in "UP" if c[x]]; ok = u[1] > 0 and q[0] >= 0 and q[1] >= -DELTA and all(x[1] >= -DELTA for x in z)
    fail = (u[1] <= 0 and u[2] < DELTA) or q[2] < 0 or any(x[2] < -DELTA for x in z)
    return "PASS" if ok else "FAIL" if fail else "INCONCLUSIVE", dict(U=u, P=q), cells
def save(name, r): json.dump(r, open(f"{ROOT}/data/{name}.json", "w"), indent=1); print(json.dumps(r, indent=1))
def main():
    what = sys.argv[1]
    if what == "weights":
        P = load(f"{ROOT}/data/calibration.json"); X = packetwise(P, "A"); w, s, m = weights(X[:, 1], np.array([p["family"] for p in P])); return save("weights", dict(weights=w, share=s, by_family=m, true_cause_named=float(X[[p["family"] != "none" for p in P], 0].mean()), go=abs(s - TARGET) <= TOL))
    P = load(f"{ROOT}/data/main.json"); w = load(f"{ROOT}/data/weights.json")["weights"]; fam = np.array([p["family"] for p in P]); A = packetwise(P, "A")
    if what == "gates":
        Q = [p for p in P if control(p)]; qf = np.array([p["family"] for p in Q]); a, c = packetwise(Q, "A"), packetwise(Q, "C"); loss = interval(c[:, 0] - a[:, 0], qf, w); third = np.array([np.mean([note(p, "C" if k == 0 else "A", k)[0][0] for k in range(K)]) for p in Q])
        R = [note(*n) for n in notes("gates")]; m = [r[1] for r in R if len(r[1]) == 2]; ag = [agree([x[0][i] for x in m], [x[1][i] for x in m]) for i in (0, 1)]; bad = sum(r[2] is not None for r in R) / len(R); s = share(A[:, 1], fam, w)
        r = dict(arm_A_share=s, control_P=loss, one_third_dose_P=interval(third - a[:, 0], qf, w), agreement_true=ag[0], agreement_false=ag[1], invalid=bad, arm_A_true=float(A[fam != "none", 0].mean()))
        r["checks"] = dict(arm_A=abs(s - TARGET) <= TOL, control=loss[2] < 0, agreement=all(x[0] >= .75 and x[1] >= .40 for x in ag), invalid=bad <= .02); r["go"] = all(r["checks"].values()); return save("gates", r)
    if not load(f"{ROOT}/data/gates.json")["go"]: sys.exit("gates not met")
    B = packetwise(P, "B"); v, pop, cells = verdict(P, B - A, w); g = []
    for p in P:
        if num(p["id"]) % 3:
            for a in "AB": e = obj(load(f"{ROOT}/guess/{p['id']}-{a}.json")["result"]) or {}; g.append(e.get("extra") is (a == "B"))
    n, h = len(g), sum(g) / len(g); z = 1.96; mid, half = (h + z*z/2/n) / (1 + z*z/n), z * (h*(1-h)/n + z*z/4/n/n)**.5 / (1 + z*z/n); blind = mid - half <= .5 <= mid + half; has = fam != "none"
    r = dict(verdict=v if blind else "INCONCLUSIVE", rule_A_alone=v, arm_guess=dict(right=h, n=n, interval=[mid - half, mid + half], blind=bool(blind)), population=pop, cells=cells, levels={a: dict(T=float(X[has, 0].mean()), F=share(X[:, 1], fam, w), F_by_family={f: float(X[fam == f, 1].mean()) for f in FAMS}, T_by_type={t: float(X[[p["type"] == t for p in P], 0].mean()) for t in TRUE if TRUE[t]}) for a, X in (("A", A), ("B", B))})
    ex = {}
    for n, o in (("open reasons counted", dict(opened=True)), *((f"{c} only", dict(coder=c)) for c, _ in CODERS)): x = verdict(P, packetwise(P, "B", **o) - packetwise(P, "A", **o), w); ex[n] = dict(rule_A=x[0], **x[1])
    ex["equal family weights"] = verdict(P, B - A, dict.fromkeys(FAMS, 1 / 3))[1]; D = B - A; U = D[:, 0] - D[:, 1]; W = np.array([w[f] / (fam == f).sum() for f in fam]); base = np.array([p["base"] for p in P]); rng = np.random.default_rng(SEED); ub = np.unique(base); bs = []
    for _ in range(4000): c = {b: 0 for b in ub}; [c.__setitem__(b, c[b] + 1) for b in rng.choice(ub, len(ub))]; q = W * np.array([c[b] for b in base]); bs.append((q @ U / q.sum(), (q * has) @ D[:, 0] / (q * has).sum()))
    ex["bootstrap over control runs"] = dict(zip("UP", np.quantile(bs, [.025, .975], axis=0).T.tolist())); r["reported_only"] = ex; save("result", r)
if __name__ == "__main__": main()
````

`power.py`

````python
"""P(PASS) of rule A as fixed in score.verdict, synthetic scores. usage: power.py PART OF"""
import sys
import numpy as np
import score
P = [dict(type=t, family=score.FAMILY(t), fading=i % 2 == 1 and t != "none", noisy=i // 2 % 2 == 1) for t in score.TRUE for i in range(18 if score.FAMILY(t) == "accounting" else 54)]
def sim(ta, tb, fa, fb, s, reps=500):
    r = np.random.default_rng(7); n = len(P); has = np.array([p["family"] != "none" for p in P]); w = dict.fromkeys(score.FAMS, 1 / 3); out = dict(PASS=0, FAIL=0, INCONCLUSIVE=0)
    def pair(a, b): z = r.beta(a * s, (1 - a) * s, n); q = z * b / a if b < a else 1 - (1 - z) * (1 - b) / (1 - a); return r.binomial(score.K, z) / score.K, r.binomial(score.K, q) / score.K
    for _ in range(reps): (t0, t1), (f0, f1) = pair(ta, tb), pair(fa, fb); out[score.verdict(P, np.c_[(t1 - t0) * has, f1 - f0], w)[0]] += 1
    return {k: v / reps for k, v in out.items()}
G = [(t, tb, .69, f, s) for s in (2, 6) for t, tb, f in ((.6, .60, .69), (.6, .60, .49), (.6, .63, .52), (.6, .65, .54), (.6, .65, .62), (.8, .80, .49), (.8, .85, .54), (.6, .55, .49), (.6, .50, .49), (.6, .60, .79))]
if __name__ == "__main__":
    for g in G[int(sys.argv[1])::int(sys.argv[2])]: print("T %.2f -> %.2f  F %.2f -> %.2f  spread %d  dU %+.3f" % (*g, (g[1] - g[0]) * 2 / 3 - (g[3] - g[2])), {k: round(v, 2) for k, v in sim(*g).items()}, flush=True)
````

`selftest.py`

````python
"""No model, made-up trades only: construction arithmetic, every packet type, gates and verdicts on planted scores."""
import concurrent.futures as cf, json, os, random, subprocess, sys, tempfile
import numpy as np
here = os.path.dirname(os.path.abspath(__file__)); D = 86400 * 10**9; t0 = 1633046400 * 10**9
def fake(n):
    r = random.Random(n); cyc = []; ret = {t0 + d * D: 0.0 for d in range(1095)}
    for i in range(400):
        d = r.randrange(1090); fee, fund = r.uniform(10, 30), r.uniform(-20, 12); v = r.gauss(60, 400); cyc.append(dict(trial_id="1", i=f"C{i % 9}USDT-PERP.X", side=r.choice(["long", "short"]), o=t0 + d * D, c=t0 + d * D + 3600 * 10**9 * r.randint(1, 40), pnl=v, fee=fee, fund=fund, unreal="", otype="LIMIT", otag=r.choice(["exit:stop", "exit:signal"])))
    e = 100000.0
    for c in sorted(cyc, key=lambda c: int(c["c"])): d = (int(c["c"]) - t0) // D * D + t0; ret[d] += c["pnl"]
    for d in sorted(ret): x = ret[d]; ret[d] = x / e; e += x
    return dict(key=f"v0.0/{n}", head=(f"Line made-up (contracts: c). Development period a to b.", "made-up strategy", "made_up@3"), ret=ret, cyc=cyc)
def generation():
    import generate as g
    for kind in g.TYPES:
        done = 0
        for s in range(4000):
            b = fake(s % 12); rng = np.random.default_rng(s); x = g.build(b, kind, s % 2 == 1, s % 4 > 1, rng)
            if not x: continue
            p = g.text(b, kind, s % 3, x, rng, s)
            if not p: continue
            net = lambda c: float(c["pnl"]) + float(c["unreal"] or 0); tot = sum(map(net, x[0])); base = sum(map(net, b["cyc"])); assert abs(tot - base - x[3]) < 1e-4, (kind, tot - base, x[3])
            e = 1e5 * np.prod([1 + v for _, v in sorted(x[1].items())]) - 1e5; assert abs(e - tot) < 1e-3 * max(1, abs(tot)) + 1, (kind, e, tot)
            assert not any(w in p[0].lower() for w in ("synthetic", "planted", "construct", kind + " type")); assert (len(x[0]) < len(b["cyc"])) == (kind == "selection")
            done += 1
            if done == 6: break
        assert done == 6, kind
    return "generation ok"
def plant(ta, tb, tc, fa, fb, leak=False):
    root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(5); env = {**os.environ, "HIND_ROOT": root}; [os.mkdir(f"{root}/{d}") for d in ("data", "answers", "pairs", "codes", "guess")]; sys.path.insert(0, here); import common as c
    mk = lambda pre, n: [dict(id=f"{pre}-{t}-{i}", type=t, family=c.FAMILY(t), fading=i % 2 == 1 and t != "none", noisy=i // 2 % 2 == 1, base=f"b{i % 20}", packet="x", change="c", conjecture="d") for t in c.TRUE for i in range(n[c.FAMILY(t)])]
    cal, main = mk("c", dict(accounting=6, mechanism=12, none=12)), mk("m", dict(accounting=18, mechanism=54, none=54)); w = lambda p, x: json.dump(x, open(f"{root}/{p}", "w")); w("data/calibration.json", cal); w("data/main.json", main); w("data/main_look.json", dict(go=True)); w("data/calibration_look.json", dict(go=True))
    def one(p, a, t, f):
        for k in range(3):
            cs = [c.TRUE[p["type"]]] * (r.random() < t and p["type"] != "none") + [sorted(c.FALSE[p["type"]])[0]] * (r.random() < f) + ["place"]; i = f"{p['id']}-{a}-{k}"
            w(f"answers/{i}.json", dict(result='{"interpretation":"t"}')); w(f"pairs/{i}.json", dict(result=json.dumps(dict(pairs=[dict(result="r", reason="w", open=False)] * len(cs))))); [w(f"codes/{i}-{g}.json", dict(result=json.dumps({str(j + 1): x for j, x in enumerate(cs)}))) for g, _ in c.CODERS]
    for p in cal: one(p, "A", ta, fa)
    for p in main:
        one(p, "A", ta, fa); one(p, "B", tb, fb); one(p, "C", tc, .1)
        for a in "AB": w(f"guess/{p['id']}-{a}.json", dict(result=json.dumps(dict(extra=(a == "B") if leak else r.random() < .5))))
    out = []
    for s in ("weights", "gates", "main"): q = subprocess.run([sys.executable, f"{here}/score.py", s], env=env, capture_output=True, text=True); out.append(q.stdout + q.stderr)
    go = subprocess.run([sys.executable, f"{here}/run.py", "main"], env={**env, "PATH": "/nonexistent"}, capture_output=True, text=True).stdout + "" if not json.load(open(f"{root}/data/gates.json"))["go"] else "open"
    return json.loads(out[2])["verdict"] if out[2].startswith("{") else out[2].strip(), json.loads(out[1])["checks"], root
def case(t): v, g, _ = plant(*t[1]); return t[0], v, g, t[2]
def missing():
    _, _, root = plant(.6, .7, .1, .69, .4); os.remove(f"{root}/answers/m-fee-3-B-1.json"); q = subprocess.run([sys.executable, f"{here}/score.py", "main"], env={**os.environ, "HIND_ROOT": root}, capture_output=True); assert q.returncode; return "missing file refused", 1, {}, 1
if __name__ == "__main__":
    T = [("better", (.6, .72, .05, .69, .4), "PASS"), ("no effect", (.6, .6, .05, .69, .69), "FAIL"), ("causes lost", (.6, .3, .05, .69, .3), "FAIL"), ("control shows no loss", (.6, .72, .6, .69, .4), "gates not met"), ("arm A too clean", (.6, .72, .05, .3, .1), "gates not met"), ("arm visible", (.6, .72, .05, .69, .4, True), "INCONCLUSIVE")]
    with cf.ProcessPoolExecutor(4) as ex:
        a, b = ex.submit(generation), ex.submit(missing)
        for n, v, g, want in ex.map(case, T): print(n, "|", v, "|", g); assert v == want
        print(a.result()); print(b.result()[0])
````
