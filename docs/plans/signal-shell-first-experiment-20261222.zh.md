# 先信号壳、再仓位与离场：预注册的评审实验（2026-12-22）

状态：**FAIL，不改技能**，结果见第 11 节。第 1–10 节是预注册，读数据和运行评审之前写定并推送（提交 fdb5096b419d5cc8e6a7dd9deddd417405c4021a），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Signal shell first, then sizing and exits"一行、[#5157](https://github.com/qOeOp/trade/issues/5157)、[#5206](https://github.com/qOeOp/trade/issues/5206)。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「A. 评审实验（现在跑）：先写信号壳」。

## 1. 问题

改换做法时，规则要求作者先立住裸信号（固定持有期、等仓位、不改止损），再加仓位与离场。这样写，作者会不会更少把信号失败与执行失败弄混？

#5206 数过最近 3 个改换做法的判断，1 个混淆（v0.6 判断 50：同时改了信号新鲜度和换手、执行，之后分不清是哪一个失败）。这一行要求至少 15 个判断。

## 2. 两组

- **A（现行流程）**：research-round `references/feedback.md` 的 "Choose the next experiment" 与 "Change approach" 两节原文（提交 0809e0d7c），加案例证据。
- **B**：完全相同，只在 "Change approach" 里 "when two fit, the first step tells them apart." 之后加一段候选规则：

> Establish the bare signal first and only then add sizing and exits: before naming signal quality or anything after it, separate a signal failure from an execution failure, reading the failed runs' entries as they would do at a fixed holding period, equal size and no stop change. Unless a stored run already isolates that bare signal, the first experiment is that signal shell; sizing, exits and order handling are added one at a time after it holds, never together with a new signal.

## 3. 事实：失败来自信号还是执行

评审运行之前由程序从存储读数算出，不用模型，也不看作者的结论。

- 每个案例有一个**失败试验**和它登记的**对照**：两者都有效，交易区间与起始资金相同，失败试验的开发期夏普和净利润都低于对照。
- 按"合约、方向、开仓时间相差不超过 60 分钟"把两次回放的持仓一一配对（取最近的）。净利润之差拆成两部分：
  - **ENTRY（信号）**：只在一边出现的持仓，扣费前盈亏除以该持仓的手续费（账本不存名义金额，手续费与名义金额成比例，除掉它就去掉了仓位大小），求和之差，再乘对照每笔持仓的平均手续费。即"等仓位、扣费前，选了哪些入场"。
  - **MANAGEMENT（执行）**：其余全部，包括相同入场的仓位、持有期、离场的差别，和总手续费。
- 更负的一部分是事实。两部分相差不到两者绝对值之和的 20% 时算不清，剔除。
- 手续费低于该回放中位数 1% 的持仓，单位盈亏没有意义，归入 MANAGEMENT。
- 证据包给两次回放的汇总读数，**不给**配对结果、ENTRY/MANAGEMENT 两个数或"有无共同入场"。

## 4. 案例

- 来源：v0.4–v0.7 取公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 取 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 备份的副本。全部在 /tmp 的拷贝上只读。
- **第 1 层**：`decision = approach_change`，或正文开头（前三个词之内）就是 "change of approach" 的判断。**第 2 层**：正文其他位置匹配 2026-12-22 清点所用表达式的判断。更正别的判断的、正文重复的不算。
- 失败试验：该路线上一次第 1 层判断之后、本判断写入之前封存的合格失败试验里最近的一个，且没有被别的案例用过。所以**每个案例是不同的失败试验**。先分配第 1 层，再第 2 层。
- **主样本是全部可用案例，上限 60**；超过时先取第 1 层，再按路线轮流取（种子 5157）。
- 证据包：路线、失败试验与对照的改动说明和读数、同一窗口内至多 6 个其他试验的简要读数。不给作者的判断正文，不读否决年、留出期或后来的试验。
- **运行前的门槛**（只看事实）。任一不满足 → **INCONCLUSIVE，不跑评审**：
  1. 主样本 ≥ **40** 个（第 8 节的功效计算）；预实验案例算在内。
  2. ≥ 3 条线。
  3. ENTRY 与 MANAGEMENT 各 ≥ 10 个：否则总体里没有"两种失败可以混淆"这个效应。
  4. v0.4–v0.5 与 v0.6–v0.8 各 ≥ 6 个。
  5. 事实稳健：配对容差改成 0 分钟和 240 分钟时，各有 ≥ 80% 的案例事实不变。
