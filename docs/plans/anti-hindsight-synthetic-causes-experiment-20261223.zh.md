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

[全文 54 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-synthetic-causes-experiment-20261223.zh.md?plain=1#L283-L336)

`common.py`

[全文 54 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-synthetic-causes-experiment-20261223.zh.md?plain=1#L342-L395)

`generate.py`

[全文 89 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-synthetic-causes-experiment-20261223.zh.md?plain=1#L401-L489)

`run.py`

[全文 35 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-synthetic-causes-experiment-20261223.zh.md?plain=1#L495-L529)

`score.py`

[全文 66 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-synthetic-causes-experiment-20261223.zh.md?plain=1#L535-L600)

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

[全文 53 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-synthetic-causes-experiment-20261223.zh.md?plain=1#L624-L676)
