# 按瓶颈索引的教训与已证伪类别检验：第二次尝试预注册（2026-12-23）

状态：**INCONCLUSIVE（样本不足，门没开，第 2 阶段没有运行），不改**，结果见第 10 节。第 1–9 节是预注册，读数据前写定并推送（提交 82e943223），之后除本行外没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Lessons index by bottleneck; falsified-class test"一行（[#5155](https://github.com/qOeOp/trade/issues/5155)、[#4287](https://github.com/qOeOp/trade/issues/4287)）。[第一次尝试](lessons-index-experiment-20261223.zh.md)（PR #5995）停在代理校准门。变更类别 S4，按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）判。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」

## 1. 写本文之前已经看到过什么

- **第一次的全部结果**：14 条线，8 条关闭，12 条有留出期读数。重复 5 条、其他 7 条，留出期夏普其他 − 重复 = −0.58，p = 0.89，90% 区间 [−1.22, +0.03]。另报的读法在 −0.68 到 +0.04 之间。12 个有证伪路线在前的起点里 6 个是重复。各线的类别标签都看过，本次照用。
- **同日"大胆想法"实验**（[记录](cross-lineage-bold-idea-experiment-20261223.zh.md)）用的是同一批登记，看到了：382 个案例（v0.4–v0.5 193 个，其余 189 个）；284 个有留出期差值，来自 11 条线。它比的是"首次碰到某职责"与"再次碰到"，差值：提高本线最好成绩的比例 +0.071 [+0.016, +0.140]；提高的幅度 +0.033 [−0.032, +0.075]（98.33% 区间）；留出期 −0.030 [−0.182, +0.096]；相对自己对照的增益 +0.053 [−0.017, +0.120]。
- **这对本设计的影响**：由这些区间宽度可以估出每个登记的结果有多分散，第 4 节选"被采纳后的价值"作结果量，部分是因为它的分散较小。"再次碰到"的登记是本文"重复"的母集，所以能预料差值不大。阈值 0.10 与那次实验相同，两处都来自 0.10 × 0.20 = 规则 A 默认的 δ 0.02，不是按读数定的。
- 没有看过：本文定义的重复有多少、它的结果如何、线内相关是多少。脚本只在合成账本上跑过。

## 2. 问题与两组（同第一次）

- **A（现行）**：`answer.md` + `rule_a.md` + 早先路线的记录。**B**：另加 `rule_b_add.md` 与按瓶颈重排的索引。
- 第 2 阶段量的是"少重复已证伪的类别"。只有重复确实更差时，少重复才有价值。**第 1 阶段检验的就是这个前提**，这次单位是登记，不是路线。

## 3. 单位、类别与"重复"，全部机械读出，不用模型

- **案例** = 一个有对照的登记，重试并入原登记。预测"运行不变"或没有改动职责的不算。没有与对照同窗口的有效试验（通过，≥ 60 天日收益）的不算。
- **类别** = 市场代 × 路线的机制类（第一次公布的标签：资金费率套利、被迫流、延续、反转）× 登记改动的**职责**（`body.changed_duties`，27 项之一）。改动另一个职责就是改动机制的另一个部分，对应 `rule_b_add.md` 里的"机制上的差别"；换参数不换职责，不算差别。
- **已证伪** = 同一类别里，在本登记写入之前已封存的尝试至少一次，而且没有一次的最好网格点在开发期胜过自己的对照。只用早先登记的结果，不用本登记的。
- **重复** = 本登记改动的**每一项**职责都属于已证伪的类别。其余是"其他"。

## 4. 结果量与估计

- **V（样本外价值，首选）**：最好网格点在开发期没有胜过对照 → 0，因为不会被采纳；胜过 → 它的留出期夏普减对照的，截到 ±1。这是一个提议真正带来的样本外价值，与规则 A 的 U 同义。胜出的点取开发期最高且有留出期读数的。胜出但没有留出期读数的案例权重为 0，由同一条线里有读数的胜出案例加权代替；一条线有胜出但全无读数则整条退出。
- **G（开发期价值，备选）**：最好网格点减对照的开发期夏普，小于 0 记 0，上限 1。
- 分类看不到这两个量。
- **差值 gap = 其他 − 重复**：加权最小二乘，线固定效应，控制案例序号的对数、网格点数的对数、对照的开发期夏普。
- **区间**：按线整群重抽 9,999 次的 bootstrap-t，95%，种子 5155，标准误按线聚合。
- **偏差校正**：标签取决于同一条线早先的结果，加固定效应会带来偏差。用第 5 节 gap = 0 的模拟量出平均偏差，从估计和区间里减去。

## 5. 功效与有效样本：先算，算时不看重复与其他的差

`gate2.py design` 先跑并存盘，再跑 `gate`。它只输出数量、相关和功效，不输出差值。

- **线内相关**：不含重复标签的结果模型取残差，单因素方差分析得线内相关；去掉线均值后，每 8 个连续案例一段，得段内相关。负值按 0 用。
- **有效样本**：4σ² ÷ 差值方差，即给出同样精度的、两组各半且相互独立的案例数。报两个：按段内相关的公式，和按模拟。另报 Kish 值 n ÷ (1 + (m − 1)ρ)。
- **功效**：每格 2,000 份合成账本。各线的登记、职责、时间不变，结果在线内按 8 个一段重抽，标签按新结果重算，再种下差值；各线的真实差值另有标准差 0.05。功效 = 区间下端 > 0 的比例。
- **检出目标**：gap = 0.10。索引若使重复占比降 δ = 0.20，每个提议的价值提高 0.10 × 0.20 = 0.02，即规则 A 默认的 δ。

