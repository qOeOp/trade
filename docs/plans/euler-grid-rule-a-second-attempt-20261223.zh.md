# 粗到细（Euler）网格：规则 A 第二次尝试预注册（2026-12-23）

状态：**FAIL，不改**（第 14 节）。校准通过。但这个 FAIL 依赖网格点的摆法：事后换一种摆法，总体差值变为很小的正数，所以这一行还不能当作已被否定。第 1–12 节在读账本之前写定并推送（提交 0f2ec4f28）；第 12 节的脚本含第 13 节写明的一处更正。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Coarse-to-fine (Euler) grid refinement, each refinement counted in K"一行。[第一次尝试](euler-grid-rule-a-experiment-20261222.zh.md)（PR #5982）校准没过，两组没有比较过。按 [change-classes.md](../../.agents/skills/product-doctor/references/change-classes.md) 属于 S4，按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 判。只做实验：不改技能、产品代码、账本结构或收盘门槛；通过也只记录。

所有者原话：2026-12-23「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」；2026-12-22「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「B. 规则 A 重跑（class S）：N_eff（tau_int 有效独立观测数）；粗到细（Euler）网格」。

## 1. 已经看到过什么

本文不是在不知情的情况下写的。写之前已经看到：

- **第一次的拟合读数**（那份文档第 13 节）：阈值停在 1.088；事后两次搜索最好为 1.27 和 1.14。两次搜索都卡在"各线开发期均值的标准差"：账本 0.396，而各线误差相互独立时，单是抽样误差就给出 0.402–0.959。最近的向量还有一项也偏离：线内开发期标准差，账本 0.967，模拟中位 0.719。13 项账本读数的数值都看到了。
- **规则能起作用的段**：350 个调参段里 15 段大到能分两步，按第一次的归类只有 4 段两组不同，真实数目在 4 到 15 之间。
- **第一次的人造参数预览**：总体 ΔU 与 0 分不开，若干尖峰格为负。
- **本次的人造参数冒烟**：同样跑通了很小样本的比较步骤（总体 6,000 条线，每格 400 条），看到总体 ΔU +0.0006 [−0.005, +0.007]，判定函数给出 FAIL，列出的失败条款里有若干尖峰格和一个平台格。第 9 节的预测受它影响；看到之后没有改格子、δ、容差或判定。
- **两份别的实验的失败方式**：[紧缩夏普门槛](dsr-closing-gate-experiment-20261219.zh.md)第 13 节与 [N_eff](neff-rule-a-experiment-20261222.zh.md) 第 13 节都看到同一形状：线内的差别延续到留出期，线的整体水平不延续。

写本文时没有打开任何一代账本，也没有打开第一次留在 `/tmp` 的数据和拟合文件；没有拿新模型对账本读数做过任何拟合。

## 2. 两组、目标、通过规则：与第一次相同

- **现行**：`research-round` 今天的规则。一批登记的网格点全部跑完才读，批内不加点；过开发期门槛要求候选和网格邻点都过；没有规定预算怎样分粗细。模型里是一个固定的 K 点粗网格。
- **新**：先跑 K1 = max(D + 2, round(0.36 K)) 点的粗网格，其余 K2 = K − K1 点放在第一步开发期夏普最高者周围一个粗步长之内。每个点都计入 K 和有效试验数。K2 ≥ 1 才分两步。
- 收盘规则、平台检查、推荐方式、随机数两组相同。
- U = E[1{推荐}·(真实样本外夏普 − 0.5)]，P = P(推荐了真实样本外夏普 ≥ 1 的候选)，单位是一条线，δ = 0.02。
- **条款 1**（校准总体）：ΔU 的 95% 区间整体高于 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。总体上没有一条线不同时改用例外条款。
- **条款 2**（每一格）：ΔU 与 ΔP 的区间下端都 ≥ −δ。
- **判决**：全部满足 → PASS。有不满足的条款且至少一条分辨得清 → FAIL（条款 1 的 U：区间上端 < δ；其余条款：区间半宽 ≤ δ）。不满足的条款全都分辨不清，或校准关卡没过 → INCONCLUSIVE。

## 3. 模型改了什么

第一次的模型（那份文档第 3 节）照用，只改下面四处。前三处针对已知的卡点，第四处是配套。

| 改动 | 参数 | 为什么 |
|---|---|---|
| **各线共有的误差** | h ∈ [0, 1]：一条线的运行误差里有 h 的份额是整条线不变的，其余照旧随改规则逐步更新。两条线的这部分误差相关，相关矩阵**由账本直接测量并固定**，不拟合 | 各线在重叠的时段交易同一市场。两条线的夏普误差的相关，等于它们日收益的相关乘以窗口重叠 |
| **改进随水平递减** | κ ∈ [0, 1]，T ∈ [−1, 3]：改规则的平均步长是 κ·(T − 当前最好的开发期读数)，取代常数 μ。样本外只得到其中 φ_c 的份额 | Agent 总从开发期最好的运行出发。起点低的线容易提高，起点碰巧读得高的线，改动多半变差。各线的开发期水平因此靠拢，而样本外不靠拢 |
| **改坏的规则** | p_b ∈ [0, 0.5]，B ∈ [0.3, 3]：每次改规则有 p_b 的概率再减去均值为 B 的指数分布量，开发期与样本外减得一样多 | 线内差别大，且差别延续到留出期，而线的水平不延续。改坏的规则（例如交易过密、费用吃掉收益）在哪个时段都差 |
| ρ_c 的下限由 0.3 降到 0 | | 整条线不变的部分已由 h 承担 |

- 共有误差的测量（`measure.py` 的 `cross`）：每个运行的日收益在自己的窗口内标准化；线 i 与线 j 的运行误差相关 = 两线运行两两乘积在共同日期上的和 ÷ √(天数 i × 天数 j)，对运行对取平均。开发期、留出期各一个矩阵。整线误差的相关矩阵 = 该值 ÷ h，截到 ±0.95，再调成半正定、对角为 1。否决年不设线间相关。
- 如果测得的线间相关很小，这一处就帮不上忙，卡点要靠第二处解决。不为了拟合去放大它。
- **对两组的含义**：新规则若只是把开发期读数推高，第二处会让之后的改进变少，这对新规则不利；若它让真实值更好，好处照样往后传。与两步网格直接有关的参数（a、λ、φ_g）与第一次完全相同，没有为制造效应而改。

## 4. 账本说这条规则多常起作用

- 能分两步的段：350 段里 15 段（第一次测得，本次重测）。
- **归类更正**："已经局部细化"要求后来的每个点都只移动较早的点已经动过的常数，且离当时最好点不超过该常数的一个较早步长。第一次把较早没动过的常数当作步长等于整个范围，于是逐个常数轮流调的段也被归入。更正后这些段算作"规则起作用"。
- **例外条款是否适用**：第一次的归类比更正后更宽，按它也有 4 段两组不同，所以更正后至少 4 段。两组在校准总体上会在一部分线上推荐不同，**例外条款不适用**，条款 1 按原文判。只有重测出 0 段时才改用例外。
- 总体上的差别只来自有这种段的几条线，其余线两组逐条相同、差值为 0，这会把 ΔU 摊薄。规则 A 对总体只要求严格大于 0，不要求达到 δ。

## 5. 校准

**自由参数**（均匀先验，共 15 个）：m [−1, 1]，s [0.1, 1.5]，b_F [0, 3]，s_F [0, 1.5]，τ [0.05, 1.2]，φ_c [0, 1]，a [0, 1]，λ [0.05, 1.5]，φ_g [0, 1]，ρ_c [0, 1]，κ [0, 1]，T [−1, 3]，p_b [0, 0.5]，B [0.3, 3]，h [0, 1]。参数比 13 项读数多，所以接受集会是一片区域而不是一个点；它的宽度进入总体区间。

**直接测得、固定不拟合**：同第一次（各线的段、K、坐标、开发期天数、年化波动、整年否决年数、段内误差占比 n），另加上面的线间相关。

**目标与容差：第一次的 13 项，一项不改、不放宽。** 每项历史读数都要落在该向量模拟 400 份账本所得的 2.5%–97.5% 区间内。

**算法**：近似贝叶斯的序贯蒙特卡洛加 Metropolis 移动。

- 4,800 个先验向量，留最好的 800 个。阈值每代取偏差的 60% 分位，每代移动 3 轮，一半用协方差随机游走，一半用两个粒子之差（第一次只有前者，最后只剩 6 个不同向量）。每向量 100 份账本，最多 45 代。
- 降到 1 之后，用每向量 400 份账本从头再降，最多 15 代，再在阈值 1 上移动 8 轮。
- **更严的一步**：最后每个向量再用 400 份全新的账本重读一次，两次都 13 项全中才算接受。这样靠运气压线的向量不算数。

**关卡，任何一条不过就是 INCONCLUSIVE，不做比较**：

1. 至少 50 个不同的接受向量。
2. 校准世界含有要找的效应：至少 10% 的接受向量 a·√φ_g ≥ 0.1。

拟合好坏全部报告。没过时报告卡在哪一项、差多少。

## 6. 总体、格子、样本量

- **校准总体**：至少 400,000 条线，每个接受向量 × 每条账本线同样多份。区间用按向量重抽加线内正态误差的两级自助法，2,000 次。
- **格子**：与第一次相同的 108 格，每格 40,000 条线，正态 95% 区间：真实优势 m ∈ {0, 1, 2}（s = 0）× 延续份额 φ_c = φ_g ∈ {0.3, 0.9} × 年化波动 ∈ {15%, 30%} × 曲面 ∈ {平 a = 0；平台 a = 0.5、λ = 0.5；尖峰 a = 0.5、λ = 0.1} × (K, D) ∈ {(5, 1), (9, 2), (25, 2)}。每条线 10 次改规则，中间插 2 个调参段；其余参数取接受集中位。
- **功效**：检出 δ = 0.02、双侧 0.05、功效 80% 需要 n = (2.80·σ_D/δ)²；保守取 σ_D = 1，n = 19,600。每格 40,000 条，半宽 ≤ 0.0098；总体线内部分半宽约 0.003，向量之间的差别由自助法计入。实际半宽在结果中报告；半宽 > δ 时按第 2 节判，不事后加样本。

## 7. 种子与随机数

种子 202612235，每个用途用 `SeedSequence([种子, 用途, 编号…])` 或同样的列表。若为了速度改变随机数的抽法，关卡和判决以本文脚本的随机数流为准。

## 8. 只报告、不作关卡

