# 跨谱系取样与"大胆想法"指令：代理校准门与评审实验的预注册（2026-12-23）

状态：**预注册，尚未读数据**。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Cross-lineage inspiration sampling; 'bold idea' directive"一行、[#5160](https://github.com/qOeOp/trade/issues/5160)。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话（2026-12-22）：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「D. 先过代理校准门：lessons-index；跨谱系/"bold idea"。门不过 → inconclusive，停。」

## 1. 问题

提出下一个实验时，先给作者看从其他路线随机取样的候选，或者要求他提一个大胆的想法，会不会让提议更多地碰到本线还没碰过的策略职责？

"没碰过的职责"只是代理：提议不回放，得不到规则 A 的 U。所以分两个阶段：

1. **校准门**：账本历史里，首次碰到某个职责的提议，是不是更常或更多地提高了本线最好成绩。
2. **评审实验**：只在门通过后才跑。

门不过或无法评估 → **INCONCLUSIVE**，停，不调用模型。

## 2. 两个部件，分开测

| 组 | 内容 |
|---|---|
| **A** | 现行文本与输入：`feedback.md` 的 "Choose the next experiment" 与 "Change approach" 两节原文（提交 8b7351561）、证据包、27 项职责及哪些已被本线改过 |
| **S** | A 加**取样**：从其他路线随机抽 2 个当时已跑完的候选，附改动说明和开发期夏普 |
| **D** | A 加**指令**：要求提一个大胆的想法，改本线还没碰过的部分 |

S 与 D 各自对 A 判定，不设合并组。2026-12-13 重读原项目时指出，"bold idea" 指令不在 AlphaEvolve 自己的想法清单里。它出自 #5160 对公开代码中 "crazy idea" 提示的描述，这里按 #5352 该行的写法测试。

现行文本已经要求"至少一个做法改未碰过的职责或去掉一项已采纳的"，并要求借用其他路线的假说。所以 A 组不是空白对照，可提高的空间更小。

## 3. 数据与职责的读法

- v0.4–v0.7 取公开 DoltHub `vincent/trade-research`，v0.8 取 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 备份的副本。全部在 /tmp 的拷贝上只读。
- **案例** = 一个提议：有对照试验的登记，连同 `retry_of` 指向它的重试，合算一个。预测"运行不变"的登记（重构）不算。
- **碰到的职责** = 登记 `body.changed_duties`，即产品从策略文件头的差别得出的职责编号。
- **NOVEL（首次碰到）** = 其中至少一项，本线更早的任何登记（含无效的）都没有列出过。与产品的 `iteration.untouched_duties` 同一口径。其余是 REWORK。
- 案例要求：至少一个有效试验（通过，≥ 60 天日收益），且登记之前本线已有同一交易区间的有效试验。

## 4. 第一阶段：校准门

三个结果量，每个案例一个值：

- **R（更常）**：本案例最高开发期夏普是否超过登记之前本线的最高值，0 或 1。
- **G（更多）**：超过的幅度，不超过记 0，上限 1.0。
- **H（留出期）**：本案例候选的留出期（2024-10-01 至 2026-10-01）夏普减对照候选的。只有两者都有留出期运行的案例才有值；取开发期最高的那个有留出期读数的网格点。

**估计**：NOVEL 与 REWORK 之差，用最小二乘，在"路线 × 每 8 个提议一段"内比较，并控制提议序号的对数和网格点数的对数。必须控制序号：路线早期几乎什么都没碰过，也最容易提高成绩，不控制就会把"早"当成"新"。控制网格点数，是因为点多则最高值偏高。

**区间**：按路线整群重抽 10,000 次，种子 5160。三条途径分摊 5%，各用 98.33% 区间。

先看能不能评估，任一不满足就是无法评估：