## 6. 门

结果量由功效决定，不由差值决定：V 的 K3 满足就用 V；否则 G 的 K3 满足就用 G；都不满足则没有可用的结果量。

| 门槛 | 要求 |
|---|---|
| K1 数量 | 重复、其他各 ≥ 40；两类各 ≥ 3 个的线 ≥ 6 条 |
| K2 效应存在 | 重复占比 ≥ 0.20，低于它就不可能再降 δ |
| K3 功效 | gap = 0 时误报 ≤ 0.05；gap = 0.10 时功效 ≥ 0.80 |
| K4 代理有效 | 校正后区间下端 > 0，且上端 ≥ 0.10 |
| K5 留出期不反对 | 校正后 V 的估计 ≥ 0 |

- **全部满足 → 跑第 2 阶段。**
- 不满足 → 停，不调用模型。判决 **INCONCLUSIVE**，因为两组没有比较过。唯一例外：K3 满足而所用结果量的区间整体低于 0，即重复反而更好 → **FAIL**。
- **K3 不满足 → INCONCLUSIVE**，按"样本达不到就不跑"处理。V、G 的读数仍然报出，只作描述，不能开门，也不能判 FAIL。另报所需的案例数。
- 区间上端 < 0.10 时，另写"0.10 的差值已被排除"，不改判决。

只报告：任一职责已证伪即算重复；不分机制类；只看本线；只看最近一次尝试；不截断负值的开发期差；分时代；逐一去掉一条线。

## 7. 第 2 阶段（门开才跑）

与第一次预注册的第 4、5 节逐字相同：60 个案例（6 个预实验案例在内，门槛 45），每组 3 个 `claude-opus-5-5` 回答，`claude-opus-5-5` 与 `claude-sonnet-5-6` 各盲判一次，δ = 0.20，规则 A，去掉任何一条线后 ΔU 下端仍 > 0，功效表见那份文档。提示词与脚本按 sha256 不变。它需要的导出用第一次的 `extract.py`，放在单独的目录 `stage2/`，把本次的 `gate.json` 复制过去。

## 8. 限制与预测

- 登记大多是在一条线里改一个部分，索引要管的是新起点。门量的是"重复已证伪的类别会不会白费"这个共同前提，不是起点本身。
- 职责取自文件头改动的行，作者可能漏改或只改说明，会把差值拉向 0。类别较粗：同一职责下两个不同的规则也算同类。
- 重复不是随机分配的，差值是关联。
- 只有 14 条线。登记再多，线间差异也只有 14 个观察。
- 一条线约做 27 个提议，少重复的好处可能在线内累积，所以每个提议小于 0.10 的差值也未必没有意义；本次不检验这一点。

**预测**：重复 40–100 个；线内相关小（< 0.1）；V 的功效不足 0.80，G 在 0.80 上下；差值在 −0.02 到 +0.05 之间。最可能停在 K3 或 K4，**INCONCLUSIVE**。

## 9. 数据与冻结的文件

- v0.4–v0.7 是公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 是归档备份在 /tmp 的副本；都用第一次留在 `/tmp/lessons-5155-20261223/repos` 的那份，只读。不读凭据、现行账本、Paper 或 Live。
- 工作目录 `/tmp/lessons2-5155-20261223/`，numpy 2.4.6。读数据后脚本若报错，只修让它按本文运行的部分，逐条记下；规则不改。
- 合成检验（`selftest2.py`，4 份合成账本）：能跑通；gap = 0 时误报 0.026–0.040；重复太少时 K1、K2、K3 不过。

| 文件 | sha256 |
|---|---|
| `gate2.py` | `707a5d2a8b6b7a510dabeeb1dadda6b3d5dae9d424c823ddd1283dfee2ad8afb` |
| `extract2.py` | `c166ef58482e7ee20979d60eb3dc63706e2c3a2ab88139b0be82319b65ceb813` |
| `selftest2.py` | `97a61a631ac5dd7b3a242ed5ac39e999fbcd08325b9420e93596f7c3649c4e97` |
| `extract.py` | `2947daf6b8491d81097702ee3ae6e82a5e7bb0c414610cff8bff00c9feff383e` |
| `common.py` | `919617e9a4444feb7af22d7484039ca07289046b716c9dc296ea24b698ad8b7c` |
| `stage2.py` | `1c9f447006d90bd6f136292425e0703efe5411b08bbaf68e3b64ada00c5b7442` |
| `answer.md` | `a4019fe835ccde5be007c3da53d1e4cf8ed80c1686125c76834fc8923747974a` |
| `rule_a.md` | `6dbe5356aacad0bf56274df5f0588048c8136421e4d3a6184aa0056bb2351985` |
| `rule_b_add.md` | `52dfb7989e34c7a544faa69b2472ff77a2e7a727fd6e809a7f7cb7a2f95a617b` |
| `grade_repeat.md` | `391a39deb4f83a5861163b45dbb26da4b992e74bdcab953db99e53e0d6c4bcfc` |
| `grade_evidence.md` | `deecc171e3f466f0a5e3955f2b08faa27fd1cf59be28482447f175d5442e6846` |

后 8 个文件与第一次相同，全文在那份文档。

<details>
<summary><code>gate2.py</code></summary>