推荐率、推荐中真实样本外夏普 ≤ 0 的比例、两组不同的线数；留出期门槛另计 250 个先前试验时的总体结果；用第一次的归类、以及 15 段全算作起作用时的总体结果。

## 9. 预测（运行前写下）

- 校准成功的把握约一半。线间标准差应当能降下来；难的是同时保住 0.967 的线内标准差和 0.5 左右的线内斜率。
- 线间日收益相关我猜平均在 0.1 上下，不足以单独解决卡点，主要靠"改进随水平递减"。
- 若校准成功：总体 |ΔU| < 0.005，上端 < δ；尖峰格里 K 越大新规则越可能有超过 δ 的损失。最可能的判决是 FAIL，由条款 2 决定。

## 10. 数据

只读。v0.4–v0.7 是公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 是 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 备份在 `/tmp` 的副本；都用第一次留在 `/tmp/euler-rule-a-20261222/` 的那份，重新抽取并与第一次的抽取比对。取每条至少有 5 个 `passed` 研究运行的线。不碰现行账本，不读凭据。

## 11. 局限（事先知道的）

- 曲面是平稳高斯场，没有"最优点多在默认值附近"这类先验。
- 逐个常数轮流调的段，现行组按固定粗网格模拟，不是按账本里逐批跟进的走法，所以可能略微高估新规则在这些段上的好处。
- 否决年与留出期的真实夏普取相同；有效试验数只算本线的试验；平台检查只看网格里已有的邻点。两组相同。
- "改进随水平递减"和"各线的开发期水平本来就相近"在这 13 项读数上可能分不开。

## 12. 脚本

目录 `/tmp/euler-rule-a2-20261223/scripts`。在仓库根目录运行：`extract.sh 账本目录 代 W/data`；`measure.py W v04 v05 v06 v07 v08`；`euler_sim.py describe W`、`fit W`、`compare W`。冒烟只用人造账本（`synth.py`、`smoke.py`、`smokefit.py`、`smokemeasure.py`）：分段的紧缩夏普下限与产品函数一致；两组共用随机数；没有网格时两组逐条相同；人造账本能被拟合到阈值 1；三处改动各自的作用方向与第 3 节所说一致（线间标准差：全部改动 0.55，去掉水平递减 1.31；线内标准差：0.99，去掉改坏的规则 0.70）。

SHA-256：

- `extract.sh`：`46175a813d5804aa07f1c997de0fca0898bccca707f915173331f38baba66598`
- `measure.py`：`65ba681df0289450b7bacfd1af914f9bb405dd53656f51103e719a7717291b04`
- `euler_sim.py`：`80ac5b18596ad35e3b8b079a4930962df709cf5367a4cbe94b71e00434944b60`
- `synth.py`：`956f49c6e8c2c59f8f5c56ae9aa64a1fa59169f6d32208313282f49df75d8672`
- `smoke.py`：`68c533c231dbaea409205e54bfef17cdfc4548e5afa6d8fcab295843fb4b4bb2`
- `smokefit.py`：`768b2ab465bd9c012c6e66bcf128c8b875dbc858c06f8137c5b1f0156058f4c5`
- `smokemeasure.py`：`a38447601db825afa01701ed16380bde3179c23b0f7abd002a58b9515ea048d7`

### extract.sh

```sh
#!/bin/zsh
# Read-only SELECTs from one ledger copy. Usage: extract.sh LEDGER_DIR GEN OUT_DIR
set -e
cd $1; G=$2; O=$3
q() { dolt sql -r csv -q "$2" > $O/$G.$1.csv }
q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end, l.created_at, (SELECT MIN(c.created_at) FROM line_close c WHERE c.line_id = l.line_id) AS closed_at FROM research_line l ORDER BY l.line_id"
q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256 AS c, t.research_registration_id AS reg, t.trade_start AS s, t.trade_end AS e FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY t.trial_id"
q ret "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY rt.trial_id, rt.ts_event_ns"
q cands "SELECT source_sha256 AS c, parent_source_sha256 AS parent, TO_BASE64(source) AS b64 FROM candidate"
```

### measure.py

```python
"""Ledger history -> W/data/history.json (tuning episodes, their coordinates, the calibration readings' inputs) and
W/data/cross.json (correlation of the runs of two lines, development and holdout).
Usage (repository root): uv run --frozen python measure.py W GEN [GEN ...]   (reads W/data/GEN.{lines,trials,ret,cands}.csv)"""
import ast, base64, csv, json, math, sys
from collections import defaultdict
from datetime import datetime, timezone
import numpy as np
from report import iteration

csv.field_size_limit(10**9)
W, GENS = sys.argv[1], sys.argv[2:]
rd = lambda g, n: list(csv.DictReader(open(f"{W}/data/{g}.{n}.csv")))
day = lambda s: datetime.fromisoformat(s.strip()[:10]).replace(tzinfo=timezone.utc)
sr = lambda x: float(np.mean(x) / np.std(x, ddof=1) * math.sqrt(365)) if len(x) > 2 and np.std(x) > 0 else None
SAME = 0.999   # an episode whose runs' mean daily-return correlation is at least this only rescales one path


class Numbers(ast.NodeTransformer):
    """The number literals of a source in tree order (docstrings dropped as rules_of drops them)."""
    def __init__(self): self.out = []
    def visit_Constant(self, n):
        if isinstance(n.value, (int, float)) and not isinstance(n.value, bool): self.out.append(float(n.value))
        elif isinstance(n.value, str) and iteration._SPELLED.fullmatch(n.value.strip()): self.out.append(float(n.value))
        return n


def numbers(src):
    tree = ast.parse(src)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body \
                and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    v = Numbers(); v.visit(tree); return v.out


def coords(vectors):
    """Tuned constants scaled to [0, 1] (log scale when all positive and max/min >= 4); collinear columns once."""
    if len({len(v) for v in vectors}) != 1: return None
    M = np.array(vectors); cols = []
    for j in range(M.shape[1]):
        x = M[:, j]
        if x.max() == x.min(): continue
        if x.min() > 0 and x.max() / x.min() >= 4: x = np.log(x)
        u = (x - x.min()) / (x.max() - x.min())
        if not any(np.allclose(u, c, atol=0.02) or np.allclose(1 - u, c, atol=0.02) for c in cols): cols.append(u)
    return np.array(cols).T if cols else np.zeros((len(vectors), 1))


def shared(runs):
    """One line's runs {day: return}, each standardized over its own window: their daily mean and the window's days."""
    z = defaultdict(float)
    for r in runs:
        v = np.array(list(r.values())); s = v.std()
        for d, q in r.items(): z[d // 86_400_000_000_000] += (q - v.mean()) / s / len(runs)
    return z, float(np.mean([len(r) for r in runs])) if runs else 1.0


def cross(lines):
    """Mean correlation of the Sharpe errors of a run of line i and one of line j: the sum of the products of their
    standardized returns on common days over sqrt(days_i days_j); days outside the overlap contribute nothing."""
    return [[1.0 if i == j else sum(a[d] * b[d] for d in a.keys() & b.keys()) / math.sqrt(na * nb) for j, (b, nb) in enumerate(lines)] for i, (a, na) in enumerate(lines)]


out, devs, holds = [], [], []
for g in GENS:
    cands = {c["c"]: c for c in rd(g, "cands")}
    src = lambda c: base64.b64decode(cands[c]["b64"])
    rules = {}
    def rule(c):
        if c not in rules:
            try: rules[c] = iteration.rules_of(src(c))
            except SyntaxError: rules[c] = c
        return rules[c]
    def core(c):
        while c in cands and cands[c]["parent"] in cands and rule(cands[c]["parent"]) == rule(c): c = cands[c]["parent"]
        return c
    ret = defaultdict(list)
    for r in rd(g, "ret"): ret[r["trial_id"]].append((int(r["ts_event_ns"]), float(r["native_return"])))
    trials = rd(g, "trials")
    for t in trials:
        a, b = day(t["s"]).timestamp() * 1e9, day(t["e"]).timestamp() * 1e9
        t["r"] = {ts: v for ts, v in sorted(ret[t["trial_id"]]) if a <= ts < b}
    for l in rd(g, "lines"):
        ds, de = day(l["dev_start"]), day(l["dev_end"])
        mine = [t for t in trials if t["line_id"] == l["line_id"]]
        latest = {}
        for t in mine:
            if t["purpose"] == "research" and len(t["r"]) >= 180 and sr(list(t["r"].values())) is not None: latest[t["c"]] = t
        first = {}
        for t in mine:
            if t["purpose"] == "research" and t["c"] in latest: first.setdefault(t["c"], t)
        runs = sorted(latest.values(), key=lambda t: int(first[t["c"]]["trial_id"]))
        if len(runs) < 5: continue
        hist = defaultdict(list)
        for t in mine:
            if t["purpose"] == "history" and t["r"]: hist[t["c"]].append(t)
        eps = defaultdict(list)
        for t in runs: eps[core(t["c"])].append(t)
        line = dict(gen=g, name=l["name"], closed=bool(l["closed_at"].strip()), dev_days=(de - ds).days, episodes=[])
        vols, nveto, held = [], 0, []
        series = []
        for ep in eps.values():
            x = coords([numbers(src(t["c"])) for t in ep]) if len(ep) > 1 else np.zeros((1, 1))
            aligned = x is not None
            if not aligned: x = np.linspace(0, 1, len(ep))[:, None]
            e = dict(x=x.round(4).tolist(), reg=[int(first[t["c"]]["reg"] or 0) for t in ep], aligned=aligned, dev=[], hold=[], veto=[])
            for t in ep:
                v = np.array(list(t["r"].values())); e["dev"].append(sr(v)); vols.append(float(np.std(v, ddof=1) * math.sqrt(365)))
                hs = [h for h in hist[t["c"]] if day(h["s"]) >= de and (day(h["e"]) - day(h["s"])).days >= 700 and (day(h["s"]) - de).days < 5]
                if hs and sr(list(hs[-1]["r"].values())[:730]) is not None: held.append(dict(list(hs[-1]["r"].items())[:730]))
                e["hold"].append(sr(list(hs[-1]["r"].values())[:730]) if hs else None)
                ys = {}
                for h in hist[t["c"]]:
                    if day(h["e"]) <= ds and 360 <= (day(h["e"]) - day(h["s"])).days <= 370 and len(h["r"]) >= 300:
                        ys[h["s"]] = float(np.prod([1 + q for q in h["r"].values()]) - 1)
                nveto = max(nveto, len(ys)); e["veto"].append(all(v >= 0 for v in ys.values()))
                series.append(t["r"])
            out_r = []
            for i in range(len(ep)):
                for j in range(i):
                    k = [d for d in ep[i]["r"] if d in ep[j]["r"]]
                    if len(k) > 30: out_r.append(float(np.corrcoef([ep[i]["r"][d] for d in k], [ep[j]["r"][d] for d in k])[0, 1]))
            e["rho"] = float(np.mean(out_r)) if out_r else None
            e["flat"] = bool(out_r) and e["rho"] >= SAME
            line["episodes"].append(e)
        ids = np.concatenate([[i] * len(e["dev"]) for i, e in enumerate(line["episodes"])])
        days = sorted(set.intersection(*[set(s) for s in series]))
        order = [t for ep in eps.values() for t in ep]
        if len(days) > 60:
            C = np.corrcoef([[t["r"][d] for d in days] for t in order])
            m = np.triu(ids[:, None] != ids[None, :], 1)
            line["rho_cross"] = float(np.nanmean(C[m])) if m.any() else None
            r2 = C[np.triu_indices(len(order), 1)] ** 2; line["msc"] = float(np.nanmean(r2 - (1 - r2) / (len(days) - 2)))
        else: line["rho_cross"], line["msc"] = None, 0.0
        line["vol"], line["n_veto"] = float(np.median(vols)), nveto
        out.append(line); devs.append(shared(series)); holds.append(shared(held))
json.dump(dict(dev=cross(devs), hold=cross(holds)), open(f"{W}/data/cross.json", "w"), indent=1)
json.dump(out, open(f"{W}/data/history.json", "w"), indent=1)
print(len(out), "lines", sum(len(e["dev"]) for l in out for e in l["episodes"]), "runs")
```