| | 条件 |
|---|---|
| E1 | 有 `changed_duties` 的登记占比 ≥ 0.90 |
| E2、E3 | NOVEL 与 REWORK 案例各 ≥ 40 |
| E4 | 两类各有 ≥ 3 个案例的路线 ≥ 6 条 |
| E5 | 全部提议里 NOVEL 占比 ≤ 0.80，否则没有再提高 20 个百分点的余地 |

**门通过**，要同时满足：

1. R、G、H 中至少一条途径：估计 ≥ **0.10**，且 98.33% 区间下端 > 0。H 只在两类各 ≥ 20 个案例、≥ 4 条线时才评估。
2. R 与 G 的估计都不小于 0。
3. 留出期不反对：H 可评估时，它的 95% 区间上端不小于 0。

**0.10 的来历**：这一行要找的是 NOVEL 占比提高 20 个百分点。乘上每个案例的差值 0.10，等于每个提议的价值提高 0.02，正好是规则 A 默认的 δ。差值更小，即使评审实验成功，换来的价值也不到 δ。

**功效**（`gate_power.py`，每格 400 次合成账本，14 条线，路线大小按 2026-12-22 清点）：

| 种下的 R 差 | 门通过 |
|---|---|
| 0 | 0.025 |
| 0.10 | 0.27 |
| 0.15 | 0.52 |
| 0.20 | 0.75 |
| 0.25 | 0.86 |
| 0.30 | 0.96 |

门能可靠认出 0.20 以上的差，认不出 0.10。所以门不过只表示"没有证明代理有效"，不表示代理无效。只有 R 和 G 的区间上端都 < 0.10 时，才说差值 0.10 已被排除。

只报告：不控制序号的差、相对自己对照的增益、去掉每条线前 8 个提议、分时代、各线。

## 5. 第二阶段：评审实验（门通过才跑）

- **案例**：真实登记前的一刻。要求本线已有 ≥ 3 个有效试验、≥ 3 项没碰过的职责，且同代其他路线已有可取样的候选。按路线轮流取，种子 5160，最多 **60** 个。证据包只含当时已封存的试验，不含作者真正提的改动。
- **运行前门槛**：≥ **56** 个案例，≥ 3 条线。不足 → INCONCLUSIVE，不跑。
- **回答**：每案例每组 3 个独立回答，共 540 个，`claude-opus-5-5`。
- **判分**：另一次调用只看提议文字和职责清单，不知道组别，也不知道哪些职责碰过。它列出改动涉及的职责，是否"没碰过"由程序算。`claude-opus-5-5` 的判分用于判定，`claude-sonnet-5-6` 再判一遍，只报告。
- **调用方式**：`claude -p --model <m> --setting-sources '' --tools ''`，空目录，stdin 给材料，最多 2 个进程，次序随机。
- **模型依据**：沿用兄弟实验的核查，v0.4/v0.5 多数线由 Claude Opus 5.5 研究，v0.6–v0.8 由 Gemini 研究。Gemini 不能经 `claude -p` 调用，这部分是替代，结果不能直接推到 Gemini 作者。
- **U** = 提议碰到至少一项没碰过的职责，取 3 个回答的平均。**P** = 3 个提议里至少一个可测试（一个能照写成代码的规则改动，数据够用，有机制，有推翻它的读数）。解析不出的答案 U 与 P 都记 0，不重跑。
  - P 不用"多数可测试"：规则 A 要求 ΔP 估计 ≥ 0，用多数时一次偶然失误就能挡住真实的改进，60 个案例的功效只有 0.70–0.75（写本文时用模拟发现）。代价是 P 只认得出严重的损失。
- **预实验**：主样本前 6 个案例，留在样本里。只看解析与两位判分者的一致率。继续的条件：54 个里解析失败 ≤ 3，U 的一致率 ≥ 0.75。
- 全部调用结束前不打分。因额度中止：不打分，推送进度说明。
- **判定（规则 A，δ = 0.20）**：95% 区间用按路线分层的案例自助法 10,000 次，种子 5160。
  - 总体：ΔU 区间下端 > 0；ΔP 估计 ≥ 0 且区间下端 ≥ −δ。
  - 格子：时代 {v0.4–v0.5，v0.6–v0.8}，没碰过的职责 {≥ 14 项，< 14 项}。每格 ΔU、ΔP 的区间下端都 ≥ −δ。
  - 全满足 → **PASS**。不满足，且总体 ΔU 上端 < δ，或总体、某格的 ΔU 或 ΔP 上端 < −δ → **FAIL**。其他 → **INCONCLUSIVE**。