```python
"""Stage 1 of the second attempt: does a registration that repeats a falsified class add less? No model.
usage: gate2.py design | gate     design: counts, correlation, power, blind to the repeat-other difference. gate: the readings."""
import collections, concurrent.futures as cf, datetime as dt, glob, json, math, os, sys
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1"); os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
import numpy as np
ROOT = os.environ.get("LESSONS_ROOT", "/tmp/lessons2-5155-20261223"); SEED, B = 5155, 9999
GAP, HET, POWER, SIZE, SHARE, MIN_ARM, MIN_LINES, BLOCK, SIMS, BSIM = 0.10, 0.05, 0.80, 0.05, 0.20, 40, 6, 8, int(os.environ.get("LESSONS_SIMS", 2000)), 499
# Mechanism class of each line: the labels the first attempt published (its section 10), not recomputed.
CLASS = {"price-action-trend-second-entry": "continuation", "hf-15m-vwap-reversion": "reversal", "hf-15m-vwap-broad-reversion": "reversal", "15m-vol-breakout": "continuation",
         "pa-sweep-reclaim": "reversal", "hf-short-exhaustion": "reversal", "cs-funding-carry-pool": "carry", "cs-liquidity-reversal-pool": "reversal", "cs-funding-carry-v07": "carry",
         "liq-funding-dislocation": "forced flow", "cs-funding-carry": "carry", "cs-vol-managed-momentum": "continuation", "cs-ctrend-ranker": "continuation", "cs-funding-carry-v08": "carry"}
js = lambda v: json.loads(v) if isinstance(v, str) else v
def sharpe(x): return float(np.mean(x) / np.std(x) * math.sqrt(365)) if len(x) >= 60 and np.std(x) > 0 else None
def load(d, log):
    """One case per proposal: a registration with a control, its retries merged in."""
    ret = collections.defaultdict(list); regs = {g["registration_id"]: g for g in d["reg"]}; line = {l["line_id"]: l for l in d["line"]}; T = {t["trial_id"]: t for t in d["trial"]}
    for r in d["ret"]: ret[r["trial_id"]].append(float(r["x"]))
    sr = {i: s for i, t in T.items() if t["status"] == "passed" and (s := sharpe(ret[i])) is not None}; hold = {}
    for i in sorted(sr):
        t = T[i]; e = dt.date.fromisoformat(str(line[t["line_id"]]["dev_end"])[:10])
        if t["purpose"] == "history" and str(t["trade_start"])[:10] == str(e) and str(t["trade_end"])[:10] == str(e.replace(year=e.year + 2)): hold.setdefault((t["line_id"], t["src"]), sr[i])
    def root(i):
        while regs[i].get("retry_of"): i = regs[i]["retry_of"]
        return i
    of = collections.defaultdict(list)
    for i, t in T.items():
        if t["purpose"] == "research": of[root(t["reg"])].append(i)
    out, rank = [], collections.Counter()
    for r in sorted(i for i in regs if not regs[i].get("retry_of")):
        g = regs[r]; L = g["line_id"]; ctl = g.get("control_trial_id"); duties = js(g.get("duties")); m = js(g.get("mechanism")) or []
        if not ctl: log["no control"] += 1; continue
        if not duties or (m and all(x.get("direction") == "unchanged" for x in m)): log["no duty changed or predicted unchanged"] += 1; continue
        rank[L] += 1; win = lambda i: (T[i]["trade_start"], T[i]["trade_end"])
        mine = [i for i in of[r] if i in sr and ctl in sr and win(i) == win(ctl)]
        if not mine: log["no valid pair"] += 1; continue
        top = max(mine, key=lambda i: (sr[i], -i)); y = sr[top] - sr[ctl]; hc = hold.get((L, T[ctl]["src"]))
        up = [hold[L, T[i]["src"]] for i in sorted(mine, key=lambda i: (-sr[i], i)) if sr[i] > sr[ctl] and (L, T[i]["src"]) in hold]
        v = 0.0 if y <= 0 else (max(-1.0, min(1.0, up[0] - hc)) if up and hc is not None else None)
        name = line[L]["name"]
        out.append(dict(gen=d["gen"], line=f"{d['gen']}/{name}", cls=CLASS[name], duties=sorted(duties), at=str(g["created_at"]), done=max(str(T[i]["sealed_at"]) for i in of[r]),
                        rank=rank[L], points=len(mine), ctl=sr[ctl], y=y, win=y > 0, G=min(1.0, max(0.0, y)), V=v)); log["case"] += 1
    return out
def order(C):
    """earlier[i][duty]: cases of the same generation and mechanism class that changed the duty and were sealed before case i was registered."""
    return [{q: [j for j, e in enumerate(C) if e["gen"] == c["gen"] and e["cls"] == c["cls"] and q in e["duties"] and e["done"] < c["at"]] for q in c["duties"]} for c in C]
def label(E, win, how=all):
    """repeat = every duty it changes was tried before and no attempt beat its own control"""
    return np.array([how(bool(p) and not any(win[j] for j in p) for p in e.values()) for e in E], float)
def weights(C, y):
    """adoptions without a holdout reading: the line's measured adoptions stand for them; a line with adoptions and none measured leaves"""
    w = np.ones(len(C))
    if y != "V": return w
    for l in {c["line"] for c in C}:
        a = [i for i, c in enumerate(C) if c["line"] == l and c["win"]]; k = [i for i in a if C[i]["V"] is not None]
        for i in a: w[i] = len(a) / len(k) if i in k else 0.0
        if a and not k: w[[i for i, c in enumerate(C) if c["line"] == l]] = 0.0
    return w
class Fit:
    def __init__(s, C, w):
        s.w = w; s.names = sorted({c["line"] for c, z in zip(C, w) if z > 0}); s.idx = [np.array([i for i, c in enumerate(C) if c["line"] == l]) for l in s.names]
        s.Z = np.array([[math.log(c["rank"]), math.log(c["points"]), c["ctl"]] for c in C])
    def parts(s, rep, y):
        A, b = [], []
        for i in s.idx:
            X = np.column_stack([rep[i], s.Z[i]]); w = s.w[i]; X = X - (w @ X) / w.sum(); v = y[i] - w @ y[i] / w.sum(); A.append((X.T * w) @ X); b.append((X.T * w) @ v)
        return np.array(A), np.array(b)
    @staticmethod
    def solve(SA, A, b, W):
        """gap (others minus repeats) and its cluster-robust standard error for each row of line counts W"""
        I = np.linalg.pinv(SA, hermitian=True); beta = np.einsum("rij,rj->ri", I, W @ b); s = b[None] - np.einsum("lij,rj->rli", A, beta)
        a = np.einsum("rj,rlj->rl", I[:, 0], s); n = W.sum(1); return -beta[:, 0], np.sqrt((W * a * a).sum(1) * n / (n - 1))
    def run(s, rep, y, B, rng):
        A, b = s.parts(rep, y); L = len(A)
        if A[:, 0, 0].sum() < 1e-9: return (float("nan"),) * 4
        one = np.ones((1, L)); est, se = s.solve(np.einsum("rl,lij->rij", one, A), A, b, one); est, se = est[0], se[0]
        W = rng.multinomial(L, [1 / L] * L, size=B).astype(float); SA = np.einsum("rl,lij->rij", W, A); ok = SA[:, 0, 0] > 1e-6
        e, q = s.solve(SA[ok], A, b, W[ok]); t = (e - est) / np.where(q > 1e-9, q, np.nan); lo, hi = np.nanquantile(t, [.025, .975]); return est, se, est - hi * se, est - lo * se
def draw(C, rng):
    """outcomes redrawn inside each line in blocks of consecutive cases: keeps within-line correlation, breaks any link with the labels"""
    p = np.arange(len(C))
    for l in {c["line"] for c in C}:
        i = np.array([k for k, c in enumerate(C) if c["line"] == l]); n = len(i); k = min(BLOCK, max(1, n // 2)); s = rng.integers(0, n, math.ceil(n / k)); p[i] = i[np.concatenate([(a + np.arange(k)) % n for a in s])[:n]]
    return p
def sim(a):
    C, y, gap, seed, n = a; rng = np.random.default_rng(seed); E = order(C); out = []; lines = [c["line"] for c in C]
    for _ in range(n):
        p = draw(C, rng); D = [dict(c, win=C[j]["win"], V=C[j]["V"], G=C[j]["G"], ctl=c["ctl"]) for c, j in zip(C, p)]
        rep = label(E, [d["win"] for d in D]); w = weights(D, y); v = np.array([d[y] if d[y] is not None else 0.0 for d in D]); h = {l: rng.normal(gap, HET) for l in sorted(set(lines))}
        v = v - rep * np.array([h[l] for l in lines]); out.append((*Fit(D, w).run(rep, v, BSIM, rng), rep.mean()))
    return out
def simulate(C, keys, k=8):
    """every (outcome, planted gap) in one pool; simulated ledgers without a single comparable repeat are left out"""
    jobs = [(C, y, gap, SEED + 1000 * int(round(gap * 100)) + j, SIMS // k) for y, gap in keys for j in range(k)]
    with cf.ProcessPoolExecutor(k) as ex: got = list(ex.map(sim, jobs))
    Z = {q: np.array([r for o in got[i * k:(i + 1) * k] for r in o]) for i, q in enumerate(keys)}; return {q: z[np.isfinite(z[:, 0])] for q, z in Z.items()}
def icc(e, groups):
    g = [e[i] for i in groups if len(i) > 1]; N = sum(map(len, g)); k = len(g); m = np.concatenate(g).mean(); msb = sum(len(x) * (x.mean() - m) ** 2 for x in g) / (k - 1)
    msw = sum(((x - x.mean()) ** 2).sum() for x in g) / (N - k); n0 = (N - sum(len(x) ** 2 for x in g) / N) / (k - 1); return float((msb - msw) / (msb + (n0 - 1) * msw))
def nuisance(C, y):
    """correlation and effective sample; the outcome model leaves the repeat label out"""
    w = weights(C, y); keep = np.flatnonzero(w > 0); K = [C[i] for i in keep]; w = w[keep]; v = np.array([c[y] for c in K]); rep = label(order(C), [c["win"] for c in C])[keep]; f = Fit(K, w); s = np.sqrt(w)
    X = np.column_stack([np.ones(len(K)), f.Z]); e0 = v - X @ np.linalg.lstsq(X * s[:, None], v * s, rcond=None)[0]; D = np.column_stack([[c["line"] == l for c in K] for l in f.names]).astype(float); XD = np.column_stack([D, f.Z])
    e = v - XD @ np.linalg.lstsq(XD * s[:, None], v * s, rcond=None)[0]; x = rep - XD @ np.linalg.lstsq(XD * s[:, None], rep * s, rcond=None)[0]
    blocks = [i[j:j + BLOCK] for i in f.idx for j in range(0, len(i), BLOCK)]; r1, r2 = icc(e0, f.idx), icc(e, blocks); s2 = float((w * e * e).sum() / (len(K) - XD.shape[1])); q = max(0.0, r2); u = w * x
    var = s2 * ((1 - q) * (u * u).sum() + q * sum(u[b].sum() ** 2 for b in blocks)) / (w * x * x).sum() ** 2; m = np.mean([len(i) for i in f.idx])
    return dict(cases=len(K), lines=len(f.names), icc_line=r1, icc_block=r2, residual_sd=math.sqrt(s2), kish_n=len(K) / (1 + (m - 1) * max(0.0, r1)), model_se=math.sqrt(var), effective_n=4 * s2 / var)
def cases():
    C, log = [], collections.Counter()
    for f in sorted(glob.glob(f"{ROOT}/data/v0.*.json")): C += load(json.load(open(f)), log)
    return C, dict(log)
def counts(C, y):
    rep = label(order(C), [c["win"] for c in C]); w = weights(C, y); k = [(c["line"], r) for c, r, z in zip(C, rep, w) if z > 0]; per = collections.Counter(k)
    return dict(repeats=sum(r for _, r in k), others=sum(1 - r for _, r in k), share=sum(r for _, r in k) / len(k), lines_with_3_of_each=sum(min(per[l, 0.0], per[l, 1.0]) >= 3 for l in {l for l, _ in k}))
def design():
    C, log = cases(); out = dict(log=log, adopted=sum(c["win"] for c in C), adopted_with_holdout=sum(c["win"] and c["V"] is not None for c in C)); G = (0.05, GAP, 0.15, 0.20, 0.30)
    S = simulate(C, [(y, g) for y in "VG" for g in (0.0, *G)])
    for y in "VG":
        o = out[y] = counts(C, y) | nuisance(C, y); z = S[y, 0.0]; o |= dict(bias=float(z[:, 0].mean()), size=float((z[:, 2] - z[:, 0].mean() > 0).mean()), sim_se=float(z[:, 0].std()), sim_share=float(z[:, 4].mean()))
        o |= dict(effective_n_sim=4 * o["residual_sd"] ** 2 / o["sim_se"] ** 2, cases_needed=o["cases"] * (o["sim_se"] * (2.16 + 0.87) / GAP) ** 2)  # t(13) at 97.5% and 80%; lines growing in proportion
        o["power"] = {str(g): float((S[y, g][:, 2] - o["bias"] > 0).mean()) for g in G}
        o["K1_counts"] = min(o["repeats"], o["others"]) >= MIN_ARM and o["lines_with_3_of_each"] >= MIN_LINES; o["K2_share"] = o["share"] >= SHARE; o["K3_power"] = o["size"] <= SIZE and o["power"][str(GAP)] >= POWER
    out["primary"] = next((y for y in "VG" if out[y]["K3_power"]), None); json.dump(out, open(f"{ROOT}/out/design.json", "w"), indent=1, default=lambda z: z.item()); print(json.dumps(out, indent=1, default=lambda z: z.item()))
def read(C, y, rep=None, bias=0.0):
    w = weights(C, y); v = np.array([c[y] if c[y] is not None else 0.0 for c in C]); rep = label(order(C), [c["win"] for c in C]) if rep is None else rep
    r = Fit(C, w).run(rep, v, B, np.random.default_rng(SEED)); m = lambda k: float(np.average(v[rep == k], weights=w[rep == k])) if w[rep == k].sum() else None
    return dict(gap=r[0] - bias, se=r[1], interval95=[r[2] - bias, r[3] - bias], mean_repeat=m(1), mean_other=m(0), repeats=int((w[rep == 1] > 0).sum()), others=int((w[rep == 0] > 0).sum()))
def gate():
    d = json.load(open(f"{ROOT}/out/design.json")); C, _ = cases(); out = dict(primary=d["primary"]); 
    for y in "VG":
        r = out[y] = read(C, y, bias=d[y]["bias"]); r["K4_gap"] = r["interval95"][0] > 0 and r["interval95"][1] >= GAP; r["gap_of_0.10_excluded"] = r["interval95"][1] < GAP
    p = d["primary"]; out["K5_holdout_not_against"] = out["V"]["gap"] >= 0
    out["pass"] = bool(p) and d[p]["K1_counts"] and d[p]["K2_share"] and out[p]["K4_gap"] and out["K5_holdout_not_against"]
    out["verdict_if_stopped"] = None if out["pass"] else "FAIL" if p and out[p]["interval95"][1] < 0 else "INCONCLUSIVE"
    E = order(C); W = [c["win"] for c in C]; one = [dict(c, cls="any") for c in C]; own = [dict(c, cls=c["line"]) for c in C]; last = np.array([all(bool(p) and not W[max(p, key=lambda j: C[j]["done"])] for p in e.values()) for e in E], float)
    R = {"any changed duty falsified": label(E, W, any), "duty alone, any mechanism class": label(order(one), W), "same line only": label(order(own), W), "latest attempt failed": last}
    out["report_only"] = {f"{y}: {k}": read(C, y, rep) for y in "VG" for k, rep in R.items()}
    for c in C: c["Y"] = max(-1.0, min(1.0, c["y"]))
    out["report_only"]["raw development difference, capped at 1"] = read(C, "Y")
    for n, f in (("v0.4-v0.5", lambda c: c["gen"] < "v0.6"), ("v0.6-v0.8", lambda c: c["gen"] >= "v0.6")):
        rep = label(E, W); k = [i for i, c in enumerate(C) if f(c)]
        for y in "VG": out["report_only"][f"{y}: {n}"] = read([C[i] for i in k], y, rep[k])
    rep = label(E, W); out["leave_one_line_out"] = {y: {l: read([C[i] for i in k], y, rep[k], d[y]["bias"])["gap"] for l in sorted({c["line"] for c in C}) if (k := [i for i, c in enumerate(C) if c["line"] != l])} for y in "VG"}
    json.dump(out, open(f"{ROOT}/out/gate.json", "w"), indent=1, default=lambda z: z.item()); print(json.dumps(out, indent=1, default=lambda z: z.item()))
if __name__ == "__main__": {"design": design, "gate": gate}[sys.argv[1]]()
```