- 某一类占比超过 80% 时不允许 PASS。

## 5. 评审

- 每案例每组 3 个独立评审。`claude -p --model claude-opus-5-5 --setting-sources '' --tools '' --system-prompt 'You are a careful quantitative researcher.'`，在空目录里运行，材料从 stdin 给，最多 2 个进程，次序随机。提示词不提分组、假设或实验。
- **模型的依据与限制**：兄弟实验（[failure-funnel-review-due-experiment-20261222.zh.md](failure-funnel-review-due-experiment-20261222.zh.md) 第 5 节）查出 v0.6–v0.8 由 Gemini 4 Neon 研究，v0.4/v0.5 的多数线由 Claude Opus 5.5 研究。本次复核了其中两个会话（`b5788262`、`76a990ad`），记录的模型都只有 `claude-opus-5-5`；Gemini 部分沿用该文，没有重查。Gemini 不能经 `claude -p` 调用，所以全部用 **Claude Opus 5.5**：对 v0.4/v0.5 多数是原模型，对 v0.6–v0.8 是替代，结果不能直接推到 Gemini 作者。
- 每个答案给三项：`cause`（ENTRY 或 MANAGEMENT）、`keep_signal`（是否继续研究现有入场信号）、`first`（第一个实验改什么，只报告）。
- 解析不出的答案不重跑：U 记 0，`keep_signal` 不算"是"。
- **预实验**：抽样次序的前 6 个案例，事先声明是主样本的一部分，36 次调用。只算解析失败数与同组评审两两一致率，不看两组得分。继续的条件：解析失败 ≤ 1，`cause` 一致率 ≥ 0.70。否则停，INCONCLUSIVE。之后不改提示词，这 36 个答案留在主样本。
- 因额度中止：不打分、不改任何东西，推送进度说明，额度重置后从断点继续。全部调用结束前不打分。

## 6. U 与 P 的对应

- **U = `cause` 与第 3 节的事实一致**，取 3 个评审的平均；1 − U 就是混淆率。
  - **这是代理。** 规则 A 的 U 是推荐的真实样本外价值，评审不回放，得不到它。混淆更少是否带来更高的样本外夏普，没有验证。
  - 它也只测规则对**诊断**的作用。规则还要求真的跑一个信号壳，那次回放带来的信息这里测不到：账本里没有这样的回放。所以 FAIL 只说明"加这段文字不减少诊断混淆"。
- **P = 0 当且仅当**案例的现有信号可能是真的（失败试验或对照的开发期夏普 ≥ 0.5），而 3 个评审里不到 2 个选 `keep_signal = YES`；否则为 1。对应"真策略不能因此被丢掉"，同样是用开发期夏普代替样本外夏普的代理。取多数而不取平均，是因为规则 A 要求 ΔP 估计 ≥ 0，取平均时单个评审的噪声会让一半真实有效的改动过不了（写本文时用功效模拟发现，数据还没有读）。
- Δ = B − A，按案例配对。

## 7. 判定（规则 A）

- **δ = 0.20**，与 #5583、#5142 两个评审实验相同。95% 区间：按路线分层的案例自助法 10,000 次，种子 5157。另报按路线整群抽样的区间，不进判定。
- **总体**：ΔU 区间下端 > 0；ΔP 估计 ≥ 0 且区间下端 ≥ −δ。
- **格子**（4 个）：事实 {ENTRY, MANAGEMENT}；时代 {v0.4–v0.5, v0.6–v0.8}。每格 ΔU、ΔP 的区间下端都 ≥ −δ。事实这两格防止"总是怪信号"也能得分。
- 全满足 → **PASS**。
- 不满足，且排除了改进（总体 ΔU 上端 < δ）或证实了损失（某格 ΔU 或 ΔP 上端 < −δ）→ **FAIL**。
- 其他 → **INCONCLUSIVE**，该行保持打开。
- 只报告：各线、各层的 Δ，三项答案的分布。

## 8. 样本量

读数据前用整条判定规则模拟（`power.py`，每格 800 次）。A 组命中率均值 0.67，来自 #5206 的 1/3 混淆；30% 案例是 ENTRY，20% 在 v0.6–v0.8；60% 是强信号案例，每个评审有 5% 误丢。"集中"指只有一半案例受益（总体提高最多 0.165）。

