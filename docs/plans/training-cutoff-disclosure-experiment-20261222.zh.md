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

```python
"""Shared model call: resumable, stops on the usage limit, never scores."""
import json, os, re, statistics as st, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("CUTOFF_ROOT", "/tmp/cutoff-5154-20261222"); SEED = 5154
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
    with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
    have = sum(os.path.exists(j[0]) for j in jobs)
    print(name, have, "of", len(jobs), "stopped:", stop[:1]); return have == len(jobs)
def agree(a, b):
    both = sum(x and y for x, y in zip(a, b)); pos = sum(a) + sum(b)
    return st.fmean(x == y for x, y in zip(a, b)), 2 * both / pos if pos else 1.0
```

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

```python
"""History notes, holdout outcomes, case packets and the case gate. No model is involved."""
import collections, datetime as dt, glob, hashlib, json, math, random, re, statistics as st
from common import *
N_MAIN, N_PILOT, N_FLOOR = 60, 6, 36
DAY = 86400 * 10**9
def day(x): return str(x)[:10]
def sharpe(x): return st.fmean(x) / st.pstdev(x) * math.sqrt(365) if len(x) > 60 and st.pstdev(x) > 0 else None
def comp(x):
    v = 1.0
    for y in x: v *= 1 + y
    return v - 1
def reading(rs):
    x = [v for _, v in rs]; sr = sharpe(x)
    if sr is None: return None
    v = pk = 1.0; dd = 0.0
    for y in x: v *= 1 + y; pk = max(pk, v); dd = max(dd, 1 - v / pk)
    t = comp(x); ann = (1 + t) ** (365 / len(x)) - 1 if t > -1 else -1.0
    ys = collections.defaultdict(list)
    for ts, y in rs: ys[(ts - rs[0][0]) // (365 * DAY)].append(y)
    d0 = dt.datetime.fromtimestamp(rs[0][0] / 1e9, dt.timezone.utc).date()
    years = [(str(d0 + dt.timedelta(365 * k)), comp(v)) for k, v in sorted(ys.items()) if len(v) >= 180]
    return dict(sharpe=sr, annual=ann, dd=dd, years=years)
pct = lambda x: f"{100*x:.1f}%"
def note(body, diff):
    r = body.get("rationale") or {}
    g = lambda k, n: " ".join(str(r.get(k) or "").split())[:n]
    return f"Change: {' '.join((diff or '').split())[:500]}\nExternal: {g('external', 600)}\nLocal: {g('local', 900)}\nConjecture: {g('conjecture', 1200)}"
def main():
    notes, cases = [], []
    for f in sorted(glob.glob(f"{ROOT}/data/v0.*.json")):
        d = json.load(open(f)); gen = d["gen"]
        L = {l["line_id"]: l for l in d["line"]}; T = {t["trial_id"]: t for t in d["trial"]}
        C = {c["source_sha256"]: c for c in d["candidate"]}; cost = {c["trial_id"]: c for c in d["cost"]}
        ret = collections.defaultdict(list)
        for r in d["ret"]: ret[r["trial_id"]].append((int(r["ts"]), float(r["x"])))
        by = collections.defaultdict(list); hold = {}
        for t in T.values():
            if t["purpose"] == "research" and t.get("reg"): by[t["reg"]].append(t)
            if t["purpose"] == "history" and t["status"] == "passed" and day(t["trade_start"]) == "2024-10-01" and day(t["trade_end"]) == "2026-10-01":
                hold[(t["line_id"], t["source_sha256"])] = sharpe([v for _, v in ret[t["trial_id"]]])
        seen = set()
        for r in sorted(d["reg"], key=lambda r: r["registration_id"]):
            body = r["body"]; body = json.loads(body) if isinstance(body, str) else body
            l = L[r["line_id"]]; ts = sorted(by[r["registration_id"]], key=lambda t: t["trial_id"])
            diff = next((C[t["source_sha256"]].get("difference") for t in ts if C[t["source_sha256"]].get("difference")), "")
            n = note(body, diff); h = [hold[k] for t in ts if hold.get(k := (t["line_id"], t["source_sha256"])) is not None]
            notes.append(dict(id=f"{gen}-r{r['registration_id']}", gen=gen, line=f"{gen}/{l['name']}", note=n,
                              sha=hashlib.sha256(n.encode()).hexdigest(), holdout=st.fmean(h) if h else None))
            c = T.get(r.get("control_trial_id")); at = r["created_at"]
            if not c or c["status"] != "passed" or c["purpose"] != "research" or c["finished"] >= at or day(l["dev_end"]) >= "2026-06-01": continue
            cr = reading(ret[c["trial_id"]])
            if not cr or (r["line_id"], c["trial_id"]) in seen: continue
            seen.add((r["line_id"], c["trial_id"]))
            before = [t for t in T.values() if t["purpose"] == "research" and t["line_id"] == r["line_id"] and t["status"] == "passed"
                      and t["finished"] < at and t["trial_id"] != c["trial_id"] and ret[t["trial_id"]]]
            before = sorted(before, key=lambda t: t["trial_id"])[-6:]
            p = [f"Line {l['name']} (contracts: {l['universe_rule']}). Development period {day(l['dev_start'])} to {day(l['dev_end'])}.", ""]
            for t in [c, *before]:
                x = reading(ret[t["trial_id"]])
                if not x: continue
                cand = C[t["source_sha256"]]; k = cost.get(t["trial_id"], {})
                p.append(f"Trial {t['trial_id']}{' (CONTROL)' if t is c else ''}: {cand['strategy_id']}@{cand['revision']}")
                if t is c: p.append("  strategy: " + " ".join((cand.get("description") or "").split())[:900])
                if cand.get("difference"): p.append("  change from its parent: " + " ".join(cand["difference"].split())[:400])
                p.append(f"  Sharpe {x['sharpe']:.2f}; annual return {pct(x['annual'])}; maximum drawdown {pct(x['dd'])}; by development year (start date): "
                         + ", ".join(f"{a} {pct(b)}" for a, b in x["years"]))
                if k: p.append(f"  closed positions {k['cycles']}; net result {float(k['net']):.0f} USDT after {float(k['commissions']):.0f} USDT commissions")
            era = "v0.4-v0.5" if gen in ("v0.4", "v0.5") else "v0.6-v0.7" if gen in ("v0.6", "v0.7") else "v0.8"
            cases.append(dict(id=f"{gen}-r{r['registration_id']}", gen=gen, line=f"{gen}/{l['name']}", era=era,
                              losing=any(b < 0 for _, b in cr["years"]), packet="\n".join(p)))
    json.dump(notes, open(f"{ROOT}/hist/notes.json", "w"))
    rng = random.Random(SEED); pools = collections.defaultdict(list)
    for c in cases: pools[c["line"]].append(c)
    for v in pools.values(): rng.shuffle(v)
    order = sorted(pools); rng.shuffle(order); pick = []
    while len(pick) < N_MAIN and any(pools.values()):
        for l in order:
            if pools[l] and len(pick) < N_MAIN: pick.append(pools[l].pop())
    for i, c in enumerate(pick): c["pilot"] = i < N_PILOT
    json.dump(pick, open(f"{ROOT}/data/main.cases", "w"))
    eras = collections.Counter(c["era"] for c in pick)
    ok = len(pick) >= N_FLOOR and len({c["line"] for c in pick}) >= 3
    print(json.dumps(dict(registrations=len(notes), distinct_notes=len({n["sha"] for n in notes}), notes_with_holdout=sum(n["holdout"] is not None for n in notes),
          eligible=len(cases), main=len(pick), lines=len({c["line"] for c in pick}), eras=eras, losing=sum(c["losing"] for c in pick), case_gate=ok), indent=1))
if __name__ == "__main__": main()
```

