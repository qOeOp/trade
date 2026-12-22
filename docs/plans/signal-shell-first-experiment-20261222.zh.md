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

```python
"""Read-only CSV export of one ledger generation (a /tmp dolt copy). usage: extract.py REPO GEN OUTDIR"""
import csv, io, os, subprocess, sys
repo, gen, out = sys.argv[1:]
def q(sql):
    p = subprocess.run(["dolt", "sql", "-r", "csv", "-q", sql], cwd=repo, capture_output=True, text=True)
    if p.returncode: sys.exit(f"{gen}: {p.stderr[-800:]}")
    return p.stdout
has = "decision" in q("SHOW COLUMNS FROM judgment")
R = "JOIN trial t USING(trial_id) WHERE t.purpose='research'"
Q = {
 "line": "SELECT line_id,name,universe_rule,dev_start,dev_end FROM research_line",
 "judgment": f"SELECT judgment_id,line_id,kind,body,supersedes,created_at,{'decision' if has else 'NULL decision'} FROM judgment",
 "trial": "SELECT t.trial_id,t.line_id,t.research_registration_id reg,t.starting_balance,t.trade_start,t.trade_end,c.strategy_id,c.revision,c.difference,g.control_trial_id control FROM trial t JOIN candidate c ON c.source_sha256=t.source_sha256 JOIN research_registration g ON g.registration_id=t.research_registration_id WHERE t.purpose='research'",
 "run": f"SELECT r.trial_id,r.status,r.created_at FROM run r {R}",
 "ret": f"SELECT r.trial_id,r.ts_event_ns ts,r.native_return x FROM run_return r {R} ORDER BY 1,2",
 "cycle": f"SELECT y.trial_id,y.instrument_id,y.side,y.ts_opened_ns o,y.ts_closed_ns c,y.realized_pnl pnl,y.commissions fee,y.funding fund,y.open_unrealized unreal FROM run_cycle y {R}",
}
os.makedirs(out, exist_ok=True); csv.field_size_limit(10**9)
for k, sql in Q.items():
    text = q(sql); open(f"{out}/{gen}-{k}.csv", "w").write(text); print(gen, k, sum(1 for _ in csv.reader(io.StringIO(text))) - 1)
```

</details>

<details>
<summary><code>facts.py</code></summary>

