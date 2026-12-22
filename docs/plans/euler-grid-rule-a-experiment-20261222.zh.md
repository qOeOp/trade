# 粗到细（Euler）网格：规则 A 校准模拟预注册（2026-12-22）

状态：**INCONCLUSIVE，不改**（校准关卡没过，没有做两组比较，见第 13 节）。第 1–12 节在读任何账本数据之前写定并推送（提交 829025467）。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Coarse-to-fine (Euler) grid refinement, each refinement counted in K"一行。2026-12-13 的实验 8（[记录](https://github.com/qOeOp/trade/issues/5352#issuecomment-7668891276)）判为通过，但它的通过规则写在规则 A 之前。按 [change-classes.md](../../.agents/skills/product-doctor/references/change-classes.md)，这一条属于 S4，要按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 重做。只做实验：不改技能、产品代码、账本结构或收盘门槛；即使通过也只记录，是否采用由所有者决定。

所有者原话（2026-12-22）：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」；当天的派发：「B. 规则 A 重跑（class S）：N_eff（tau_int 有效独立观测数）；粗到细（Euler）网格」。

## 1. 两组

- **现行**：`research-round` 今天的规则。一批登记的网格点先全部跑完再读，批内不加点；过开发期门槛要求候选和它的网格邻点都过。没有任何一句规定预算怎样分到粗、细两步。所以现行组把一个调参段的 K 个点放在一个固定的粗网格上。
- **新**：同样的 K 个点分两步。先跑 K1 个点的粗网格，再把其余 K2 = K − K1 个点放在第一步开发期夏普最高者周围一个粗步长之内（不出原范围）。每个点都计入 K，也计入有效试验数。
  - K1 = max(D + 2, round(0.36 K))，D 是调的常数个数。这在 K = 25、D = 2 时就是实验 8 的 9 + 16。
  - K2 ≥ 1 才能分两步：D = 1 要 K ≥ 4，D = 2 要 K ≥ 5，D = 3 要 K ≥ 6。更小的网格两组相同。
- 两组的收盘规则、平台规则、推荐方式完全相同，用同一串随机数。

**规则作用在哪里**：只改变调参段里试哪些点。它经三条路影响一条线推荐什么：（1）段内胜者离真实最优点更近，或者更贴合噪声；（2）胜者是下一次改规则的起点，好坏都往后传；（3）细步的邻点彼此更像，所以平台检查、有效试验数和夏普方差都会变，门槛随之变松或变紧。模型三条都含。

## 2. 目标与通过规则

U、P、规则 A、两组完全相同时的例外、"功效不足即不定"：全部按 experiment-acceptance.md 原文。

- U = E[1{推荐}·(真实样本外夏普 − 0.5)]，P = P(推荐了真实样本外夏普 ≥ 1 的候选)。单位是一条线。δ = 0.02。
- 条款 1（校准总体）：ΔU 的 95% 区间整体高于 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。校准总体上没有一条线不同时，改用例外条款。
- 条款 2（每一格）：ΔU 与 ΔP 的区间下端都 ≥ −δ。
- 判决：
  - 全部满足 → **PASS**。
  - 有不满足的条款，且其中至少一条是分辨得清的 → **FAIL**。"分辨得清"：条款 1 的 U，区间上端 < δ（δ 的改进被排除）；其余条款，区间半宽 ≤ δ。
  - 不满足的条款全都分辨不清 → **INCONCLUSIVE**。

## 3. 模型

一条线按账本里实际的调参段顺序走。一"段"是同一个核心（只差数字，`report.iteration.rules_of` 相同）的全部研究运行；只有一个点的段就是一次改规则。

- **线**：真实样本外夏普起点 L ~ N(m, s²)；开发期另加只在开发期出现的整线拟合 F ~ N(b_F, s_F²)。
- **改规则**：从本线至今开发期夏普最高的运行出发。开发期与样本外真实夏普各加 μ + τ·z，其中 φ_c 的份额是两边共有的，其余各自独立。1 − φ_c 就是衰减。
- **参数曲面**：段内坐标 x ∈ [0, 1]^D。真实夏普加上 a·f(x)，f 是平方指数核的高斯场，长度尺度 λ（占调参范围的比例；大是平台，小是尖峰）。φ_g 的份额是开发期与样本外共有的，其余各自独立。
- **读数**：真实夏普 + 抽样误差。误差的标准差是 √(365/天数)：开发期用该线实测天数，留出期 730 天，每个整年否决年 365 天。同一段内的误差也是同一长度尺度的场，占比 n，所以相近参数的误差相近；改规则后误差以 ρ_c 延续。留出期、否决年各有独立的误差，真实夏普相同。
- **两两相关**：每个运行带 24 个独立坐标的日收益代表，按产品公式算两两相关平方的均值和有效试验数。
- **收盘规则**：`report/closing_rule.py` 现行门槛。紧缩夏普 ≥ 0.5 恰好等于夏普 ≥ SR0，所以直接比较夏普。
  - 开发期：夏普 ≥ SR0(有效试验数，本线夏普方差)，候选与它的网格邻点（一维为左右相邻点，多维为最近的 2D 个点）都要过。
  - 否决年：每个整年年化 ≥ 0，即该年夏普 ≥ σ/2。
  - 留出期：夏普 ≥ SR0(参与者数，留出期夏普方差)。