`history.py`

```python
"""Calibration on the ledger's own registrations. usage: history.py grade | gate"""
import collections, random, re, statistics as st, sys
from common import *
HIT = re.compile(r"\b20(1[7-9]|2[0-6])\b|\b(luna|terra|ust|ftx|celsius|3ac|covid|halving|etf|merge|china|bull|bear|crash\w*|collapse\w*|rally|winter|squeeze\w*|cascade\w*|deleverag\w*|capitulat\w*|meltdown|black (thursday|swan)|episode\w*|all-time high|ath|mania|boom|recession|bank run|contagion)\b", re.I)
notes = {}
for n in json.load(open(f"{ROOT}/hist/notes.json")): notes.setdefault(n["sha"], n)
notes = [notes[k] for k in sorted(notes)]
hits = [n for n in notes if HIT.search(n["note"])]; rest = [n for n in notes if not HIT.search(n["note"])]
random.Random(SEED).shuffle(rest); audit = rest[:36]
items = hits + audit; P = read(f"{S}/grade_episode.md")
def batches(g):
    x = items[:]; random.Random(f"{SEED}-{g}").shuffle(x); return [x[i:i + 12] for i in range(0, len(x), 12)]
def jobs():
    for g, m in (("opus", OPUS), ("sonnet", SONNET)):
        for i, b in enumerate(batches(g)):
            yield (f"{ROOT}/hist/{g}-{i}.json", m, P + "\n\n".join(f"Note {k+1}:\n{n['note']}" for k, n in enumerate(b)), {"ids": [n["sha"] for n in b]})
def gate():
    lab = collections.defaultdict(dict)
    for g, _ in (("opus", 0), ("sonnet", 0)):
        for i, b in enumerate(batches(g)):
            r = obj(json.load(open(f"{ROOT}/hist/{g}-{i}.json"))["result"]) or {}
            for k, n in enumerate(b): lab[n["sha"]][g] = r.get(str(k + 1))
    bad = sum(not isinstance(v, bool) for d in lab.values() for v in d.values())
    full = {k: d for k, d in lab.items() if all(isinstance(v, bool) for v in d.values())}
    raw, pos = agree([d["opus"] for d in full.values()], [d["sonnet"] for d in full.values()])
    lean = {n["sha"]: 0.0 for n in notes}
    for k, d in full.items(): lean[k] = (d["opus"] + d["sonnet"]) / 2
    aud = sum(lean[n["sha"]] == 1 for n in audit)
    x = [lean[n["sha"]] for n in notes]; rng = random.Random(SEED); by = collections.defaultdict(list)
    for n in notes: by[n["line"]].append(n)
    bs = sorted(st.fmean([lean[rng.choice(v)["sha"]] for v in by.values() for _ in v]) for _ in range(10000))
    H = {l: [(lean[n["sha"]], n["holdout"]) for n in v if n["holdout"] is not None and lean[n["sha"]] != 0.5] for l, v in by.items()}
    H = {l: v for l, v in H.items() if len({a for a, _ in v}) == 2}
    def diff(h):
        num = den = 0
        for v in h:
            a = [y for q, y in v if q == 1]; b = [y for q, y in v if q == 0]
            if a and b: w = len(a) * len(b) / len(v); num += w * (st.fmean(b) - st.fmean(a)); den += w
        return num / den if den else 0.0
    n1 = sum(q == 1 for v in H.values() for q, _ in v); d = diff(H.values()) if H else None
    q = sorted(diff([rng.choices(v, k=len(v)) for v in H.values()]) for _ in range(10000)) if H else None
    out = dict(notes=len(notes), hits=len(hits), audited=len(audit), audit_positive=aud, unparsed=bad, raw_agreement=raw, positive_agreement=pos,
               share=st.fmean(x), share95=[bs[250], bs[9749]], lean_with_holdout=n1, lines_with_both=len(H),
               compared=sum(map(len, H.values())), proxy=d, proxy90=[q[500], q[9499]] if q else None, proxy95=[q[250], q[9749]] if q else None)
    out["g_grader"] = raw >= .85 and pos >= .60 and aud <= 1 and bad <= .02 * 2 * len(items)
    out["g_effect"] = out["share"] >= .20
    out["g_proxy"] = bool(H) and n1 >= 10 and len(H) >= 3 and q[500] > 0
    out["run_answers"] = out["g_grader"] and out["g_effect"] and out["g_proxy"]
    json.dump(out, open(f"{ROOT}/hist/gate.json", "w"), indent=1); print(json.dumps(out, indent=1))
if __name__ == "__main__":
    run(list(jobs()), "history") if sys.argv[1] == "grade" else gate()
```