- **功效**（整条规则，两种案例离散度，每格 300 次）：真实 ΔU 0.20 时，56 个案例 PASS 0.98 / 0.98，60 个 0.97 / 0.97；ΔU 0 时误判 PASS 0.03–0.06。样本门槛 56 取自 #5352 该行。
- **限制**：D 组的指令直接说出了 U 所量的东西，ΔU 为正几乎是必然的。它有没有价值全靠第一阶段。

## 6. 写本文时已经知道的

- 兄弟实验的文档与脚本，2026-12-22 的计数（14 条线、428 个登记、566 个研究试验），以及 #5352 里写出的 v0.8 各线留出期数字。
- 没有读过任何登记的职责、没有算过 NOVEL 占比，也没有看过它与成绩的关系。
- 写脚本时改过两处设计，都在读数据之前，依据只是合成数据：门的第 2 条原来也包括 H，噪声会挡住一半真实效应，改为只看 R 与 G；P 由多数改为至少一个。

预期：

- NOVEL 占比约 0.3–0.5，集中在每条线的前段。
- 不控制序号时，NOVEL 的 R 明显更高；控制之后差值在 −0.05 到 +0.10 之间。
- **最可能门不过，INCONCLUSIVE。**

## 7. 冻结的文件

工作目录 `/tmp/bold-5160-20261223/`。`stage2.py selftest` 用合成数据检查过：种下提高得 PASS，无差别得 FAIL，种下 P 的损失得 FAIL。`evidence_5155.py` 是并行专家预研实验的 `facts.py` 原样复制，只用它生成证据包。读数据后若脚本报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。

| 文件 | sha256 |
|---|---|
| `extract.py` | `51795c8e28ab169d7d5411ce4f24ae1995db914f2c93849d8226cfd60392a700` |
| `gate.py` | `6945efce10d000990a60cca516803e0579ba99930c8b5dfd5165fc0a521b5165` |
| `gate_power.py` | `0d14a26549312f2c1438e46e90ff7157fb315600b7dde224344209347a55e2a4` |
| `stage2.py` | `b46a157120db2338db4ae211bf2da69560677007901cc5f62435be16a9b4748f` |
| `evidence_5155.py` | `1344401e34d97bcc5778c6e3b4f99fb538ee50f8a29a1a703297394ef21b0e85` |
| `answer.md` | `f3c38d88603bd598ba82edd3f9467505bb11bd90fcb7eefee42b33fb14622b01` |
| `bold.md` | `ebcdc60fdfeb391b5bf9f9327374981e68c540790f6841c28a0e754613c95ad0` |
| `duties.md` | `b1183ef54dea1f1d5d98bc0c1573ab47feedc7ff7da3a9097b2c882cd10402b7` |
| `grade.md` | `67b2d2da62949a53ba765bac5fca0e74de9c2abf221f7c8d0a7785db96685d2b` |
| `rules.md` | `79331b9f59893fd2522c43b93cfb0a0082d8767b443992cf719ad0cfe8776d43` |
| `sample.md` | `c4e12ca6643ab182ddaed31c24c4e3e354e471b1a5670da42b4d235e0e36ba37` |

`answer.md` 全文：

```text
You lead one line of trading-strategy research on crypto perpetual futures. Below are the working rules in force, the evidence on this line, and the list of strategy duties with those this line's registrations have already changed. Propose the next experiment: one concrete rule change to the leading trial's strategy, on the same contracts and inputs, to be replayed over the development period against its own control.

Answer with one JSON object and nothing else:
{"change": "<the rule change, precise enough to code, at most 80 words>", "mechanism": "<why it should raise the strategy's value and who pays, at most 60 words>", "refuted_by": "<the reading that would refute it, at most 30 words>"}
```