### euler_sim.py

```python
"""Rule A experiment: two-stage (coarse, then local) grid against one fixed coarse grid at an equal trial budget K.
Specification: docs/plans/euler-grid-rule-a-second-attempt-20261223.zh.md. Usage: python euler_sim.py CMD W [PROCS]
  describe W   the measured history: grids, readings, eligibility             -> W/out/describe.json
  fit W        calibration (sequential Monte Carlo onto the acceptance region) -> W/out/fit.json, fit.npz
  compare W    population and cells (refuses unless the calibration gate held) -> W/out/compare.json, *.npz
"""
import json, math, os, sys
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1"); os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import numpy as np
from statistics import NormalDist

SEED, DELTA = 202612235, 0.02
NAMES = ["m", "s", "bF", "sF", "tau", "phi_c", "a", "lam", "phi_g", "rho_c", "kap", "T", "pb", "B", "h"]
LO = np.array([-1.0, 0.1, 0.0, 0.0, 0.05, 0.0, 0.0, 0.05, 0.0, 0.0, 0.0, -1.0, 0.0, 0.3, 0.0])
HI = np.array([1.0, 1.5, 3.0, 1.5, 1.2, 1.0, 1.0, 1.5, 1.0, 1.0, 1.0, 3.0, 0.5, 3.0, 1.0])
N_PART, INIT, MAX_GEN, LAST_GEN, KEEP, MOVES, LAST_MOVES, MIN_ACC = 800, 6, 45, 15, 0.6, 3, 8, 50
R_FIT, R_LAST = 100, 400          # simulated ledgers per vector: search generations, last generation
POP_LINES, CELL_LINES, BOOT = 400000, 40000, 2000
M, S = 32, 24          # Fourier features per field; coordinates of the return sketch the pairwise correlations are read on
YEAR = 365.0
ND = NormalDist(); EG = 0.5772156649015329
PPF = np.array([0.0, 0.0] + [ND.inv_cdf(1 - 1 / n) for n in range(2, 4000)])


# ------------------------------------------------------------------ designs
@lru_cache(None)
def design(n, D):
    """n points of [0, 1]^D: evenly spaced (D = 1), a lattice (n = m^D), else a maximin design (fixed seed)."""
    if D == 1: return np.array([[0.5]]) if n == 1 else np.linspace(0, 1, n)[:, None]
    if n == 1: return np.full((1, D), 0.5)
    m = round(n ** (1 / D))
    if m ** D == n and m >= 2:
        ax = np.array([0.25, 0.75]) if m == 2 else np.linspace(0, 1, m)
        return np.stack(np.meshgrid(*[ax] * D, indexing="ij"), -1).reshape(-1, D)
    g = np.random.default_rng(1000 * n + D); best, score = None, -1
    for _ in range(4000):
        p = (np.argsort(g.random((D, n)), 1).T + 0.5) / n
        d = ((p[:, None] - p[None]) ** 2).sum(-1); d[np.diag_indices(n)] = 9
        if d.min() > score: best, score = p, d.min()
    return best


def step(n, D):
    if D == 1: return 1 / (n - 1)
    m = round(n ** (1 / D))
    if m ** D == n: return 0.5 if m == 2 else 1 / (m - 1)
    p = design(n, D); d = np.abs(p[:, None] - p[None]).max(-1); d[np.diag_indices(n)] = 9
    return float(d.min(1).mean())


def split(K, D):
    """Stage sizes of the rule: K1 = max(D + 2, round(0.36 K)) (9 of 25, as recorded), K2 = K - K1."""
    k1 = max(D + 2, round(0.36 * K)); return k1, K - k1


def refine(x1, read1, K2):
    """Stage 2 points [R, K2, D] around each line's stage-1 winner, inside one coarse step and the range."""
    R, K1, D = x1.shape; h = step(K1, D); w = read1.argmax(1); r = np.arange(R); xw = x1[r, w]
    if D == 1:
        lo, hi = np.maximum(xw[:, 0] - h, 0), np.minimum(xw[:, 0] + h, 1)
        left = np.where(w > 0, read1[r, np.maximum(w - 1, 0)], -np.inf); right = np.where(w < K1 - 1, read1[r, np.minimum(w + 1, K1 - 1)], -np.inf)
        nr = np.where(right >= left, (K2 + 1) // 2, K2 // 2); nr = np.where(w == 0, K2, np.where(w == K1 - 1, 0, nr)); nl = K2 - nr
        j = np.arange(1, K2 + 1)[None]
        rightside = xw + (hi[:, None] - xw) * j / (nr[:, None] + 1)
        jl = j - nr[:, None]
        leftside = xw - (xw - lo[:, None]) * jl / (nl[:, None] + 1)
        return np.where(j <= nr[:, None], rightside, leftside)[..., None]
    lo, hi = np.maximum(xw - h, 0), np.minimum(xw + h, 1)
    return lo[:, None] + (hi - lo)[:, None] * design(K2, D)[None]


# ------------------------------------------------------------------ one line structure, R lines
def sim(st, p, R, rng, arm, common=None):
    """R lines of structure `st` under parameters `p`. arm: 'hist' (the ledger's own coordinates, calibration),
    'cur' (eligible episodes on one fixed coarse design) or 'new' (eligible episodes in two stages). The draws do not
    depend on the arm. `common` [R, 2]: this line's persistent development and holdout errors, correlated between lines
    in the calibration; without it they are the line's own draws."""
    nv = st["n_veto"]; nn = 2 + nv + S
    se = np.concatenate([[math.sqrt(YEAR / st["dev_days"]), math.sqrt(YEAR / 730)], np.ones(nv)])
    L = p["m"] + p["s"] * rng.standard_normal(R); F = p["bF"] + p["sF"] * rng.standard_normal(R)
    inc_d, inc_o = L + F, L.copy(); inc_e = rng.standard_normal((R, nn)); ln = rng.standard_normal((R, nn)); inc_read = np.full(R, -np.inf); r = np.arange(R)
    if common is not None: ln[:, :2] = common
    hl, hs = math.sqrt(p["h"]), math.sqrt(1 - p["h"])          # line-persistent share of the error, and the rest
    T = sum(len(e["x"]) for e in st["episodes"])
    read, oos, sk, xs = np.empty((R, T, 2 + nv)), np.empty((R, T)), np.empty((R, T, S)), []
    at = 0
    for i, e in enumerate(st["episodes"]):
        K = len(e["x"]); z = rng.standard_normal((R, 3)); xi = rng.standard_normal((R, nn)); bad = (rng.random(R) < p["pb"]) * rng.exponential(size=R) * p["B"]
        if i == 0: d, o, ec = inc_d, inc_o, inc_e
        else:
            q = math.sqrt(p["phi_c"]); u = math.sqrt(1 - p["phi_c"])
            pull = p["kap"] * (p["T"] - inc_read)
            d = inc_d + pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 1]); o = inc_o + p["phi_c"] * pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 2])
            ec = p["rho_c"] * inc_e + math.sqrt(1 - p["rho_c"] ** 2) * xi
        et = hl * ln + hs * ec
        tuned = K > 1 and not e["flat"]
        split_it = tuned and e["eligible"] and arm != "hist"
        D = e["D"] if split_it or (tuned and arm != "hist" and e["eligible"]) else len(e["x"][0])
        if tuned and arm == "hist":       # exact fields at the ledger's fixed coordinates, the same kernel
            x = np.array(e["x"]); C = np.linalg.cholesky(np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)) + 1e-8 * np.eye(K))
            f = np.einsum("kj,rjf->rkf", C, rng.standard_normal((R, K, 3 + nn))); g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
            dd = d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); oo = o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2])
            ee = math.sqrt(1 - p["n"]) * et[:, None] + math.sqrt(p["n"]) * f[..., 3:]; x = np.broadcast_to(x, (R, *x.shape))
        elif tuned:
            w = rng.standard_normal((R, M, D)) / p["lam"]; A = rng.standard_normal((R, 2 * M, 3 + nn)) / math.sqrt(M)
            def at_points(x):
                ang = np.einsum("rkd,rmd->rkm", x, w); f = np.concatenate([np.cos(ang), np.sin(ang)], 2) @ A
                g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
                dd = d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); oo = o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2])
                return dd, oo, math.sqrt(1 - p["n"]) * et[:, None] + math.sqrt(p["n"]) * f[..., 3:]
            if split_it and arm == "new":
                k1, k2 = split(K, D); x1 = np.broadcast_to(design(k1, D), (R, k1, D)); one = at_points(x1)
                x2 = refine(x1, one[0] + se[0] * one[2][..., 0], k2); two = at_points(x2)
                x = np.concatenate([x1, x2], 1); dd, oo, ee = (np.concatenate(v, 1) for v in zip(one, two))
            else:
                x = np.broadcast_to(design(K, D) if split_it else np.array(e["x"]), (R, K, D)); dd, oo, ee = at_points(x)
        else:
            x = np.broadcast_to(np.array(e["x"]), (R, K, D)); dd, oo = np.repeat(d[:, None], K, 1), np.repeat(o[:, None], K, 1); ee = np.repeat(et[:, None], K, 1)
        rd = np.concatenate([dd[..., None], np.repeat(oo[..., None], 1 + nv, 2)], 2) + se * ee[..., :2 + nv]
        read[:, at:at + K], oos[:, at:at + K], sk[:, at:at + K] = rd, oo, ee[..., 2 + nv:]; xs.append(x); at += K
        b = rd[..., 0].argmax(1); better = rd[r, b, 0] > inc_read
        inc_read = np.where(better, rd[r, b, 0], inc_read); inc_d = np.where(better, dd[r, b], inc_d); inc_o = np.where(better, oo[r, b], inc_o)
        inc_e = np.where(better[:, None], ec, inc_e)
    return read, oos, sk, xs


# ------------------------------------------------------------------ the closing rule (report.closing_rule) on Sharpe readings
def floor(V, N):
    """SR0 of report.measures.deflated_sharpe_of, annualized: a deflated Sharpe >= 0.5 is exactly a Sharpe >= SR0."""
    N = np.maximum(N, 1.0); inv = np.vectorize(lambda q: ND.inv_cdf(q) if 0 < q < 1 else 0.0)
    return np.maximum(0, np.sqrt(V) * ((1 - EG) * inv(1 - 1 / N) + EG * inv(1 - 1 / (N * math.e)))) * (N > 1)


def msc(sk):
    """Mean over pairs of r^2 - (1 - r^2) / (S - 2); the squared correlations summed as |Z'Z|^2 (ones on the diagonal)."""
    z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); T = sk.shape[1]
    r2 = (((z.transpose(0, 2, 1) @ z) ** 2).sum((1, 2)) - T) / (T * (T - 1)); return r2 - (1 - r2) / (S - 2)


def near(x):
    """Each point's grid neighbours: its 2 D nearest points (adjacent points for D = 1)."""
    R, K, D = x.shape
    if K == 1: return None
    if D == 1:
        o = x[..., 0].argsort(1, kind="stable"); rank = o.argsort(1, kind="stable"); r = np.arange(R)[:, None]
        return np.stack([o[r, np.maximum(rank - 1, 0)], o[r, np.minimum(rank + 1, K - 1)]], 2)
    d = ((x[:, :, None] - x[:, None]) ** 2).sum(-1); d[:, np.arange(K), np.arange(K)] = np.inf
    return d.argsort(2, kind="stable")[:, :, :min(2 * D, K - 1)]


def recommend(read, sk, xs, vol, prior=0):
    """Index of the recommended trial per line, -1 for none: highest development Sharpe among the trials that pass the
    development gate with every grid neighbour, every whole veto year and the holdout gate."""
    R, T, _ = read.shape; dev, hold = read[..., 0], read[..., 1]; r = np.arange(R)[:, None, None]
    ms = np.clip(msc(sk), 0, 1); neff = T / (1 + (T - 1) * ms)
    dp = dev >= floor(dev.var(1, ddof=1), neff)[:, None]; plat = dp.copy(); at = 0
    for x in xs:
        K = x.shape[1]
        if K > 1: plat[:, at:at + K] &= dp[:, at:at + K][r, near(x)].all(2)
        at += K
    ok = plat & (read[..., 2:] >= vol / 2).all(2) & (hold >= floor(hold.var(1, ddof=1), np.full(R, T + prior))[:, None])
    return np.where(ok.any(1), np.where(ok, dev, -np.inf).argmax(1), -1)


def score(read, oos, sk, xs, vol, prior=0):
    k = recommend(read, sk, xs, vol, prior); th = np.where(k >= 0, oos[np.arange(len(k)), k], 0.0)
    return (k >= 0) * (th - 0.5), (k >= 0) & (th >= 1), k, th


# ------------------------------------------------------------------ calibration readings, one function for ledger and simulation
def index(hist):
    ix = dict(line=[], ep=[], hold=[], tune=[], adj=[], allp=[]); at = 0; ep = 0
    for li, l in enumerate(hist):
        for e in l["episodes"]:
            K = len(e["x"]); tuned = K > 1 and not e["flat"]
            ix["line"] += [li] * K; ix["ep"] += [ep] * K; ix["hold"] += [h is not None for h in e["hold"]]; ix["tune"] += [tuned] * K
            if tuned and K >= 3:
                nb = near(np.array(e["x"])[None])[0]
                ix["adj"] += sorted({(at + min(i, j), at + max(i, j)) for i in range(K) for j in nb[i] if i != j})
                ix["allp"] += [(at + i, at + j) for j in range(K) for i in range(j)]
            at += K; ep += 1
    ix = {k: np.array(v) for k, v in ix.items()}
    hl = [li for li, l in enumerate(hist) if (ix["hold"] & (ix["line"] == li)).sum() >= 5]; ix["holdlines"] = hl
    return ix


def within(x, y, g):
    """Pooled within-group sums of products of [R, T] arrays and the degrees of freedom."""
    G = np.unique(g); I = (g[:, None] == G[None]).astype(float); c = I.sum(0)
    mx, my = x @ I / c, y @ I / c
    return ((x - mx @ I.T) * (y - my @ I.T)).sum(1), len(g) - len(G)


def stats(dev, hold, ix):
    t = ix["tune"]; h = t & ix["hold"]; hl = np.isin(ix["line"], ix["holdlines"]) & ix["hold"]; o = {}
    o["grid_sd_dev"] = np.sqrt(np.divide(*within(dev[:, t], dev[:, t], ix["ep"][t])))
    a, df = within(hold[:, h], hold[:, h], ix["ep"][h]); o["grid_sd_hold"] = np.sqrt(a / df)
    o["grid_slope"] = within(dev[:, h], hold[:, h], ix["ep"][h])[0] / within(dev[:, h], dev[:, h], ix["ep"][h])[0]
    sq = lambda q: ((dev[:, q[:, 0]] - dev[:, q[:, 1]]) ** 2).mean(1)
    o["grid_rough"] = sq(ix["adj"]) / sq(ix["allp"])
    a, df = within(dev, dev, ix["line"]); o["line_sd_dev"] = np.sqrt(a / df)
    o["line_slope"] = within(dev[:, hl], hold[:, hl], ix["line"][hl])[0] / within(dev[:, hl], dev[:, hl], ix["line"][hl])[0]
    ls = np.unique(ix["line"]); md = np.stack([dev[:, ix["line"] == l].mean(1) for l in ls], 1)
    mh = np.stack([hold[:, hl & (ix["line"] == l)].mean(1) for l in ix["holdlines"]], 1)
    o["mean_dev"], o["sd_dev"], o["mean_hold"], o["sd_hold"] = md.mean(1), md.std(1, ddof=1), mh.mean(1), mh.std(1, ddof=1)
    pct = []
    for l in ix["holdlines"]:
        q = hl & (ix["line"] == l); d, y = dev[:, q], hold[:, q]; b = d.argmax(1); pct.append((y < y[np.arange(len(y)), b][:, None]).mean(1))
    o["best_pct"] = np.median(np.stack(pct, 1), 1)
    return o


def cross_rho(sk, eps):
    z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); I = (eps[:, None] == np.unique(eps)[None]).astype(float); c = I.sum(0)
    pairs = (len(eps) ** 2 - (c ** 2).sum()) / 2     # pairs of runs in different episodes: |sum z|^2 less each episode's own
    return ((z.sum(1) ** 2).sum(1) - ((I.T @ z) ** 2).sum((1, 2))) / 2 / pairs if pairs else np.full(len(sk), np.nan)


GATED = ["grid_sd_dev", "grid_sd_hold", "grid_slope", "grid_rough", "line_sd_dev", "line_slope", "mean_dev", "sd_dev", "mean_hold", "sd_hold",
         "best_pct", "rho_cross", "rec_lines"]


# ------------------------------------------------------------------ history
def rank(x):
    x = np.array(x); return int(np.linalg.matrix_rank(x - x.mean(0), tol=0.05)) if len(x) > 1 else 0


def refined(e, wide=False):
    """The ledger's own episode already refined locally: after earlier registrations holding at least two points, every
    later point moves only constants those earlier points varied, by at most the best one's nearest earlier spacing.
    wide: the first attempt's rule, where a constant that had not varied yet counted as spaced over its whole range."""
    x, reg, dev = np.array(e["x"]), np.array(e["reg"]), np.array(e["dev"]); regs = list(dict.fromkeys(reg.tolist()))
    for cut in range(1, len(regs)):
        early = np.isin(reg, regs[:cut])
        if early.sum() < 2: continue
        w = x[early][dev[early].argmax()]; gap = np.abs(x[early] - w); gap = np.where(gap > 1e-9, gap, np.inf).min(0)
        gap = np.where(np.isfinite(gap), gap, 1.0 if wide else 0.0)
        if (np.abs(x[~early] - w) <= gap + 1e-9).all(): return True
    return False


def load(W):
    hist = json.load(open(f"{W}/data/history.json"))
    for l in hist:
        for e in l["episodes"]:
            K = len(e["x"]); e["D"] = min(3, max(1, rank(e["x"]))); e["refined"] = K > 1 and refined(e); e["refined_wide"] = K > 1 and refined(e, True)
            e["fits"] = K > 1 and not e["flat"] and split(K, e["D"])[1] >= 1; e["eligible"] = e["fits"] and not e["refined"]
    return hist


def between(C, h):
    """Correlation matrix of the lines' persistent errors that gives runs of two lines the measured correlation C:
    C / h, clipped to +-0.95 and to a positive semidefinite matrix with unit diagonal. Returns a square root."""
    A = np.clip(np.array(C) / max(h, 1e-6), -0.95, 0.95); np.fill_diagonal(A, 1.0); w, V = np.linalg.eigh(A); X = V * np.sqrt(np.maximum(w, 0))
    return X / np.linalg.norm(X, axis=1, keepdims=True)


def historical(hist, ix):
    f = lambda k: np.array([[np.nan if v is None else v for l in hist for e in l["episodes"] for v in e[k]]], float)
    o = {k: float(v[0]) for k, v in stats(f("dev"), f("hold"), ix).items()}
    tr = [e["rho"] for l in hist for e in l["episodes"] if len(e["x"]) > 1 and not e["flat"] and e["rho"] is not None]
    o["rho_grid"] = float(np.mean(tr)); o["rho_cross"] = float(np.mean([l["rho_cross"] for l in hist if l["rho_cross"] is not None]))
    rec = []
    for li in ix["holdlines"]:           # the current closing rule on the ledger's own readings (display-only re-read)
        l = hist[li]; ep = l["episodes"]; dev = np.array([v for e in ep for v in e["dev"]]); T = len(dev)
        hold = np.array([np.nan if v is None else v for e in ep for v in e["hold"]], float); veto = np.array([v for e in ep for v in e["veto"]])
        ms = min(max(l["msc"], 0), 1); dp = dev >= floor(np.array([dev.var(ddof=1)]), np.array([T / (1 + (T - 1) * ms)]))[0]; plat = dp.copy(); at = 0
        for e in ep:
            K = len(e["x"])
            if K > 1: plat[at:at + K] &= dp[at:at + K][near(np.array(e["x"])[None])[0]].all(1)
            at += K
        ok = plat & veto & (np.nan_to_num(hold, nan=-9) >= floor(np.array([np.nanvar(hold, ddof=1)]), np.array([float(T)]))[0]); rec.append(bool(ok.any()))
    o["rec_lines"] = float(sum(rec)); return o, rec


PAIRS = {}
def kbar(hist, lam):
    """Mean kernel correlation over the tuned episodes' pairs (episodes weighted equally, as rho_grid)."""
    if id(hist) in PAIRS: d, w = PAIRS[id(hist)]; return float((w * np.exp(-d / (2 * lam ** 2))).sum())
    v = []
    for l in hist:
        for e in l["episodes"]:
            if len(e["x"]) > 1 and not e["flat"] and e["rho"] is not None:
                x = np.array(e["x"]); d = ((x[:, None] - x[None]) ** 2).sum(-1)[np.triu_indices(len(x), 1)]; v.append(d)
    PAIRS[id(hist)] = np.concatenate(v), np.concatenate([np.full(len(d), 1 / len(d) / len(v)) for d in v]); return kbar(hist, lam)


def params(v, hist, rho_grid):
    p = dict(zip(NAMES, map(float, v))); p["n"] = (1 - rho_grid) / max(1 - kbar(hist, p["lam"]), 1e-9); return p


# ------------------------------------------------------------------ calibration
def ledgers(hist, ix, p, R, rng):
    dev, hold, rho, rec = [], [], [], np.zeros(R)
    com = np.stack([rng.standard_normal((R, len(hist))) @ between(C, p["h"]).T for C in G["cross"]], 2)   # [R, lines, 2]
    for li, l in enumerate(hist):
        read, oos, sk, xs = sim(l, p, R, rng, "hist", com[:, li]); dev.append(read[..., 0]); hold.append(read[..., 1])
        eps = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])])
        if l["rho_cross"] is not None: rho.append(cross_rho(sk, eps))
        if li in ix["holdlines"]: rec += recommend(read, sk, xs, l["vol"]) >= 0
    o = stats(np.concatenate(dev, 1), np.concatenate(hold, 1), ix); o["rho_cross"] = np.nanmean(np.stack(rho, 1), 1); o["rec_lines"] = rec
    return o


G = {}
def init(W):
    x = json.load(open(f"{W}/data/cross.json")); G["cross"] = [x["dev"], x["hold"]]; G["hist"] = load(W); G["ix"] = index(G["hist"]); G["obs"] = historical(G["hist"], G["ix"])[0]


def distance(job):
    """Scaled misfit of one vector per gated reading: |history - simulated median| over the simulated 95% interval's
    half on that side; <= 1 exactly when the history lies inside the interval. Accepted: every reading <= 1."""
    key, v, R = job; p = params(v, G["hist"], G["obs"]["rho_grid"])
    if p["n"] > 1: return np.full(len(GATED), np.inf), None
    o = ledgers(G["hist"], G["ix"], p, R, np.random.default_rng([SEED, *key])); d, med = [], []
    for k in GATED:
        lo, m, hi = np.quantile(o[k], [0.025, 0.5, 0.975]); x = G["obs"][k]; med.append(m)
        d.append((x - m) / max(hi - m, 1e-9) if x >= m else (m - x) / max(m - lo, 1e-9))
    return np.array(d), np.array(med)


def fit(W, procs):
    """ABC sequential Monte Carlo with Metropolis moves (Drovandi & Pettitt 2011): uniform prior on the box, thresholds
    falling to 1, no importance weights. First on R_FIT ledgers per vector, then the same descent on R_LAST, then
    LAST_MOVES moves at threshold 1. Accepted: vectors that also hold every reading on a second, fresh set of R_LAST."""
    init(W); g = np.random.default_rng([SEED, 0]); dim = len(LO); trace = []; calls = [0]
    with ProcessPoolExecutor(procs, initializer=init, initargs=(W,)) as ex:
        def run(V, R):
            calls[0] += 1; z = list(ex.map(distance, [((calls[0], i), v, R) for i, v in enumerate(V)], chunksize=5))
            return np.array([a for a, _ in z]).reshape(-1, len(GATED)), np.array([b if b is not None else [np.nan] * len(GATED) for _, b in z]).reshape(-1, len(GATED))
        def sweep(X, D, Q, eps, moves, R):
            """Refill the particles over the threshold from those under it, then move all: half by a random walk on the
            particles' covariance, half by a scaled difference of two particles (both symmetric)."""
            good = np.flatnonzero(D.max(1) <= eps); bad = np.flatnonzero(D.max(1) > eps); pick = g.choice(good, len(bad)); X[bad], D[bad], Q[bad] = X[pick], D[pick], Q[pick]
            took = 0; n = len(X)
            for _ in range(moves):
                L = np.linalg.cholesky(2.38 ** 2 / dim * np.cov(X.T) + 1e-8 * np.eye(dim))
                walk = (g.standard_normal(X.shape) @ L.T) * g.choice([0.2, 0.5, 1.0], (n, 1))
                diff = (X[g.integers(0, n, n)] - X[g.integers(0, n, n)]) * g.choice([0.3, 0.6, 1.0], (n, 1)) + 0.01 * (HI - LO) * g.standard_normal(X.shape)
                Y = X + np.where(g.random((n, 1)) < 0.5, walk, diff); inside = np.flatnonzero(((Y >= LO) & (Y <= HI)).all(1))
                E, P = run(Y[inside], R); ok = E.max(1) <= eps; k = inside[ok]; X[k], D[k], Q[k] = Y[k], E[ok], P[ok]; took += ok.sum()
            return X, D, Q, took / (moves * n)
        def descend(X, D, Q, R, gens, stage):
            for _ in range(gens):
                eps = max(1.0, float(np.quantile(D.max(1), KEEP))); X, D, Q, took = sweep(X, D, Q, eps, MOVES, R)
                trace.append(dict(stage=stage, generation=len(trace) + 1, threshold=round(eps, 3), moved=round(float(took), 3), distinct=len(np.unique(X, axis=0)))); print(trace[-1], flush=True)
                np.savez(f"{W}/out/fit_state.npz", X=X, D=D, Q=Q)
                if eps <= 1.0: return X, D, Q, True
            return X, D, Q, False
        X = LO + (HI - LO) * g.random((INIT * N_PART, dim)); D, Q = run(X, R_FIT); np.savez(f"{W}/out/fit_prior.npz", X=X, D=D, Q=Q)
        best = np.argsort(D.max(1))[:N_PART]; X, D, Q = X[best], D[best], Q[best]
        X, D, Q, reached = descend(X, D, Q, R_FIT, MAX_GEN, "search"); D, Q = run(X, R_LAST); took = 0.0
        if reached: X, D, Q, reached = descend(X, D, Q, R_LAST, LAST_GEN, "last")
        if reached: X, D, Q, took = sweep(X, D, Q, 1.0, LAST_MOVES, R_LAST)
        D2, _ = run(X, R_LAST); keep = (D.max(1) <= 1) & (D2.max(1) <= 1) if reached else np.zeros(len(X), bool)
    A, QA = X[keep], Q[keep]; distinct = len(np.unique(A, axis=0)); obs = G["obs"]; worst = np.maximum(D, D2); top = worst.max(1).argmin()
    res = dict(trace=trace, reached=reached, last_moved=round(float(took), 3), particles=len(X), vectors=len(A), distinct=distinct, observed=obs,
               missed_first=dict(zip(GATED, (D > 1).sum(0).tolist())), missed_second=dict(zip(GATED, (D2 > 1).sum(0).tolist())), median_misfit=dict(zip(GATED, np.median(D2, 0).round(3).tolist())),
               closest=dict(misfit=float(worst[top].max()), vector=dict(zip(NAMES, X[top].round(3).tolist())), per_reading=dict(zip(GATED, worst[top].round(3).tolist())), simulated_median=dict(zip(GATED, Q[top].round(3).tolist()))))
    if distinct:
        wq = lambda x: np.quantile(x, [.1, .5, .9]).round(3).tolist()
        n = np.array([params(v, G["hist"], obs["rho_grid"])["n"] for v in A]); res["quantiles"] = {k: wq(A[:, i]) for i, k in enumerate(NAMES)}; res["quantiles"]["n"] = wq(n)
        res["simulated_median"] = {k: wq(QA[:, j]) for j, k in enumerate(GATED)}; res["real_surface_share"] = float((A[:, NAMES.index("a")] * np.sqrt(A[:, NAMES.index("phi_g")]) >= 0.1).mean())
    res["differing_episodes"] = sum(e["eligible"] for l in G["hist"] for e in l["episodes"])
    res["gate_calibrated"] = distinct >= MIN_ACC; res["gate_effect"] = bool(distinct and res["real_surface_share"] >= 0.1)
    np.savez(f"{W}/out/fit.npz", accepted=A, X=X, D=D, D2=D2, Q=Q); json.dump(res, open(f"{W}/out/fit.json", "w"), indent=1); print(json.dumps(res, indent=1))


# ------------------------------------------------------------------ comparison
def pair(job):
    """One batch of lines, both arms on the same draws: per line dU, dP, differ, and each arm's readings."""
    st, p, R, key, prior = job; out = []
    for arm in ("cur", "new"):
        read, oos, sk, xs = sim(st, p, R, np.random.default_rng(key), arm); out.append(score(read, oos, sk, xs, st["vol"], prior))
    (u0, p0, k0, t0), (u1, p1, k1, t1) = out
    return np.stack([u1 - u0, p1.astype(float) - p0, ((k0 >= 0) != (k1 >= 0)) | (t0 != t1), u0, u1, p0, p1, k0 >= 0, k1 >= 0,
                     (k0 >= 0) & (t0 <= 0), (k1 >= 0) & (t1 <= 0)], 1).astype(np.float32)


def ci(x): h = 1.96 * x.std(ddof=1) / math.sqrt(len(x)); return [float(x.mean()), float(x.mean() - h), float(x.mean() + h)]


def cells(med):
    out = {}
    for edge in (0.0, 1.0, 2.0):
        for keep in (0.3, 0.9):
            for vol in (0.15, 0.30):
                for surf, (a, lam) in dict(flat=(0.0, 0.5), plateau=(0.5, 0.5), spike=(0.5, 0.1)).items():
                    for K, D in ((5, 1), (9, 2), (25, 2)):
                        p = dict(med, m=edge, s=0.0, a=a, lam=lam, phi_c=keep, phi_g=keep)
                        one = dict(x=[[0.0]], flat=False, eligible=False, D=1); g = dict(x=[[0.0] * D] * K, flat=False, eligible=True, D=D)
                        st = dict(episodes=[one] * 4 + [g] + [one] * 4 + [g] + [one] * 2, n_veto=1, dev_days=1096, vol=vol)
                        out[f"edge={edge} keep={keep} vol={vol} {surf} K={K} D={D}"] = (st, p)
    return out


def compare(W, procs):
    f = json.load(open(f"{W}/out/fit.json")); init(W); hist = G["hist"]
    if not (f["gate_calibrated"] and f["gate_effect"]): print("calibration gate not met: INCONCLUSIVE, no comparison"); return
    A = np.load(f"{W}/out/fit.npz")["accepted"]; ps = [params(v, hist, G["obs"]["rho_grid"]) for v in A]; res = {}
    with ProcessPoolExecutor(procs) as ex:
        per = math.ceil(POP_LINES / len(ps) / len(hist))
        def population(prior, tag, acts="eligible"):
            H = [dict(l, episodes=[dict(e, eligible=e["fits"] and dict(eligible=not e["refined"], wide=not e["refined_wide"], all=True)[acts]) for e in l["episodes"]]) for l in hist]
            jobs = [(l, p, per, [SEED, 3, i, j], prior) for i, p in enumerate(ps) for j, l in enumerate(H)]
            x = np.stack(list(ex.map(pair, jobs, chunksize=8))).reshape(len(ps), len(hist) * per, -1)
            np.savez_compressed(f"{W}/out/{tag}.npz", x=x); g = np.random.default_rng([SEED, 4]); vm = x.mean(1); vs = x.std(1, ddof=1) / math.sqrt(x.shape[1])
            ii = g.integers(0, len(ps), (BOOT, len(ps))); bs = (vm[ii] + vs[ii] * g.standard_normal((*ii.shape, vm.shape[1]))).mean(1)
            q = lambda k: [float(vm[:, k].mean()), *map(float, np.quantile(bs[:, k], [0.025, 0.975]))]
            m = vm.mean(0); return dict(lines=int(x.shape[0] * x.shape[1]), dU=q(0), dP=q(1), differ=float(m[2]), U=[float(m[3]), float(m[4])], P=[float(m[5]), float(m[6])],
                        recommended=[float(m[7]), float(m[8])], recommended_oos_le_0=[float(m[9]), float(m[10])], differing_lines=int(x[..., 2].sum()))
        res["population"] = population(0, "population"); res["report_prior250"] = population(250, "population_prior250")
        res["report_first_attempt_class"] = population(0, "population_wide", "wide"); res["report_all_large_enough"] = population(0, "population_all", "all")
        med = {k: f["quantiles"][k][1] for k in [*NAMES, "n"]}; cs = cells(med); res["cell_base"] = med; B = 20
        jobs = [(st, p, CELL_LINES // B, [SEED, 5, c, b], 0) for c, (st, p) in enumerate(cs.values()) for b in range(B)]
        x = np.stack(list(ex.map(pair, jobs, chunksize=1))).reshape(len(cs), CELL_LINES, -1); np.savez_compressed(f"{W}/out/cells.npz", x=x, names=list(cs))
        res["cells"] = {n: dict(dU=ci(y[:, 0]), dP=ci(y[:, 1]), differ=float(y[:, 2].mean()), U=[float(y[:, 3].mean()), float(y[:, 4].mean())],
                                P=[float(y[:, 5].mean()), float(y[:, 6].mean())]) for n, y in zip(cs, x)}
    res.update(judge(res)); json.dump(res, open(f"{W}/out/compare.json", "w"), indent=1); print(json.dumps({k: v for k, v in res.items() if k != "cells"}, indent=1))


def judge(res):
    pop, cs = res["population"], res["cells"]; half = lambda c: (c[2] - c[1]) / 2; bad = []   # (clause, resolved)
    keeps = lambda c: c[0] >= 0 and c[1] >= -DELTA
    if pop["differing_lines"] == 0:
        if not all(keeps(c["dP"]) for c in cs.values()): bad.append(("exception: P in a cell", all(half(c["dP"]) <= DELTA for c in cs.values())))
        if not any(c["differ"] > 0 and c["dU"][1] > 0 for c in cs.values()): bad.append(("exception: no cell improves U", True))
    else:
        if not pop["dU"][1] > 0: bad.append(("rule 1: U", pop["dU"][2] < DELTA))
        if not keeps(pop["dP"]): bad.append(("rule 1: P", half(pop["dP"]) <= DELTA))
    for n, c in cs.items():
        for k in ("dU", "dP"):
            if c[k][1] < -DELTA: bad.append((f"rule 2: {k} {n}", half(c[k]) <= DELTA))
    return dict(failed_clauses=bad, verdict="PASS" if not bad else "FAIL" if any(r for _, r in bad) else "INCONCLUSIVE")


def describe(W):
    init(W); hist = G["hist"]; ix = index(hist); obs, rec = historical(hist, ix); E = [(l, e) for l in hist for e in l["episodes"]]; from_k = {}
    for _, e in E: key = f"K={len(e['x'])} D={e['D'] if len(e['x']) > 1 else 0}"; from_k[key] = from_k.get(key, 0) + 1
    win = [np.array(e["x"])[np.argmax(e["dev"])][0] for _, e in E if len(e["x"]) >= 3 and not e["flat"] and e["D"] == 1]
    res = dict(lines=[dict(gen=l["gen"], name=l["name"], closed=l["closed"], runs=sum(len(e["x"]) for e in l["episodes"]), cores=len(l["episodes"]), tuned=sum(len(e["x"]) > 1 for e in l["episodes"]),
                           flat=sum(e["flat"] for e in l["episodes"]), fits=sum(e["fits"] for e in l["episodes"]), refined=sum(e["fits"] and e["refined"] for e in l["episodes"]), refined_wide=sum(e["fits"] and e["refined_wide"] for e in l["episodes"]),
                           eligible=sum(e["eligible"] for e in l["episodes"]), dev_days=l["dev_days"], vol=round(l["vol"], 3), n_veto=l["n_veto"], rho_cross=l["rho_cross"],
                           holdouts=sum(h is not None for e in l["episodes"] for h in e["hold"])) for l in hist],
               episodes=from_k, unaligned=sum(not e["aligned"] for _, e in E), observed=obs, reread_recommends=rec, winner_position=[round(float(w), 2) for w in win],
               large_enough=[dict(line=l["name"], gen=l["gen"], K=len(e["x"]), D=e["D"], batches=len(set(e["reg"])), refined=e["refined"], refined_wide=e["refined_wide"]) for l, e in E if e["fits"]],
               lines_with_eligible=sum(any(e["eligible"] for e in l["episodes"]) for l in hist),
               cross={k: dict(zip(("min", "median", "mean", "max"), [round(float(f(np.array(C)[np.triu_indices(len(hist), 1)])), 3) if len(hist) > 1 else None for f in (np.min, np.median, np.mean, np.max)])) for k, C in zip(("dev", "hold"), G["cross"])})
    json.dump(res, open(f"{W}/out/describe.json", "w"), indent=1); print(json.dumps(res, indent=1))


if __name__ == "__main__":
    cmd, W = sys.argv[1:3]; procs = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    dict(describe=lambda: describe(W), fit=lambda: fit(W, procs), compare=lambda: compare(W, procs))[cmd]()
```