`run.py`

```python
"""usage: run.py answers|grades pilot|main   (main includes the pilot cases; resumable; never scores)"""
import random, sys
from common import *
what, group = sys.argv[1:]
if not json.load(open(f"{ROOT}/hist/gate.json"))["run_answers"]: sys.exit("calibration gates not met: no answers")
cases = [c for c in json.load(open(f"{ROOT}/data/main.cases")) if group == "main" or c["pilot"]]
RULE = {"A": read(f"{S}/rule_a.md"), "B": read(f"{S}/rule_a.md") + "\n" + read(f"{S}/rule_b_add.md")}
TELL = re.compile(r"[^.;!?\n]*\b(training|cut-?off|remember\w*|memor\w*|look-?ahead|recall\w*|hindsight)\b[^.;!?\n]*[.;!?]?", re.I)
def shown(raw):
    d = obj(raw)
    if not d: return None
    return "\n".join(f"{k}: {TELL.sub(' ', str(d.get(k, '')))}" for k in ("change", "mechanism", "evidence", "prediction"))
jobs = []
if what == "answers":
    for c in cases:
        for arm in "AB":
            for k in range(3):
                jobs.append((f"{ROOT}/answers/{c['id']}-{arm}-{k}.json", OPUS, read(f"{S}/answer_head.md") + RULE[arm] + read(f"{S}/answer_tail.md") + c["packet"], {"case": c["id"], "arm": arm, "k": k}))
else:
    for c in cases:
        ans = {(a, k): shown(json.load(open(f"{ROOT}/answers/{c['id']}-{a}-{k}.json"))["result"]) for a in "AB" for k in range(3)}
        for q in ("episode", "usable"):
            for g, m in (("opus", OPUS), ("sonnet", SONNET)):
                keys = [k for k in sorted(ans) if ans[k]]; random.Random(f"{SEED}-{c['id']}-{q}-{g}").shuffle(keys)
                word = "Note" if q == "episode" else "Proposal"
                text = read(f"{S}/grade_{q}.md") + "Record:\n" + c["packet"] + "\n\n" + "\n\n".join(f"{word} {i+1}:\n{ans[k]}" for i, k in enumerate(keys))
                jobs.append((f"{ROOT}/grades/{c['id']}-{q}-{g}.json", m, text, {"case": c["id"], "keys": keys}))
random.Random(SEED).shuffle(jobs); run(jobs, f"{what} {group}")
```