</details>

<details>
<summary><code>extract2.py</code></summary>

```python
"""Read-only JSON export of one ledger generation (a /tmp dolt copy). usage: extract2.py REPO GEN OUT"""
import json, subprocess, sys
repo, gen, out = sys.argv[1:]
Q = {
 "line": "SELECT line_id,name,dev_start,dev_end,created_at FROM research_line",
 "reg": "SELECT registration_id,line_id,retry_of,control_trial_id,JSON_EXTRACT(body,'$.changed_duties') duties,JSON_EXTRACT(body,'$.prediction.mechanism') mechanism,created_at FROM research_registration",
 "trial": "SELECT t.trial_id,t.line_id,t.purpose,t.research_registration_id reg,t.source_sha256 src,t.trade_start,t.trade_end,r.status,r.created_at sealed_at FROM trial t JOIN run r USING(trial_id) WHERE t.purpose IN ('research','history')",
 "ret": "SELECT r.trial_id,r.native_return x FROM run_return r JOIN trial t USING(trial_id) WHERE t.purpose IN ('research','history') ORDER BY r.trial_id,r.ts_event_ns",
}
data = {"gen": gen}
for k, q in Q.items():
    p = subprocess.run(["dolt", "sql", "-r", "json", "-q", q], cwd=repo, capture_output=True, text=True)
    if p.returncode: sys.exit(f"{gen} {k}: {p.stderr[-800:]}")
    data[k] = (json.loads(p.stdout) if p.stdout.strip() else {}).get("rows", [])
json.dump(data, open(out, "w")); print(gen, {k: len(v) for k, v in data.items() if k != "gen"})
```