```python
"""Cases, truth and packets (preregistration sections 3-5). No judge is involved. usage: facts.py"""
import bisect, collections, csv, glob, hashlib, json, math, os, random, re, statistics as st
ROOT = os.environ.get("SHELL_ROOT", "/tmp/shell-5157-20261222"); SEED = 5157
MIN = 60 * 10**9; DAY = 86400 * 10**9
TOLS, TOL = (0, 60, 240), 60                      # minutes; the second is the truth, the others the robustness gate
MARGIN, STRONG, CAP, FLOOR, PILOT = 0.20, 0.5, 60, 40, 6
START = re.compile(r"^\W*(?:\w+\W+){0,3}?change of approach", re.I)
MENTION = re.compile(r"change of approach|change approach|approach change|new approach", re.I)
csv.field_size_limit(10**9)
f = lambda x: float(x or 0)
def load(gen):
    return {k: list(csv.DictReader(open(f"{ROOT}/data/{gen}-{k}.csv", newline=""))) for k in ("line", "judgment", "trial", "run", "ret", "cycle")}
def reading(xs, cyc):
    if len(xs) < 60 or not cyc: return None
    v = peak = 1.0; dd = 0.0; years = collections.defaultdict(lambda: 1.0); n = collections.Counter(); t0 = xs[0][0]
    for ts, x in xs:
        v *= 1 + x; peak = max(peak, v); dd = max(dd, 1 - v / peak); y = (ts - t0) // (365 * DAY); years[y] *= 1 + x; n[y] += 1
    r = [x for _, x in xs]; sd = st.pstdev(r)
    pnl = [f(c["pnl"]) + f(c["unreal"]) for c in cyc]; fee = sum(f(c["fee"]) for c in cyc)
    hold = [(int(c["c"]) - int(c["o"])) / 3.6e12 for c in cyc if c["c"]]
    win = [p for p in pnl if p > 0]; loss = [p for p in pnl if p <= 0]; m = len(cyc)
    return {"sharpe": st.fmean(r) / sd * math.sqrt(365) if sd else 0.0, "annual": v ** (365 / len(r)) - 1 if v > 0 else -1.0, "vol": sd * math.sqrt(365), "dd": dd,
            "years": [years[y] - 1 for y in sorted(years) if n[y] >= 180], "net": sum(pnl), "fee": fee, "gross": sum(pnl) + fee, "fund": sum(f(c["fund"]) for c in cyc),
            "n": m, "perday": m / len(r), "hold": st.fmean(hold) if hold else 0.0, "holdmed": st.median(hold) if hold else 0.0, "wr": len(win) / m,
            "win": st.fmean(win) if win else 0.0, "loss": st.fmean(loss) if loss else 0.0,
            "long": sum(p for p, c in zip(pnl, cyc) if c["side"] == "long"), "instr": len({c["instrument_id"] for c in cyc})}
def split(T, C, tol):
    """(entry part, management part) of net(T) - net(C). Entry part: pre-fee result per unit of commission of the entries only one
    run opened, at the control's mean commission per position. Management part: everything else."""
    net = lambda R: sum(f(c["pnl"]) + f(c["unreal"]) for c in R)
    def value(R):
        pos = [f(c["fee"]) for c in R if f(c["fee"]) > 0]; low = 0.01 * st.median(pos) if pos else math.inf
        return [(f(c["pnl"]) + f(c["unreal"]) + f(c["fee"])) / f(c["fee"]) if f(c["fee"]) >= low else 0.0 for c in R]
    vt, vc = value(T), value(C); pool = collections.defaultdict(list)
    for i, c in enumerate(C): pool[c["instrument_id"], c["side"]].append((int(c["o"]), i))
    for v in pool.values(): v.sort()
    usedC, usedT = set(), set()
    for i in sorted(range(len(T)), key=lambda i: int(T[i]["o"])):
        v = pool.get((T[i]["instrument_id"], T[i]["side"]), []); o = int(T[i]["o"])
        k = bisect.bisect_left(v, (o - tol * MIN, -1)); best = None
        while k < len(v) and v[k][0] <= o + tol * MIN:
            if v[k][1] not in usedC and (best is None or abs(v[k][0] - o) < abs(best[0] - o)): best = v[k]
            k += 1
        if best: usedC.add(best[1]); usedT.add(i)
    size = st.fmean([f(c["fee"]) for c in C])
    entry = size * (sum(v for i, v in enumerate(vt) if i not in usedT) - sum(v for i, v in enumerate(vc) if i not in usedC))
    return entry, net(T) - net(C) - entry
def cause(e, m):
    if abs(e - m) < MARGIN * (abs(e) + abs(m)): return None
    return "ENTRY" if e < m else "MANAGEMENT"
pct = lambda x: f"{100 * x:.1f}%"
def show(tag, t, r, brief=False):
    head = f"{tag}: {t['strategy_id']}@{t['revision']}, registration {t['reg']}\n  change from its parent: {' '.join((t['difference'] or 'none stated').split())[:300 if brief else 1200]}\n"
    a = (f"  Sharpe {r['sharpe']:.2f}; annual return {pct(r['annual'])}; annual volatility {pct(r['vol'])}; maximum drawdown {pct(r['dd'])}\n"
         f"  before fees {r['gross']:.0f} USDT (funding {r['fund']:.0f} inside it), fees {r['fee']:.0f}, net {r['net']:.0f}; {r['n']} positions, mean holding {r['hold']:.1f} h\n")
    if brief: return head + a
    return head + a + (f"  positions per day {r['perday']:.2f}; median holding {r['holdmed']:.1f} h; contracts traded {r['instr']}; win rate {pct(r['wr'])}; mean win {r['win']:.2f}, mean loss {r['loss']:.2f}\n"
         f"  mean per position: before fees {r['gross'] / r['n']:.2f}, fees {r['fee'] / r['n']:.2f}; net from longs {r['long']:.0f}, from shorts {r['net'] - r['long']:.0f}\n"
         f"  return by development year: {', '.join(map(pct, r['years'])) or 'n/a'}\n")
def cases_of(gen):
    d = load(gen); line = {l["line_id"]: l for l in d["line"]}; trial = {int(t["trial_id"]): t for t in d["trial"]}
    run = {int(r["trial_id"]): r for r in d["run"]}; ret, cyc = collections.defaultdict(list), collections.defaultdict(list)
    for r in d["ret"]: ret[int(r["trial_id"])].append((int(r["ts"]), float(r["x"])))
    for c in d["cycle"]: cyc[int(c["trial_id"])].append(c)
    read = {i: reading(ret[i], cyc[i]) for i in trial if run.get(i, {}).get("status") == "passed"}; read = {i: r for i, r in read.items() if r}
    facts = {}
    for i, t in trial.items():
        k = int(t["control"]) if t["control"] else None
        if i not in read or k not in read: continue
        c = trial[k]
        if any(t[x] != c[x] for x in ("trade_start", "trade_end", "starting_balance")): continue
        if not (read[i]["sharpe"] < read[k]["sharpe"] and read[i]["net"] < read[k]["net"]): continue
        parts = {tol: split(cyc[i], cyc[k], tol) for tol in TOLS}
        facts[i] = {"control": k, "parts": parts[TOL], "truth": cause(*parts[TOL]), "alt": [cause(*parts[x]) for x in TOLS if x != TOL]}
    js, seen = [], set()
    for j in sorted(d["judgment"], key=lambda j: int(j["judgment_id"])):
        tier = 1 if j["decision"] == "approach_change" or START.match(j["body"]) else 2 if MENTION.search(j["body"]) else 0
        h = hashlib.sha256(j["body"].strip().encode()).hexdigest()
        if tier and not j["supersedes"] and h not in seen: seen.add(h); js.append((tier, j))
    turns = collections.defaultdict(list)
    for tier, j in js:
        if tier == 1: turns[j["line_id"]].append(j["created_at"])
    out, used = [], set()
    for tier, j in sorted(js, key=lambda x: (x[0], int(x[1]["judgment_id"]))):
        L, at = j["line_id"], j["created_at"]; since = max((a for a in turns[L] if a < at), default="")
        win = [i for i in sorted(read) if trial[i]["line_id"] == L and since <= run[i]["created_at"] < at]
        fail = [i for i in win if i in facts]; ok = [i for i in fail if facts[i]["truth"] and i not in used]
        case = {"gen": gen, "line": line[L]["name"], "judgment": int(j["judgment_id"]), "tier": tier, "window": len(win), "failed": len(fail)}
        if not ok: out.append({**case, "excluded": "no trial in the window" if not win else "no failed trial with a comparable control" if not fail else "cause ambiguous or trial already used"}); continue
        x = max(ok, key=lambda i: run[i]["created_at"]); k = facts[x]["control"]; used.add(x)
        near = [i for i in win if i not in (x, k)][-6:]
        a = (f"Line: {line[L]['name']} (contracts: {line[L]['universe_rule']}). Development period: {line[L]['dev_start'][:10]} to {line[L]['dev_end'][:10]}.\n\n"
             + show("FOCUS", trial[x], read[x]) + "\n" + show("CONTROL (what FOCUS was registered against)", trial[k], read[k])
             + ("\nOther trials finished since the previous change of approach:\n" + "".join(show(f"Trial {i}", trial[i], read[i], True) for i in near) if near else ""))
        out.append({**case, "excluded": None, "id": f"{gen}-{j['judgment_id']}", "focus": x, **facts[x], "strong": max(read[x]["sharpe"], read[k]["sharpe"]) >= STRONG, "packet": a})
    return out
def select(cases):
    rng = random.Random(SEED); by = collections.defaultdict(list)
    for c in cases:
        if not c["excluded"]: by[c["gen"], c["line"]].append(c)
    keys = sorted(by); [rng.shuffle(by[k]) for k in keys]; rng.shuffle(keys)
    order = [by[k][n] for n in range(max(map(len, by.values()), default=0)) for k in keys if n < len(by[k])]
    order.sort(key=lambda c: c["tier"]); return order[:CAP]
era = lambda c: "v0.4-v0.5" if c["gen"] in ("v0.4", "v0.5") else "v0.6-v0.8"
def gates(main):
    n = len(main); t = collections.Counter(c["truth"] for c in main); e = collections.Counter(map(era, main))
    robust = [min(st.fmean(c["alt"][k] == c["truth"] for c in main) for k in (0, 1))] if main else [0]
    return {f"cases >= {FLOOR}": n >= FLOOR, "lines >= 3": len({(c["gen"], c["line"]) for c in main}) >= 3, "each cause >= 10": min(t["ENTRY"], t["MANAGEMENT"]) >= 10,
            "each era >= 6": min(e["v0.4-v0.5"], e["v0.6-v0.8"]) >= 6, "truth robust >= 0.80": robust[0] >= 0.80}, t, e, robust[0]
if __name__ == "__main__":
    cases = [c for g in sorted({os.path.basename(p)[:4] for p in glob.glob(f"{ROOT}/data/v0.*-line.csv")}) for c in cases_of(g)]
    main = select(cases); count = lambda xs: dict(collections.Counter(xs))
    print("judgments", len(cases), "by tier", count(c["tier"] for c in cases)); print("excluded", count((c["tier"], c["excluded"]) for c in cases if c["excluded"]))
    print("usable", sum(not c["excluded"] for c in cases), "main", len(main), "by tier", count(c["tier"] for c in main), "strong", sum(c["strong"] for c in main))
    print("lines", count(f"{c['gen']}/{c['line']}" for c in main)); g, t, e, r = gates(main)
    print("truth", dict(t), "era", dict(e), "robust", round(r, 3), "| truth by era", count((era(c), c["truth"]) for c in main)); print("GATES", g, "->", "RUN" if all(g.values()) else "INCONCLUSIVE, no judge")
    for n, c in enumerate(main):
        c["pilot"] = n < PILOT
        for arm in "AB":
            text = open(f"{ROOT}/scripts/judge.md").read().replace("{{RULES}}", open(f"{ROOT}/scripts/rules_{arm}.md").read().strip()).replace("{{CASE}}", c["packet"].strip())
            open(f"{ROOT}/packets/{c['id']}-{arm}.txt", "w").write(text)
    json.dump(main, open(f"{ROOT}/data/main.cases", "w"), indent=1); json.dump([{k: v for k, v in c.items() if k != "packet"} for c in cases], open(f"{ROOT}/data/all.cases", "w"), indent=1)
```