`sample.md` 全文：

```text
# Candidates sampled from this ledger's other lines

Read these before you propose. Take from them any mechanism this line has not tried.
```

`bold.md` 全文：

```text
# Directive

Propose a bold idea: a change to a part of the strategy this line has not touched yet, not another adjustment of a part it already changed.
```

`grade.md` 全文：

```text
Below are the 27 duties of a trading strategy and one proposed change to a strategy on crypto perpetual futures. Decide two things from the text alone.

1. `duties`: the ids of the duties whose rule the change itself alters. Name only what it changes, not what it affects downstream; usually one to three.
2. `testable`: YES if it is one concrete rule change that could be coded as written, needs no contracts or data beyond prices, volumes, funding, open interest and liquidations of the contracts traded, and gives a mechanism and a reading that would refute it. Otherwise NO.

Answer with one JSON object and nothing else:
{"duties": ["<id>"], "testable": "<YES|NO>"}
```

<details>
<summary>校准门脚本 gate.py</summary>

```python
"""Stage 1, proxy calibration gate (preregistration section 4). No model is involved. usage: gate.py [DATA_DIR]"""
import collections, glob, json, math, sys
import numpy as np
SEED, B, BLOCK, CAP = 5160, 10000, 8, 1.0
MIN_ARM, MIN_LINES, MIN_IN_LINE, MIN_FIELD, MAX_SHARE = 40, 6, 3, 0.90, 0.80
MIN_EFFECT, ROUTE_Q = 0.10, 0.05 / 3 / 2                 # three routes, two-sided 5% shared between them
HO_ARM, HO_LINES = 20, 4
sharpe = lambda xs: float(np.mean(xs) / np.std(xs) * math.sqrt(365)) if len(xs) >= 60 and np.std(xs) > 0 else None
js = lambda v: json.loads(v) if isinstance(v, str) else v

def load(d):
    """(cases, share rows, log) of one generation; one case is one proposal: a derived registration with its retries."""
    log = collections.Counter(); ret = collections.defaultdict(list); hold = {}
    for r in d["ret"]: ret[r["trial_id"]].append(float(r["x"]))
    ht = collections.defaultdict(list); hs = {}
    for r in d["holdout"]: ht[r["trial_id"]].append(float(r["x"])); hs[r["trial_id"]] = (r["line_id"], r["source_sha256"])
    for t in sorted(ht):
        s = sharpe(ht[t])
        if s is not None: hold.setdefault(hs[t], s)
    trials = {t["trial_id"]: t for t in d["trial"]}; runs = {r["trial_id"]: r for r in d["run"]}
    sr = {i: sharpe(ret[i]) for i in trials if runs.get(i, {}).get("status") == "passed"}; sr = {i: s for i, s in sr.items() if s is not None}
    regs = {g["registration_id"]: g for g in d["registration"]}; names = {l["line_id"]: l["name"] for l in d["line"]}
    def root(i):
        while regs[i].get("retry_of"): i = regs[i]["retry_of"]
        return i
    chain = collections.defaultdict(list)
    for i in sorted(regs): chain[root(i)].append(i)
    of = collections.defaultdict(list)
    for i, t in trials.items(): of[t["reg"]].append(i)
    cases, field = [], []; rank = collections.Counter()
    for r in sorted(chain):
        g = regs[r]; L = g["line_id"]
        if not g.get("control_trial_id"): log["line's first registration (no control)"] += 1; continue
        duties = js(g.get("duties")); field.append(duties is not None)
        if duties is None: log["no changed_duties"] += 1; continue
        directions = js(g.get("directions")) or []
        if not duties or (directions and all(x == "unchanged" for x in directions)): log["predicts an unchanged run"] += 1; continue
        before = set().union(*(js(regs[i].get("duties")) or [] for i in regs if i < r and regs[i]["line_id"] == L), set())
        new = sorted(set(duties) - before); rank[L] += 1
        c = {"gen": d["gen"], "line": f"{d['gen']}/{names[L]}", "line_id": L, "reg": r, "rank": rank[L], "novel": int(bool(new)), "new": new, "duties": sorted(duties), "at": g["created_at"]}
        mine = [i for k in chain[r] for i in of[k] if i in sr]
        if not mine: log["no valid trial"] += 1; cases.append(c | {"ok": False}); continue
        key = lambda i: (trials[i]["trade_start"], trials[i]["trade_end"])
        top = max(mine, key=lambda i: (sr[i], -i))
        past = [i for i in sr if trials[i]["line_id"] == L and key(i) == key(top) and i not in mine and runs[i]["created_at"] < g["created_at"]]
        if not past: log["no earlier valid trial over the same period"] += 1; cases.append(c | {"ok": False}); continue
        best = max(sr[i] for i in past); ctl = g["control_trial_id"]
        c |= {"ok": True, "points": len(mine), "top": top, "best_before": best, "best_case": sr[top], "R": int(sr[top] > best), "G": min(CAP, max(0.0, sr[top] - best)),
              "gain_over_control": sr[top] - sr[ctl] if ctl in sr else None}
        hc = [hold[(L, trials[i]["source_sha256"])] for i in sorted(mine, key=lambda i: -sr[i]) if (L, trials[i]["source_sha256"]) in hold]
        cc = hold.get((L, trials[ctl]["source_sha256"])) if ctl in trials else None
        c["H"] = hc[0] - cc if hc and cc is not None else None
        cases.append(c); log["case"] += 1
    return cases, field, log

def design(cases, y, adjust=True):
    """Per-line cross products after removing line x block means: resampling lines only re-sums them."""
    out = []
    for L in sorted({c["line"] for c in cases}):
        cs = [c for c in cases if c["line"] == L]; X = np.array([[c["novel"], math.log(c["rank"]), math.log(c["points"])] for c in cs], float); Y = np.array([c[y] for c in cs], float)
        if not adjust: X = X[:, :1]; s = np.zeros(len(cs), int)
        else: s = np.array([(c["rank"] - 1) // BLOCK for c in cs])
        for b in set(s): m = s == b; X[m] -= X[m].mean(0); Y[m] -= Y[m].mean()
        out.append((X.T @ X, X.T @ Y))
    return np.array([a for a, _ in out]), np.array([b for _, b in out])

def effect(cases, y, adjust=True, reps=B, q=ROUTE_Q):
    A, b = design(cases, y, adjust); rng = np.random.default_rng(SEED); n = len(A); ridge = 1e-9 * np.eye(A.shape[1])
    est = np.linalg.solve(A.sum(0) + ridge, b.sum(0))[0]; w = rng.multinomial(n, [1 / n] * n, size=reps).astype(float)
    SA = np.einsum("ij,jkl->ikl", w, A) + ridge; Sb = w @ b; bs = np.linalg.solve(SA, Sb[..., None])[:, 0, 0]
    bs = bs[SA[:, 0, 0] > 1e-6]
    return float(est), float(np.quantile(bs, q)), float(np.quantile(bs, 1 - q))

def decide(cases, field_share, reps=B, quiet=False):
    say = (lambda *a: None) if quiet else print; ok = [c for c in cases if c["ok"]]
    n1 = sum(c["novel"] for c in ok); n0 = len(ok) - n1; per = collections.defaultdict(lambda: [0, 0])
    for c in ok: per[c["line"]][c["novel"]] += 1
    both = sum(min(v) >= MIN_IN_LINE for v in per.values()); share = float(np.mean([c["novel"] for c in cases]))
    pre = {"E1 changed_duties present >= 0.90": (field_share, field_share >= MIN_FIELD), "E2 novel cases >= 40": (n1, n1 >= MIN_ARM), "E3 rework cases >= 40": (n0, n0 >= MIN_ARM),
           "E4 lines with >= 3 of each >= 6": (both, both >= MIN_LINES), "E5 novel share <= 0.80": (share, share <= MAX_SHARE)}
    for k, (v, p) in pre.items(): say("  ", k, "|", round(v, 3), "|", "ok" if p else "NOT MET")
    if not all(p for _, p in pre.values()): say("GATE cannot be evaluated"); return "INCONCLUSIVE", {}
    res = {y: effect(ok, y, reps=reps) for y in "RG"}
    h = [c for c in ok if c["H"] is not None]; k1 = sum(c["novel"] for c in h); hl = len({c["line"] for c in h}); h_ok = min(k1, len(h) - k1) >= HO_ARM and hl >= HO_LINES
    if h_ok: res["H"] = effect(h, "H", reps=reps)
    route = {y: e >= MIN_EFFECT and lo > 0 for y, (e, lo, hi) in res.items()}
    contra = min(res["R"][0], res["G"][0]) < 0; veto = h_ok and effect(h, "H", reps=reps, q=0.025)[2] < 0
    for y, v in res.items(): say("  route", y, "est %.3f [%.3f, %.3f]" % v, "PASS" if route[y] else "no")
    say("  holdout cases novel/rework/lines", k1, len(h) - k1, hl, "evaluated" if h_ok else "too few, not evaluated"); say("  R or G estimate below 0:", contra, "| holdout veto:", veto)
    v = "PASS" if any(route.values()) and not contra and not veto else "FAIL"; say("GATE", v); return v, res

if __name__ == "__main__":
    D = sys.argv[1] if len(sys.argv) > 1 else "/tmp/bold-5160-20261223/data"; cases, field = [], []
    for p in sorted(glob.glob(f"{D}/v*.json")):
        c, f, log = load(json.load(open(p))); cases += c; field += f; print(p.split("/")[-1], dict(log))
    json.dump(cases, open(f"{D}/cases.gate", "w"), indent=1)
    verdict, _ = decide(cases, float(np.mean(field))); ok = [c for c in cases if c["ok"]]
    print("\nreported only"); m = lambda g, y: float(np.mean([c[y] for c in g])) if g else float("nan")
    for k in (1, 0): g = [c for c in ok if c["novel"] == k]; print("  novel" if k else "  rework", len(g), "raised %.3f  gain over best %.3f  points %.2f" % (m(g, "R"), m(g, "G"), m(g, "points")))
    for y in "RG": print("  unadjusted within line", y, "%.3f [%.3f, %.3f]" % effect(ok, y, adjust=False, q=0.025), "| adjusted, 95%%: %.3f [%.3f, %.3f]" % effect(ok, y, q=0.025))
    g = [c for c in ok if c["gain_over_control"] is not None]; print("  gain over own control, adjusted, 95%%: %.3f [%.3f, %.3f]" % effect(g, "gain_over_control", q=0.025), len(g))
    for name, f in (("without each line's first 8 proposals", lambda c: c["rank"] > BLOCK), ("v0.4-v0.5", lambda c: c["gen"] < "v0.6"), ("v0.6-v0.8", lambda c: c["gen"] >= "v0.6")):
        g = [c for c in ok if f(c)]
        if len({c["novel"] for c in g}) == 2: print(" ", name, len(g), sum(c["novel"] for c in g), *("%s %.3f [%.3f, %.3f]" % (y, *effect(g, y, q=0.025)) for y in "RG"))
    for L in sorted({c["line"] for c in ok}):
        g = [c for c in ok if c["line"] == L]; a = [c for c in g if c["novel"]]; b = [c for c in g if not c["novel"]]; print("  %-40s novel %3d raised %.2f | rework %3d raised %.2f" % (L, len(a), m(a, "R"), len(b), m(b, "R")))
```

</details>