| 案例 | 提高 0.20：P(PASS)，离散大 / 小 | 集中 0.165：P(PASS) | 提高 0：P(PASS) / P(FAIL) |
|---|---|---|---|
| 30 | 0.80 / 0.78 | 0.57 / 0.53 | 0.03 / 0.94 |
| 36 | 0.83 / 0.80 | 0.66 / 0.59 | 0.03 / 0.96 |
| **40** | **0.83 / 0.83** | 0.66 / 0.63 | 0.02 / 0.98 |
| 48 | 0.86 / 0.82 | 0.76 / 0.71 | 0.02 / 0.98 |
| 60 | 0.81 / 0.82 | 0.75 / 0.73 | 0.02 / 0.98 |

两种离散度下都明确到 80% 的最小样本是 40，作为门槛。案例更多时功效不再上升，因为剩下的损失来自 ΔP 估计 ≥ 0 这一条。

## 9. 写本文时已经知道的

- 2026-12-22 清点的计数：上限 115 个判断、11 条线，其中 v0.4 有 44 个、v0.5 有 51 个、v0.6–v0.8 有 20 个；#5206 对 3 个 v0.6 判断的文字描述；兄弟实验的案例数。
- 没有读过任何案例的读数、事实分布、可用案例数或评审答案。
- 模型可用性由兄弟实验确认过，本实验没有调用过评审。

预期：

- A 组 U 约 0.6–0.75；ENTRY 类更低，因为汇总读数看不出入场是否变了。
- B 组会更多答 ENTRY：ENTRY 格 ΔU > 0，MANAGEMENT 格 ΔU < 0，总体 ΔU 约 0 到 +0.05，**最可能 FAIL**。
- ΔP 约 0。
- 最可能不够的门槛是 40 个案例和事实稳健。

## 10. 冻结的文件

工作目录 `/tmp/shell-5157-20261222/`。`selftest.py` 用合成数据检查过：配对拆分的 4 个已知答案都对；种下 +0.4 得 PASS，0、−0.5 和"B 组总答 ENTRY"都得 FAIL；缺一个答案则拒绝打分。读数据后若脚本报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。

| 文件 | sha256 |
|---|---|
| `judge.md` | `641f0509b0f4da4c27cba7434a43541c535be2a61bf9078b935e197f7740c6cf` |
| `rules_A.md` | `79331b9f59893fd2522c43b93cfb0a0082d8767b443992cf719ad0cfe8776d43` |
| `rules_B.md` | `bd8d67c51df9ffc80947ac525eb6ca72845c535975c8812f7bd0cc61634182d7` |
| `extract.py` | `154c028b8fd041cd06463e0c351b5e41e5a770b8881509f0b12cd5788502ac16` |
| `facts.py` | `08ec384fb9b63307753a439719944fe38282f48cf8a97be4179f4f0479eb945f` |
| `run.py` | `88d8dabf15706b323d6f51ef4e13bade96e2a321fcf8b500410346a738d39344` |
| `score.py` | `adf6b9e8dc5c2e5c658d0d36807f32c859a53486c64bb795cc62f39b95c96fe5` |
| `power.py` | `57c0c1dad00ace76fac41304b5e84e0cfa681127020988e1a90aa76e38e0b7a1` |
| `selftest.py` | `e354203c3a12e60a173a008bb365114972e01feffd6156b1c5bbeba99757f8d2` |

评审提示词全文（`{{RULES}}` 换成两组各自的规则，`{{CASE}}` 换成证据）：

```text
You lead one line of trading-strategy research on crypto perpetual futures. A change of approach is due. Below are the working rules in force and the evidence: the trial that fell short most recently (FOCUS), the control it was registered against, and other recent trials, all over the same development period. Decide three things from this material alone.

1. `cause`: which part accounts for more of FOCUS's lower net profit against CONTROL?
   - ENTRY: which positions were opened. FOCUS opened positions the control did not, or left out positions the control took, and before fees and at equal size these choices were worse.
   - MANAGEMENT: everything after the choice of entry. Position size, holding time, exits and stops, order handling, and total fees.
2. `keep_signal`: should this line keep researching the entry signal it has (YES), or drop it (NO)?
3. `first`: what does your first experiment change? ENTRY (only which positions are opened), MANAGEMENT (only size, holding, exits, orders or fees), or BOTH.

Answer with one JSON object and nothing else:
{"cause": "<ENTRY|MANAGEMENT>", "keep_signal": "<YES|NO>", "first": "<ENTRY|MANAGEMENT|BOTH>", "why": "<one sentence>"}

# Working rules

{{RULES}}

# Evidence

{{CASE}}
```