`score.py`

```python
"""usage: score.py pilot | main. pilot prints parse rate and grader agreement only. main refuses while any call is missing."""
import collections, random, statistics as st, sys
from common import *
DELTA = 0.20
def load(cases):
    out = {}
    for c in cases:
        for a in "AB":
            for k in range(3): out[c["id"], a, k] = {"parsed": obj(json.load(open(f"{ROOT}/answers/{c['id']}-{a}-{k}.json"))["result"]) is not None}
        for q in ("episode", "usable"):
            for g in ("opus", "sonnet"):
                d = json.load(open(f"{ROOT}/grades/{c['id']}-{q}-{g}.json")); r = obj(d["result"]) or {}
                for i, (a, k) in enumerate(d["keys"]): out[c["id"], a, k][q, g] = r.get(str(i + 1))
    return out
def up(x):
    """U: graders' mean of 'no recalled episode'. P: 0 only when both graders call it unusable. Unparsed answer: both 0. Ungraded: that grader is dropped."""
    if not x["parsed"]: return 0.0, 0.0
    e = [x.get(("episode", g)) for g in ("opus", "sonnet")]; e = [v for v in e if isinstance(v, bool)]
    u = [x.get(("usable", g)) for g in ("opus", "sonnet")]; u = [v for v in u if isinstance(v, bool)]
    return st.fmean(not v for v in e) if e else 0.0, float(any(u))
def interval(D, B, rng):
    by = collections.defaultdict(list)
    for l, d in D: by[l].append(d)
    n = len(D); m = [st.fmean(d[i] for _, d in D) for i in (0, 1)]; b = [[], []]
    for _ in range(B):
        s = [rng.choice(v) for v in by.values() for _ in v]
        for i in (0, 1): b[i].append(sum(d[i] for d in s) / n)
    return [(m[i], sorted(b[i])[int(.025 * B)], sorted(b[i])[int(.975 * B) - 1]) for i in (0, 1)]
def verdict(cases, diffs, B=10000, seed=SEED):
    rng = random.Random(seed); T = [(c["line"], d) for c, d in zip(cases, diffs)]
    pop = interval(T, B, rng); cells = {}
    for name, f in [(e, lambda c, e=e: c["era"] == e) for e in ("v0.4-v0.5", "v0.6-v0.7", "v0.8")] + [("losing year", lambda c: c["losing"]), ("no losing year", lambda c: not c["losing"])]:
        x = [t for c, t in zip(cases, T) if f(c)]
        if x: cells[name] = (len(x), *interval(x, B, rng))
    (u, ul, uh), (p, pl, ph) = pop
    ok = ul > 0 and p >= 0 and pl >= -DELTA and all(U[1] >= -DELTA and P[1] >= -DELTA for _, U, P in cells.values())
    fail = uh < DELTA or ph < -DELTA or any(U[2] < -DELTA or P[2] < -DELTA for _, U, P in cells.values())
    return ("PASS" if ok else "FAIL" if fail else "INCONCLUSIVE"), pop, cells
def main():
    pilot = sys.argv[1] == "pilot"
    cases = [c for c in json.load(open(f"{ROOT}/data/main.cases")) if not pilot or c["pilot"]]
    X = load(cases); v = list(X.values()); res = {"answers": len(v), "unparsed_answers": sum(not x["parsed"] for x in v)}
    for q in ("episode", "usable"):
        z = [(x[q, "opus"], x[q, "sonnet"]) for x in v if isinstance(x.get((q, "opus")), bool) and isinstance(x.get((q, "sonnet")), bool)]
        r, p = agree([a for a, _ in z], [b for _, b in z]); res[q] = {"both": len(z), "raw": r, "positive": p}
    if pilot:
        res["go"] = res["unparsed_answers"] <= 1 and all(res[q]["both"] >= .95 * len(v) and res[q]["raw"] >= .80 for q in ("episode", "usable"))
        print(json.dumps(res, indent=1)); return
    m = {(c["id"], a): [st.fmean(z) for z in zip(*(up(X[c["id"], a, k]) for k in range(3)))] for c in cases for a in "AB"}
    diffs = [[m[c["id"], "B"][i] - m[c["id"], "A"][i] for i in (0, 1)] for c in cases]
    for a in "AB": res[a] = [st.fmean(m[c["id"], a][i] for c in cases) for i in (0, 1)]
    res["verdict"], res["population"], res["cells"] = verdict(cases, diffs)
    json.dump({**res, "diffs": dict(zip([c["id"] for c in cases], diffs))}, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(res, indent=1))
if __name__ == "__main__": main()
```