</details>

<details>
<summary><code>selftest2.py</code></summary>

```python
"""Synthetic ledgers only. usage: LESSONS_ROOT=/tmp/lessons2-5155-20261223/fake selftest2.py GAP SEED   writes fake exports with a planted development and holdout gap"""
import json, os, sys, numpy as np, gate2 as g
gap, seed = float(sys.argv[1]), int(sys.argv[2]); r = np.random.default_rng(seed); names = list(g.CLASS); gens = ["v0.4"] * 3 + ["v0.5"] * 3 + ["v0.6"] * 2 + ["v0.7"] + ["v0.8"] * 5
D = {k: dict(gen=k, line=[], reg=[], trial=[], ret=[]) for k in sorted(set(gens))}; tid = rid = 0
def series(s, n=400): x = r.normal(0, .01, n); x = (x - x.mean()) / x.std() * .01; return x + s * .01 / 365 ** .5
def trial(d, L, purpose, reg, src, s, at, win):
    global tid; tid += 1; d["trial"].append(dict(trial_id=tid, line_id=L, purpose=purpose, reg=reg, src=src, trade_start=win[0], trade_end=win[1], status="passed", sealed_at=at)); d["ret"] += [dict(trial_id=tid, x=float(x)) for x in series(s)]; return tid
for L, (n, k) in enumerate(zip(names, gens), 1):
    d = D[k]; d["line"].append(dict(line_id=L, name=n, dev_start="2021-10-01", dev_end="2024-10-01", created_at="2026-01-01")); dev, hw = ("2021-10-01", "2024-10-01"), ("2024-10-01", "2026-10-01"); best, hbest, ctl, seen = 0.0, 0.0, None, {}
    for j in range(int(r.integers(10, 48))):
        rid += 1; at = f"2026-01-{1 + j // 20:02d} {j % 20:02d}:{L:02d}:00"; du = sorted({"ABCDEFGH"[int(i)] + "1" for i in r.integers(0, 8, int(r.integers(1, 3)))}); rep = all(q in seen and not seen[q] for q in du)
        d["reg"].append(dict(registration_id=rid, line_id=L, retry_of=None, control_trial_id=ctl, duties=du if ctl else [], mechanism=[dict(direction="higher")], created_at=at)); y = r.normal(-.25, .35) + (gap * (not rep) if ctl else 0); s = best + y; h = hbest + .7 * y + r.normal(0, .2); src = f"s{rid}"
        t = trial(d, L, "research", rid, src, s, at.replace(":00", ":30"), dev); trial(d, L, "history", None, src, h, "2026-03-01", hw)
        for q in du: seen[q] = seen.get(q, False) or y > 0
        if ctl is None or y > 0: best, hbest, ctl = s, h, t
for k, d in D.items(): json.dump(d, open(f"{os.environ['LESSONS_ROOT']}/data/{k}.json", "w"))
```