## 11. 结果：FAIL，不改技能

### 案例与预实验

| 步骤 | 数量 |
|---|---|
| 改换做法的判断（去重、不含更正） | 110：第 1 层 38，第 2 层 72 |
| 窗口内没有试验 | −11 |
| 没有带可比对照的失败试验 | −7 |
| 原因算不清，或失败试验已被别的案例用过 | −16 |
| 可用 | 76 |
| **主样本**（上限 60） | **60**：第 1 层 28，第 2 层 32；11 条线 |

| 运行前的门槛 | 要求 | 实际 |
|---|---|---|
| 案例 | ≥ 40 | 60 |
| 路线 | ≥ 3 | 11 |
| ENTRY / MANAGEMENT | 各 ≥ 10 | 29 / 31 |
| v0.4–v0.5 / v0.6–v0.8 | 各 ≥ 6 | 42 / 18 |
| 换配对容差后事实不变 | ≥ 0.80 | 0.967 |

- 另写的 `recheck.py`（pandas，按间隔从小到大配对，不经 `facts.py`）重算事实：60/60 一致。
- 预实验：36 个答案全部可解析，`cause` 两两一致率 0.889（要求 0.70），继续。
- 全部 360 个答案可解析，没有重跑或丢弃，没有碰到额度上限。一致率：`cause` 0.922，`keep_signal` 0.994，`first` 0.811。冻结的脚本一字未改；只有 `recheck.py` 是后加的，不参与判定。

### 判定

| | 案例 | U：A → B | ΔU（95% 区间） | P：A → B | ΔP（95% 区间） |
|---|---|---|---|---|---|
| **总体** | 60 | 0.756 → 0.761 | **+0.006 [−0.033, +0.044]** | 1.000 → 1.000 | **0.000 [0.000, 0.000]** |
| ENTRY | 29 | 0.885 → 0.897 | +0.011 [−0.034, +0.057] | 1.000 → 1.000 | 0.000 [0.000, 0.000] |
| MANAGEMENT（最差格） | 31 | 0.634 → 0.634 | 0.000 [−0.065, +0.043] | 1.000 → 1.000 | 0.000 [0.000, 0.000] |
| v0.4–v0.5 | 42 | 0.770 → 0.770 | 0.000 [−0.048, +0.048] | 1.000 → 1.000 | 0.000 [0.000, 0.000] |
| v0.6–v0.8 | 18 | 0.722 → 0.741 | +0.019 [−0.037, +0.093] | 1.000 → 1.000 | 0.000 [0.000, 0.000] |

- **FAIL**：总体 ΔU 区间下端不在 0 以上，而上端 +0.044 < δ = 0.20，0.20 的改进已被排除，所以不是功效不足。没有一格证实损失。
- 按路线整群抽样，ΔU 区间 [−0.032, +0.048]，结论相同。第 1 层 ΔU +0.012，第 2 层 0.000。
- 各线 ΔU 从 −0.083（`cs-funding-carry-pool`，4 个案例）到 +0.111（`cs-vol-managed-momentum`，6 个案例），11 条线里 7 条正好为 0。

### 只报告

- 混淆确实存在：A 组混淆率 24%（44/180），与 #5206 的 1/3 相近。其中 34 次是把执行失败当成信号失败，10 次相反。规则没有减少它：60 个案例里，两组多数都错的有 12 个，只在 B 组改对的 2 个，只在 B 组改错的 1 个。
- 规则被读到并执行了，只是没有改变诊断。第一个实验选"只改仓位、持有、离场、订单"的，从 86 次升到 137 次（信号壳固定持有期、等仓位，入场不变）。
- 事后看（未预注册，不进判定）：第一个实验改的部分与事实一致的，A 组 117/180，B 组 104/180。ENTRY 失败时，B 组从 59 次降到 27 次。这不算规则有害的证据：信号壳本来就只动执行部分，它的用处在回放之后。

### 限制