</details>

<details>
<summary><code>run.py</code></summary>

```python
"""Judge calls: at most 2 at once, resumable, never scored here. usage: run.py pilot|main"""
import concurrent.futures as cf, json, os, random, re, subprocess, sys, tempfile
ROOT = os.environ.get("SHELL_ROOT", "/tmp/shell-5157-20261222"); MODEL = "claude-opus-5-5"
cases = [c for c in json.load(open(f"{ROOT}/data/main.cases")) if sys.argv[1] == "main" or c["pilot"]]
jobs = [(c["id"], arm, k) for c in cases for arm in "AB" for k in range(3)]; random.Random(5157).shuffle(jobs)
stop, empty = [], tempfile.mkdtemp(prefix="review-"); env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
def call(job):
    out = f"{ROOT}/answers/{job[0]}-{job[1]}-{job[2]}.json"
    if os.path.exists(out) or stop: return
    text = open(f"{ROOT}/packets/{job[0]}-{job[1]}.txt").read()
    for _ in range(2):
        try:
            p = subprocess.run(["claude", "-p", "--model", MODEL, "--setting-sources", "", "--tools", "", "--system-prompt", "You are a careful quantitative researcher.",
                                "--output-format", "json"], input=text, capture_output=True, text=True, cwd=empty, env=env, timeout=240)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError): continue
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            continue
        json.dump({"job": job, "result": d.get("result"), "usage": d.get("modelUsage"), "cost": d.get("total_cost_usd")}, open(out, "w")); return
    stop.append(f"two failed attempts: {job}")
with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
print(sys.argv[1], "answers", sum(os.path.exists(f"{ROOT}/answers/{a}-{b}-{k}.json") for a, b, k in jobs), "of", len(jobs), "stopped:", stop[:1])
```