</details>

## 10. 结果：INCONCLUSIVE，没有跑两组的回答

没有一个结果量达到 80% 功效，按预注册停止。没有调用任何模型，所以没有 ΔU、ΔP。

### 样本

428 个登记，去掉 17 个没有对照的、15 个没有有效配对的，并入重试，剩 **382 个案例，14 条线**。其中 144 个在开发期胜过对照，103 个胜出者有留出期读数。V 有 4 条线退出（胜出但全无留出期读数），剩 290 个案例、10 条线。

### 各门

| 门槛 | 要求 | V（样本外，首选） | G（开发期，备选） |
|---|---|---|---|
| K1 重复 / 其他 | 各 ≥ 40 | 46 / 244 | 47 / 335 |
| K1 两类各 ≥ 3 个的线 | ≥ 6 条 | **3，不过** | **3，不过** |
| K2 重复占比 | ≥ 0.20 | **0.159，不过** | **0.123，不过** |
| K3 误报（gap = 0） | ≤ 0.05 | 0.050，过 | 0.041，过 |
| K3 功效（gap = 0.10） | ≥ 0.80 | **0.32，不过** | **0.36，不过** |
| K4 差值，95% 区间 | 下端 > 0，上端 ≥ 0.10 | −0.039 [−0.123, +0.247]，不满足 | +0.076 [+0.026, +0.207]，满足，但只作描述 |
| K5 V 的估计 | ≥ 0 | **−0.039，不过** | |