- **推荐**：全部过关者中开发期夏普最高的一个；没有就不推荐。

## 4. 账本测量（预注册推送之后才读）

数据只读：v0.4–v0.7 取自公开 DoltHub `vincent/trade-research` 浅克隆，v0.8 取自 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的备份在 `/tmp` 恢复的副本。各代列名若与 v0.8 不同，只改 `extract.sh` 的列名并在结果中写明。取每条至少有 5 个 `passed` 研究运行的线。

**直接测得、固定不拟合**：每条线的段数、每段的 K 与坐标、开发期天数、年化波动、整年否决年数，以及：

- **多常用网格调参**：K ≥ 2 的段数、D、能分两步的段数。
- **已经在局部细化的段**：较早的登记已有至少两个点，而之后的点全落在当时最好点的一个步长之内。这些段两组相同，因为 Agent 已经那样做了。其余能分两步的段是"规则起作用的段"。
- **只缩放的段**：段内两两日收益相关均值 ≥ 0.999，曲面是平的，两组相同。
- **段内误差占比 n**：由段内日收益相关均值与 λ 解出，n > 1 的向量不接受。

坐标是源码里变动的数字，缩放到 [0, 1]（全为正且最大/最小 ≥ 4 时取对数），共线的只算一个。

## 5. 校准

**自由参数（均匀先验）**：m [−1, 1]，s [0.1, 1.5]，b_F [0, 3]，s_F [0, 1.5]，τ [0.05, 1.2]，μ [−0.8, 0.1]，φ_c [0, 1]，a [0, 1]，λ [0.05, 1.5]，φ_g [0, 1]，ρ_c [0.3, 1]。

**目标与容差**：下面 13 项历史读数，每一项都要落在该向量模拟 400 份同结构账本所得的 2.5%–97.5% 区间内。这样容差就是账本自身的抽样误差，拟合中不放宽。

| 读数 | 主要约束 |
|---|---|
| 段内开发期夏普标准差、段内留出期夏普标准差 | a、n |
| 段内留出期对开发期夏普的斜率 | φ_g：曲面有多少是真的 |
| 相邻点与全部点对的开发期夏普均方差之比 | λ：曲面有多像平台 |
| 线内开发期夏普标准差、线内斜率 | τ、μ、φ_c |
| 各线开发期夏普均值的均值与标准差 | b_F、s_F |
| 各线留出期夏普均值的均值与标准差 | m、s |
| 开发期最佳者在本线留出期的分位（中位） | φ_c、φ_g |
| 跨段日收益相关均值 | ρ_c |
| 按现行收盘规则重读，有候选可推荐的线数 | 推荐率 |

留出期读数只用至少有 5 个留出期运行的线。最后一项只为校准，不对旧线翻案。

**算法**：近似贝叶斯的序贯蒙特卡洛加 Metropolis 移动（Drovandi 与 Pettitt 2011）。600 个向量，阈值逐代降到 1（即 13 项全部落入区间），搜索时每向量 100 份账本，最多 30 代；到 1 之后改用每向量 400 份账本再移动 8 轮。结果是均匀先验限制在接受区域上的样本。

**关卡，任何一条不过就判 INCONCLUSIVE，不做比较**：

1. 阈值降到 1，并且最后有至少 50 个不同的接受向量。
2. 校准世界含有要找的效应：至少 10% 的接受向量，其真实可延续的曲面幅度 a·√φ_g ≥ 0.1。
3. 若账本里没有一个"规则起作用的段"，两组在校准总体上必然相同，按例外条款由格子判；不为制造效应而改校准。

拟合好坏全部报告：每项历史值与模拟中位、各参数 10%/50%/90% 分位。

## 6. 总体与格子

- **校准总体**：至少 400,000 条线。每个接受向量 × 每条账本线的结构，同样多份。区间用按向量重抽加线内正态误差的两级自助法，2,000 次。
- **格子**：108 格，每格 40,000 条线，正态 95% 区间。
  - 真实优势 m ∈ {0, 1, 2}（s = 0）；
  - 衰减：延续份额 φ_c = φ_g ∈ {0.3, 0.9}；
  - 年化波动 ∈ {15%, 30%}；
  - 曲面 ∈ {平：a = 0；平台：a = 0.5、λ = 0.5；尖峰：a = 0.5、λ = 0.1}；
  - 预算 (K, D) ∈ {(5, 1), (9, 2), (25, 2)}，最后一个是实验 8 的配置。
  - 每条线 10 次改规则，中间插 2 个调参段；开发期 1,096 天，1 个整年否决年；其余参数取接受集中位。

## 7. 样本量与功效

- 检出 δ = 0.02、双侧 0.05、功效 80%：n = (2.80·σ_D/δ)²。σ_D 是一条线差值的标准差。|ΔU| 只在两组推荐不同的线上非零，一般不超过 2，保守取 σ_D = 1，n = 19,600；ΔP 每条线在 {−1, 0, 1}，σ_D ≤ 1，同样是 19,600。
- 每格 40,000 条，半宽 ≤ 0.0098。总体 400,000 条，线内部分半宽约 0.003；向量之间的差别由自助法计入。都够得到，所以不会因样本小而不定；会不定的只有校准关卡。
- 实际半宽在结果中报告。半宽 > δ 时按第 2 节判，不事后加样本。