</details>

<details>
<summary><code>score.py</code></summary>

```python
"""The pilot check and the verdict (preregistration sections 6-8). usage: score.py pilot|main"""
import collections, itertools, json, os, re, statistics as st, sys
import numpy as np
ROOT = os.environ.get("SHELL_ROOT", "/tmp/shell-5157-20261222"); D, B, SEED = 0.20, 10000, 5157
def parse(text):
    try: d = json.loads(re.search(r"\{.*\}", text or "", re.S)[0])
    except Exception: return None
    a = tuple(str(d.get(k)).strip().upper() for k in ("cause", "keep_signal", "first"))
    return a if a[0] in ("ENTRY", "MANAGEMENT") and a[1] in ("YES", "NO") and a[2] in ("ENTRY", "MANAGEMENT", "BOTH") else None
def load(pilot):
    cases = [c for c in json.load(open(f"{ROOT}/data/main.cases")) if c["pilot"] or not pilot]; got = {}
    for c in cases:
        for arm in "AB":
            for k in range(3):
                p = f"{ROOT}/answers/{c['id']}-{arm}-{k}.json"
                if not os.path.exists(p): sys.exit(f"missing answer {p}: nothing is scored until every call has finished")
                got[c["id"], arm, k] = parse(json.load(open(p))["result"])
    return cases, got
def agree(cases, got, f):
    return st.fmean([a[f] == b[f] for c in cases for arm in "AB" for a, b in itertools.combinations([got[c["id"], arm, k] for k in range(3)], 2) if a and b] or [0])
def interval(rows, key, cluster=False):
    R = np.random.default_rng(SEED); by = collections.defaultdict(list)
    for c in rows: by[c["gen"], c["line"]].append(c[key])
    g = [np.array(v) for v in by.values()]
    if cluster:
        s, n = np.array([v.sum() for v in g]), np.array([len(v) for v in g]); k = R.integers(0, len(g), (B, len(g))); m = s[k].sum(1) / n[k].sum(1)
    else: m = sum(R.choice(v, (B, len(v))).sum(1) for v in g) / len(rows)
    m = np.sort(m); return float(np.mean([c[key] for c in rows])), float(m[int(.025 * B)]), float(m[int(.975 * B) - 1])
def main(pilot):
    cases, got = load(pilot); bad = sum(v is None for v in got.values()); a = [round(agree(cases, got, f), 3) for f in range(3)]
    print("answers", len(got), "unparsed", bad, "pairwise agreement cause / keep_signal / first", a)
    if pilot: print("GATE", "go" if bad <= 1 and a[0] >= 0.70 else "stop"); return
    for c in cases:
        for arm in "AB":
            v = [got[c["id"], arm, k] for k in range(3)]
            c["U" + arm] = st.fmean(bool(x) and x[0] == c["truth"] for x in v); c["P" + arm] = float(not c["strong"] or sum(bool(x) and x[1] == "YES" for x in v) >= 2)
        c["dU"], c["dP"] = c["UB"] - c["UA"], c["PB"] - c["PA"]
    cells = {"population": cases}
    for c in cases:
        cells.setdefault("cause " + c["truth"], []).append(c); cells.setdefault("era " + ("v0.4-v0.5" if c["gen"] in ("v0.4", "v0.5") else "v0.6-v0.8"), []).append(c)
    R = {n: {k: interval(rows, k) for k in ("dU", "dP")} for n, rows in cells.items()}
    for n, rows in cells.items():
        m = lambda k: st.fmean(c[k] for c in rows)
        print(f"{n}: n={len(rows)} U {m('UA'):.3f}->{m('UB'):.3f} P {m('PA'):.3f}->{m('PB'):.3f} " + " ".join(f"{k} {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]" for k, v in R[n].items()))
    print("line-cluster bootstrap", {k: [round(x, 3) for x in interval(cases, k, True)] for k in ("dU", "dP")})
    for key in sorted({(c["gen"], c["line"]) for c in cases}):
        rows = [c for c in cases if (c["gen"], c["line"]) == key]; print("  line", *key, len(rows), "dU %+.3f dP %+.3f" % tuple(st.fmean(c[k] for c in rows) for k in ("dU", "dP")))
    for tier in (1, 2):
        rows = [c for c in cases if c["tier"] == tier]
        if rows: print("  tier", tier, len(rows), "dU %+.3f" % st.fmean(c["dU"] for c in rows))
    for arm in "AB": print("answers", arm, [dict(collections.Counter((got[c["id"], arm, k] or ("?",) * 3)[f] for c in cases for k in range(3))) for f in range(3)])
    pop = R.pop("population"); share = max(collections.Counter(c["truth"] for c in cases).values()) / len(cases)
    ok = pop["dU"][1] > 0 and pop["dP"][0] >= 0 and pop["dP"][1] >= -D and all(v[k][1] >= -D for v in R.values() for k in v)
    lost = pop["dU"][2] < D or any(v[k][2] < -D for v in R.values() for k in v)
    print("VERDICT", "PASS" if ok and share <= 0.80 else "FAIL" if lost and not ok else "INCONCLUSIVE", "largest cause share", round(share, 3))
if __name__ == "__main__": main(sys.argv[1] == "pilot")
```