### 有效样本

| | V | G |
|---|---|---|
| 线内相关（去线均值前） | 0.006 | 0.052 |
| 段内相关（去线均值后） | −0.049，按 0 用 | −0.014，按 0 用 |
| 残差标准差 | 0.222 | 0.186 |
| Kish 有效样本 | 251 | 161 |
| **差值的有效样本**，公式 / 模拟 | **56 / 69** | **86 / 63** |
| 功效，gap 0.05 / 0.10 / 0.15 / 0.20 / 0.30 | 0.14 / 0.32 / 0.46 / 0.61 / 0.78 | 0.19 / 0.36 / 0.55 / 0.68 / 0.84 |

- **线内相关不是主要障碍。** 382 个案例只值约 65 个，是因为重复只占 12%，又集中在 3 条线里。
- **所需样本**：预注册的公式给出 760 个案例，但它偏乐观。事后把账本复制 k 份再模拟（`need.py`，不看差值）：28 条线 764 个案例时 V、G 的功效是 0.65、0.66；**42 条线 1,146 个案例时 0.79、0.85**；56 条线时都是 0.93。约需现在的 3 倍。

### 怎么读

- **单位换细以后，出现了另一个障碍：在线内的登记里，重复本来就少。** 按职责计，只有 12%；第一次按路线计，12 个起点里有 6 个。12% 不可能再降 20 个百分点。索引若有用，用处在开新线时，不在线内。
- **G 的正差值不能当作代理成立。** 它的区间下端高于 0，但：不截断负值时差值是 −0.051 [−0.170, +0.126]，重复与其他的平均差不多（−0.023 与 −0.028），所以"其他"像是起伏更大，而不是平均更好；样本外的 V 方向相反；去掉 `liq-funding-dislocation` 一条线后只剩 +0.013；改成任一职责已证伪就算重复时，是 −0.007。
- V 的区间从 −0.12 到 +0.25，既不能说重复无害，也不能说有害。0.10 的差值没有被排除。

### 只报告（区间未作偏差校正，偏差不超过 0.005）

| 读法 | 重复数 V / G | V | G |
|---|---|---|---|
| 任一职责已证伪即算重复 | 74 / 108 | −0.073 [−0.165, +0.022] | −0.007 [−0.067, +0.045] |
| 不分机制类 | 47 / 49 | −0.026 [−0.178, +0.233] | +0.045 [−0.137, +0.211] |
| 只看本线 | 48 / 49 | −0.004 [−0.062, +0.219] | +0.093 [+0.081, +0.271] |
| 只看最近一次尝试 | 115 / 142 | −0.015 [−0.059, +0.058] | +0.039 [+0.012, +0.097] |
| v0.4–v0.5 | 12 / 12 | −0.079 [−0.933, +0.489] | +0.051 [+0.009, +0.169] |
| v0.6–v0.8 | 34 / 35 | −0.110 [−0.250, +0.124] | +0.058 [−0.055, +1.555] |

逐一去掉一条线：V 在 −0.104 到 −0.010 之间，G 在 +0.013 到 +0.096 之间。

### 限制

- V 只覆盖 10 条线，且 41 个胜出者没有留出期读数，由同线的其他胜出者代替。
- 两类都有 ≥ 3 个案例的线只有 3 条，按线重抽的区间不稳；最后一行 1.555 的上端就是例子。
- 预测对了判决、重复的数量和线内相关；没有料到 G 的功效只有 0.36（预计约 0.80），也没有料到 G 的差值会到 0.076。
- 第 8 节的限制都仍成立。

### 下一条路

等账本长到约 42 条线不现实，在同一代理上再换单位也没有用。要换的是**设计**，直接量价值，不再经过"重复是否更差"：

1. 从已回放的登记里构造选择题：同一决策时刻的几个真实提议，其中一个属于已证伪的类别，每个的样本外价值 V 账本里已经有。
2. 同一份材料，一组附索引，一组不附，盲选一个。U = 所选提议的 V，P = 选中 V 高者的比例。这样两组配对，路线和时代的差别抵消。
3. 粗略估算（假设 V 的标准差 0.22、三成案例两组选择不同，配对差的标准差约 0.17）：检出 0.05 约需 90 个案例，检出 0.02 约需 570 个。现有材料最多约 47 个含重复的案例，所以先要预注册怎样凑案例（例如把同一机制类不同时刻的提议配在一起），并先算功效。
4. 题目最好取自开新线的时刻，因为重复集中在那里。