## 8. 种子与只报告的读数

- 种子 202612228。每个用途用 `SeedSequence([种子, 用途, 编号…])`。
- 只报告、不作关卡：推荐率、推荐中真实样本外夏普 ≤ 0 的比例、两组不同的线数，以及留出期门槛另计 250 个先前试验时的总体结果。

## 9. 预测（运行前写下）

- 公开的数字是 428 个登记、566 个研究试验，平均每个登记约 1.3 个点。所以能分两步的网格很少，校准总体上两组只在少数线上不同，ΔU 大约在 ±0.005 之内，很可能分辨得出"不到 δ"。
- 平台格里 ΔU 应为正；尖峰格里粗步容易错过峰，细步又全押在一处，ΔU 可能为负并超过 δ，K 越大越明显。
- 最可能的结论是 FAIL，其次是校准不过而 INCONCLUSIVE。

## 10. 预注册之前做过什么

- 只读了规则、文档、公开评论、产品代码和账本表结构；上面引用的历史数字都来自已合并的文档。没有打开任何一代账本。
- 脚本只在人造账本（`synth.py`、`smokemeasure.py`）上冒烟：SR0 与产品函数一致；两种随机场写法的协方差一致；没有网格时两组逐条相同；人造账本能被拟合到阈值 1。
- 冒烟时也用很小的样本跑通了比较步骤，看到了人造参数下的结果：总体 ΔU 与 0 分不开，若干尖峰格为负。第 9 节的预测受此影响。看到之后没有改模型、格子、容差或判定。

## 11. 局限（事先知道的）

- 曲面是平稳高斯场，没有"最优点多在默认值附近"这类先验。
- 否决年与留出期的真实夏普取相同。
- 有效试验数只算本线的试验；产品会跨线合并。
- 平台检查只看网格里已有的邻点；边界上的候选少一个邻点也算过。两组相同。

## 12. 脚本

目录 `/tmp/euler-rule-a-20261222/scripts`。SHA-256：

- `extract.sh`：`46175a813d5804aa07f1c997de0fca0898bccca707f915173331f38baba66598`
- `measure.py`：`c84c84fcd9471970c0ecce8ccfb16eec1e423d77699253cb955f3103815dbfa3`
- `euler_sim.py`：`14c6b6453b43f2a92e6bee232979d013d98563c34cfa0fec3e38017d94d7098b`
- `synth.py`：`1aae5daec63fc06717025eb5803807defdd0793a2a51da4988e7262b3fe65758`
- `smoke.py`：`d64a75808cb9f909dc4e5db806226691108597eeb22be77634e3974d8e472541`
- `smokefit.py`：`76515a4ba92184b509885525339092415b49d09d0aac596bf175edf84c9b2b3d`
- `smokemeasure.py`：`a38447601db825afa01701ed16380bde3179c23b0f7abd002a58b9515ea048d7`

运行：`extract.sh 账本目录 代 W/data`；在仓库根目录 `measure.py W v04 v05 v06 v07 v08`；`euler_sim.py describe W`、`fit W`、`compare W`。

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
"""Ledger history -> W/data/history.json: tuning episodes, their coordinates and the calibration readings' inputs.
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


out = []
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
        vols, nveto = [], 0
        series = []
        for ep in eps.values():
            x = coords([numbers(src(t["c"])) for t in ep]) if len(ep) > 1 else np.zeros((1, 1))
            aligned = x is not None
            if not aligned: x = np.linspace(0, 1, len(ep))[:, None]
            e = dict(x=x.round(4).tolist(), reg=[int(first[t["c"]]["reg"] or 0) for t in ep], aligned=aligned, dev=[], hold=[], veto=[])
            for t in ep:
                v = np.array(list(t["r"].values())); e["dev"].append(sr(v)); vols.append(float(np.std(v, ddof=1) * math.sqrt(365)))
                hs = [h for h in hist[t["c"]] if day(h["s"]) >= de and (day(h["e"]) - day(h["s"])).days >= 700 and (day(h["s"]) - de).days < 5]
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
        out.append(line)
json.dump(out, open(f"{W}/data/history.json", "w"), indent=1)
print(len(out), "lines", sum(len(e["dev"]) for l in out for e in l["episodes"]), "runs")
```

### euler_sim.py

```python
"""Rule A experiment: two-stage (coarse, then local) grid against one fixed coarse grid at an equal trial budget K.
Specification: docs/plans/euler-grid-rule-a-experiment-20261222.zh.md. Usage: python euler_sim.py CMD W [PROCS]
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

