# 关线历史测试回放哪些候选：规则 A 预注册（2026-12-24）

状态：**INCONCLUSIVE（不定），不改**。第一次比较八个设置都不过规则 A，但校准没有复现最好的运行何时出现（第 13 节）；补上后，推荐模型差 5 个向量没过关卡，没有再比较（第 15 节）。另有一个不改变通过名单的省时间办法，待所有者决定（第 17 节）。第 1–10 节与脚本在拟合推荐模型和任何比较之前提交，之后不改。关联 [#6236](https://github.com/qOeOp/trade/issues/6236)。属 S2/S3 类（[change-classes](../../.agents/skills/product-doctor/references/change-classes.md)），按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）判。只做实验：不改产品、技能、账本或门槛。

所有者原话（2026-12-24）：「你说说什么算到位 给个标准 不至于错过好的策略 也不至于局部大量调参浪费算力 造成close line的压力」；对"最多回放 5 个推荐版本"的提议：「开会话做实验，两个分开测」。"什么时候建议关线"是另一个实验，不在本文内。

## 1. 今天的做法（代码核对）

- 参与者：路线上每个有通过的研究运行、且在第一个历史试验之前登记的源码（`ledger.lines.history_participants`），再去掉没有经济证据的（`report.history.candidates`）。网格邻点和纯调参都在内。
- 每个参与者回放每一段：否决年、开发期对照、留出期、前向段。
- 留出期门槛是紧缩夏普 ≥ 0.5，等价于"留出期夏普 ≥ SR0"，SR0 = √V × f(N)。N = 参与者数 + 此前看过这段留出期的搜索；V = 参与者留出期夏普的样本方差。
- 第一次运行就固定候选，不能重做。

## 2. 各组

"规则不同"沿用产品现有定义：去掉数字后语法树不同（`report.iteration.rules_of`）；只改数字的版本算同一条规则。

| 组 | 回放哪些 |
|---|---|
| 现行 | 全部参与者 |
| G（去掉网格点） | 每条规则一个版本：有站上平台的取其中开发期夏普最高者，否则取最高者 |
| K5、K3、K1 | 最终推荐版本，加上最近的、规则不同的较早推荐版本，共 5、3、1 个 |

关线后的选择各组相同：在回放过的候选里，取开发期门槛与平台、否决年、留出期都过的开发期夏普最高者。

**参与者变少同时改变三件事，分开测：**

| 门槛 | N | V | 用途 |
|---|---|---|---|
| own | 回放数 + 此前搜索 | 回放者的留出期方差 | **判决**：现行公式直接套在小集合上 |
| matched | 全部参与者 + 此前搜索 | 全部参与者的**开发期**夏普方差 | **判决**：门槛按全线的搜索量算，不需要多回放 |
| count | 全部 + 此前 | 回放者的留出期方差 | 只报告：只改回 N |
| spread | 回放数 + 此前 | 全部的开发期方差 | 只报告：只改回 V |
| same | 现行的门槛原样 | | 只报告：纯粹"少看几次"的作用；实际中不回放全部就算不出 |

**哪个计数是对的。** 开发期的挑选不读留出期，所以在留出期上能"碰巧通过"的只有真正回放过的候选，加上此前看过这段留出期的搜索；开发期的搜索量已经由开发期门槛的有效试验数收费。按多重检验，own 的 N 是诚实的。own 的问题在 V：两三个互相相似的推荐版本给出的方差又小又不稳，门槛会随机塌下去；只有 1 个时没有定义，产品判"未定"，所以 K1/own 永远不通过。把 N 留在全数是更保守的选择，不是更正确的选择。

## 3. 目标与判决

- U = E[1{推荐} × (真实样本外夏普 − 0.5)]，P = P(推荐了真实样本外夏普 ≥ 1 的候选)，δ = 0.02，差值都是新 − 现行。
- **共 8 个设置**：{G, K5, K3, K1} × {own, matched}。Bonferroni：每个区间取 99.375%。
- **规则 A**：总体上 ΔU 区间整体 > 0，ΔP 估计 ≥ 0 且下端 ≥ −δ；每一格 ΔU、ΔP 下端 ≥ −δ。不过的条款全都分辨不清（总体 U：上端 ≥ δ；其余：半宽 > δ）→ INCONCLUSIVE；否则 FAIL。多个通过时取 P 最高的。
- **另报"守住"读数**（回答所有者的问题，**不能据此改产品**）：总体 ΔU 下端 ≥ −0.02，ΔP 下端 ≥ −min(0.02, 现行 P 的 10%)，并且每一格 ΔU、ΔP 下端 ≥ −0.02。界限的理由：0.02 是规则 A 对"损失"的现有定义；现行 P 可能只有 0.1 出头，0.02 会放过六分之一的损失，所以再加"最多丢十分之一的好线"。
- 规则 A 要求 U **严格提高**，而本提议主要是省时间。少看几次本身只会少找到，不会多找到，所以预期很难通过。要不要为省时间接受"守住"，是改验收标准（M 类），由所有者决定。

## 4. 模拟器与校准

- **沿用** [Euler 第二次](euler-grid-rule-a-second-attempt-20261223.zh.md)的模型与 552 个接受向量（`euler_sim.py` SHA-256 `80ac5b18…4b60`，`fit.npz` `e127afed…9c59`）：14 条线、531 个研究运行，13 项账本读数两次独立重读全中。各组读**同一条**模拟线，配对是天然的。
- **新增一项：推荐模型。** 按规则出现的先后，某条规则的版本开发期夏普高于（当前推荐者 − t）时，推荐换成它。t 是唯一的新参数，取值 {0, 0.05, 0.1, 0.2, 0.3, 0.45, 0.6, 0.8, 1.0}。
  - 目标（只读开发期一侧，已测）：14 条线合计推荐过 97 条不同规则（每条线 2–14，中位 7）；最终推荐者在本线各规则里的开发期分位平均 0.938。
  - 容差：两项都落在该向量、该 t 模拟 100 份账本的 2.5%–97.5% 区间内。至少 50 个不同向量被接受才比较，否则 INCONCLUSIVE，不报告比较。接受的（向量, t）组成总体。
- **此前搜索数**：各线实测，同代其他线交易窗口与留出期重叠、有运行的试验数，0–153，中位约 90。没有按合约筛，是上限。

## 5. 总体、格子、功效

- **总体**：约 400,000 条线。区间用两级自助法（向量重抽，加线内正态误差）。
- **格子** 192 个，每格 40,000 条线：真实优势 {0, 0.7, 1.3, 2.0} × 样本外延续 {0.3, 0.9} × 年化波动 {15%, 30%} × 曲面 {平台, 尖峰} × 搜索形状 {24 条规则无网格；12 条规则带 4 个 5 点网格，共 28 点；6 条规则全是网格，共 42 点} × 此前搜索 {0, 150}。避开优势恰为 1（[仓位常数实验](sizing-constant-rule-a-experiment-20261223.zh.md)第 13.4 节的教训）。其余参数取接受集中位，t 取接受集中位。
- **功效**：检出 δ、双侧 0.00625、功效 80% 需 n = ((2.73 + 0.84)·σ/δ)² ≈ 32,000（σ 保守取 1）。每格 40,000 条够用；总体更够。
- **只报告的总体**：此前搜索为 0；为 250；以及不要求开发期门槛与平台（`anypass`：产品的 Live 准入只看否决年与留出期）。
- **成本读数**：每条线回放的候选数 × 段数；时间用账本实测的每段中位分钟数（0.3–30 分钟）。

种子 202612241。运行后不加样本、不换种子。

## 6. 早先结论哪些还成立

- **成立的机制**：#5177 第 5 轮的门 H 只检验一个按开发期选出的候选，在低波动、有优势的格子里丢 P，因为旧流程"每条线看留出期约 40 次"本身就能多找到一些真策略。本文的 `same` 列直接量这一项。
- **不能照搬的数字**：那时的门槛是 20/15 点阈值，不随看的次数变严，也不看波动；今天的 SR0 随 N 变严，多看的好处已被抵掉一部分。那时推荐"最后一个过关者"，今天取开发期最高者。那时的校准世界里没有真实夏普 ≥ 0.5 的线，P 恒为 0；现在的校准世界里有。
- [紧缩夏普门槛实验](dsr-closing-gate-experiment-20261219.zh.md)的两种模型没校准成功，本文不用。

## 7. 第二种设计：已关闭路线的留出期重读（描述，不参与选择）

主实验判决写定之后再做。取归档账本（v0.4、v0.5、v0.8）里已关闭的线，用存下的留出期与否决年读数，按每个设置重算谁通过。

- 能说明：在真实路线上，各设置会不会改变通过名单，省多少段回放。
- 不能说明：哪个设置更会找好策略。留出期就是检验本身，没有另一份"真值"；只有 8 条线，留出期重叠且已用过；它们是按旧目标研究的。
- 不用它选 K。不读 `pa-intraday-session-momentum`，也不读现行账本。

## 8. 预测（运行前写下）

- 推荐模型能校准（把握约七成），t 约 0.1–0.3。
- `same` 下 ΔP 全为负：G 很小，K5 约 −0.01，K1 最大，约 −0.03。
- own 门槛在 K3 塌得最厉害，噪声推荐上升，格子里 ΔU 有明显损失；K1/own 永不通过，丢掉全部 P。
- matched 与现行门槛接近。G/matched 最可能"守住"；K5/matched 在总体上守住，在"24 条规则"的格子里可能不过。
- 规则 A：八个设置都 FAIL 的把握约八成。

## 9. 局限（事先知道的）

- 真实的推荐是 Agent 的判断，模型只用开发期夏普加一个容差。
- 否决年与留出期的真实夏普取相同，留出期之后不再衰减。
- 网格邻点按坐标定；15 个参数对 13 项读数，沿用的结构是看过第一次拟合后选的。
- 14 条线多数按旧的 20/15 目标研究，新规则下推荐的节奏可能不同。
- 若采用，被略去的候选永远不能再测：第一次运行就固定了候选，之后不能补。候选名单必须能从第一次历史试验之前的推荐记录推出，不需要新字段。

## 10. 脚本

`rec.sh 账本目录 代 输出目录`（只读归档副本）；仓库根目录 `PYTHONPATH=. python ledger_facts.py EULER_DATA 输出目录 W/data/facts.json`；`closing_sim.py recfit W`、`pop W measured|zero|p250|anypass`、`cells W i n`、`judge W`。`euler_sim.py` 全文在 Euler 第二次的文档里。冒烟（`smoke.py`，编造的参数）：现行组与 `euler_sim.score` 逐条相同；K1/own 永不通过；`same` 下 K1 ⊆ K3 ⊆ K5 ⊆ G ⊆ 现行。

### rec.sh

SHA-256 `fdb170a1ae1965793e77cfe659c77b6f1bf4297fda2cd0040d30ed76849abde5`

```sh
#!/bin/zsh
# Read-only SELECTs from one archived ledger copy. Usage: rec.sh LEDGER_DIR GEN OUT_DIR
set -e
cd $1; G=$2; O=$3
q() { dolt sql -r csv -q "$2" > $O/$G.$1.csv }
q recs "SELECT j.judgment_id, j.line_id, j.created_at, j.supersedes, s.seq, s.role, s.source_sha256 AS c FROM judgment j JOIN judgment_subject s ON s.judgment_id = j.judgment_id WHERE j.kind = 'recommendation' AND s.source_sha256 IS NOT NULL ORDER BY j.judgment_id, s.seq"
q alltrials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256 AS c, t.trade_start AS s, t.trade_end AS e, t.created_at AS opened, r.status, r.created_at AS sealed FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id ORDER BY t.trial_id"
q lines "SELECT line_id, name, dev_start, dev_end FROM research_line ORDER BY line_id"
```

### ledger_facts.py

SHA-256 `d1798ea603736016afc2466f8df7f6ee1a40e748356c94fcfd59b953412267c4`

```python
"""Development-side facts of the archived lines for the recommendation model and the closing cost. Reads no holdout
return. Usage (repository root): PYTHONPATH=. python ledger_facts.py EULER_DATA RECS_DATA OUT.json"""
import base64, csv, json, math, statistics as st, sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import numpy as np
from report import iteration
csv.field_size_limit(10**9)
E, D, OUT = sys.argv[1:4]
rd = lambda p: list(csv.DictReader(open(p)))
T = lambda s: datetime.fromisoformat(s.strip()).replace(tzinfo=timezone.utc) if s and s.strip() else None
sr = lambda x: float(np.mean(x) / np.std(x, ddof=1) * math.sqrt(365)) if len(x) > 2 and np.std(x) > 0 else None
out = []
for g in ("v04", "v05", "v06", "v07", "v08"):
    cands = {c["c"]: c for c in rd(f"{E}/{g}.cands.csv")}; rules = {}
    def rule(c):
        if c not in rules:
            try: rules[c] = iteration.rules_of(base64.b64decode(cands[c]["b64"]))
            except SyntaxError: rules[c] = c
        return rules[c]
    def core(c):
        while c in cands and cands[c]["parent"] in cands and rule(cands[c]["parent"]) == rule(c): c = cands[c]["parent"]
        return c
    recs, al = rd(f"{D}/{g}.recs.csv"), rd(f"{D}/{g}.alltrials.csv")
    research = {t["trial_id"]: t for t in al if t["purpose"] == "research" and t["status"] == "passed"}
    ret = defaultdict(list)
    for r in rd(f"{E}/{g}.ret.csv"):
        if r["trial_id"] in research: ret[r["trial_id"]].append((int(r["ts_event_ns"]), float(r["native_return"])))
    for l in rd(f"{D}/{g}.lines.csv"):
        lid, de = l["line_id"], T(l["dev_end"]); he = de.replace(year=de.year + 2)
        mine = [t for t in al if t["line_id"] == lid]; dev = {}
        for t in mine:
            if t["trial_id"] in research:
                a, b = T(t["s"]).timestamp() * 1e9, T(t["e"]).timestamp() * 1e9
                v = [q for ts, q in sorted(ret[t["trial_id"]]) if a <= ts < b]
                if len(v) >= 180 and sr(v) is not None: dev[t["c"]] = sr(v)
        best = {}
        for c, v in dev.items(): best[core(c)] = max(v, best.get(core(c), -9))
        seq = [r["c"] for r in recs if r["line_id"] == lid and r["role"] == "recommended" and r["c"] in dev]
        vers = list(dict.fromkeys(core(c) for c in reversed(seq)))
        hist = [t for t in mine if t["purpose"] == "history" and T(t["sealed"])]
        prior = sum(1 for t in al if t["line_id"] != lid and t["status"] and T(t["s"]) and T(t["s"]) < he and de < T(t["e"]))
        m = [(T(t["sealed"]) - T(t["opened"])).total_seconds() / 60 for t in hist]
        out.append(dict(gen=g, name=l["name"], runs=len(dev), groups=len(best), rec_groups=len(vers), prior=prior,
                        final_pct=float(np.mean([v < best[vers[0]] - 1e-12 for k, v in best.items() if k != vers[0]])) if vers and len(best) > 1 else None,
                        segment_minutes=round(st.median(m), 1) if m else None, history_trials=len(hist)))
        print(json.dumps(out[-1]))
json.dump(out, open(OUT, "w"), indent=1)
```

### closing_sim.py

SHA-256 `bc8ce1179ad635fc4493845a951cf27d7389a2c5af9cc24f282e16785d1c4a9e`

```python
"""Rule A experiment: which candidates a line's closing history test replays. Specification:
docs/plans/closing-candidates-experiment-20261224.zh.md. Lines come from euler_sim.sim (arm "hist") unchanged; every
arm reads the SAME simulated line, so the comparison is paired by construction.
Usage: python closing_sim.py CMD W [PROCS]
  recfit W   tolerance of the recommendation model on the accepted vectors -> W/out/recfit.json, recfit.npz
  pop W TAG  population TAG (measured | zero | p250 | anypass)              -> W/out/pop_TAG.npz
  cells W I N   cells I::N                                                  -> W/out/cells_I.npz
  judge W    intervals and verdicts                                        -> W/out/judge.json
"""
import itertools, json, math, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import euler_sim as S

SEED, DELTA = 202612241, 0.02
SETS, BARS = ("G", "K5", "K3", "K1"), ("own", "count", "spread", "matched", "same")
JUDGED = [(s, b) for s in SETS for b in ("own", "matched")]           # 8 settings: Bonferroni
ALPHA = 0.05 / len(JUDGED); Z = S.ND.inv_cdf(1 - ALPHA / 2)
TOL = (0.0, 0.05, 0.1, 0.2, 0.3, 0.45, 0.6, 0.8, 1.0)                  # tolerance grid, annualized development Sharpe
R_REC, POP_LINES, CELL_LINES, BOOT, MIN_ACC = 100, 400000, 40000, 2000, 50
_n = np.arange(2, 2001); FACTOR = np.concatenate([[0, 0], [(1 - S.EG) * S.ND.inv_cdf(1 - 1 / k) + S.EG * S.ND.inv_cdf(1 - 1 / (k * math.e)) for k in _n]])
bar = lambda V, N: np.maximum(0, np.sqrt(V) * FACTOR[N])               # SR0 at integer trial counts, annualized


def plateau(read, sk, xs):
    """Trials that pass the development gate together with every grid neighbour (as euler_sim.recommend)."""
    R, T, _ = read.shape; dev = read[..., 0]; r = np.arange(R)[:, None, None]; ms = np.clip(S.msc(sk), 0, 1)
    dp = dev >= S.floor(dev.var(1, ddof=1), T / (1 + (T - 1) * ms))[:, None]; plat = dp.copy(); at = 0
    for x in xs:
        K = x.shape[1]
        if K > 1: plat[:, at:at + K] &= dp[:, at:at + K][r, S.near(x)].all(2)
        at += K
    return plat


def versions(dev, plat, sizes, tol):
    """rep [R, E]: each rule's version (highest development Sharpe among those on a plateau, else among all). back
    [R, E]: 0 for the finally recommended rule, 1 for the recommended one before it, ...; -1 never recommended. A rule is
    recommended when its version reads above the recommended one's reading less `tol`."""
    R = len(dev); key = dev + 100.0 * plat; reps, at = [], 0
    for K in sizes: reps.append(at + key[:, at:at + K].argmax(1)); at += K
    rep = np.stack(reps, 1); rd = np.take_along_axis(dev, rep, 1); inc = np.full(R, -np.inf); took = np.zeros(rep.shape, bool)
    for i in range(rep.shape[1]): took[:, i] = rd[:, i] > inc - tol; inc = np.where(took[:, i], rd[:, i], inc)
    back = np.where(took, took[:, ::-1].cumsum(1)[:, ::-1] - 1, -1); return rep, back, rd


def arms(read, oos, sk, xs, vol, prior, tol, anypass=False):
    """Per line: columns (u, p, recommended, true <= 0, replayed) for `cur`, then for every set x bar."""
    R, T, _ = read.shape; dev, hold = read[..., 0], read[..., 1]; r = np.arange(R); plat = plateau(read, sk, xs)
    rep, back, _ = versions(dev, plat, [x.shape[1] for x in xs], tol); veto = (read[..., 2:] >= vol / 2).all(2)
    ok = veto if anypass else veto & plat; Vh, Vd = hold.var(1, ddof=1), dev.var(1, ddof=1); full = np.full(R, T + prior)
    def out(mask, b):
        k = np.where(mask & ok & (hold >= b[:, None]), dev, -np.inf); i = k.argmax(1); rec = k[r, i] > -np.inf; th = oos[r, i]
        return [rec * (th - 0.5), rec & (th >= 1), rec, rec & (th <= 0), mask.sum(1)]
    now = bar(Vh, full); cols = out(np.ones((R, T), bool), now)
    for s in SETS:
        keep = back >= -1 if s == "G" else (back >= 0) & (back < int(s[1:])); mask = np.zeros((R, T), bool)
        np.put_along_axis(mask, rep, keep, 1); n = mask.sum(1); mu = np.where(mask, hold, 0).sum(1) / n
        with np.errstate(divide="ignore", invalid="ignore"): V = np.where(n > 1, (np.where(mask, hold - mu[:, None], 0) ** 2).sum(1) / (n - 1), np.inf)  # one reading: undefined, never passes
        for b in (bar(V, n + prior), bar(V, full), bar(Vd, n + prior), bar(Vd, full), now): cols += out(mask, b)
    return np.stack(cols, 1).astype(np.float32)


def batch(job):
    l, p, R, key, prior, tol, anypass = job; read, oos, sk, xs = S.sim(l, p, R, np.random.default_rng(key), "hist"); return arms(read, oos, sk, xs, l["vol"], prior, tol, anypass)


# ------------------------------------------------------------------ recommendation model
def recjob(job):
    i, p = job; H = S.G["hist"]; rng = np.random.default_rng([SEED, 1, i]); com = np.stack([rng.standard_normal((R_REC, len(H))) @ S.between(C, p["h"]).T for C in S.G["cross"]], 2)
    n, pct = np.zeros((len(TOL), R_REC)), np.zeros((len(TOL), R_REC))
    for li, l in enumerate(H):
        read, _, sk, xs = S.sim(l, p, R_REC, rng, "hist", com[:, li]); plat = plateau(read, sk, xs)
        for t, tol in enumerate(TOL):
            rep, back, _ = versions(read[..., 0], plat, [x.shape[1] for x in xs], tol)
            best = np.stack([read[:, a:b, 0].max(1) for a, b in itertools.pairwise(np.cumsum([0] + [x.shape[1] for x in xs]))], 1); last = best[np.arange(R_REC), (back == 0).argmax(1)]
            n[t] += (back >= 0).sum(1); pct[t] += (best < last[:, None] - 1e-12).sum(1) / (best.shape[1] - 1) / len(H)
    return [[*np.quantile(n[t], [.025, .5, .975]), *np.quantile(pct[t], [.025, .5, .975])] for t in range(len(TOL))]


def vectors(W):
    S.init(W); H = S.G["hist"]; A = np.unique(np.load(f"{W}/out/fit.npz")["accepted"], axis=0); return H, [S.params(v, H, S.G["obs"]["rho_grid"]) for v in A], A


def recfit(W, procs):
    H, ps, A = vectors(W); F = json.load(open(f"{W}/data/facts.json")); assert [f["name"] for f in F] == [l["name"] for l in H]
    obs = (sum(f["rec_groups"] for f in F), float(np.mean([f["final_pct"] for f in F])))
    with ProcessPoolExecutor(procs, initializer=S.init, initargs=(W,)) as ex: q = np.array(list(ex.map(recjob, list(enumerate(ps)), chunksize=4)))
    ok = (q[..., 0] <= obs[0]) & (obs[0] <= q[..., 2]) & (q[..., 3] <= obs[1]) & (obs[1] <= q[..., 5]); pairs = np.argwhere(ok)
    d = len(np.unique(pairs[:, 0])); np.savez(f"{W}/out/recfit.npz", pairs=pairs)
    res = dict(observed=dict(recommended_rules=obs[0], final_percentile=obs[1]), per_tolerance={str(t): dict(accepted=int(ok[:, i].sum()), rules=np.median(q[:, i, 1]).item(), percentile=np.median(q[:, i, 4]).item()) for i, t in enumerate(TOL)},
               pairs=len(pairs), distinct_vectors=d, gate=d >= MIN_ACC); json.dump(res, open(f"{W}/out/recfit.json", "w"), indent=1); print(json.dumps(res, indent=1))


# ------------------------------------------------------------------ population and cells
def population(W, tag, procs):
    H, ps, _ = vectors(W); F = json.load(open(f"{W}/data/facts.json")); pairs = np.load(f"{W}/out/recfit.npz")["pairs"]; assert json.load(open(f"{W}/out/recfit.json"))["gate"]
    per = math.ceil(POP_LINES / len(pairs) / len(H)); prior = lambda j: {"zero": 0, "p250": 250}.get(tag, F[j]["prior"])
    jobs = [(l, ps[i], per, [SEED, 2, a, j], prior(j), TOL[t], tag == "anypass") for a, (i, t) in enumerate(pairs) for j, l in enumerate(H)]
    with ProcessPoolExecutor(procs) as ex: x = np.stack(list(ex.map(batch, jobs, chunksize=16)))
    np.savez_compressed(f"{W}/out/pop_{tag}.npz", x=x.reshape(len(pairs), len(H), per, -1), vec=pairs[:, 0]); print(tag, x.shape)


def cells(base):
    """Edge x share kept out of sample x volatility x surface x shape of the search x earlier searches. The edge avoids
    1, where P's threshold turns on rounding (sizing-constant experiment, section 13.4)."""
    one = dict(x=[[0.0]], flat=False, eligible=False, D=1); g = lambda K, D: dict(x=S.design(K, D).tolist(), flat=False, eligible=False, D=D); out = {}
    shapes = dict(rules=[one] * 24, mixed=[one, one, g(5, 1)] * 4 + [one] * 4, grids=[g(5, 1), g(9, 2)] * 3)
    for edge, keep, vol, (surf, (a, lam)), (sh, eps), prior in itertools.product((0.0, 0.7, 1.3, 2.0), (0.3, 0.9), (0.15, 0.30), dict(plateau=(0.5, 0.5), spike=(0.5, 0.1)).items(), shapes.items(), (0, 150)):
        out[f"edge={edge} keep={keep} vol={vol} {surf} {sh} prior={prior}"] = (dict(episodes=eps, n_veto=1, dev_days=1096, vol=vol), dict(base, m=edge, s=0.0, a=a, lam=lam, phi_c=keep, phi_g=keep), prior)
    return out


def runcells(W, i, n, procs):
    f = json.load(open(f"{W}/out/fit.json")); base = {k: f["quantiles"][k][1] for k in [*S.NAMES, "n"]}; pairs = np.load(f"{W}/out/recfit.npz")["pairs"]; tol = float(np.median(np.array(TOL)[pairs[:, 1]]))
    cs = cells(base); names = list(cs)[i::n]; B = 20; idx = {k: c for c, k in enumerate(cs)}; keep = [0, 1, 2, 3, 4]
    jobs = [(cs[k][0], cs[k][1], CELL_LINES // B, [SEED, 3, idx[k], b], cs[k][2], tol, False) for k in names for b in range(B)]
    with ProcessPoolExecutor(procs) as ex: x = np.stack(list(ex.map(batch, jobs, chunksize=1))).reshape(len(names), CELL_LINES, -1)
    c = lambda s, b: 5 * (1 + SETS.index(s) * len(BARS) + BARS.index(b)); m = lambda v, z=Z: [float(v.mean()), float(v.mean() - z * v.std(ddof=1) / math.sqrt(len(v))), float(v.mean() + z * v.std(ddof=1) / math.sqrt(len(v)))]
    json.dump({k: dict(cur=y[:, :5].mean(0).tolist(), **{f"{s}/{b}": dict(dU=m(y[:, c(s, b)] - y[:, 0]), dP=m(y[:, c(s, b) + 1] - y[:, 1]), arm=y[:, c(s, b):c(s, b) + 5].mean(0).tolist()) for s in SETS for b in BARS}) for k, y in zip(names, x)}, open(f"{W}/out/cells_{i}.json", "w"))
    print("cells", i, len(names))


# ------------------------------------------------------------------ judging
def summary(W, tag):
    """Two-level bootstrap: parameter vectors resampled (all tolerances of a vector together), then the normal error within."""
    z = np.load(f"{W}/out/pop_{tag}.npz"); x, vec = z["x"].astype(float), z["vec"]; u = np.unique(vec); g = np.random.default_rng([SEED, 4]); res = {}
    pair_mean = lambda d: (np.array([d[vec == v].mean() for v in u]), np.array([math.sqrt((d[vec == v].reshape(d[vec == v].shape[0], -1).var(1, ddof=1) / d[0].size).mean() / (vec == v).sum()) for v in u]))
    ii = g.integers(0, len(u), (BOOT, len(u))); e = g.standard_normal(ii.shape)
    def q(d):
        m, s = pair_mean(d); b = (m[ii] + s[ii] * e).mean(1); return [float(m.mean()), *map(float, np.quantile(b, [ALPHA / 2, 1 - ALPHA / 2]))]
    lvl = lambda c: [float(pair_mean(x[..., c + k])[0].mean()) for k in range(5)]; res["cur"] = lvl(0); res["lines"] = int(np.prod(x.shape[:3]))
    for (a, s), (b, br) in itertools.product(enumerate(SETS), enumerate(BARS)):
        c = 5 * (1 + a * len(BARS) + b); res[f"{s}/{br}"] = dict(dU=q(x[..., c] - x[..., 0]), dP=q(x[..., c + 1] - x[..., 1]), dNoise=q(x[..., c + 3] - x[..., 3]), arm=lvl(c), differ=float(((x[..., c] != x[..., 0]) | (x[..., c + 2] != x[..., 2])).mean()))
    return res


def judge(W):
    pop = {t: summary(W, t) for t in ("measured", "zero", "p250", "anypass") if os.path.exists(f"{W}/out/pop_{t}.npz")}; cs = {}; i = 0
    while os.path.exists(f"{W}/out/cells_{i}.json"): cs.update(json.load(open(f"{W}/out/cells_{i}.json"))); i += 1
    assert len(cs) == 192, len(cs); main = pop["measured"]; verdict = {}; half = lambda c: (c[2] - c[1]) / 2
    for s, b in JUDGED:
        k = f"{s}/{b}"; m = main[k]; bad = []
        if not m["dU"][1] > 0: bad.append(("rule 1 U", m["dU"][2] < DELTA))
        if not (m["dP"][0] >= 0 and m["dP"][1] >= -DELTA): bad.append(("rule 1 P", half(m["dP"]) <= DELTA))
        low = [(n, w, c[k][w]) for n, c in cs.items() for w in ("dU", "dP") if c[k][w][1] < -DELTA]; bad += [(f"rule 2 {w} {n}", half(v) <= DELTA) for n, w, v in low]
        keep = m["dU"][1] >= -DELTA and m["dP"][1] >= -min(DELTA, 0.1 * main["cur"][1]) and not low
        verdict[k] = dict(rule_a="PASS" if not bad else "FAIL" if any(r for _, r in bad) else "INCONCLUSIVE", keeps_finding_power=keep, clauses=[n for n, _ in bad if n.startswith("rule 1")], cells_failed=len(low),
                          worst_dU=min((c[k]["dU"][0], n) for n, c in cs.items()), worst_dP=min((c[k]["dP"][0], n) for n, c in cs.items()))
    json.dump(dict(population=pop, verdict=verdict, cells=cs), open(f"{W}/out/judge.json", "w"), indent=1); print(json.dumps(dict(population=pop, verdict=verdict), indent=1))


if __name__ == "__main__":
    cmd, W, *a = sys.argv[1:]
    if cmd == "recfit": recfit(W, int(a[0]))
    elif cmd == "pop": population(W, a[0], int(a[1]))
    elif cmd == "cells": runcells(W, int(a[0]), int(a[1]), int(a[2]))
    else: judge(W)
```

### smoke.py

SHA-256 `e0846b6ee392d85412b180cb48e70a2bd83cc81b4d7abdbfb5580b939d7e1dbd`

```python
"""Invariants on invented parameters (not an accepted vector); prints no comparison number."""
import sys, time, numpy as np, euler_sim as S, closing_sim as C
p = dict(m=0.6, s=0.8, bF=0.5, sF=0.5, tau=0.5, phi_c=0.5, a=0.4, lam=0.7, phi_g=0.7, rho_c=0.5, kap=0.2, T=1.0, pb=0.1, B=1.0, h=0.4, n=0.3)
cs = C.cells(p); assert len(cs) == 192; t = time.time()
for name in list(cs)[100:192:13]:
    st, q, prior = cs[name]; q = dict(p, a=q["a"], lam=q["lam"]); read, oos, sk, xs = S.sim(st, q, 3000, np.random.default_rng(1), "hist")
    x = C.arms(read, oos, sk, xs, st["vol"], prior, 0.2); u, pp, k, th = S.score(read, oos, sk, xs, st["vol"], prior)
    assert np.allclose(x[:, 0], u, atol=1e-5) and (x[:, 1] == pp).all() and (x[:, 2] == (k >= 0)).all()          # today's arm = the calibrated simulator's own closing rule
    c = lambda s, b: 5 * (1 + C.SETS.index(s) * 5 + C.BARS.index(b))
    assert x[:, c("K1", "own") + 2].sum() == 0 and x[:, c("K1", "count") + 2].sum() == 0                          # one participant: undefined, never passes
    assert (x[:, c("K1", "same") + 2] <= x[:, c("K3", "same") + 2]).all() and (x[:, c("K3", "same") + 2] <= x[:, c("K5", "same") + 2]).all() and (x[:, c("K5", "same") + 2] <= x[:, c("G", "same") + 2]).all() and (x[:, c("G", "same") + 2] <= x[:, 2]).all()
    assert (x[:, c("K1", "own") + 4] == 1).all() and (x[:, c("K5", "own") + 4] <= 5).all() and (x[:, c("G", "own") + 4] == len(st["episodes"])).all() and (x[:, 4] == read.shape[1]).all()
    plat = C.plateau(read, sk, xs); rep, back, rd = C.versions(read[..., 0], plat, [y.shape[1] for y in xs], 0.0); last = rd[np.arange(3000), (back == 0).argmax(1)]
    assert np.allclose(last, rd.max(1)) and ((back == 0).sum(1) == 1).all()                                       # tolerance 0: the final one is the best
print("ok", round(time.time() - t, 1), "s for", 8 * 3000, "lines")
```

## 11. 结果：八个设置都 FAIL，不改

预注册提交 `3ce968c941a69667f9ca0dbbe0001a3063a176d8`，推送后才拟合与比较；脚本未改。本节的判决先于第 12 节的重读写定。

- **校准通过**：833 组（向量, t），507 个不同向量（要求 50）。账本推荐过 97 条不同规则、最终推荐者分位 0.938；t = 0.3 时模拟中位 100 条、0.957。
- **现行**：U 0.1699，P 0.1182，推荐率 17.0%，推荐了真实样本外夏普 ≤ 0 的线占 0.56%，每线回放 37.9 个候选。总体 408,170 条线，区间为 99.375%。

| 设置 | 每线回放 | ΔU | ΔP | 推荐了样本外 ≤ 0 的线 | 规则 A | "守住" | 越过 −δ 的区间（共 384） |
|---|---|---|---|---|---|---|---|
| G/own | 25.0 | −0.0036 [−0.0053, −0.0020] | −0.0014 [−0.0026, −0.0002] | 0.64% | FAIL | 否 | 113 |
| G/matched | 25.0 | +0.0009 [−0.0023, +0.0039] | +0.0004 [−0.0019, +0.0025] | 0.64% | FAIL | 否 | 191 |
| K5/own | 4.2 | −0.0151 [−0.0212, −0.0100] | +0.0050 [+0.0004, +0.0089] | 1.52% | FAIL | 否 | 183 |
| K5/matched | 4.2 | −0.0515 [−0.0577, −0.0460] | −0.0390 [−0.0431, −0.0356] | 0.41% | FAIL | 否 | 323 |
| K3/own | 2.8 | −0.0126 [−0.0195, −0.0067] | +0.0084 [+0.0036, +0.0128] | 1.74% | FAIL | 否 | 198 |
| K3/matched | 2.8 | −0.0576 [−0.0646, −0.0518] | −0.0444 [−0.0489, −0.0406] | 0.33% | FAIL | 否 | 369 |
| K1/own | 1 | −0.1699 [−0.1863, −0.1538] | −0.1182 [−0.1273, −0.1092] | 0 | FAIL | 否 | 384 |
| K1/matched | 1 | −0.0816 [−0.0906, −0.0735] | −0.0635 [−0.0691, −0.0583] | 0.19% | FAIL | 否 | 383 |

格子半宽最大 0.017 < δ，全部分辨得清，所以是 FAIL，不是功效不足。

**两个作用分开看（ΔP）：**

| 集合 | 只少看几次（same） | 只改 N 与 V 的合计（own − same） |
|---|---|---|
| G | −0.0071 | +0.0057 |
| K5 | −0.0473 | +0.0523 |
| K3 | −0.0527 | +0.0611 |
| K1 | −0.0706 | 无定义 |

- **少看本身代价很大。** 门槛不变时，K5 让找到好策略的机会从 11.8% 降到 7.1%，少了四成。留出期只有两年，读数误差约 0.7 个夏普；真正好的规则常常不是开发期最高的那几个，也可能碰巧读低。这与 #5177 第 5 轮门 H 的结论相同，在今天的门槛下仍成立。
- **K5/own 看似守住 P，靠的是门槛塌了。** 四五个相似版本的留出期方差小，门槛随之降低，推荐了样本外 ≤ 0 的线从 0.56% 升到 1.52%（2.7 倍），U 下降。其中方差的作用大于计数：只把 N 改回全数（count），ΔP 仍有 −0.0080；只把 V 改回（spread），ΔP 为 −0.0232。
- **G 在总体上几乎没有损失**（matched 与现行分不开），省约三分之一的回放。但网格多的格子（6 条规则、42 点）里 ΔU 平均 −0.03 到 −0.13，不能采用。"全是规则、没有网格"的格子里 G/own 与现行逐条相同，符合构造。
- 只报告的总体（此前搜索 0、250，以及不要求平台）里，K5/matched、K3/matched、K1 的 ΔU、ΔP 都明显为负。G 的符号随此前搜索数变化，幅度都在 0.01 以内。

## 12. 重读已关闭的线（描述，第 11 节判决提交之后才做）

8 条已关闭的线（v0.4 三条、v0.5 三条、v0.8 两条），每格是"过否决年与留出期 / 再加开发期门槛与平台"的候选数，括号内为留出期门槛（年化夏普）：

| 线 | 现行 | G/own | K5/own | K3/own | matched 各组 | K1/own |
|---|---|---|---|---|---|---|
| v05 15m-vol-breakout | 0/0（1.42） | 0/0（1.41） | 0/0（0.95） | **1/1（0.37）** | 0/0（2.54） | 无定义 |
| v05 pa-sweep-reclaim | **1/1（1.02）** | 0/0（1.30） | 0/0（0.47） | 0/0（0.52） | 0/0（1.96） | 无定义 |
| 其余 6 条 | 0/0（0.87–2.56） | 0/0 | 0/0（0.37–1.22；1 条无定义） | 0/0（0.12–1.09；1 条无定义） | 0/0（1.78–4.05） | 无定义 |

- **own 的门槛在真实账本上也塌**：K3/own 有定义的 7 条中位只有 0.43，唯一多出来的"通过"靠的是 0.37 的门槛。
- **matched 比现行严得多**：这些线的开发期夏普方差大于留出期方差。模拟里两者接近，所以模拟低估了它的严格程度。
- 不能说明哪个设置更会找好策略；不用它选 K。

## 13. 事后发现：校准没有复现"最好的运行何时出现"，第 11 节对 K 各组降为不定

比较之后做的核对（`order.py`，只读开发期）。起因是另一实验的会话指出校准从没检查过这一点。

- 含最好运行的那条规则在线内的平均位置：账本 **0.773**；552 个向量的模拟中位，10% / 50% / 90% 为 0.361 / 0.525 / 0.615。只有 **13 个**向量的 95% 区间包含账本值，远少于要求的 50 个。
- K 各组保留的正是**最近**的推荐版本。若真实路线越往后越好，K 丢掉的好策略就比模拟说的少。这个偏差的方向对 K 不利。
- 因此：按登记的条款八个设置是 FAIL，但**对 K5、K3、K1，这次比较不算在校准过的模拟器上做的，结论降为 INCONCLUSIVE**。G 不用推荐顺序，受影响较小，但用的是同一批向量，一并重跑。

## 14. 第二次尝试：预注册（拟合之前提交）

**已经看到的**：第 11–13 节全部数字，包括每个设置的 ΔU、ΔP。这不是盲的检验。两项新读数里，`late_best` 的账本值已看过；`late_hold` 没有算过。

**只改校准**，各组、U、P、δ、8 个设置、Bonferroni、判决写法、格子、样本量都不变。

- 目标由 13 项加到 15 项，容差规则相同（账本值落在模拟的 2.5%–97.5% 区间）：
  - `late_best`：含最好开发期运行的规则在线内的位置，各线平均；
  - `late_hold`：线内留出期夏普对规则先后位置的斜率。K 各组靠的就是"后来的版本样本外是否更好"。
- 模型结构与先验范围不变，粒子从第一次的 800 个出发（新的接受区包含在旧的里面）。算法、每向量模拟份数与"两次独立重读都全中"的要求不变。
- **关卡**：至少 50 个不同向量通过 15 项；推荐模型重新拟合后仍至少 50 个。任何一条不过 → **INCONCLUSIVE，不报告比较**，并写出下一次要改的模型结构。
- 种子：拟合 202612242，比较 202612243。
- **预测**：关卡能过的把握约五成。若过，K5/same 的 ΔP 会从 −0.047 缩小，但仍明显为负；K5/matched 仍不过规则 A。

脚本：`closing_sim.py` 只改种子一行；`euler_sim.py` 不变；新增 `refit.py`。

### reread.py

SHA-256 `ec42b64332589c83aac1ad577ae10b131e0f093ce54d14f57fab25455275aa7e`

```python
"""Section 7: closed lines' stored holdouts re-read under every setting. Descriptive; run after the verdict is written.
Usage (repository root): PYTHONPATH=.:SCRIPTS python reread.py EULER_DATA RECS_DATA OUT.json"""
import base64, csv, json, math, sys
from collections import defaultdict
from datetime import datetime, timezone
import numpy as np
import closing_sim as C
from ledger import lines
from report import iteration, measures
csv.field_size_limit(10**9)
E, D, OUT = sys.argv[1:4]; rd = lambda p: list(csv.DictReader(open(p)))
T = lambda s: datetime.fromisoformat(s.strip()).replace(tzinfo=timezone.utc) if s and s.strip() else None
sr = lambda x: float(np.mean(x) / np.std(x, ddof=1) * math.sqrt(365)) if len(x) > 2 and np.std(x) > 0 else None
hist = {(l["gen"], l["name"]): l for l in json.load(open(f"{E}/history.json"))}; out = []
for g in ("v04", "v05", "v08"):
    cands = {c["c"]: c for c in rd(f"{E}/{g}.cands.csv")}; rules = {}
    def rule(c):
        if c not in rules:
            try: rules[c] = iteration.rules_of(base64.b64decode(cands[c]["b64"]))
            except SyntaxError: rules[c] = c
        return rules[c]
    def core(c):
        while c in cands and cands[c]["parent"] in cands and rule(cands[c]["parent"]) == rule(c): c = cands[c]["parent"]
        return c
    recs, al, tr = rd(f"{D}/{g}.recs.csv"), rd(f"{D}/{g}.alltrials.csv"), rd(f"{E}/{g}.trials.csv"); ret = defaultdict(list)
    for r in rd(f"{E}/{g}.ret.csv"): ret[r["trial_id"]].append((int(r["ts_event_ns"]), float(r["native_return"])))
    for l in rd(f"{E}/{g}.lines.csv"):
        h = hist.get((g, l["name"]))
        if not l["closed_at"].strip() or h is None: continue
        ds, de = T(l["dev_start"]), T(l["dev_end"]); mine = [t for t in tr if t["line_id"] == l["line_id"]]; info = {}
        for t in mine:
            a, b = T(t["s"]), T(t["e"]); v = [q for ts, q in sorted(ret[t["trial_id"]]) if a.timestamp() * 1e9 <= ts < b.timestamp() * 1e9]; o = info.setdefault(t["c"], dict(veto={}, hold=None, dev=None))
            if t["purpose"] == "research" and len(v) >= 180: o["dev"] = sr(v)
            elif t["purpose"] == "history" and abs((a - de).days) < 5 and (b - a).days >= 700: o["hold"] = sr(v)
            elif t["purpose"] == "history" and b <= ds and 360 <= (b - a).days <= 370 and len(v) >= 300: o["veto"][t["s"]] = measures.annual_return(float(np.prod([1 + q for q in v])), len(v))
        info = {c: o for c, o in info.items() if o["dev"] is not None}; held = {c: o["hold"] for c, o in info.items() if o["hold"] is not None}
        years = max((len(o["veto"]) for o in info.values()), default=0); veto = {c: len(o["veto"]) == years and all(x >= 0 for x in o["veto"].values()) for c, o in info.items()}
        prior = next(f["prior"] for f in json.load(open(f"{D}/../x/data/facts.json")) if f["gen"] == g and f["name"] == l["name"])
        # the development gate with its plateau, on the grouping and coordinates of history.json (runs in the same order)
        first = {}
        for t in mine:
            if t["purpose"] == "research" and t["c"] in info: first.setdefault(t["c"], len(first))
        eps = defaultdict(list)
        for c in sorted(info, key=first.get): eps[core(c)].append(c)
        dev = np.array([info[c]["dev"] for c in info]); n = len(dev); ms = min(max(h["msc"], 0), 1); fl = C.S.floor(np.array([dev.var(ddof=1)]), np.array([n / (1 + (n - 1) * ms)]))[0]; plat = {}
        assert [len(v) for v in eps.values()] == [len(e["x"]) for e in h["episodes"]]
        for ep, e in zip(eps.values(), h["episodes"]):
            dp = np.array([info[c]["dev"] >= fl for c in ep]); nb = C.S.near(np.array(e["x"])[None])
            ok = dp if nb is None else dp & dp[nb[0]].all(1); plat.update(zip(ep, ok.tolist()))
        seq = [r["c"] for r in recs if r["line_id"] == l["line_id"] and r["role"] == "recommended" and r["c"] in info]; vers = {}
        for c in reversed(seq): vers.setdefault(core(c), c)
        G = [max(ep, key=lambda c: (plat[c], info[c]["dev"])) for ep in eps.values()]; sets = dict(all=list(info), G=G, **{f"K{k}": list(vers.values())[:k] for k in (5, 3, 1)})
        Vd = float(dev.var(ddof=1)); row = dict(gen=g, line=l["name"], candidates=n, rules=len(eps), prior=prior, holdouts=len(held), veto_years=years, sets={})
        for s, cs in sets.items():
            hs = [held[c] for c in cs if c in held]; V = float(np.var(hs, ddof=1)) if len(hs) > 1 else float("inf")
            for b, SR0 in dict(own=C.bar(V, len(cs) + prior), matched=C.bar(Vd, n + prior)).items():
                if s == "all" and b == "matched": continue
                falls = [c for c in cs if c in held and veto[c] and held[c] >= SR0]
                row["sets"][f"{s}/{b}"] = dict(replayed=len(cs), bar=round(float(SR0), 2), pass_history=len(falls), pass_all_gates=sum(plat[c] for c in falls), best_holdout=round(max(hs), 2) if hs else None)
        out.append(row); print(g, l["name"], n, "runs", {k: (v["replayed"], v["bar"], v["pass_history"], v["pass_all_gates"]) for k, v in row["sets"].items()})
json.dump(out, open(OUT, "w"), indent=1)
```

### posthoc.py

SHA-256 `b09a49bc4626510704342b42a83ce14a24acc1e744e5420e815346c755658fa9`

```python
"""POST HOC, reported only: where the best development run and the really good candidates sit in a line; the K5 loss by
tolerance; how many participants would still need their other segments if every holdout were replayed first."""
import json, sys, numpy as np
from concurrent.futures import ProcessPoolExecutor
import closing_sim as C
S = C.S
def one(job):
    l, p, R, key, prior = job; read, oos, sk, xs = S.sim(l, p, R, np.random.default_rng(key), "hist"); T = read.shape[1]; dev, hold = read[..., 0], read[..., 1]
    b = C.bar(hold.var(1, ddof=1), np.full(R, T + prior)); return [((dev.argmax(1) + 0.5) / T).mean(), (hold >= b[:, None]).sum(1).mean(), T, (oos >= 1).any(1).mean()]
if __name__ == "__main__":
    W = sys.argv[1]; H, ps, _ = C.vectors(W); F = json.load(open(f"{W}/data/facts.json")); pairs = np.load(f"{W}/out/recfit.npz")["pairs"]
    with ProcessPoolExecutor(3) as ex: y = np.array(list(ex.map(one, [(l, p, 40, [C.SEED, 5, i, j], F[j]["prior"]) for i, p in enumerate(ps) for j, l in enumerate(H)], chunksize=32))).reshape(len(ps), len(H), 4)
    obs = [(int(np.argmax([v for e in l["episodes"] for v in e["dev"]])) + 0.5) / sum(len(e["dev"]) for e in l["episodes"]) for l in H]
    acc = np.unique(pairs[:, 0]); pos = y[acc, :, 0].mean(1)
    print("best run position: ledger", round(float(np.mean(obs)), 3), np.round(obs, 2).tolist(), "simulated mean over lines, vectors 2.5/50/97.5%", np.quantile(pos, [.025, .5, .975]).round(3).tolist())
    print("lines holding any candidate with true Sharpe >= 1:", round(float(y[acc, :, 3].mean()), 3))
    hp = y[acc, :, 1].mean(0); n = y[0, :, 2]; seg = np.array([l["n_veto"] + 3 for l in H]); print("participants passing the holdout bar per line", round(float(hp.mean()), 2), "of", round(float(n.mean()), 1))
    print("segments per line: all", round(float((n * seg).mean()), 1), "holdout first", round(float((n + hp * (seg - 1)).mean()), 1))
    m = np.array([f["segment_minutes"] or 0 for f in F]); print("segment hours per line, by line: all", (n * seg * m / 60).round(1).tolist(), "holdout first", ((n + hp * (seg - 1)) * m / 60).round(1).tolist())
    z = np.load(f"{W}/out/pop_measured.npz")["x"]; c = lambda s, b: 5 * (1 + C.SETS.index(s) * 5 + C.BARS.index(b))
    for t in range(len(C.TOL)):
        q = z[pairs[:, 1] == t]
        if len(q) > 5: print("tolerance", C.TOL[t], len(q), {k: round(float((q[..., c(*k.split("/")) + 1] - q[..., 1]).mean()), 4) for k in ("K5/own", "K5/matched", "K5/same", "K3/matched")}, "K5 replayed", round(float(q[..., c("K5", "own") + 4].mean()), 2))
```

### order.py

SHA-256 `2c9624db25c8613318cbfe0576433fd21b44f9949d2b2dd0512f43d563bf811e`

```python
"""POST HOC: does the calibration reproduce WHEN a line's best run appears? One simulated ledger of 14 lines gives one mean
position, so the ledger's value is compared with each vector's own 95% interval of that mean."""
import sys, numpy as np
from concurrent.futures import ProcessPoolExecutor
import closing_sim as C
S = C.S
def one(job):
    i, p = job; H = S.G["hist"]; g = np.random.default_rng([C.SEED, 6, i]); com = np.stack([g.standard_normal((200, len(H))) @ S.between(Q, p["h"]).T for Q in S.G["cross"]], 2); out = np.zeros(200)
    for li, l in enumerate(H):
        dev = S.sim(l, p, 200, g, "hist", com[:, li])[0][..., 0]; ep = np.concatenate([[k] * len(e["x"]) for k, e in enumerate(l["episodes"])]); out += (ep[dev.argmax(1)] + .5) / len(l["episodes"]) / len(H)
    return np.quantile(out, [.025, .5, .975])
if __name__ == "__main__":
    W = sys.argv[1]; H, ps, _ = C.vectors(W); obs = np.mean([(int(np.argmax([max(e["dev"]) for e in l["episodes"]])) + .5) / len(l["episodes"]) for l in H])
    with ProcessPoolExecutor(4, initializer=S.init, initargs=(W,)) as ex: q = np.array(list(ex.map(one, list(enumerate(ps)), chunksize=4)))
    print("rule holding the best run, mean position: ledger", round(float(obs), 3), "| simulated medians 10/50/90/max", np.quantile(q[:, 1], [.1, .5, .9, 1]).round(3).tolist(), "| vectors whose 95% interval holds the ledger's value:", int(((q[:, 0] <= obs) & (obs <= q[:, 2])).sum()), "of", len(ps))
```

### refit.py

SHA-256 `1d7d451af22405b699826472a6e7e46ad958fc843540e3a7a42badbce38e505f`

```python
"""Second attempt: the calibration with two readings of ORDER added. Same model, prior box and tolerance rule; the particles
start from the first calibration's (its region contains the new one). Usage: python refit.py fit|smoke W [PROCS]"""
import inspect, sys
import numpy as np
import euler_sim as S

S.SEED = 202612242; S.GATED = [*S.GATED, "late_best", "late_hold"]; _stats = S.stats


def stats(dev, hold, ix):
    """late_best: position (0 to 1) of the rule holding a line's best development run among the line's rules in order of
    first run, averaged over lines. late_hold: pooled within-line slope of the holdout Sharpe on that position."""
    o = _stats(dev, hold, ix); pos = np.zeros(len(ix["line"])); late = []
    for l in np.unique(ix["line"]):
        q = np.flatnonzero(ix["line"] == l); e = ix["ep"][q]; n = e.max() - e.min() + 1; pos[q] = (e - e.min() + 0.5) / n; late.append(pos[q][dev[:, q].argmax(1)])
    hl = np.isin(ix["line"], ix["holdlines"]) & ix["hold"]; x = np.broadcast_to(pos[hl], (len(dev), int(hl.sum()))); g = ix["line"][hl]
    o["late_best"] = np.mean(late, 0); o["late_hold"] = S.within(x, hold[:, hl], g)[0] / S.within(x, x, g)[0]; return o


S.stats = stats
src = inspect.getsource(S.fit); old = "X = LO + (HI - LO) * g.random((INIT * N_PART, dim)); D, Q = run(X, R_FIT);"; assert old in src
exec(src.replace(old, "X = np.load(f\"{W}/data/start.npz\")[\"X\"]; D, Q = run(X, R_FIT);"), S.__dict__)

if __name__ == "__main__":
    cmd, W, *a = sys.argv[1:]
    if cmd == "fit": S.fit(W, int(a[0]))
    else:                                   # smoke: invented vector, no ledger value printed
        S.init(W); v = (S.LO + S.HI) / 2; p = S.params(v, S.G["hist"], S.G["obs"]["rho_grid"]); p["n"] = min(p["n"], 1.0); o = S.ledgers(S.G["hist"], S.G["ix"], p, 50, np.random.default_rng(1))
        assert all(k in o and np.isfinite(o[k]).all() and len(o[k]) == 50 for k in S.GATED) and (0 < o["late_best"]).all() and (o["late_best"] < 1).all() and all(k in S.G["obs"] for k in S.GATED); print("ok")
```


## 15. 第二次尝试的结果：INCONCLUSIVE，没有比较

预注册提交 `6ce265ced`。

- **线的模型校准通过**：549 个不同向量 15 项全中（要求 50）。`late_best` 账本 0.773，模拟中位的 10% / 50% / 90% 为 0.666 / 0.682 / 0.701，在区间内但偏低；`late_hold` 账本 0.898，模拟 0.348 / 0.616 / 0.940，也就是账本里后来的规则样本外确实更好。
- **推荐模型没过关：45 个不同向量，要求 50。** 差得不多，但门槛是事先定的，不放宽。按登记停下，没有运行比较。
- **卡在哪里**：线越往后越好时，"一超过就换推荐"的模型换得太勤。容差 0.2 时合计推荐 126 条规则、分位 0.974；账本是 97 条、0.938。
- 预测核对：关卡能过的把握约五成；线的模型过了，推荐模型没过。

## 16. 能说什么，不能说什么

- **不改**。没有任何设置通过规则 A。
- **K5、K3、K1：不定。** 第 11 节的损失方向有机制支持（少看几次就少找到），但幅度是在顺序没校准的模拟器上得到的，不能引用为结论。
- **不受幅度影响的两点**：
  - K1 在现行公式下没有定义，永远不会通过。
  - 小集合直接套现行公式（own）时，门槛由几个相似版本的方差决定，会塌。8 条已关闭的线里，K3/own 有定义的 7 条门槛中位 0.43；现行为 0.87–2.56。任何 K 方案都必须先解决这个门槛。
- **G（只去掉网格点）**：第一次比较里总体上几乎无损失，网格多的格子里有明显损失。同样来自没校准顺序的向量，只作线索。
- 格子不是历史，最差格的数字不说明现有路线会损失那么多。

## 17. 更直接的省时间办法：先回放留出期（事后，未采用）

关线慢不一定要靠少测候选。门槛只需要全部参与者的**留出期**；留出期没过的候选，否决年与前向段的结果都不能让它通过。所以可以先回放全部留出期，只给过了门槛的候选补其余各段。能通过的候选名单不变，参与者数和方差也不变，因此没有本文的选择问题。

账本里 8 条已关闭的线（`holdout_first.py`，用每段实际用时）：377 个参与者中只有 **2 个**的留出期达到今天的门槛。

| 没过留出期的候选 | 剩下的回放时间占原来的比例 |
|---|---|
| 只跳过否决年与前向段，开发期对照照跑 | 44%–95% |
| 对照也跳过 | **18%–41%** |

- 代价：没过的候选不再有否决年读数和复现核对，以后读旧线时少了这些信息；这些留出期读数也没有对照来证明可复现。
- 今天的代码不允许：`line close` 要求每段都有历史运行（`HISTORY_INCOMPLETE`），缺对照时判"未定"。改它涉及"需要哪些读数"（S2）和放宽一条拒绝，需要所有者同意。它的验收可以是逐条核对通过名单完全相同，不必靠模拟。
- 时间是旧版本、旧机器负载下的实测，今天的绝对时间会不同；段与段并行时，省下的墙钟时间也可能少于比例。

## 18. 若继续：第三次尝试改什么

1. 沿用 549 个 15 项向量，不重拟合线的模型。
2. 推荐模型改为**按间隔评审**：每 5 个研究运行（`REVIEW_DUE` 的现行间隔）才可能换推荐，其余不变。理由来自技能原文，不是为了凑数；预期同时降低推荐条数和最终分位。
3. G 单独判：它不用推荐模型，不该被推荐模型的关卡挡住。
4. 只保留 matched 一种门槛，并把 V 的来源改成能复现账本的一种：账本里开发期方差明显大于留出期方差，模拟没有复现。
5. 先请所有者定一件事：规则 A 要求 U 严格提高，而少回放主要省时间。若"守住 P、省时间"不能作为通过理由，K 方案再测也很难被采用。

脚本 `closing_sim.py` 第二次的 SHA-256：`68323c7fe8817c0b71dcb5267a93082feb52e43d91c10f1158c1ea6a4effff08`（只差种子一行）。原始输出在会话的临时目录，会被清理；15 项向量另存于协调会话的共享笔记目录 `calibration-15-readings-6236/`。

### holdout_first.py

SHA-256 `275a0b5ac7f13089d3f7cc1153e6e9900379ba6b6d806549d457f252495c3e0e`

```python
"""POST HOC, ledger only: replay time by segment kind, and closed-line participants whose stored holdout reaches today's
bar. Those are the only ones whose veto years can still change a verdict. PYTHONPATH=.:SCRIPTS python holdout_first.py EULER_DATA RECS_DATA"""
import csv, json, math, sys
from collections import defaultdict
from datetime import datetime
import numpy as np
import closing_sim as C
csv.field_size_limit(10**9); E, D = sys.argv[1:3]; rd = lambda p: list(csv.DictReader(open(p))); T = lambda s: datetime.fromisoformat(s.strip())
F = {(f["gen"], f["name"]): f for f in json.load(open(f"{D}/../x/data/facts.json"))}; tot = defaultdict(float); saved = []
for g in ("v04", "v05", "v06", "v07", "v08"):
    al = rd(f"{D}/{g}.alltrials.csv"); closed = {l["name"] for l in rd(f"{E}/{g}.lines.csv") if l["closed_at"].strip()}; held = {t["trial_id"] for t in al if t["purpose"] == "history"}; ret = defaultdict(list)
    for r in rd(f"{E}/{g}.ret.csv"):
        if r["trial_id"] in held: ret[r["trial_id"]].append((int(r["ts_event_ns"]), float(r["native_return"])))
    for l in rd(f"{D}/{g}.lines.csv"):
        ds, de = T(l["dev_start"]), T(l["dev_end"]); best, hold, parts = {}, {}, set()
        for t in al:
            if t["line_id"] != l["line_id"] or t["purpose"] != "history" or t["status"] != "passed": continue
            a, b = T(t["s"]), T(t["e"]); kind = "forward" if (a - de).days >= 725 else "holdout" if a >= de else "control" if b == de and a >= ds else "veto"
            best[t["c"], kind, b if kind == "veto" else 0] = (T(t["sealed"]) - T(t["opened"])).total_seconds() / 3600; parts.add(t["c"])
            if kind == "holdout" and (b - a).days >= 700:
                v = [q for _, q in sorted(ret[t["trial_id"]])]
                if len(v) > 2 and np.std(v) > 0: hold[t["c"]] = np.mean(v) / np.std(v, ddof=1) * math.sqrt(365)
        h = defaultdict(float)
        for (c, k, _), x in best.items(): h[k] += x
        if l["name"] in closed and len(hold) > 1:
            bar = float(C.bar(np.var(list(hold.values()), ddof=1), len(hold) + F[g, l["name"]]["prior"])); ok = {c for c, v in hold.items() if v >= bar}
            need = h["holdout"] + h["control"] + sum(x for (c, k, _), x in best.items() if c in ok and k in ("veto", "forward"))
            row = dict(line=l["name"], participants=len(parts), reach_bar=len(ok), hours={k: round(v, 1) for k, v in h.items()}, kept_with_control=round(need / sum(h.values()), 2), kept_holdout_only=round((need - sum(x for (c, k, _), x in best.items() if k == "control" and c not in ok)) / sum(h.values()), 2)); print(g, row)
```