### synth.py

```python
"""A synthetic history.json for smoke tests (no ledger data): python synth.py W"""
import json, sys, numpy as np, euler_sim as S
g = np.random.default_rng(int(sys.argv[2]) if len(sys.argv) > 2 else 1); H = []
p = dict(m=0.0, s=0.7, bF=1.2, sF=0.5, tau=0.4, phi_c=0.4, a=0.4, lam=0.4, phi_g=0.5, rho_c=0.7, kap=0.4, T=1.2, pb=0.15, B=1.5, h=0.4, n=0.1)
for li in range(12):
    eps = []
    for _ in range(int(g.integers(8, 25))):
        K = int(g.choice([1, 1, 1, 2, 3, 4, 5])); D = 1 if K < 5 else int(g.integers(1, 3))
        x = S.design(K, D) if K > 1 else np.zeros((1, 1)); eps.append(dict(x=x.tolist(), reg=[1] * K, aligned=True, flat=False, eligible=False, D=D))
    l = dict(gen="syn", name=f"l{li}", closed=True, dev_days=1096, episodes=eps, vol=0.15, n_veto=1); read, oos, sk, xs = S.sim(l, p, 1, g, "hist"); at = 0
    for e in eps:
        K = len(e["x"]); e["dev"] = read[0, at:at + K, 0].tolist(); e["hold"] = read[0, at:at + K, 1].tolist() if li < 9 else [None] * K; e["veto"] = (read[0, at:at + K, 2] > .075).tolist()
        c = np.corrcoef(sk[0, at:at + K]) if K > 1 else None; xx = np.array(e["x"]); e["rho"] = float(1 - p["n"] * (1 - np.exp(-((xx[:, None] - xx[None]) ** 2).sum(-1)[np.triu_indices(K, 1)] / (2 * p["lam"] ** 2)).mean())) if K > 1 else None; at += K
    l["rho_cross"] = float(S.cross_rho(sk, np.concatenate([[i] * len(e["x"]) for i, e in enumerate(eps)]))[0]); l["msc"] = float(S.msc(sk)[0]); H.append(l)
json.dump(H, open(sys.argv[1] + "/data/history.json", "w"))

n = len(H); json.dump({k: [[1.0 if i == j else 0.15 for i in range(n)] for j in range(n)] for k in ("dev", "hold")}, open(sys.argv[1] + "/data/cross.json", "w"))
```