SEED, DELTA = 202612228, 0.02
NAMES = ["m", "s", "bF", "sF", "tau", "mu", "phi_c", "a", "lam", "phi_g", "rho_c"]
LO = np.array([-1.0, 0.1, 0.0, 0.0, 0.05, -0.8, 0.0, 0.0, 0.05, 0.0, 0.3])
HI = np.array([1.0, 1.5, 3.0, 1.5, 1.2, 0.1, 1.0, 1.0, 1.5, 1.0, 1.0])
N_PART, MAX_GEN, KEEP, MOVES, LAST_MOVES, MIN_ACC = 600, 30, 0.5, 2, 8, 50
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
def sim(st, p, R, rng, arm):
    """R lines of structure `st` under parameters `p`. arm: 'hist' (the ledger's own coordinates, calibration),
    'cur' (eligible episodes on one fixed coarse design) or 'new' (eligible episodes in two stages). The draws do not
    depend on the arm."""
    nv = st["n_veto"]; nn = 2 + nv + S
    se = np.concatenate([[math.sqrt(YEAR / st["dev_days"]), math.sqrt(YEAR / 730)], np.ones(nv)])
    L = p["m"] + p["s"] * rng.standard_normal(R); F = p["bF"] + p["sF"] * rng.standard_normal(R)
    inc_d, inc_o = L + F, L.copy(); inc_e = rng.standard_normal((R, nn)); inc_read = np.full(R, -np.inf); r = np.arange(R)
    T = sum(len(e["x"]) for e in st["episodes"])
    read, oos, sk, xs = np.empty((R, T, 2 + nv)), np.empty((R, T)), np.empty((R, T, S)), []
    at = 0
    for i, e in enumerate(st["episodes"]):
        K = len(e["x"]); z = rng.standard_normal((R, 3)); xi = rng.standard_normal((R, nn))
        if i == 0: d, o, ec = inc_d, inc_o, inc_e
        else:
            q = math.sqrt(p["phi_c"]); u = math.sqrt(1 - p["phi_c"])
            d = inc_d + p["mu"] + p["tau"] * (q * z[:, 0] + u * z[:, 1]); o = inc_o + p["mu"] + p["tau"] * (q * z[:, 0] + u * z[:, 2])
            ec = p["rho_c"] * inc_e + math.sqrt(1 - p["rho_c"] ** 2) * xi
        tuned = K > 1 and not e["flat"]
        split_it = tuned and e["eligible"] and arm != "hist"
        D = e["D"] if split_it or (tuned and arm != "hist" and e["eligible"]) else len(e["x"][0])
        if tuned and arm == "hist":       # exact fields at the ledger's fixed coordinates, the same kernel
            x = np.array(e["x"]); C = np.linalg.cholesky(np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)) + 1e-8 * np.eye(K))
            f = np.einsum("kj,rjf->rkf", C, rng.standard_normal((R, K, 3 + nn))); g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
            dd = d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); oo = o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2])
            ee = math.sqrt(1 - p["n"]) * ec[:, None] + math.sqrt(p["n"]) * f[..., 3:]; x = np.broadcast_to(x, (R, *x.shape))
        elif tuned:
            w = rng.standard_normal((R, M, D)) / p["lam"]; A = rng.standard_normal((R, 2 * M, 3 + nn)) / math.sqrt(M)
            def at_points(x):
                ang = np.einsum("rkd,rmd->rkm", x, w); f = np.concatenate([np.cos(ang), np.sin(ang)], 2) @ A
                g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
                dd = d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); oo = o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2])
                return dd, oo, math.sqrt(1 - p["n"]) * ec[:, None] + math.sqrt(p["n"]) * f[..., 3:]
            if split_it and arm == "new":
                k1, k2 = split(K, D); x1 = np.broadcast_to(design(k1, D), (R, k1, D)); one = at_points(x1)
                x2 = refine(x1, one[0] + se[0] * one[2][..., 0], k2); two = at_points(x2)
                x = np.concatenate([x1, x2], 1); dd, oo, ee = (np.concatenate(v, 1) for v in zip(one, two))
            else:
                x = np.broadcast_to(design(K, D) if split_it else np.array(e["x"]), (R, K, D)); dd, oo, ee = at_points(x)
        else:
            x = np.broadcast_to(np.array(e["x"]), (R, K, D)); dd, oo = np.repeat(d[:, None], K, 1), np.repeat(o[:, None], K, 1); ee = np.repeat(ec[:, None], K, 1)
        rd = np.concatenate([dd[..., None], np.repeat(oo[..., None], 1 + nv, 2)], 2) + se * ee[..., :2 + nv]
        read[:, at:at + K], oos[:, at:at + K], sk[:, at:at + K] = rd, oo, ee[..., 2 + nv:]; xs.append(x); at += K
        b = rd[..., 0].argmax(1); better = rd[r, b, 0] > inc_read
        inc_read = np.where(better, rd[r, b, 0], inc_read); inc_d = np.where(better, dd[r, b], inc_d); inc_o = np.where(better, oo[r, b], inc_o)
        inc_e = np.where(better[:, None], ee[r, b], inc_e)
    return read, oos, sk, xs


# ------------------------------------------------------------------ the closing rule (report.closing_rule) on Sharpe readings
def floor(V, N):
    """SR0 of report.measures.deflated_sharpe_of, annualized: a deflated Sharpe >= 0.5 is exactly a Sharpe >= SR0."""
    N = np.maximum(N, 1.0); inv = np.vectorize(lambda q: ND.inv_cdf(q) if 0 < q < 1 else 0.0)
    return np.maximum(0, np.sqrt(V) * ((1 - EG) * inv(1 - 1 / N) + EG * inv(1 - 1 / (N * math.e)))) * (N > 1)