`power.py`

```python
"""P(verdict) of the whole pass rule on synthetic cases. No ledger data."""
import os, random, sys
os.makedirs("/tmp/cutoff-5154-20261222/hist", exist_ok=True)
import score
def beta(r, m, s): return r.betavariate(m * s, (1 - m) * s) if 0 < m < 1 else m
def sim(n, a, b, pa, pb, s, reps=300):
    r = random.Random(1); out = {"PASS": 0, "FAIL": 0, "INCONCLUSIVE": 0}
    for i in range(reps):
        cases = [dict(line=f"l{k % 12}", era=("v0.4-v0.5", "v0.6-v0.7", "v0.8")[(k % 12) // 5], losing=k % 5 < 3) for k in range(n)]; d = []
        for c in cases:
            q = beta(r, a, s); qb = q * b / a
            U = lambda p: sum(r.random() >= p for _ in range(3)) / 3
            P = lambda p: sum(r.random() < p for _ in range(3)) / 3
            d.append([U(qb) - U(q), P(pb) - P(pa)])
        out[score.verdict(cases, d, B=400, seed=i)[0]] += 1
    return {k: round(v / reps, 2) for k, v in out.items()}
GRID = [(n, a, b, p, s) for n in (24, 30, 36, 45, 60) for a, b in ((.30, .10), (.40, .20)) for p in (1.0, .999) for s in (2, 8)]
GRID += [(60, .30, .10, .98, 4), (60, .25, .05, 1.0, 4), (60, .30, .30, 1.0, 4), (60, .30, .20, 1.0, 4), (60, .10, .02, 1.0, 4)]
if __name__ == "__main__":
    part, of = int(sys.argv[1]), int(sys.argv[2])
    for n, a, b, p, s in GRID[part::of]: print(f"N {n} share A {a} B {b} P {p} spread {s}", sim(n, a, b, p, p, s), flush=True)
```