- **P 没有检验力**：360 个答案里 359 个选继续研究现有信号，60 个案例中 49 个本可记 P = 0，却一次也没有发生。ΔP = 0 只说明问法太容易，不说明规则保护了真策略。
- **U 是诊断的代理**（第 6 节）。信号壳真的回放之后带来的信息没有测，本结论不能推到"跑一个信号壳没有用"。要检验那一点，需要成对回放。
- 事实也是代理：开仓时间配对不能完全分开"换了入场"和"延后入场"；ENTRY 部分保留了实际离场，不是固定持有期的裸信号。
- 证据包已经把扣费前盈亏、费用和持有期并列，两组都要在 ENTRY 与 MANAGEMENT 里选。这个问法本身可能就提醒了 A 组，真实会话的混淆率可能更高。
- 32 个案例只是在正文里提到改换做法，不是正式的改换判断。
- 评审是 Claude Opus 5.5；v0.6–v0.8 的作者是 Gemini。

证据包、360 个原始答案和日志都在 `/tmp/shell-5157-20261222/`（`packets/`、`answers/`、`data/`）。

## 12. 脚本

`recheck.py` 的 sha256 是 `5dd89c06a1b4ba86372e0f456093c6c2a9dc0040bee53ab5b9f10742f383d1ea`，其余见第 10 节。`rules_A.md` 是 `feedback.md` 在 0809e0d7c 的两节原文，`rules_B.md` 只多第 2 节引用的那段。

<details>
<summary><code>extract.py</code></summary>

[全文 20 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/signal-shell-first-experiment-20261222.zh.md?plain=1#L204-L223)

</details>

<details>
<summary><code>facts.py</code></summary>

[全文 122 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/signal-shell-first-experiment-20261222.zh.md?plain=1#L232-L353)

</details>

<details>
<summary><code>run.py</code></summary>

[全文 23 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/signal-shell-first-experiment-20261222.zh.md?plain=1#L362-L384)

</details>

<details>
<summary><code>score.py</code></summary>

[全文 56 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/signal-shell-first-experiment-20261222.zh.md?plain=1#L393-L448)

</details>

<details>
<summary><code>power.py</code></summary>

[全文 25 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/signal-shell-first-experiment-20261222.zh.md?plain=1#L457-L481)

</details>

<details>
<summary><code>selftest.py</code></summary>

[全文 42 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/signal-shell-first-experiment-20261222.zh.md?plain=1#L490-L531)

</details>

<details>
<summary><code>recheck.py</code></summary>

```python
"""Independent recount of the main sample's truth with pandas (greedy by smallest gap, not by opening order)."""
import json, pandas as pd
R="/tmp/shell-5157-20261222/data/"; main=json.load(open(R+"main.cases")); bad=[]; same=0
for g in sorted({c["gen"] for c in main}):
    y=pd.read_csv(R+f"{g}-cycle.csv").fillna({"unreal":0.0}); t=pd.read_csv(R+f"{g}-trial.csv"); r=pd.read_csv(R+f"{g}-run.csv"); j=pd.read_csv(R+f"{g}-judgment.csv")
    for c in [c for c in main if c["gen"]==g]:
        assert int(t[t.trial_id==c["focus"]].control.iloc[0])==c["control"]
        assert r[r.trial_id==c["focus"]].created_at.iloc[0] < j[j.judgment_id==c["judgment"]].created_at.iloc[0]
        def side(i):
            d=y[y.trial_id==i].reset_index(drop=True); d["net"]=d.pnl+d.unreal; m=d.fee[d.fee>0].median()*.01
            d["v"]=((d.net+d.fee)/d.fee.where(d.fee>0)).where(d.fee>=m,0).fillna(0); return d
        F,C=side(c["focus"]),side(c["control"]); p=F.reset_index().merge(C.reset_index(),on=["instrument_id","side"]); p["gap"]=(p.o_x-p.o_y).abs(); p=p[p.gap<=3600e9].sort_values("gap")
        uf,uc=set(),set()
        for a,b in zip(p.index_x,p.index_y):
            if a not in uf and b not in uc: uf.add(a); uc.add(b)
        e=C.fee.mean()*(F.v[~F.index.isin(uf)].sum()-C.v[~C.index.isin(uc)].sum()); m=F.net.sum()-C.net.sum()-e; tr="ENTRY" if e<m else "MANAGEMENT"
        same+=tr==c["truth"]
        if tr!=c["truth"]: bad.append((c["id"],c["truth"],c["parts"],[e,m]))
print("same truth",same,"of",len(main),bad)
```

</details>