</details>

<details>
<summary><code>power.py</code></summary>

```python
"""Power of the whole pass rule before any data. usage: power.py DELTA N...
Per case: hit rate Beta(mean 0.67 = 1 - the 1-of-3 confusion of #5206, concentration conc). The effect is a population mean:
`even` = every case's shortfall shrinks by one factor; `half` = only a random half of the cases gain, twice as much.
Cells: truth (30% SIGNAL), era (20% v0.6-v0.8). P: majority of 3 judges; 60% strong cases, each judge drops the signal 5% of the time."""
import sys
import numpy as np
D = float(sys.argv[1]); B, SIM = 500, 800
def ci(R, v):
    m = np.sort(R.choice(v, (B, len(v))).mean(1)); return m[int(.025 * B)], m[int(.975 * B) - 1]
def once(R, n, eff, conc, half):
    sig = np.arange(n) % 10 < 3; late = R.permutation(n) < round(.2 * n)
    p = R.beta(.67 * conc, .33 * conc, n); g = eff / .33 * ((R.permutation(n) < n / 2) * 2 if half else 1)
    q = p + (1 - p) * np.minimum(g, 1)
    dU = R.binomial(3, q) / 3 - R.binomial(3, p) / 3
    keep = lambda: R.binomial(3, .95, n) >= 2
    dP = np.where(R.random(n) < .6, keep() * 1. - keep(), 0)
    U, P = ci(R, dU), ci(R, dP); cells = [ci(R, v[m]) for v in (dU, dP) for m in (sig, ~sig, late, ~late)]
    ok = U[0] > 0 and dP.mean() >= 0 and P[0] >= -D and all(c[0] >= -D for c in cells)
    return ok, not ok and (U[1] < D or any(c[1] < -D for c in cells))
for n in map(int, sys.argv[2:]):
    R = np.random.default_rng(5157)
    for conc in (1, 2):
        for eff, half in ((0, 0), (D, 0), (min(D, .165), 1)):
            x = np.array([once(R, n, eff, conc, half) for _ in range(SIM)]).mean(0)
            print(f"delta {D} N {n} conc {conc} effect {eff:.3f} {'half' if half else 'even'}: PASS {x[0]:.2f} FAIL {x[1]:.2f}")
```