def msc(sk):
    z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); C = z @ z.transpose(0, 2, 1)
    iu = np.triu_indices(sk.shape[1], 1); r2 = C[:, iu[0], iu[1]] ** 2
    return (r2 - (1 - r2) / (S - 2)).mean(1)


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
    z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); C = z @ z.transpose(0, 2, 1)
    m = np.triu(eps[:, None] != eps[None], 1); return C[:, m].mean(1) if m.any() else np.full(len(sk), np.nan)


GATED = ["grid_sd_dev", "grid_sd_hold", "grid_slope", "grid_rough", "line_sd_dev", "line_slope", "mean_dev", "sd_dev", "mean_hold", "sd_hold",
         "best_pct", "rho_cross", "rec_lines"]


# ------------------------------------------------------------------ history
def rank(x):
    x = np.array(x); return int(np.linalg.matrix_rank(x - x.mean(0), tol=0.05)) if len(x) > 1 else 0


def refined(e):
    """The ledger's own episode already refined locally: after earlier registrations holding at least two points, every
    later point lies within one step (the winner's nearest earlier spacing, per constant that varied) of the best so far."""
    x, reg, dev = np.array(e["x"]), np.array(e["reg"]), np.array(e["dev"]); regs = list(dict.fromkeys(reg.tolist()))
    for cut in range(1, len(regs)):
        early = np.isin(reg, regs[:cut])
        if early.sum() < 2: continue
        w = x[early][dev[early].argmax()]; gap = np.abs(x[early] - w); gap = np.where(gap > 1e-9, gap, np.inf).min(0)
        gap = np.where(np.isfinite(gap), gap, 1.0)
        if (np.abs(x[~early] - w) <= gap + 1e-9).all(): return True
    return False


def load(W):
    hist = json.load(open(f"{W}/data/history.json"))
    for l in hist:
        for e in l["episodes"]:
            K = len(e["x"]); e["D"] = min(3, max(1, rank(e["x"]))); e["refined"] = K > 1 and refined(e)
            e["fits"] = K > 1 and not e["flat"] and split(K, e["D"])[1] >= 1; e["eligible"] = e["fits"] and not e["refined"]
    return hist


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


def kbar(hist, lam):
    """Mean kernel correlation over the tuned episodes' pairs (episodes weighted equally, as rho_grid)."""
    v = []
    for l in hist:
        for e in l["episodes"]:
            if len(e["x"]) > 1 and not e["flat"] and e["rho"] is not None:
                x = np.array(e["x"]); d = ((x[:, None] - x[None]) ** 2).sum(-1)[np.triu_indices(len(x), 1)]; v.append(np.exp(-d / (2 * lam ** 2)).mean())
    return float(np.mean(v))


def params(v, hist, rho_grid):
    p = dict(zip(NAMES, map(float, v))); p["n"] = (1 - rho_grid) / max(1 - kbar(hist, p["lam"]), 1e-9); return p


# ------------------------------------------------------------------ calibration
def ledgers(hist, ix, p, R, rng):
    dev, hold, rho, rec = [], [], [], np.zeros(R)
    for li, l in enumerate(hist):
        read, oos, sk, xs = sim(l, p, R, rng, "hist"); dev.append(read[..., 0]); hold.append(read[..., 1])
        eps = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])])
        if l["rho_cross"] is not None: rho.append(cross_rho(sk, eps))
        if li in ix["holdlines"]: rec += recommend(read, sk, xs, l["vol"]) >= 0
    o = stats(np.concatenate(dev, 1), np.concatenate(hold, 1), ix); o["rho_cross"] = np.nanmean(np.stack(rho, 1), 1); o["rec_lines"] = rec
    return o