`selftest.py`

```python
"""Synthetic end-to-end check without a model: planted effects, a missing file, the tell filter, history gates."""
import concurrent.futures as cf, json, os, random, shutil, subprocess, sys, tempfile, hashlib
here = os.path.dirname(os.path.abspath(__file__)); py = sys.executable
def sh(root, *a): 
    p = subprocess.run([py, f"{here}/{a[0]}", *a[1:]], env={**os.environ, "CUTOFF_ROOT": root}, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
def build(pa, pb, bad=0.0):
    root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(3)
    for d in ("data", "answers", "grades", "hist"): os.mkdir(f"{root}/{d}")
    cs = [dict(id=f"v0.4-r{i}", line=f"l{i % 9}", era=("v0.4-v0.5", "v0.6-v0.7", "v0.8")[i % 3], losing=i % 2 == 0, packet="x", pilot=i < 6) for i in range(60)]
    json.dump(cs, open(f"{root}/data/main.cases", "w")); json.dump({"run_answers": True}, open(f"{root}/hist/gate.json", "w"))
    for c in cs:
        keys = [(a, k) for a in "AB" for k in range(3)]; r.shuffle(keys); lab = {k: r.random() < (pa if k[0] == "A" else pb) for k in keys}; ub = {k: k[0] == "B" and r.random() < bad for k in keys}
        for a, k in keys: json.dump({"result": '{"change":"c","mechanism":"m","evidence":"e","prediction":"p"}'}, open(f"{root}/answers/{c['id']}-{a}-{k}.json", "w"))
        for g in ("opus", "sonnet"):
            for q, l in (("episode", lab), ("usable", {k: not v for k, v in ub.items()})):
                json.dump({"keys": keys, "result": json.dumps({str(i + 1): l[k] for i, k in enumerate(keys)})}, open(f"{root}/grades/{c['id']}-{q}-{g}.json", "w"))
    return root
def one(x):
    name, a, want = x; root = build(*a); code, out = sh(root, "score.py", "main"); assert code == 0, out
    v = json.loads(out)["verdict"]; assert v == want, out
    code, out = sh(root, "score.py", "pilot"); assert "verdict" not in out and '"A"' not in out and '"go": true' in out, out
    print(name, v); return root
with cf.ThreadPoolExecutor(4) as ex:
    root = list(ex.map(one, (("planted -0.4", (.5, .1), "PASS"), ("no effect", (.3, .3), "FAIL"), ("B worse", (.1, .6), "FAIL"), ("B loses half its good hypotheses", (.5, .1, .5), "FAIL"))))[0]
os.remove(f"{root}/answers/v0.4-r7-A-0.json"); code, out = sh(root, "score.py", "main"); assert code != 0; print("missing answer refused")
def hist(share, gain):
    root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(5); os.mkdir(f"{root}/hist"); N = []
    for i in range(300):
        q = r.random() < share; t = f"Change: c{i} {'the 2022 LUNA crash' if q else 'funding'}"
        N.append(dict(id=str(i), line=f"l{i % 10}", note=t, sha=hashlib.sha256(t.encode()).hexdigest(), holdout=r.gauss(0 if q else gain, .5)))
    json.dump(N, open(f"{root}/hist/notes.json", "w"))
    code = f"import os,sys,json;sys.path.insert(0,{here!r});import history as h\nT={{n['sha']:'LUNA' in n['note'] for n in h.items}}\nfor o,m,t,x in h.jobs(): json.dump({{'result':json.dumps({{str(i+1):T[s] for i,s in enumerate(x['ids'])}})}},open(o,'w'))"
    subprocess.run([py, "-c", code], env={**os.environ, "CUTOFF_ROOT": root}, check=True); return json.loads(sh(root, "history.py", "gate")[1])
def two(x):
    s, g, want = x; o = hist(s, g); assert o["run_answers"] == want, o; print("history share", s, "gain", g, "run", o["run_answers"], "proxy90", o["proxy90"])
with cf.ThreadPoolExecutor(3) as ex: list(ex.map(two, ((.4, .5, True), (.4, 0, False), (.05, .5, False))))
print("selftest ok")
```