### smoke.py

```python
"""Smoke checks on synthetic data only: python smoke.py W"""
import sys, time, math, numpy as np, euler_sim as S
from report import measures
g = np.random.default_rng(0); W = sys.argv[1]; S.init(W); H, ix, obs = S.G["hist"], S.G["ix"], S.G["obs"]
r = g.normal(0.001, 0.01, 1096); sr = r.mean() / r.std(ddof=1)
for V, N in ((0.003, 6.3), (0.003, 40.0)):
    f = float(S.floor(np.array([V * 365]), np.array([N]))[0]) / math.sqrt(365); lo, hi = [measures.deflated_sharpe_of(f + d, 0, 3, 1096, N, V, 1.0) for d in (-1e-6, 1e-6)]
    print("floor is DSR=0.5:", round(f, 5), lo < 0.5 < hi)
for K, D in ((4, 1), (5, 1), (6, 2), (9, 2), (25, 2)):
    k1, k2 = S.split(K, D); x1 = np.broadcast_to(S.design(k1, D), (2, k1, D)); rd = np.zeros((2, k1)); rd[0, 0] = 1; rd[1, 1] = 1; rd[1, 2] = .5
    x2 = S.refine(x1, rd, k2); print(K, D, (k1, k2), "stage 2 of line 2 around", x1[1, 1].round(2), x2[1].round(2).tolist()[:9], "range ok", x2.min() >= 0, x2.max() <= 1)
truth = np.array([0.0, 0.7, 1.2, 0.5, 0.4, 0.4, 0.4, 0.4, 0.5, 0.7, 0.4, 1.2, 0.15, 1.5, 0.4])
t = time.time(); D, q = S.distance(((0,), truth, 400)); print("truth: misses", [k for k, m in zip(S.GATED, D) if m > 1], round(time.time() - t, 2), "s")
t = time.time(); [S.distance(((k,), truth, 100)) for k in range(10)]; print("search vector", round((time.time() - t) / 10, 3), "s each")
pp = S.params(truth, H, obs["rho_grid"]); st = dict(H[0], episodes=[dict(x=S.design(5, 1).tolist(), flat=False, eligible=False, D=1)])
a, b = [S.sim(st, pp, 40000, np.random.default_rng(k), arm)[0][..., 0] for k, arm in ((1, "hist"), (2, "cur"))]
print("exact and Fourier fields, mean sq difference by lag:", [[round(float(((c[:, 0] - c[:, j]) ** 2).mean()), 3) for j in range(1, 5)] for c in (a, b)])
p = S.params(truth, H, obs["rho_grid"]); one = dict(x=[[0.0]], flat=False, eligible=False, D=1)
for K, D in ((5, 1), (25, 2)):
    st = dict(episodes=[one] * 4 + [dict(x=[[0.0] * D] * K, flat=False, eligible=True, D=D)] + [one] * 3, n_veto=1, dev_days=1096, vol=.15)
    a, b = [S.sim(st, p, 3000, np.random.default_rng([1, 2]), arm) for arm in ("cur", "new")]
    print(K, D, "draws shared before the grid:", np.array_equal(a[0][:, :4], b[0][:, :4]), "marginal sd", a[0][:, 4:4 + K, 0].std().round(3), b[0][:, 4:4 + K, 0].std().round(3))
    t = time.time(); d = S.pair((st, p, 2000, [1], 0)); print("pair 2000 lines", round(time.time() - t, 2), "s, finite", np.isfinite(d).all())
no = dict(st, episodes=[one] * 6); print("no grid: arms differ on", S.pair((no, p, 2000, [1], 0))[:, 2].sum())
one_at_a_time = dict(x=[[0, .5], [.5, .5], [1, .5], [.5, 0], [.5, 1]], reg=[1, 1, 1, 2, 2], dev=[0, 1, 0, 0, 0]); local = dict(x=[[0.0], [.5], [1], [.4], [.6]], reg=[1, 1, 1, 2, 2], dev=[0, 1, 0, 0, 0])
print("classifier, one constant at a time (corrected, first attempt):", S.refined(one_at_a_time), S.refined(one_at_a_time, True), " local:", S.refined(local), S.refined(local, True))
X = S.between([[1, .2, .1], [.2, 1, 0], [.1, 0, 1]], .5); print("between-line correlations", (X @ X.T).round(3).tolist())
for name, change in (("full", {}), ("no pull", dict(kap=0.0)), ("no broken changes", dict(pb=0.0)), ("independent lines", None)):
    keep = S.G["cross"]; S.G["cross"] = [np.eye(len(H))] * 2 if change is None else keep; q = dict(p, **(change or {}))
    o = S.ledgers(H, ix, q, 2000, np.random.default_rng(9)); S.G["cross"] = keep; print(f"{name:18s}", {k: o[k].mean().round(3) for k in ("sd_dev", "sd_hold", "line_sd_dev", "line_slope", "mean_dev", "mean_hold")})
```