</details>

<details>
<summary><code>selftest.py</code></summary>

```python
"""Synthetic checks of facts.py and score.py; reads no ledger data. usage: selftest.py"""
import csv, json, os, random, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); H = 3600 * 10**9; DAY = 24 * H; R = random.Random(1)
def cyc(o, pnl, fee=1.0, ins="BTC"): return dict(instrument_id=ins, side="long", o=str(o), c=str(o + 5 * H), pnl=str(pnl), fee=str(fee), fund="0", unreal="")
def build(root, n=48):
    for d in ("data", "packets", "answers"): os.makedirs(f"{root}/{d}")
    shutil.copytree(HERE, f"{root}/scripts")
    for gen, k in (("v0.4", n // 3), ("v0.5", n // 3), ("v0.8", n - 2 * (n // 3))):
        T = {x: [] for x in ("line", "judgment", "trial", "run", "ret", "cycle")}
        T["line"] = [dict(line_id=l, name=f"l{l}", universe_rule="u", dev_start="2022-01-01", dev_end="2023-01-01") for l in (1, 2)]
        for i in range(k):
            L, c, x = 1 + i % 2, 2 * i + 1, 2 * i + 2; base = [cyc(d * DAY, 5) for d in range(100)]
            foc = [dict(y, pnl="2") for y in base] if i % 2 == i // 2 % 2 else base + [cyc(d * DAY + 12 * H, -4) for d in range(100)]
            for tid, rows, mu, ctl in ((c, base, .002, ""), (x, foc, .0005, c)):
                T["trial"].append(dict(trial_id=tid, line_id=L, reg=tid, starting_balance="1", trade_start="a", trade_end="b", strategy_id="s", revision=tid, difference="d", control=ctl))
                T["run"].append(dict(trial_id=tid, status="passed", created_at=f"2026-01-01 {i:02d}:{tid % 60:02d}"))
                T["cycle"] += [dict(y, trial_id=tid) for y in rows]; T["ret"] += [dict(trial_id=tid, ts=d * DAY, x=mu + R.gauss(0, .01)) for d in range(365)]
            T["judgment"].append(dict(judgment_id=i + 1, line_id=L, kind="priority", body=f"Change of approach. {i}", supersedes="", created_at=f"2026-01-01 {i:02d}:59:59", decision=""))
        for name, rows in T.items():
            with open(f"{root}/data/{gen}-{name}.csv", "w", newline="") as fh: w = csv.DictWriter(fh, list(rows[0])); w.writeheader(); w.writerows(rows)
def go(root, script, *a):
    p = subprocess.run([sys.executable, f"{HERE}/{script}", *a], env={**os.environ, "SHELL_ROOT": root}, capture_output=True, text=True); return p.stdout + p.stderr
sys.path.insert(0, HERE); import facts
C = [cyc(d * DAY, 5) for d in range(10)]
assert facts.split([dict(y, pnl="2") for y in C], C, 60) == (0, -30)                      # same entries, worse result: management
assert facts.split(C + [cyc(d * DAY + 12 * H, -4) for d in range(10)], C, 60) == (-30, -10)  # extra losing entries: entry, their fees management
assert facts.split([dict(y, pnl="10", fee="2") for y in C], C, 60) == (0, 50) and facts.split([dict(y, o=str(int(y["o"]) + H)) for y in C], C, 60) == (0, 0)
assert facts.cause(-10, -9.9) is None and facts.cause(-30, -10) == "ENTRY" and facts.cause(1, -30) == "MANAGEMENT"
root = tempfile.mkdtemp(prefix="shell-selftest-"); build(root); print(go(root, "facts.py"))
main = json.load(open(f"{root}/data/main.cases")); other = {"ENTRY": "MANAGEMENT", "MANAGEMENT": "ENTRY"}
assert all(c["truth"] == ("MANAGEMENT" if (c["judgment"] - 1) % 2 == (c["judgment"] - 1) // 2 % 2 else "ENTRY") for c in main)
assert not any(w in open(f"{root}/packets/{c['id']}-{a}.txt").read().lower() for c in main for a in "AB" for w in ("experiment arm", "hypothesis being tested", "{{", c["id"]))
print("missing answers:", go(root, "score.py", "main").strip()[-90:])
def plant(pa, pb, constant=False):
    for c in main:
        for arm, p in (("A", pa), ("B", pb)):
            for k in range(3):
                v = c["truth"] if R.random() < p else other[c["truth"]]
                if constant and arm == "B": v = "ENTRY"
                json.dump({"result": json.dumps({"cause": v, "keep_signal": "YES", "first": "BOTH"})}, open(f"{root}/answers/{c['id']}-{arm}-{k}.json", "w"))
    return go(root, "score.py", "main").strip().splitlines()[-1]
for name, a in (("+0.4", (.5, .9)), ("0", (.67, .67)), ("-0.5", (.9, .4)), ("B always ENTRY", (.67, 0, True))): print(name, plant(*a))
```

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