G = {}
def init(W):
    G["hist"] = load(W); G["ix"] = index(G["hist"]); G["obs"] = historical(G["hist"], G["ix"])[0]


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
    falling to 1, no importance weights. The last stage (threshold 1, R_LAST ledgers) is the calibrated population."""
    init(W); g = np.random.default_rng([SEED, 0]); dim = len(LO); trace = []; calls = [0]
    with ProcessPoolExecutor(procs, initializer=init, initargs=(W,)) as ex:
        def run(V, R):
            calls[0] += 1; z = list(ex.map(distance, [((calls[0], i), v, R) for i, v in enumerate(V)], chunksize=5))
            return np.array([a for a, _ in z]), np.array([b if b is not None else [np.nan] * len(GATED) for _, b in z])
        def sweep(X, D, Q, eps, moves, R):
            """Refill the particles over the threshold from those under it, then move all of them."""
            good = np.flatnonzero(D.max(1) <= eps); bad = np.flatnonzero(D.max(1) > eps); pick = g.choice(good, len(bad)); X[bad], D[bad], Q[bad] = X[pick], D[pick], Q[pick]
            L = np.linalg.cholesky(2.38 ** 2 / dim * np.cov(X.T) + 1e-8 * np.eye(dim)); took = 0
            for m in range(moves):
                Y = X + (g.standard_normal(X.shape) @ L.T) * g.choice([0.2, 0.5, 1.0], (len(X), 1)); inside = np.flatnonzero(((Y >= LO) & (Y <= HI)).all(1))
                E, P = run(Y[inside], R); ok = E.max(1) <= eps; k = inside[ok]; X[k], D[k], Q[k] = Y[k], E[ok], P[ok]; took += ok.sum()
            return X, D, Q, took / (moves * len(X))
        X = LO + (HI - LO) * g.random((4 * N_PART, dim)); D, Q = run(X, R_FIT); best = np.argsort(D.max(1))[:N_PART]; X, D, Q = X[best], D[best], Q[best]; eps = np.inf
        while len(trace) < MAX_GEN:
            eps = max(1.0, min(eps, float(np.quantile(D.max(1), KEEP)))); X, D, Q, took = sweep(X, D, Q, eps, MOVES, R_FIT)
            trace.append(dict(generation=len(trace) + 1, threshold=round(eps, 3), moved=round(float(took), 3), distinct=len(np.unique(X, axis=0)))); print(trace[-1], flush=True)
            if eps <= 1.0: break
        reached = eps <= 1.0; took = 0.0
        if reached:
            D, Q = run(X, R_LAST); reached = bool((D.max(1) <= 1).sum() >= dim + 2)
        if reached: X, D, Q, took = sweep(X, D, Q, 1.0, LAST_MOVES, R_LAST)
    miss = D > 1; A = X if reached else X[:0]; distinct = len(np.unique(A, axis=0)) if reached else 0; obs = G["obs"]
    res = dict(trace=trace, reached=reached, last_moved=round(float(took), 3), vectors=len(A), distinct=distinct, observed=obs, still_missing=dict(zip(GATED, miss.sum(0).tolist())))
    if reached:
        wq = lambda x: np.quantile(x, [.1, .5, .9]).round(3).tolist()
        n = np.array([params(v, G["hist"], obs["rho_grid"])["n"] for v in A]); res["quantiles"] = {k: wq(A[:, i]) for i, k in enumerate(NAMES)}; res["quantiles"]["n"] = wq(n)
        res["simulated_median"] = {k: wq(Q[:, j]) for j, k in enumerate(GATED)}; res["real_surface_share"] = float((A[:, 7] * np.sqrt(A[:, 9]) >= 0.1).mean())
    res["differing_episodes"] = sum(e["eligible"] for l in G["hist"] for e in l["episodes"])
    res["gate_calibrated"] = distinct >= MIN_ACC; res["gate_effect"] = bool(reached and res["real_surface_share"] >= 0.1)
    np.savez(f"{W}/out/fit.npz", accepted=A); json.dump(res, open(f"{W}/out/fit.json", "w"), indent=1); print(json.dumps(res, indent=1))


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
        def population(prior, tag):
            jobs = [(l, p, per, [SEED, 3, i, j], prior) for i, p in enumerate(ps) for j, l in enumerate(hist)]
            x = np.stack(list(ex.map(pair, jobs, chunksize=8))).reshape(len(ps), len(hist) * per, -1)
            np.savez_compressed(f"{W}/out/{tag}.npz", x=x); g = np.random.default_rng([SEED, 4]); vm = x.mean(1); vs = x.std(1, ddof=1) / math.sqrt(x.shape[1])
            ii = g.integers(0, len(ps), (BOOT, len(ps))); bs = (vm[ii] + vs[ii] * g.standard_normal((*ii.shape, vm.shape[1]))).mean(1)
            q = lambda k: [float(vm[:, k].mean()), *map(float, np.quantile(bs[:, k], [0.025, 0.975]))]
            m = vm.mean(0); return dict(lines=int(x.shape[0] * x.shape[1]), dU=q(0), dP=q(1), differ=float(m[2]), U=[float(m[3]), float(m[4])], P=[float(m[5]), float(m[6])],
                        recommended=[float(m[7]), float(m[8])], recommended_oos_le_0=[float(m[9]), float(m[10])], differing_lines=int(x[..., 2].sum()))
        res["population"] = population(0, "population"); res["report_prior250"] = population(250, "population_prior250")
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
    hist = load(W); ix = index(hist); obs, rec = historical(hist, ix); E = [(l, e) for l in hist for e in l["episodes"]]; from_k = {}
    for _, e in E: key = f"K={len(e['x'])} D={e['D'] if len(e['x']) > 1 else 0}"; from_k[key] = from_k.get(key, 0) + 1
    win = [np.array(e["x"])[np.argmax(e["dev"])][0] for _, e in E if len(e["x"]) >= 3 and not e["flat"] and e["D"] == 1]
    res = dict(lines=[dict(gen=l["gen"], name=l["name"], closed=l["closed"], runs=sum(len(e["x"]) for e in l["episodes"]), cores=len(l["episodes"]), tuned=sum(len(e["x"]) > 1 for e in l["episodes"]),
                           flat=sum(e["flat"] for e in l["episodes"]), fits=sum(e["fits"] for e in l["episodes"]), refined=sum(e["fits"] and e["refined"] for e in l["episodes"]),
                           eligible=sum(e["eligible"] for e in l["episodes"]), dev_days=l["dev_days"], vol=round(l["vol"], 3), n_veto=l["n_veto"], rho_cross=l["rho_cross"],
                           holdouts=sum(h is not None for e in l["episodes"] for h in e["hold"])) for l in hist],
               episodes=from_k, unaligned=sum(not e["aligned"] for _, e in E), observed=obs, reread_recommends=rec, winner_position=[round(float(w), 2) for w in win])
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
p = dict(m=0.0, s=0.7, bF=1.2, sF=0.5, tau=0.4, mu=-0.2, phi_c=0.4, a=0.4, lam=0.4, phi_g=0.5, rho_c=0.9, n=0.1)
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
truth = np.array([0.0, 0.7, 1.2, 0.5, 0.4, -0.2, 0.4, 0.4, 0.4, 0.5, 0.9])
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
```

### smokefit.py

```python
"""Smoke fit and comparison on synthetic data, reduced sizes: python smokefit.py W"""
import sys, euler_sim as S
if __name__ == "__main__":
    S.N_PART, S.LAST_MOVES, S.R_FIT, S.R_LAST = 120, 3, 60, 150; S.fit(sys.argv[1], 6)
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

## 13. 结果：INCONCLUSIVE（校准关卡没过，没有做比较）

预注册提交 `829025467b35658e7b863f3e18c662fb60304f8b`，2026-12-22 14:16 UTC 推送，之后才打开账本。除文首状态行外，第 1–12 节自那时起没有改动，脚本 SHA-256 与第 12 节一致。

**判决**：校准的阈值停在 1.088，没有降到 1，接受向量 0 个（要求至少 50 个不同的）。按第 5 节关卡 1，结论不定，不做比较。所以**没有 ΔU、ΔP，没有最差格**；计划的 400,000 条总体线和 108 × 40,000 条格子线都没有跑。规则不加，#5352 这一行保持开放。2026-12-13 的"PASS"不是规则 A 下的通过。

### 13.1 账本测量

各代 HEAD：v0.4 `rah0i0u9ehq2besq95isujpun0lkqerm`、v0.5 `fdui41v1djgecbfhd02k46me8knl99qr`、v0.6 `jme298r9mot6kaqjhst7uhrger9lpnop`、v0.7 `3ip2ldi6cra2997f39evqhs3lpaodjkv`、v0.8 `331e8m0145c3g60kuqdqfeva4tjuj29c`。`extract.sh` 没有改列名。14 条线、531 个研究运行；v0.4、v0.5 各线运行数 44/37/28 与 34/83/62，与已发表的一致。

- **多常用网格调参**：350 段中 298 段只有一个点，52 段有两个点以上，15 段大到能分两步。
- **规则起作用的段**：15 段里 11 段按第 4 节归为已经局部细化，剩 4 段，分布在 3 条线上。
- **这个归类偏宽**：某个常数在后来的登记里第一次变动时，它没有"较早的步长"，脚本按整个范围算，于是逐个常数轮流调的段也被归入。15 段里真正能受规则影响的介于 4 与 15 之间。这是预注册脚本自身的缺点，事后发现，没有改。它不影响校准，因为校准不读这个归类。
- **曲面**：段内日收益相关均值 0.88；段内留出期对开发期夏普的斜率 0.68。相邻点与全部点对的均方差之比为 1.01，看不出平台；但多数段点少而维数高，"相邻"几乎就是"全部"，这个读数对 λ 的约束很弱。

### 13.2 拟合

搜索 30 代，从第 25 代起只剩 6 个不同的向量，不再移动。改用每向量 400 份账本重读时，留下的 600 个粒子全部不满足"各线开发期均值的标准差"，577 个另外不满足段内开发期标准差和留出期均值标准差。

事后诊断（只报告，不影响判决，没有比较过两组）：

- 换算法（差分进化）、换两个种子各重搜一次。各自最好的 40 个向量，用 400 份新账本重读，最大偏差最小为 1.27 和 1.14，没有一个 ≤ 1。80 个向量全部卡在同一项：各线开发期均值的标准差。所以不是第一次搜索的算法失灵。
- 最大偏差 1.27 的那次搜索，其最近向量（1,000 份账本）：

  | 读数 | 账本 | 模拟 2.5% / 50% / 97.5% |
  |---|---|---|
  | 段内开发期夏普标准差 | 0.355 | 0.340 / 0.404 / 0.486 |
  | 段内留出期夏普标准差 | 0.411 | 0.330 / 0.401 / 0.491 |
  | 段内斜率 | 0.679 | 0.330 / 0.597 / 0.817 |
  | 相邻与全部点对之比 | 1.010 | 0.968 / 1.001 / 1.015 |
  | 线内开发期夏普标准差 | **0.967** | 0.605 / 0.719 / 0.918 |
  | 线内斜率 | 0.512 | −0.032 / 0.303 / 0.609 |
  | 各线开发期均值的均值 | 0.979 | 0.723 / 1.094 / 1.498 |
  | 各线开发期均值的标准差 | **0.396** | 0.456 / 0.726 / 1.060 |
  | 各线留出期均值的均值 | −0.121 | −0.743 / −0.235 / 0.283 |
  | 各线留出期均值的标准差 | 0.636 | 0.464 / 0.795 / 1.229 |
  | 最佳者留出期分位 | 0.616 | 0.475 / 0.707 / 0.869 |
  | 跨段日收益相关 | 0.582 | 0.536 / 0.583 / 0.633 |
  | 重读可推荐的线数 | 2 | 0 / 3 / 5 |

- **原因**：14 条线的开发期平均夏普彼此太接近。假如各线真实水平完全相同，只有各自独立的抽样误差，标准差的 2.5%–97.5% 也是 0.402–0.959（中位 0.646），账本的 0.396 比这还小。模型让各线的误差相互独立，所以参数怎么取都难以达到。各线共用同一段市场、Agent 都把开发期读数调到相近水平，都可能造成这种接近；这两种解释没有检验。

### 13.3 对预测的核对

第 9 节把"校准不过而不定"列为第二可能的结果。最可能的 FAIL 没有得到检验。能分两步的网格很少，这一条成立。

### 13.4 局限与重做条件

- 不定不等于无效：本次没有任何证据说两步网格更好或更差。
- 重做要先写新的预注册，改模型结构，例如让各线共有一部分市场误差，或给开发期水平加上选择效应；并先修正"已经局部细化"的归类。
- 现有历史里规则能起作用的段至多 15 个，所以即使校准成功，总体上的差别也只会出现在少数线上。

原始输出：`/tmp/euler-rule-a-20261222/`（`data/` 账本抽取，`out/` 测量、拟合与诊断，`scripts/` 脚本）。

### 13.5 事后诊断脚本（不在预注册内）

#### diagnose.py

SHA-256 `ea5b5b89f1c77cbad93df4f8b3192f3b458b661624785a52b537220d121b71a7`。

```python
"""POST HOC, reported only: why the calibration missed. Two independent searches (new seeds, wider moves, no acceptance use):
minimise the scaled misfit from random starts by differential evolution on 100 ledgers, re-read the best vectors on 400 fresh ledgers.
Usage: python diagnose.py W SEED [PROCS]   -> W/out/diagnose_SEED.json; no arm is ever compared."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, euler_sim as S