### smokefit.py

```python
"""Smoke fit and comparison on synthetic data, reduced sizes: python smokefit.py W"""
import sys, euler_sim as S
if __name__ == "__main__":
    S.N_PART, S.INIT, S.MOVES, S.LAST_MOVES, S.R_FIT, S.R_LAST = 100, 4, 2, 2, 50, 100; S.fit(sys.argv[1], 6)
    S.POP_LINES, S.CELL_LINES, S.BOOT = 6000, 400, 200; S.compare(sys.argv[1], 6)
```

### smokemeasure.py

```python
"""measure.py on made-up sources and returns: python smokemeasure.py W"""
import base64, csv, sys, numpy as np, datetime as dt
W = sys.argv[1]; g = np.random.default_rng(3); d0 = dt.datetime(2021, 10, 1, tzinfo=dt.timezone.utc); src = lambda a, b, r: f'"""doc 9"""\nfrom decimal import Decimal\nN = {a}\nQ = Decimal("{b}")\ndef f(x):\n    return x {r} N\n'
C = [("a", "", src(5, .1, ">")), ("b", "a", src(10, .1, ">")), ("c", "a", src(20, .1, ">")), ("d", "b", src(12, .2, ">")), ("e", "c", src(12, .2, "<")), ("f", "e", src(14, .2, "<"))]
w = lambda n, h, rows: csv.writer(open(f"{W}/data/syn.{n}.csv", "w")).writerows([h, *rows])
w("cands", ["c", "parent", "b64"], [(c, p, base64.b64encode(s.encode()).decode()) for c, p, s in C])
w("lines", ["line_id", "name", "dev_start", "dev_end", "created_at", "closed_at"], [(1, "l", "2021-10-01", "2024-10-01", "2026-01-01", "")])
T, Rr, base, tid = [], [], g.normal(0, .01, 2600), 0
for purpose, s, e in (("research", "2021-10-01", "2024-10-01"), ("history", "2020-10-01", "2021-10-01"), ("history", "2024-10-01", "2026-10-01")):
    for i, (c, _, _) in enumerate(C):
        tid += 1; a, b = (dt.datetime.fromisoformat(x + "T00:00:00+00:00") for x in (s, e)); T.append((tid, 1, purpose, c, (1 if i == 0 else 2 if i < 3 else i) if purpose == "research" else "", s + " 00:00:00", e + " 00:00:00"))
        Rr += [(tid, int((a + dt.timedelta(k)).timestamp() * 1e9), base[(a - d0).days + k + 400] + g.normal(.0005, .003)) for k in range((b - a).days)]
w("trials", ["trial_id", "line_id", "purpose", "c", "reg", "s", "e"], T); w("ret", ["trial_id", "ts_event_ns", "native_return"], Rr)
```

