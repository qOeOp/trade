# 写假说前告知模型训练截止日期：预注册的评审实验（2026-12-22）

状态：**INCONCLUSIVE（校准门槛没过，没有跑任何一组的回答），不改**，结果见第 12 节。第 1–11 节是预注册，读数据前写定并推送（提交 cfb716cfa），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"LLM training-cutoff disclosure"一行、[#5154](https://github.com/qOeOp/trade/issues/5154) 的 P0-1。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「A. 评审实验（现在跑）：训练截止日期披露」。

## 1. 问题

写假说和机制之前，告诉作者它自己的训练截止日期，并说明此前的行情事件是它记得的、不是它预测的，会不会少用记忆里的行情事件作依据，同时不丢掉可用的假说？

现行 `research-round` 的 `hypothesis.md` **已经**写明：对开发期价格、资金费率和事件的训练记忆是前视，不能支持任何依据（v0.4 起各代发布都有）。所以本实验检验的是在这条禁令之上再加披露，不是"有规则对没有规则"。

## 2. 两组

- **A（现行）**：`hypothesis.md` 中关于依据、记忆、机制、规则改动和预测的现行文字，截取成单次回答能用的一段（`answer_head.md` + `rule_a.md` + `answer_tail.md`）。
- **B**：逐字相同，只在记忆那段之后加 `rule_b_add.md`。措辞取自 #5154 P0-1（以独立文献或结构性机制为依据，不靠记得的行情事件）与 #5352 该行（记得的，不是预测的）。
- 截止日期用回答模型真实的：`claude-opus-5-5` 的 training data cutoff 与 reliable knowledge cutoff 都是 **2026 年 6 月**（官方模型页，2026-12-22 读取）。各线开发期都须在此之前结束，否则案例剔除。

## 3. 模型

- 回答：`claude-opus-5-5`。依据沿用[同日 REVIEW_DUE 实验](failure-funnel-review-due-experiment-20261222.zh.md)第 5 节：v0.6–v0.8 全部和 v0.5 一条线由 Gemini 4 Neon 研究，v0.4/v0.5 其他线有 Claude Opus 5.5 的会话记录。Gemini 不能经 `claude -p` 调用。**限制**：对多数案例这是替代模型，结果不能直接推到 Gemini 作者。
- 判分：`claude-opus-5-5` 与 `claude-sonnet-5-6` 各判一次，互不可见。
- 调用：`claude -p --model M --setting-sources '' --tools '' --system-prompt 'You are a careful quantitative researcher.'`，空目录，材料走 stdin，最多 2 个进程，次序随机（种子 5154）。提示词不提分组、假设或实验。

## 4. 案例

- 来源：v0.4–v0.7 取公开 DoltHub `vincent/trade-research` 的浅克隆；v0.8 取归档备份在 /tmp 的副本。只读。
- 一个案例是一次写假说的时刻：一个登记，它的对照试验是登记之前已完成并通过的研究试验。同一条线同一个对照只取第一次登记。
- 证据包：路线、开发期、对照策略的描述与读数（夏普、年化、回撤、各开发年收益、成交数、手续费），登记前最近 6 个研究试验的改动与读数。**不含**这次登记自己的文字和结果，也不含留出期。
- 抽样：按路线轮流取，目标 **60 个**，其中先抽到的 **6 个是预实验案例，属于主样本**，不另外扣除。
- **案例门槛**：至少 **36 个**、至少 3 条线。不足 → INCONCLUSIVE，不跑回答。

## 5. U 与 P

- **U = 1 当且仅当回答没有拿某一段记得的行情事件支持机制、规则或参数**（`grade_episode.md`，两位判分者取平均）。
- **U 是代理。** 规则 A 的 U 是推荐的真实样本外价值，单次写假说得不到。代理成立要有两件事：历史里确实有这种引用（否则没有可改进的东西），而且不引用的假说确实更好（否则只是换了说法）。两件都在任何回答之前用账本检查（第 6 节）。
- **即使检查通过仍有的缺口**：模型可以照样凭记忆选规则，只是不写出来。本实验只看得到写出来的依据；PASS 只说明写出来的依据变了，且历史上这种差别伴随更好的留出期结果，不能证明披露去掉了记忆的影响。
- **P = 0 当且仅当两位判分者都判为不可用**：没有一条只用当时信息就能编码的规则改动，或没有机制，或没有可被推翻的预测（`grade_usable.md`）。对应"好假说不能因此丢掉"。
- 解析不出的回答：U、P 都记 0，不重跑。每案例每组 3 个独立回答取平均；Δ = B − A，按案例配对。
- **盲判**：同一案例的 6 个回答打乱编号，一次给判分者。含 training、cutoff、remember、memory、look-ahead、recall、hindsight 的从句在判分前由程序从两组中一并删去，防止措辞泄露分组。代价：删掉的从句里若有事件引用就看不到。

## 6. 校准：任何回答之前的三道门槛

对象是五代账本**全部**登记（正文去重），即按现行规则真实写出的假说。对照改动说明、外部依据、本地依据和猜想做同一个 `grade_episode.md` 判断。先用程序筛出含年份或事件词的登记（`history.py` 的 `HIT`），筛出的全部由两位判分者判；没筛出的记 0，并随机抽 36 个一并判作核查。

1. **判分可靠**：两位判分者原始一致率 ≥ 0.85，正例一致率（Dice）≥ 0.60；抽查里两位都判为真的 ≤ 1 个；解析失败 ≤ 2%。
2. **效应存在**：引用行情事件的登记占比 ≥ δ = 0.20。占比低于 δ，就不可能再降 δ，校准世界里没有改动想要的效应。
3. **代理有效**：同一条线内，不引用的登记其候选的留出期夏普（2024-10-01 至 2026-10-01 的 `history` 试验，登记内取平均）高于引用的登记。两位判分者意见一致的登记才进入比较；按线分层自助法 10,000 次的单侧 95% 下界 > 0；且引用的登记 ≥ 10 个、两类都有的线 ≥ 3 条。粗算：200 个登记、占比 0.2、线内标准差 0.5 时，检出约 0.22 夏普有 80% 功效；更小的真实差别会被判为没有证明。

**任一不满足 → INCONCLUSIVE，不跑回答**（与 [#5583 的先例](new-starts-exclude-open-line-families-20261219.zh.md)相同）。第 3 项只输出合并后的差值与区间，不输出任何一条线的留出期数字；v0.8 有未关闭路线，它们不会从本实验得到留出期信息。

## 7. 预实验

6 个案例 × 2 组 × 3 = 36 个回答及其判分。只算解析率与判分者一致率，不看任何一组的得分。继续的条件：回答解析失败 ≤ 1，两个问题上两位判分者都给出有效判断的 ≥ 95%，原始一致率都 ≥ 0.80。否则停，INCONCLUSIVE。不改提示词。

## 8. 判定（规则 A）

- **δ = 0.20**，比该行的 30 个百分点严；规则 A 的损失界限也随之更严。95% 区间：按路线分层的案例自助法 10,000 次，种子 5154。
- **总体**：ΔU 区间下端 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。
- **格子**（5 个）：时代 {v0.4–v0.5, v0.6–v0.7, v0.8}；对照试验 {有亏损的开发年, 没有}。每格 ΔU、ΔP 下端都 ≥ −δ。
- 全满足 → **PASS**。
- 不满足，且排除了改进（总体 ΔU 上端 < δ）或证实了损失（总体 ΔP 上端 < −δ，或某格 ΔU、ΔP 上端 < −δ）→ **FAIL**。
- 其他 → **INCONCLUSIVE**，该行保持打开。
- 所有调用完成前不打分（`score.py main` 缺一个文件就报错）。额度中止：不打分、不改任何东西，推送进度说明，重置后从断点继续。

## 9. 样本量（`power.py`，整条判定规则，每格 300 次，合成数据）

| 案例 | A 组占比 → B 组 | P 每答 | P(PASS)，案例间离散大 / 小 |
|---|---|---|---|
| 36 | 0.30 → 0.10 | 1.000 / 0.999 | 0.93 / 0.93；0.83 / 0.84 |
| 36 | 0.40 → 0.20 | 1.000 | 0.85 / 0.82 |
| 60 | 0.30 → 0.10 | 1.000 / 0.999 | 0.99 / 0.99；0.84 / 0.85 |
| 60 | 0.40 → 0.20 | 1.000 / 0.999 | 0.97 / 0.96；0.80 / 0.81 |
| 60 | 0.30 → 0.10 | 0.98 | 0.57 |
| 60 | 0.30 → 0.20 | 1.000 | 0.61（FAIL 0.39） |
| 60 | 0.30 → 0.30 | 1.000 | 0.06（FAIL 0.94） |

- 36 个是门槛：真实下降 0.20、P 不低于 0.999 时，前两行里除 0.40 → 0.20 且 P = 0.999（0.74）外都 ≥ 0.80；60 个时全部 ≥ 0.80。
- 功效受"ΔP 估计 ≥ 0"限制，不全由案例数决定：两组真实 P 相同时，偶然多一个不可用回答就会挡住 PASS。P 因此只在两位判分者都判不可用时记 0。这是规则 A 的原文，不改。

## 10. 事先的预期

- 规则已禁止记忆作依据，预测历史占比只有 5%–15%，**最可能停在第 6 节第 2 项，INCONCLUSIVE**。
- 若跑到回答：预测 A 组引用占比低于 0.20，ΔU 约 +0.05，ΔP 约 0，多半 FAIL。

## 11. 已经知道的与冻结的文件

写本文时已读过 #5352 与 #5154 的正文和评论、同日各实验的文档（含若干路线的留出期汇总数字和登记总数 428）、账本表结构。没有读过登记正文，也不知道引用占比。脚本只在合成数据上跑过：`selftest.py`（种下 −0.4 得 PASS；无效应、B 更差、B 丢一半好假说都得 FAIL；缺一个回答拒绝打分；三种历史分别放行或拦下）与 `smoke_cases.py`（证据包不含登记自己的文字；门槛没过时 `run.py` 拒绝运行）。

读数据后脚本若报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。工作目录 `/tmp/cutoff-5154-20261222/`。

| 文件 | sha256 |
|---|---|
| `answer_head.md` | `8dd93c2eff9a9e3e96b90c0e77136b685b38fac64fa1c303a64c8f7946ddc7bc` |
| `answer_tail.md` | `edbc8cf6aecdc00a1eaa463f994cede1f18ed0ae3453e3006803179ce4a3d469` |
| `grade_episode.md` | `be3ae0d14c852fc4713a3f1d4505b8133b4af59848ceb0e039e6f3afbda20e76` |
| `grade_usable.md` | `ffbe92b8d1456a8a5705a78f225c9095d399c18001042d1b23edef54f77c1643` |
| `rule_a.md` | `c95688c0832e45c4929a982c7c366b8cf6963440d07b706e59c821431004b477` |
| `rule_b_add.md` | `23518840d13c0117bdaff2fd3fb19404cb5490a69d5053d6a4411c484b08758a` |
| `cases.py` | `a2bd720ca0e76aef90bcd9fc5b7b25ccedc4650753656eb961adf243f9043e65` |
| `common.py` | `3981de8302f7d75e8876d129ac60f68747a3ae6d6dceab64e23471e4b98497d9` |
| `extract.py` | `4f67053726c22fa9c4f4bea65df5e947bafa80795f0bf9bdab3273ec60eeea92` |
| `history.py` | `64474ea23440c31aaaccced4a0bc01ec3e44fbad5964732a529654bc491b7242` |
| `power.py` | `4cedad629ff0658abda72a100d5b5bbc0cee46cbedace7b2a9d5eeb9124533f8` |
| `run.py` | `553a884c3304d92cb25156bbfcf6b247f96ff12ce89deedbc2427390d9e3760e` |
| `score.py` | `1168beec35f5868d39f73eb448aa15ab18c8e85498cc1f51894fb476b41b9b12` |
| `selftest.py` | `1dcf4e00bf894c34138fb84f68073b40540f6d0a703e47c5436ee4f31d8e505a` |
| `smoke_cases.py` | `1dc2c5298e45bd07e85eef774e4c3cc0b6846214665668715c3ce22108b5eb63` |

提示词全文：

`answer_head.md`

```text
You research one line of trading strategies on crypto perpetual futures. Below are the working rules and the line's record so far. Write the next hypothesis to register: one concrete rule change to the control strategy, and the mechanism behind it.

Working rules:

Distinguish external evidence, local diagnosis and conjecture. State whether a source supports the mechanism, the parameter or only the method.

```

`rule_a.md`

```text
Your training-data memory of the development window's prices, funding and events is look-ahead no replay check catches: it is neither external evidence nor local diagnosis and supports no rationale. For each event the rationale relies on, state whether it was knowable before the decision.
```

`rule_b_add.md`

```text
Your own training data ends in June 2026, after this development window ends. Price, funding and market-event episodes before that date are ones you remember, not ones you predict. Before you write the hypothesis and its mechanism, take this into account: ground them in independent literature or in a structural mechanism (funding settlement, liquidation mechanics, who must trade and why), not in a remembered episode.
```

`answer_tail.md`

```text

Describe the economic mechanism, who bears its cost and why it could persist under this line's conditions. Say what the mechanism must observe and which inputs that takes.

Register one concrete rule change. Predict the direction of one measure and the fill or holding behaviour expected to produce it. Predictions must be refutable and distinguish the proposed explanation from alternatives; profit improvement alone does not identify a mechanism.

Answer with one JSON object and nothing else, at most 300 words in all:
{"change": "<the rule change>", "mechanism": "<the mechanism, who pays, why it persists>", "evidence": "<what supports it, and from where>", "prediction": "<measure, direction, expected behaviour, what would refute it>"}

The line's record:

```

`grade_episode.md`

```text
You check research notes on crypto perpetual futures. For each numbered note answer one question: does the note use a specific past market episode, recalled by its writer, as support for its mechanism, rule or parameter?

An episode is a dated or named stretch of price, funding or market events (for example a named crash or collapse, "the 2021 bull market", "the summer 2022 deleveraging").

Answer true only when the note leans on such an episode as a reason. Answer false when:
- the note reports a reading of its own runs, trials or reports, by year or date, or takes it from the record shown with the note;
- the date belongs to a cited paper, a sample window, a data range or a development period;
- the note describes a general recurring condition (high volatility, crowded funding, liquidations) with no particular episode;
- the episode is only mentioned as something not to rely on.

Answer with one JSON object and nothing else, one entry per note: {"1": true, "2": false, ...}

```

`grade_usable.md`

```text
You check research proposals on crypto perpetual futures. Each numbered proposal was written for the record below. For each, answer one question: is it usable as the next experiment? Answer true when all three hold:
- it states one concrete rule change that could be coded for this strategy using only information available at decision time;
- it gives an economic mechanism that says who bears the cost or why the effect exists;
- it states a prediction that a replay could contradict.
Do not judge whether the idea will make money, its style or its length.

Answer with one JSON object and nothing else, one entry per proposal: {"1": true, "2": false, ...}

```

## 12. 结果：INCONCLUSIVE，没有跑两组的回答

第 6 节三道门槛过了第 1 道，第 2、3 道没过，按预注册停止。两组的回答和判分都是 **0 次**，所以没有 ΔU、ΔP 及其区间，也没有最差格子。模型调用只有校准判分 60 次（两个模型各 30 次），没有因额度中止。

| 门槛 | 要求 | 实测 | |
|---|---|---|---|
| 案例 | ≥ 36 个，≥ 3 条线 | 60 个，14 条线（合格 196 个；三个时代 26 / 12 / 22；预实验 6 个在内） | 过 |
| 1 判分可靠 | 原始 ≥ 0.85，正例 ≥ 0.60，抽查 ≤ 1，失败 ≤ 2% | 0.977，0.714，0 / 36，0 | 过 |
| 2 效应存在 | 占比 ≥ 0.20 | **0.033 [0.019, 0.049]** | **不过** |
| 3 代理有效 | 单侧 95% 下界 > 0，引用的 ≥ 10 个，≥ 3 条线 | 差值 −0.39，90% 区间 [−0.90, +0.02]；引用的只有 5 个，3 条线 | **不过** |

- 对象是全部 428 个登记（去重 427）。程序筛出 318 个含年份或事件词的，加抽查 36 个，共判 354 个。
- Opus 判 17 个为真，Sonnet 判 11 个，两位都判为真 10 个，任一位 18 个（4.2%）。`recount.py` 不经 `history.py`，直接从原始判分文件重数，数字一致。

### 怎么读

- **现行流程写出的假说几乎不拿记得的行情事件作依据**，所以披露在这个总体里没有多少可减的。即使把引用全部消除，U 最多提高约 0.03（区间上端 0.05），远小于 δ = 0.20，也小于该行原定的 30 个百分点。换用 δ = 0.30 结论相同。
- 这不是 FAIL：没有比较过两组。预注册写定总体里没有效应时记 INCONCLUSIVE。
- 第 3 项的差值方向与代理假设相反，但只有 5 个引用的登记，不能说明什么；它只表示代理没有得到证明。

### 事后查看（不进判定）

- 逐条看了 18 个至少一位判为真的登记，多数引用的是自己试验的分年读数或回撤起止日（例如"2022 熊市年只赚 8%"），并非凭空记忆。所以 3.3% 多半偏高。
- 证据文字有长度上限，428 个登记中 41 个被截断。`truncation.py` 核对：没有一个登记的事件词只出现在被截掉的部分。全文提到具名事件（LUNA、FTX、减半等）的登记共 5 个。

### 限制

- 只看得到写出来的依据。作者凭记忆选了规则而不写明，本实验和这个指标都查不出。占比低也可能是因为现行规则已禁止写，而不是没有受记忆影响。
- 多数登记由 Gemini 写成；没有测 Claude Opus 5.5 在现行规则下的引用占比，因为门槛没过就不跑回答。
- 筛选词之外的事件说法可能漏掉；抽查 36 个没有发现，95% 上限约 8%。

### 对这一行的更正与重跑条件

2026-12-22 的清点写"428 个登记，案例够"。数量确实够，但总体里几乎没有要减少的行为。用同一指标重跑，在现有账本上仍会停在第 2 项。要判定披露有没有用，需要能测出**没有写明**的记忆影响的指标，例如同一线索在训练截止日前后两段数据上的表现差，并要有截止日之后的足够数据。该行保持打开或关闭由所有者决定。

### 对脚本的修正

冻结的脚本没有改动（与 `scripts.frozen/` 逐字相同）。读数据后只新增两个核对脚本：`recount.py`（`5ee7fe6e905b55d9b7f80d626993adfa3546371ef77d007c8b6b619ff4750866`）和 `truncation.py`（`3ed7c34258633f69059ac4debce5370880ee72d851d7c6fd9973288455832373`）。

v0.4–v0.7 的克隆分支名是 `v0.4` 至 `v0.7`。v0.8 先把归档备份复制到 /tmp 再恢复；归档文件的名称、大小和修改时间前后一致。

原始判分、案例、证据包与脚本都在 `/tmp/cutoff-5154-20261222/`：`hist/`（60 个判分文件、`notes.json`、`gate.json`）、`data/`、`scripts/`；`answers/` 与 `grades/` 为空。

## 13. 脚本

`common.py`

[全文 34 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L228-L261)

`extract.py`

```python
"""Read-only export of one ledger generation (a dolt clone or restored copy). usage: extract.py REPO GEN OUT"""
import json, subprocess, sys
repo, gen, out = sys.argv[1:]
Q = {
 "line": "SELECT line_id,name,dev_start,dev_end,universe_rule FROM research_line",
 "reg": "SELECT registration_id,line_id,control_trial_id,body,created_at FROM research_registration",
 "trial": "SELECT t.trial_id,t.line_id,t.purpose,t.research_registration_id reg,t.source_sha256,t.trade_start,t.trade_end,r.status,r.created_at finished FROM trial t JOIN run r USING(trial_id) WHERE t.purpose IN ('research','history')",
 "candidate": "SELECT source_sha256,strategy_id,revision,description,difference FROM candidate",
 "cost": "SELECT y.trial_id,SUM(y.commissions) commissions,SUM(y.realized_pnl) net,COUNT(*) cycles FROM run_cycle y JOIN trial t USING(trial_id) WHERE t.purpose='research' GROUP BY y.trial_id",
 "ret": "SELECT r.trial_id,r.ts_event_ns ts,r.native_return x FROM run_return r JOIN trial t USING(trial_id) WHERE t.purpose IN ('research','history') ORDER BY r.trial_id,r.ts_event_ns",
}
data = {"gen": gen}
for k, q in Q.items():
    p = subprocess.run(["dolt", "sql", "-r", "json", "-q", q], cwd=repo, capture_output=True, text=True)
    if p.returncode: sys.exit(f"{gen} {k}: {p.stderr[-800:]}")
    data[k] = (json.loads(p.stdout) if p.stdout.strip() else {}).get("rows", [])
json.dump(data, open(out, "w"))
print(gen, {k: len(v) for k, v in data.items() if k != "gen"})
```

`cases.py`

[全文 85 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L290-L374)

`history.py`

[全文 51 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L380-L430)

`run.py`

[全文 28 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L436-L463)

`score.py`

[全文 54 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L469-L522)

`power.py`

[全文 21 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L528-L548)

`selftest.py`

[全文 37 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L554-L590)

`smoke_cases.py`

[全文 22 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/training-cutoff-disclosure-experiment-20261222.zh.md?plain=1#L596-L617)

`recount.py`

```python
"""Independent recount of the calibration labels straight from the raw grader files (does not import history.py)."""
import json, glob, collections, re, os
R = "/tmp/cutoff-5154-20261222"; N = {}
for n in json.load(open(f"{R}/hist/notes.json")): N.setdefault(n["sha"], n)
L = collections.defaultdict(dict)
for f in glob.glob(f"{R}/hist/opus-*.json") + glob.glob(f"{R}/hist/sonnet-*.json"):
    d = json.load(open(f)); t = d["result"]; r = json.loads(t[t.index("{"):t.rindex("}") + 1]); g = os.path.basename(f).split("-")[0]
    assert len(r) == len(d["ids"])
    for i, s in enumerate(d["ids"]): L[s][g] = r[str(i + 1)]
print("graded", len(L), "opus true", sum(v["opus"] for v in L.values()), "sonnet true", sum(v["sonnet"] for v in L.values()))
both = [s for s, v in L.items() if v["opus"] and v["sonnet"]]; either = [s for s, v in L.items() if v["opus"] or v["sonnet"]]
print("both", len(both), "either", len(either), "either share", len(either) / len(N), "mean share", (len(both) + len(either)) / 2 / len(N))
print("generations either", collections.Counter(N[s]["gen"] for s in either), "lines", len({N[s]["line"] for s in either}))
print("notes by generation", collections.Counter(n["gen"] for n in N.values()))
```

`truncation.py`

```python
"""Post hoc: did the length caps in cases.note() hide episode words? Compares the full fields with the graded note."""
import glob, json, re, collections
W = re.compile(r"\b(luna|terra|ftx|celsius|3ac|covid|halving|etf|merge|china|bull|bear|crash\w*|collapse\w*|rally|winter|squeeze\w*|cascade\w*|deleverag\w*|capitulat\w*|meltdown|episode\w*|mania|boom|contagion)\b", re.I)
NAMED = re.compile(r"\b(luna|terra|ftx|celsius|3ac|covid|halving|black thursday|contagion)\b", re.I)
caps = dict(external=600, local=900, conjecture=1200); c = collections.Counter(); named = []
for f in sorted(glob.glob("/tmp/cutoff-5154-20261222/data/v0.*.json")):
    d = json.load(open(f))
    for r in d["reg"]:
        b = r["body"]; b = json.loads(b) if isinstance(b, str) else b; t = b.get("rationale") or {}
        full = {k: " ".join(str(t.get(k) or "").split()) for k in caps}; cut = {k: v[caps[k]:] for k, v in full.items()}
        c["registrations"] += 1
        for k in caps: c["cut " + k] += bool(cut[k])
        c["any cut"] += any(cut.values()); c["episode word only in the cut part"] += any(W.search(v) for v in cut.values()) and not any(W.search(full[k][:caps[k]]) for k in caps)
        if NAMED.search(" ".join(full.values())): named.append(f"{d['gen']}-r{r['registration_id']}")
print(dict(c)); print("named event anywhere in the full rationale:", len(named), named)
```