if __name__ == "__main__":
    W, seed = sys.argv[1], int(sys.argv[2]); S.init(W); g = np.random.default_rng(seed); n, dim = 96, len(S.LO); c = [0]
    with ProcessPoolExecutor(int(sys.argv[3]) if len(sys.argv) > 3 else 5, initializer=S.init, initargs=(W,)) as ex:
        def run(V, R): c[0] += 1; return np.array([d for d, _ in ex.map(S.distance, [((9, seed, c[0], i), v, R) for i, v in enumerate(V)], chunksize=4)])
        loss = lambda D: (np.minimum(D, 50) ** 4).sum(1) ** 0.25   # smooth stand-in for the maximum
        X = S.LO + (S.HI - S.LO) * g.random((n, dim)); D = run(X, S.R_FIT); L = loss(D)
        for it in range(45):
            a, b = X[g.integers(0, n, n)], X[g.integers(0, n, n)]; best = X[np.argsort(L)[g.integers(0, n // 5, n)]]; f = g.uniform(0.3, 0.9, (n, 1))
            Y = np.where(g.random((n, dim)) < 0.8, X + f * (best - X) + f * (a - b), X); Y = np.where((Y < S.LO) | (Y > S.HI), X, Y); E = run(Y, S.R_FIT); k = loss(E) < L; X[k], D[k], L[k] = Y[k], E[k], loss(E)[k]
        top = X[np.argsort(L)[:40]]; F = run(top, S.R_LAST)
    o = np.argsort(F.max(1)); res = dict(best_max_misfit=F.max(1)[o][:10].round(3).tolist(), reach_1=int((F.max(1) <= 1).sum()), of=len(top), median_misfit=dict(zip(S.GATED, np.median(F, 0).round(2).tolist())),
        over_1=dict(zip(S.GATED, (F > 1).sum(0).tolist())), best_vector=dict(zip(S.NAMES, top[o[0]].round(3).tolist())), box_10_50_90={k: np.quantile(top[:, i], [.1, .5, .9]).round(3).tolist() for i, k in enumerate(S.NAMES)})
    np.savez(f"{W}/out/diagnose_{seed}.npz", X=top, D=F); json.dump(res, open(f"{W}/out/diagnose_{seed}.json", "w"), indent=1); print(json.dumps(res))
```

#### fitread.py

SHA-256 `5187f3179e6492bf0a799def9f6fe4b42c73f912dcb9c5fbb119b994bad7d8fd`。

```python
"""POST HOC, reported only: the closest vector's readings against the ledger's, and the between-line spread that sampling error alone gives. python fitread.py W"""
import json, math, sys, numpy as np, euler_sim as S
W = sys.argv[1]; S.init(W); H, ix, obs = S.G["hist"], S.G["ix"], S.G["obs"]; z = np.load(f"{W}/out/diagnose_12.npz"); v = z["X"][z["D"].max(1).argmin()]
o = S.ledgers(H, ix, S.params(v, H, obs["rho_grid"]), 1000, np.random.default_rng(77)); r = {k: [round(obs[k], 3), *np.quantile(o[k], [.025, .5, .975]).round(3).tolist()] for k in S.GATED}
se = np.array([math.sqrt(365 / l["dev_days"]) for l in H]); g = np.random.default_rng(5); sd = (g.standard_normal((200000, len(H))) * se).std(1, ddof=1)
out = dict(closest_vector=dict(zip(S.NAMES, v.round(3).tolist())), readings=r, independent_error_alone_sd=np.quantile(sd, [.025, .5, .975]).round(3).tolist(), line_mean_dev={f"{l['gen']}/{l['name']}": round(float(np.mean([d for e in l["episodes"] for d in e["dev"]])), 2) for l in H})
json.dump(out, open(f"{W}/out/fitread.json", "w"), indent=1); print(json.dumps(out))
```