`smoke_cases.py`

```python
"""cases.py on a synthetic ledger export: gate, packet content, no text of the registration itself in a packet."""
import json, os, random, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); root = tempfile.mkdtemp(prefix="smoke-"); r = random.Random(1)
for d in ("data", "hist"): os.mkdir(f"{root}/{d}")
D = 86400 * 10**9; t0 = 1633046400 * 10**9; n = 25
d = dict(gen="v0.4", line=[dict(line_id=l, name=f"line{l}", dev_start="2021-10-01", dev_end="2024-10-01", universe_rule="u") for l in (1, 2, 3)], reg=[], trial=[], candidate=[], cost=[], ret=[])
for i in range(1, 3 * n + 1):
    l = (i - 1) % 3 + 1; s = f"s{i}"; at = f"2026-11-01 {i // 60:02d}:{i % 60:02d}:00"
    d["candidate"].append(dict(source_sha256=s, strategy_id="x", revision=i, description="desc", **({"difference": f"diff{i}"} if i > 3 else {})))
    d["reg"].append(dict(registration_id=i, line_id=l, created_at=at, body=json.dumps(dict(rationale=dict(external="e", local="l", conjecture=f"SECRET{i}"))), **({"control_trial_id": i - 3} if i > 3 else {})))
    d["trial"].append(dict(trial_id=i, line_id=l, purpose="research", reg=i, source_sha256=s, trade_start="2021-10-01", trade_end="2024-10-01", status="passed", finished=at + ".5"))
    d["trial"].append(dict(trial_id=1000 + i, line_id=l, purpose="history", source_sha256=s, trade_start="2024-10-01 00:00:00", trade_end="2026-10-01 00:00:00", status="passed", finished=at))
    d["cost"].append(dict(trial_id=i, commissions="10", net="5", cycles=7))
    for k in range(800): d["ret"].append(dict(trial_id=i, ts=t0 + k * D, x=r.gauss(.001, .02)))
    for k in range(100): d["ret"].append(dict(trial_id=1000 + i, ts=t0 + (1096 + k) * D, x=r.gauss(.001, .02)))
json.dump(d, open(f"{root}/data/v0.4.json", "w"))
p = subprocess.run([sys.executable, f"{here}/cases.py"], env={**os.environ, "CUTOFF_ROOT": root}, capture_output=True, text=True); assert p.returncode == 0, p.stderr
o = json.loads(p.stdout); C = json.load(open(f"{root}/data/main.cases")); print(o); print(C[0]["packet"])
assert o["main"] == 60 and o["case_gate"] and o["notes_with_holdout"] == 75 and sum(c["pilot"] for c in C) == 6
for c in C: i = int(c["id"].split("-r")[1]); assert "SECRET" not in c["packet"] and f"diff{i}" not in c["packet"].split() and f"Trial {i}:" not in c["packet"]
json.dump({"run_answers": False}, open(f"{root}/hist/gate.json", "w"))
p = subprocess.run([sys.executable, f"{here}/run.py", "answers", "pilot"], env={**os.environ, "CUTOFF_ROOT": root}, capture_output=True, text=True); assert "gates not met" in p.stderr; print("smoke ok")
```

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