## 13. 账本测量与一处脚本更正（拟合之前提交）

预注册提交 `0f2ec4f28f3bca9ac01417ca00ec0f666824a061`，推送之后才读账本。五代重新抽取的 CSV 与 `history.json` 都与第一次逐字节相同：14 条线、531 个研究运行、350 段；13 项历史读数因此也与第一次相同。

- **更正**：`measure.py` 计算线间相关时没有剔除留出期收益全程不变的运行（没有交易，也没有夏普读数），留出期矩阵因此出现 NaN。现与读数用同一条件剔除。这是缺陷修复，不涉及目标、容差或模型；第 12 节的脚本与 SHA-256 是更正后的版本，预注册版本见上面的提交。
- **线间日收益相关很小**：运行层面的误差相关，开发期平均 0.051、中位 0.014、最大 0.428；留出期平均 0.023、最大 0.318。与第 9 节的猜测一致，共有误差单独解决不了卡点。
- **规则起作用的段**：能分两步的 15 段中，更正归类后 3 段已经局部细化，**12 段**两组不同，分布在 7 条线上（占 14 条线的一半）。按第一次的归类是 4 段。例外条款不适用。
- 这 12 段里没有一段是一次登记完的，都跨 2 到 12 个登记；其中 8 段里，后来的登记动了之前没动过的常数。第 11 节第二条局限因此适用于全部 12 段。

## 14. 结果：FAIL，不改

**校准通过**，这一行第一次真正比较了两组。总体上新规则没有提高 U，条款 1 不过，而且 δ = 0.02 的改进被排除；108 格里 7 格的 ΔU 下端低于 −δ，条款 2 也不过。规则不加。

### 14.1 校准

- 阈值第 21 代降到 1；最后 800 个粒子里 556 个在两次独立重读中都 13 项全中，其中 **552 个不同**（要求 50）。全部接受向量都有 a·√φ_g ≥ 0.1，两道关卡都过。
- 第一次的卡点解决了：各线开发期均值的标准差，账本 0.396，接受集的模拟中位在 0.41–0.61（10%–90% 分位），账本值仍在每个接受向量的 95% 区间之内，但都偏低。线内开发期标准差 0.967，模拟 0.80–1.01。
- 线间相关很小，所以起作用的看来主要是"改进随水平递减"（没有逐处去掉再拟合来证实）：κ 的 10% 分位是 0.317，接受集基本排除了 κ = 0。

| 读数 | 账本 | 接受集模拟中位的 10% / 50% / 90% |
|---|---|---|
| 段内开发期标准差 | 0.355 | 0.359 / 0.380 / 0.405 |
| 段内留出期标准差 | 0.411 | 0.358 / 0.378 / 0.403 |
| 段内斜率 | 0.679 | 0.443 / 0.501 / 0.572 |
| 相邻与全部点对之比 | 1.010 | 0.999 / 1.000 / 1.001 |
| 线内开发期标准差 | 0.967 | 0.795 / 0.891 / 1.014 |
| 线内斜率 | 0.512 | 0.443 / 0.582 / 0.666 |
| 各线开发期均值的均值 | 0.979 | 0.738 / 0.929 / 1.178 |
| 各线开发期均值的标准差 | 0.396 | 0.409 / 0.515 / 0.608 |
| 各线留出期均值的均值 | -0.121 | -0.613 / -0.274 / 0.136 |
| 各线留出期均值的标准差 | 0.636 | 0.816 / 0.944 / 1.064 |
| 最佳者留出期分位 | 0.616 | 0.655 / 0.709 / 0.755 |
| 跨段日收益相关 | 0.582 | 0.548 / 0.576 / 0.611 |
| 重读可推荐的线数 | 2.000 | 1.000 / 2.000 / 4.000 |