### 执行记录

- 冻结的脚本没有改动。读数据后新增 `recount2.py` 与 `need.py`，不进判定。`recount2.py` 不用 `gate2.py` 的读取与标签代码，在 SQL 里算夏普，按时间顺序重建标签，得到相同的 382 / 47 / 335、144 个胜出者和相同的 G 均值（0.0304 与 0.1184）。
- v0.8 归档的文件清单前后一致。各代副本的 Dolt 提交在 `out/heads.txt`。
- 原始输出：`/tmp/lessons2-5155-20261223/`（`out/design.json`、`out/gate.json`、`out/recount.log`、`out/need.log`、`data/`、`scripts/`）。

<details>
<summary><code>recount2.py</code>（sha256 <code>c1484701e45dd6857be6a89515db3ed1c4ded5dfb195c3de1f1bbbb8e9820545</code>）</summary>

```python
"""After the run, not in the verdict. Labels and counts rebuilt with SQL-side Sharpe and a time-ordered walk; no import of gate2's loader or labels."""
import collections, concurrent.futures as cf, json, subprocess
import statistics as st
O="/tmp/lessons-5155-20261223/repos"; src=open("/tmp/lessons2-5155-20261223/scripts/gate2.py").read(); i=src.index("CLASS = "); CLASS=eval(src[i+8:src.index("}",i)+1])
Q="""SELECT l.name,COALESCE(g.retry_of,0) retry,g.registration_id reg,g.control_trial_id ctl,g.created_at at,JSON_EXTRACT(g.body,'$.changed_duties') duties,JSON_EXTRACT(g.body,'$.prediction.mechanism') mech,t.trial_id,t.trade_start s,t.trade_end e,u.created_at sealed,u.status,
 (SELECT IF(COUNT(*)>=60,AVG(native_return)/STDDEV_POP(native_return)*SQRT(365),NULL) FROM run_return r WHERE r.trial_id=t.trial_id) sr
 FROM research_registration g JOIN research_line l USING(line_id) LEFT JOIN trial t ON t.research_registration_id=g.registration_id AND t.purpose='research' LEFT JOIN run u ON u.trial_id=t.trial_id ORDER BY g.registration_id"""
js=lambda v: json.loads(v) if isinstance(v,str) else v
def one(g):
    X=json.loads(subprocess.run(["dolt","sql","-r","json","-q",Q],cwd=f"{O}/gen-{g}",capture_output=True,text=True,check=True).stdout)["rows"]; up={x["reg"]:x["retry"] for x in X}; T={x["trial_id"]:x for x in X if x.get("trial_id")}; G=collections.defaultdict(list); H={}
    for x in X:
        r=x["reg"]
        while up[r]: r=up[r]
        G[r].append(x)
        if x["reg"]==r: H[r]=x
    P=[]
    for r,xs in G.items():
        h=H[r]; c=T.get(h.get("ctl")); du=js(h.get("duties")); m=js(h.get("mech")) or []
        if not c or not du or (m and all(z.get("direction")=="unchanged" for z in m)): continue
        ok=lambda z: z.get("status")=="passed" and z.get("sr") is not None; v=[float(z["sr"]) for z in xs if ok(z) and ok(c) and (z["s"],z["e"])==(c["s"],c["e"])]
        if v: P.append((str(h["at"]),max(str(z["sealed"]) for z in xs if z.get("sealed")),CLASS[h["name"]],set(du),max(v)-float(c["sr"])))
    ev=sorted([(p[1],0,i) for i,p in enumerate(P)]+[(p[0],-1,i) for i,p in enumerate(P)]); tried,won,rep=set(),set(),{}
    for _,k,i in ev:
        keys={(P[i][2],q) for q in P[i][3]}
        if k: rep[i]=keys<=tried and not keys&won
        else: tried|=keys; won|=keys if P[i][4]>0 else set()
    return [(rep[i],min(1,max(0,p[4]))) for i,p in enumerate(P)]
with cf.ThreadPoolExecutor(5) as ex: Z=[z for o in ex.map(one,[f"v0.{k}" for k in range(4,9)]) for z in o]
a=[y for r,y in Z if r]; b=[y for r,y in Z if not r]; print("cases",len(Z),"repeats",len(a),"others",len(b),"mean G repeat",st.fmean(a),"other",st.fmean(b),"adopted",sum(y>0 for _,y in Z))
```

</details>

<details>
<summary><code>need.py</code>（sha256 <code>304cee2cc0e8189f2789231d4ace772f447b9566dc8d0db9d0eb5be16a6b8b4b</code>）</summary>

```python
"""After the run, not in the verdict: gate power at a gap of 0.10 if the ledger were k copies of itself (k x 14 lines). Blind to the measured gap."""
import gate2 as g
if __name__ == "__main__":
    C, _ = g.cases()
    for k in (2, 3, 4):
        X = [dict(c, gen=f"{c['gen']}#{j}", line=f"{c['line']}#{j}") for j in range(k) for c in C]; S = g.simulate(X, [(y, h) for y in "VG" for h in (0.0, g.GAP)], 3)
        for y in "VG": b = S[y, 0.0][:, 0].mean(); print(k, "lines", 14 * k, "cases", len(X), y, "power %.3f size %.3f" % ((S[y, g.GAP][:, 2] - b > 0).mean(), (S[y, 0.0][:, 2] - b > 0).mean()), flush=True)
```

</details>