接受集参数 10% / 50% / 90%：m -0.769 / -0.35 / 0.296；s 0.213 / 0.484 / 0.801；bF 0.35 / 1.056 / 1.878；sF 0.312 / 0.862 / 1.364；tau 0.127 / 0.315 / 0.527；phi_c 0.114 / 0.328 / 0.558；a 0.398 / 0.522 / 0.636；lam 0.728 / 1.086 / 1.396；phi_g 0.744 / 0.855 / 0.962；rho_c 0.174 / 0.491 / 0.736；kap 0.317 / 0.474 / 0.684；T 0.395 / 0.904 / 1.429；pb 0.043 / 0.126 / 0.325；B 0.829 / 1.291 / 2.001；h 0.372 / 0.57 / 0.707；n 0.212 / 0.356 / 0.529。

### 14.2 比较

| 总体 | 线数 | 两组不同的线 | ΔU（新 − 现行）[95%] | ΔP [95%] |
|---|---|---|---|---|
| **校准总体** | 404,768 | 6.7% | **-0.0004 [-0.0009, +0.0001]** | **-0.0003 [-0.0007, +0.0001]** |
| 只报告：第一次的归类（4 段） | 404,768 | 2.0% | -0.0006 [-0.0009, -0.0003] | -0.0004 [-0.0007, -0.0002] |
| 只报告：15 段全算 | 404,768 | 7.2% | -0.0004 [-0.0010, +0.0001] | -0.0003 [-0.0007, +0.0002] |
| 只报告：留出期另计 250 个试验 | 404,768 | 3.9% | -0.0003 [-0.0008, +0.0002] | -0.0000 [-0.0004, +0.0003] |
| 事后：只看有这种段的 7 条线 | 202,384 | 13.4% | -0.0007 [-0.0018, +0.0003] | -0.0006 [-0.0014, +0.0003] |

- 现行组 U 0.2121、P 0.1569；推荐率两组都是 24.4%，推荐了真实样本外夏普 ≤ 0 的线都约占 1.0%。
- 条款 1：U 的区间上端 +0.0001 < δ，分辨得清；ΔP 估计 < 0，半宽 0.0004，也分辨得清。
- 条款 2：每格 40,000 条线，半宽最大 0.0063。**最差格**（真实优势 1、延续 0.3、波动 15%、平台、K = 9、D = 2）：ΔU -0.0345 [-0.0383, -0.0307]，ΔP -0.0140 [-0.0177, -0.0103]。不过的 7 格全是平台、K = 9、D = 2。

各曲面与预算（12 格平均的 ΔU；括号内为最低到最高）：

| 曲面 | K = 5, D = 1 | K = 9, D = 2 | K = 25, D = 2 |
|---|---|---|---|
| 平 | -0.0001（-0.0004 到 +0.0002）| +0.0033（-0.0000 到 +0.0062）| -0.0003（-0.0015 到 +0.0008）|
| 平台 | +0.0010（-0.0005 到 +0.0035）| -0.0209（-0.0345 到 -0.0134）| +0.0026（-0.0023 到 +0.0122）|
| 尖峰 | +0.0012（-0.0034 到 +0.0043）| +0.0052（+0.0011 到 +0.0112）| -0.0041（-0.0138 到 +0.0038）|

### 14.3 事后检查：结论依赖网格点的摆法（不改变判决）

不过的格子都集中在一种预算上，所以看了比较结果之后查了原因。预注册的 3×3 网格包含范围两端（0、0.5、1），而两步法在 K = 9 时先取 0.25 与 0.75 的 2×2，再在其周围取 5 个不碰边的点，始终到不了角上。平台曲面的最好点常在边角，于是现行组占便宜。所以这项损失看来主要来自点的覆盖范围，不是分不分两步。

把两组、两步的所有网格都拉到触及各自范围两端，其余不变，换新种子重跑总体和 36 个 K = 9 的格子（`extent.py`）：

| | 预注册的摆法 | 拉到两端 |
|---|---|---|
| 总体 ΔU | -0.0004 [-0.0009, +0.0001] | +0.0018 [+0.0012, +0.0025] |
| 总体 ΔP | -0.0003 [-0.0007, +0.0001] | +0.0011 [+0.0006, +0.0016] |
| 12 个平台、K = 9 格的 ΔU 估计 | −0.0345 到 −0.0134 | +0.0006 到 +0.0154 |
| 36 个 K = 9 格里 ΔU、ΔP 下端的最低值 | -0.0383 | -0.0042 |

- 符号翻转了：拉到两端后，总体满足条款 1，这 36 格也满足条款 2。K = 5 和 K = 25 的格子没有用这种摆法重跑，所以**不能说它会通过**。
- 这种摆法是看到结果之后才选的，不能用来改判。它说明预注册的 FAIL 有一部分来自我选的网格画法。
- 两种摆法都排除了总体上 δ = 0.02 的改进：最乐观也只有约 +0.002。规则 A 的条款 1 只要求严格大于 0，所以这么小的改进仍可能通过。
- 账本里的网格坐标按定义缩放到各自试过的最小值与最大值，所以现行组的真实网格总是触及两端。拉到两端的摆法更接近账本，这是下次采用它的理由。

### 14.4 对预测的核对

- 说中：校准能成（事先估一半）、线间相关约 0.1 以下且不足以单独解决卡点、总体 |ΔU| < 0.005 且上端 < δ、判决 FAIL。
- 没说中：以为损失会在尖峰格、K 越大越明显。实际尖峰格最低的估计为 -0.0138，没有一格不过；不过的全是平台、K = 9。

### 14.5 局限

- 参数（15 个）多于读数（13 项）；接受集很宽，"改进随水平递减"只是与账本相容，没有被单独证实。它是看过第一次的读数之后选的结构。
- 若干读数的账本值虽在区间内，但偏向一侧：各线开发期、留出期均值的标准差都低于模拟中位，段内斜率高于模拟中位。
- 12 段全都跨多个登记，现行组却按一次跑完的固定粗网格模拟；其余见第 11 节。
- 第 14.3 节只看了一种替代摆法。

### 14.6 下一步

若继续，写新的预注册，只改一处：两组网格都触及范围两端，理由是账本坐标的定义。其余照旧：校准模型、目标、108 格、δ、通过规则。校准不读网格画法，552 个接受向量可以原样沿用；比较用新种子。必须写明已经看过第 14.3 节的总体与 K = 9 结果。更有说服力的是同时加一个按账本逐批跟进方式走的现行组。即使通过，预期收益也只有每条线约 0.002 的 U，是否值得写进技能由所有者决定。

原始输出：`/tmp/euler-rule-a2-20261223/`（`data/` 抽取与线间相关，`out/fit.json`、`fit.npz`、`fit.log` 拟合，`out/compare.json`、`population*.npz`、`cells.npz` 逐条线结果，`out/extent.json` 事后检查，`scripts/` 脚本）。临时目录会被清理，脚本全文在本文。

### 14.7 事后脚本 extent.py（不在预注册内）

SHA-256 `0bcd5b885ca049a57d3b4ad717fd4615a29bc5b19e93a04649070525cbbed0bd`。

```python
"""POST HOC, reported only: is the plateau K=9 loss the two stages, or the designs' reach? Every design (both arms, both stages)
is stretched to touch the ends of its range; everything else as registered, fresh seeds. Also splits the registered population by
lines with and without an episode the rule changes. Usage: python extent.py W [PROCS]  -> W/out/extent.json"""
import json, math, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, euler_sim as S

registered = S.design
def stretched(n, D):
    x = np.array(registered(n, D), float)
    return x if n == 1 else (x - x.min(0)) / (x.max(0) - x.min(0))
if "--registered" not in sys.argv: S.design = stretched
def pair(job): return S.pair(job)

if __name__ == "__main__":
    W = sys.argv[1]; S.init(W); H = S.G["hist"]; A = np.load(f"{W}/out/fit.npz")["accepted"]; ps = [S.params(v, H, S.G["obs"]["rho_grid"]) for v in A]
    per = math.ceil(S.POP_LINES / len(ps) / len(H)); med = json.load(open(f"{W}/out/compare.json"))["cell_base"]; res = {}
    acts = np.repeat([any(e["eligible"] for e in l["episodes"]) for l in H], per); g = np.random.default_rng([S.SEED, 91])
    def summary(x):
        o = {}
        for k, n in ((0, "dU"), (1, "dP")):
            vm, vs = x[..., k].mean(1), x[..., k].std(1, ddof=1) / math.sqrt(x.shape[1]); i = g.integers(0, len(vm), (S.BOOT, len(vm)))
            o[n] = [float(vm.mean()), *map(float, np.quantile((vm[i] + vs[i] * g.standard_normal(i.shape)).mean(1), [.025, .975]))]
        return dict(o, lines=int(x.shape[0] * x.shape[1]), differ=float(x[..., 2].mean()))
    x = np.load(f"{W}/out/population.npz")["x"]; res["registered_lines_with_episode"] = summary(x[:, acts]); res["registered_lines_without"] = summary(x[:, ~acts])
    with ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 6) as ex:
        x = np.stack(list(ex.map(pair, [(l, p, per, [S.SEED, 92, i, j], 0) for i, p in enumerate(ps) for j, l in enumerate(H)], chunksize=16))).reshape(len(ps), len(H) * per, -1)
        res["stretched_population"] = summary(x); res["stretched_lines_with_episode"] = summary(x[:, acts])
        cs = {n: c for n, c in S.cells(med).items() if "K=9" in n}; B = 10
        x = np.stack(list(ex.map(pair, [(st, p, S.CELL_LINES // B, [S.SEED, 93, c, b], 0) for c, (st, p) in enumerate(cs.values()) for b in range(B)]))).reshape(len(cs), S.CELL_LINES, -1)
        res["stretched_cells"] = {n: dict(dU=S.ci(y[:, 0]), dP=S.ci(y[:, 1])) for n, y in zip(cs, x)}
    json.dump(res, open(f"{W}/out/extent.json", "w"), indent=1)
    for k, v in res.items():
        if k != "stretched_cells": print(k, json.dumps(v))
    for n, c in res["stretched_cells"].items(): print(n, np.round(c["dU"], 4).tolist(), np.round(c["dP"], 4).tolist())
```
