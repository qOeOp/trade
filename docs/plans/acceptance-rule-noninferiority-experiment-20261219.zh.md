# 研究流程变更验收规则：严格改进 vs 非劣效界的预注册实验（2026-12-19）

比较的对象是两条**验收规则**（两种决策程序），不是某一个流程改动。现行规则：[研究流程变更的验收方法](research-process-change-method-20261214.zh.md)。

状态：**预注册**（本节在任何比较运行之前提交，之后不改；结果另起一节追加）。

## 0. 所有者决定（原话，经协调会话转达）

- 2026-12-12（现行规则的来历）：「要求高于旧流程才叫改进啊 不然我们在改个什么」；「不接受」（对"15% 波动下质量加权成功率低 5–7 个百分点"）。
- 2026-12-19（本实验）：「同意 不过改标准还是得有实验且通过」。所有者同意的方向是：主判决放在按账本校准的总体上，其他格子用非劣效界；但改标准本身必须有实验并且通过。
- 用户的两个研究目标（最大回撤、最低年化收益）不在本实验内，不改。

## 1. 两条规则

记 Δ = 新 − 旧的配对差，区间为均值的正态 95% 区间（1.96 × 标准误）；δ_U = δ_P = 0.02（方法文件沿用的最小可检出改进）。

**现行规则 R_cur**（按方法文件原文实现）：

1. 在每一格，以及在校准总体上，ΔU 的区间下端 > 0；例外格（真实优势 × 衰减 ≤ 0.5）只要求 ΔU 的估计 ≥ 0。
2. 在每一格，ΔP 的区间下端 ≥ 0。

**提议规则 R_ni**：

1. 校准总体上：ΔU 的区间下端 > 0；ΔP 的估计 ≥ 0 且区间下端 ≥ −δ_P。
2. 每一格：ΔU 的区间下端 ≥ −δ_U，ΔP 的区间下端 ≥ −δ_P（标准的非劣效检验：只有不能排除"损失超过 δ"时才算损失）。
3. 删除一条现有规则，与加入一条规则走同一个检验（删除就是一个改动，旧 = 有这条规则，新 = 没有）。

**说明：两份文本不一致。** `AGENTS.md`"Changing the research process"写的是"no criterion lost, at least one strictly gained"（任一判据显著变差才算失去）；方法文件写的是每一格 U 严格提高、P 的区间下端 ≥ 0（要证明不变差）。方法文件是现行的操作规则，本实验按它实现 R_cur；#5521 的实验按 `AGENTS.md` 的口径判。

## 2. 目标

在按历史校准的候选改动序列上，研究流程经过 N 个依次验收（接受或拒绝）的改动后：

- **U_seq**：校准总体上的期望 U 的累积变化 = Σ（被接受的改动在校准总体上的真实 ΔU）。
- **P_seq**：同样的累积，对 P，在校准总体上以及在每个 P 格上分别计。
- **误收率**：有害改动被接受的比例。
- 只报告：每类候选的接受率（有益类的接受率即功效）。

假设：改动的效应可加（一个改动的真实效应不因之前接受了别的改动而变）。

## 3. 格子与校准总体

格子沿用方法文件的维度：真实优势 s ∈ {0, 1.0, 1.5, 2.0} × 衰减 d ∈ {1.0, 0.6, 0.3} × 波动 {15%, 20%, 25%}，共 36 格。样本外真实 Sharpe = s·d；在一条路线上推荐这个优势变体的 U 值为 v = s·d − 0.5，推荐噪声为 −0.5。P 只在 s·d ≥ 1 的 12 格能变动。例外格（s·d ≤ 0.5）15 个。角格：s ∈ {0, 2.0}、d ∈ {0.3, 1.0}、波动 ∈ {15%, 25%}，共 8 个。

**校准总体**是 36 格的加权混合：

- s、d 的权重取第 9A 节第四轮校准（按账本历史拟合）钉住的区间：纯噪声路线比例 0–0.30 → s = 0 占 0.15；最大真实优势 1.05–1.85 → s = 1.0 与 1.5 各占 0.425，s = 2.0 为 0；衰减 0.37–0.58 → d = 0.3 与 0.6 各半，d = 1.0 为 0。
- 波动的权重在账本上测量（`python -m cli.main research runs`，账本提交 `t4qvll11t6ki6j720e68bd18ugkqeka4`，94 个有经济证据的研究运行；年化波动按 |ln(1 + 年化收益)| / Sharpe 估计，取最近的格点，|Sharpe| ≤ 0.2 的 7 个运行除外）：中位 14.2%，15% / 20% / 25% 的份额为 0.782 / 0.081 / 0.138。
- 账本其余读数（比较前测得）：4 条开放路线（94 个运行，`multiple_testing` 为空），22 个运行开发期达到用户目标；v0.4/v0.5 的 141 个开发期达标运行在留出期 0 个达标（第 9A 节）。

**效应是否在校准世界中。** 按上面的权重，校准总体里没有 s·d ≥ 1 的路线，所以总体上的 P 双方恒为 0（与第四轮"P 双方都是 0"一致）；P 的保护只来自格子。总体上的 U 有效应：v 在 −0.2、−0.05、0.1、0.4 四种路线上不同，外加噪声推荐。本实验想找的效应——真有益的改动因为某个角格的小损失、或某格没有显著提高而被现行规则拒绝——在候选总体中按构造存在（第 4 节 BL 类、以及 BC 类在无效应格里的零差别）。

## 4. 候选改动的总体

一个候选改动在每一格里由四种路线概率描述：a（新流程找到优势变体、旧流程没有）、b（反过来）、e（新流程多推荐噪声）、f（旧流程多推荐噪声）。真实效应 ΔU_c = v_c (a − b) + 0.5 (f − e)，ΔP_c = (a − b)·1{s·d ≥ 1}；校准总体上为按权重的加权和。

两向的基础不一致率（与第 5521 号实验各格的不一致率同一量级）：优势互换 x ~ 对数均匀 [0.001, 0.05]，噪声互换 y ~ 对数均匀 [0.0005, 0.005]，每格再乘 U(0.5, 1.5)。效应尺度 G ~ 对数均匀 [0.005, 0.3]（上端为 #5393 在 C 格 +34 个百分点的量级），H ~ 对数均匀 [0.0005, 0.01]（#5393 B 格噪声 +2%、#5521 0.4%）。g_c 是带符号的改进（乘以 v_c 的符号后就是 a − b），h_c 是噪声推荐的减少（f − e）。

六类，份额按已有历史的分类（共 15 个已检验的改动）：

| 类 | 构造 | 历史上对应的改动 | 份额 |
|---|---|---|---:|
| BC 真有益、处处不差 | g_c = G·U(0,1)，h_c = H·U(0,1) | #5352 第 3、4 条 | 2/15 |
| BL 真有益、角格略差 | BC，再在 1–3 个角格里设真实损失 ℓ ~ U(0, δ)，使该格 \|ΔU\|、\|ΔP\| < δ | #5393（B 格噪声 +2%）、#5352 第 1、8 条 | 3/15 |
| N 中性 | g = h = 0（只有两向的不一致） | #5352 第 5 条、A1/A2 各停线、门 C | 3/15 |
| HM 有害、有得有失 | g_c = G·U(−1,1)，h_c = H·U(−1,1)，只留校准总体 ΔU < 0 的抽样 | #5521、#5352 第 2、7 条、A4 | 4/15 |
| HS 明显有害 | g_c = −G·U(0,1)，h_c = −U(0.05, 0.4) | 第四轮新流程、门 B | 2/15 |
| HP 少挡噪声、丢 P | BC，但 15% 波动的 P 格 ΔP = −U(0.05, 0.07) | 第二、三轮 A1/A2（所有者「不接受」的 5–7 个百分点） | 1/15 |

有害 = HM、HS、HP；有益 = BC、BL。

## 5. 每个候选的检验

对每个候选，按方法平常的样本量模拟同一个配对蒙特卡洛检验：每格 2,000 条路线（第 9A 节 E-sim、#5521），校准总体 8,000 条（#5521）。每条路线按 (a, b, e, f, 一致) 多项抽样，配对差 D_U ∈ {v, −v, −0.5, +0.5, 0}、D_P ∈ {1, −1, 0, 0, 0}（只在 P 格），算均值与 95% 区间。两条规则读**同一次**检验结果，所以两条规则的比较是完全配对的。

## 6. 通过规则（按现行严格规则来判，所有者要求新规则在旧规则自己的尺子上胜出）

R = 2,500 个序列，每个序列 N = 15 个候选（类按第 4 节份额独立抽取）。每个判据取 R_ni − R_cur 的配对差。

1. **U_seq 严格获得**：Δ U_seq 的区间下端 > 0。
2. **误收率不变差**：对全部有害候选，Δ（接受与否，R_ni − R_cur）的区间上端 ≤ 0（与现行规则对 P 的要求同一形式：要证明不变差，而不只是没有显著变差）。
3. **P_seq 不变差**：校准总体上以及 12 个 P 格中的每一格，Δ P_seq 的区间下端 ≥ 0。

三条都满足 → **通过**；任一不满足 → **不通过**。判据 1 区间含 0 且半宽 > δ_U → **功效不足（不定）**。

事先写明的一点：R_cur 几乎不接受任何候选（它要求 21 个非例外格每格都显著提高 U），所以判据 2 的这种形式等于要求 R_ni 在全部 2,500 × 15 次检验里一个有害候选都不接受。这是现行标准本身的含义，不在事后作为理由。`AGENTS.md` 口径（区间下端 > 0 才算"失去"）下的判据 2 只报告、不作关卡。

通过：一个 PR 修改方法文件与 `AGENTS.md` 使两处写同一条规则，引用所有者原话，并按 #5393、#5521 的已有数字重判。不通过或不定：不改规则，结果记在本文件与一个新的 `agent-finding` 议题上。

## 7. 最小可检出改进与功效

判据 1 的最小可检出改进 δ = 0.02（U 的单位，累积 15 个改动后）。双侧 α = 0.05、功效 0.8：R = 2.80² · Var(D) / δ²。D = R_ni 与 R_cur 接受集合之差的真实 ΔU 之和，|D| ≤ S = Σ |ΔU_pop|（全部 15 个候选）。只用候选生成器（不用任何规则）抽 500 个序列测得 E[S²] = 0.104，故 Var(D) ≤ 0.104，R ≥ 7.84 × 0.104 / 0.0004 = 2,031；取 **R = 2,500**。

同一次生成器测量（不涉及规则）：校准总体上的真实 ΔU 中位数 BC 0.0040、BL 0.0036、HM −0.0011、HS −0.118、HP 0.0044。

## 8. 运行

- 种子 20261219；一个进程（numpy 向量化，不超过所允许的 2 个工作进程）。
- 账本只通过 `python -m cli.main research runs` 只读，输出存为 `/tmp` 下的 `runs.json`。
- 脚本附在第 9 节，只放在本文件与 `/tmp`，不进产品代码。比较之前只运行了 `calibrate`（第 3 节的波动份额）与 `selftest`（生成器不变量，不调用规则）。

## 9. 实验脚本

`uv run --frozen python exp_acceptance.py run runs.json out.json`

```python
"""Preregistered experiment: the current strict acceptance rule vs a non-inferiority rule for research-process changes.

Compares two decision procedures, not one process change. Each simulated candidate change has known true effects per
cell and on the calibrated population; both rules read the SAME simulated paired Monte Carlo test of it.

Usage: python3 exp_acceptance.py calibrate RUNS.json   # ledger-measured volatility shares (research runs output)
       python3 exp_acceptance.py selftest RUNS.json    # generator invariants only; applies no rule
       python3 exp_acceptance.py run RUNS.json OUT.json
"""
import json, math, sys
import numpy as np

SEED = 20261219
S, D, V = (0.0, 1.0, 1.5, 2.0), (1.0, 0.6, 0.3), (0.15, 0.20, 0.25)
CELLS = [(s, d, v) for s in S for d in D for v in V]                     # 36 cells
VAL = np.array([s * d - 0.5 for s, d, v in CELLS])                         # U of recommending the edge variant
HAS_EDGE = np.array([s > 0 for s, d, v in CELLS])
PCELL = np.array([s * d >= 1 for s, d, v in CELLS])                         # P can move only here
EXCEPT = np.array([s * d <= 0.5 for s, d, v in CELLS])                      # current rule's U_new >= U_old cells
CORNER = np.array([s in (0.0, 2.0) and d in (0.3, 1.0) and v in (0.15, 0.25) for s, d, v in CELLS])
N_CELL, N_POP = 2000, 8000                                                  # usual sizes (E-sim; #5521)
DELTA_U = DELTA_P = 0.02                                                    # smallest detectable improvement
SEQ_N, REPS = 15, 2500
CLASSES = ("BC", "BL", "N", "HM", "HS", "HP")
SHARES = np.array([2, 3, 3, 4, 2, 1]) / 15                                  # classified history, see the plan
HARMFUL = {"HM", "HS", "HP"}
BENEFICIAL = {"BC", "BL"}


def vol_shares(runs_json):
    runs = json.load(open(runs_json))["runs"]
    vols = []
    for r in runs:
        m = r["measures"]
        if m["annual_return"] > -1 and abs(m["sharpe_365"]) > 0.2:
            vols.append(abs(math.log1p(m["annual_return"])) / abs(m["sharpe_365"]))
    grid = np.array(V)
    idx = np.abs(np.array(vols)[:, None] - grid[None, :]).argmin(1)
    return np.bincount(idx, minlength=3) / len(idx), len(runs), len(vols), float(np.median(vols))


def pop_weights(vshare):
    """Round-4 calibration (section 9A of research-acceptance-without-user-targets-20261212): pure-noise share 0-0.30
    -> 0.15; largest true edge 1.05-1.85 -> s 1.0 and 1.5 equally; decay 0.37-0.58 -> d 0.3 and 0.6 equally;
    volatility shares measured on the ledger's research runs."""
    ws = {0.0: 0.15, 1.0: 0.425, 1.5: 0.425, 2.0: 0.0}
    wd = {1.0: 0.0, 0.6: 0.5, 0.3: 0.5}
    wv = dict(zip(V, vshare))
    w = np.array([ws[s] * wd[d] * wv[v] for s, d, v in CELLS])
    return w / w.sum()


def logu(rng, lo, hi, size=None):
    return np.exp(rng.uniform(math.log(lo), math.log(hi), size))


def candidate(rng, cls, w):
    """Per-cell line probabilities (a: new finds the edge variant, old not; b: reverse; e: new recommends noise, old
    not; f: reverse) and the true effects. g is the signed improvement of edge swaps (sign of VAL applied)."""
    C = len(CELLS)
    x = logu(rng, 0.001, 0.05) * rng.uniform(0.5, 1.5, C)
    y = logu(rng, 0.0005, 0.005) * rng.uniform(0.5, 1.5, C)
    G, H = logu(rng, 0.005, 0.3), logu(rng, 0.0005, 0.01)
    while True:
        g, h = np.zeros(C), np.zeros(C)
        if cls in ("BC", "BL"):
            g, h = G * rng.uniform(0, 1, C), H * rng.uniform(0, 1, C)
            if cls == "BL":
                k = int(rng.integers(1, 4))
                for c in rng.choice(np.flatnonzero(CORNER), k, replace=False):
                    loss = rng.uniform(0, DELTA_U)
                    if HAS_EDGE[c]:
                        g[c], h[c] = -loss / max(abs(VAL[c]), 1.0), 0.0
                    else:
                        g[c], h[c] = 0.0, -loss / 0.5
        elif cls == "HM":
            g, h = G * rng.uniform(-1, 1, C), H * rng.uniform(-1, 1, C)
        elif cls == "HS":
            g, h = -G * rng.uniform(0, 1, C), -rng.uniform(0.05, 0.4, C)
        elif cls == "HP":
            g, h = G * rng.uniform(0, 1, C), H * rng.uniform(0, 1, C)
            mask = PCELL & (np.array([v for s, d, v in CELLS]) == 0.15)
            g[mask] = -rng.uniform(0.05, 0.07, mask.sum())
        g = np.where(HAS_EDGE, g, 0.0)
        net = g * np.sign(VAL)
        a, b = np.where(HAS_EDGE, x + np.maximum(net, 0), 0), np.where(HAS_EDGE, x + np.maximum(-net, 0), 0)
        f, e = y + np.maximum(h, 0), y + np.maximum(-h, 0)
        du = VAL * (a - b) + 0.5 * (f - e)
        dp = np.where(PCELL, a - b, 0.0)
        pu, pp = float(w @ du), float(w @ dp)
        if cls != "HM" or pu < 0:
            return dict(cls=cls, a=a, b=b, e=e, f=f, du=du, dp=dp, pu=pu, pp=pp)


def ci_from(values_u, values_p, counts, n):
    """Mean and normal 95% interval of the paired line differences, from category counts (last column: concordant)."""
    m_u = (counts[..., :-1] * values_u).sum(-1) / n
    m_p = (counts[..., :-1] * values_p).sum(-1) / n
    s2_u = ((counts[..., :-1] * values_u ** 2).sum(-1) - n * m_u ** 2) / (n - 1)
    s2_p = ((counts[..., :-1] * values_p ** 2).sum(-1) - n * m_p ** 2) / (n - 1)
    h_u, h_p = 1.96 * np.sqrt(np.maximum(s2_u, 0) / n), 1.96 * np.sqrt(np.maximum(s2_p, 0) / n)
    return m_u, m_u - h_u, m_p, m_p - h_p


def test(rng, cand, w):
    """The paired Monte Carlo test the method uses: N_CELL lines per cell, N_POP lines on the calibrated population."""
    probs = np.stack([cand["a"], cand["b"], cand["e"], cand["f"]], 1)
    probs = np.concatenate([probs, 1 - probs.sum(1, keepdims=True)], 1)
    cnt = rng.multinomial(N_CELL, probs)
    vu = np.stack([VAL, -VAL, np.full(len(CELLS), -0.5), np.full(len(CELLS), 0.5)], 1)
    vp = np.stack([PCELL * 1.0, -PCELL * 1.0, np.zeros(len(CELLS)), np.zeros(len(CELLS))], 1)
    cell = ci_from(vu, vp, cnt, N_CELL)
    pprobs = (w[:, None] * probs[:, :4]).ravel()
    pcnt = rng.multinomial(N_POP, np.append(pprobs, 1 - pprobs.sum()))
    pop = ci_from(vu.ravel(), vp.ravel(), pcnt, N_POP)
    return cell, pop


def current_rule(cell, pop):
    """Method doc as written: every non-exception cell and the population U strictly gain (interval > 0);
    exception cells U_new >= U_old (estimate); every cell P interval lower end >= 0."""
    m_u, lo_u, m_p, lo_p = cell
    u_ok = np.where(EXCEPT, m_u >= 0, lo_u > 0).all()
    return bool(u_ok and (lo_p >= -1e-12).all() and pop[1] > 0)


def proposed_rule(cell, pop):
    """Population: U interval > 0, P estimate >= 0 and interval lower end >= -delta. Every cell: U and P interval
    lower ends >= -delta."""
    m_u, lo_u, m_p, lo_p = cell
    return bool(pop[1] > 0 and pop[2] >= 0 and pop[3] >= -DELTA_P
                and (lo_u >= -DELTA_U).all() and (lo_p >= -DELTA_P).all())


def mean_ci(x):
    x = np.asarray(x, float)
    sd = x.std(ddof=1) if len(x) > 1 else 0.0
    half = 1.96 * sd / math.sqrt(len(x)) if sd > 0 else 0.0
    return [float(x.mean()), float(x.mean() - half), float(x.mean() + half)]


def selftest(w):
    rng = np.random.default_rng(1)
    for cls in CLASSES:
        for _ in range(300):
            c = candidate(rng, cls, w)
            assert (c["a"] + c["b"] + c["e"] + c["f"] <= 1).all()
            if cls == "BC":
                assert (c["du"] >= -1e-12).all() and (c["dp"] >= -1e-12).all() and c["pu"] > 0
            if cls == "BL":
                assert (c["du"] > -DELTA_U).all() and (c["dp"] > -DELTA_P).all()
                assert ((c["du"] < 0) & ~CORNER).sum() == 0
            if cls == "N":
                assert np.allclose(c["du"], 0) and np.allclose(c["dp"], 0)
            if cls == "HM":
                assert c["pu"] < 0
            if cls == "HP":
                assert c["dp"].min() <= -0.05
    print("selftest ok; corner cells", int(CORNER.sum()), "P cells", int(PCELL.sum()), "exception cells",
          int(EXCEPT.sum()))


def run(w, out_path):
    rng = np.random.default_rng(SEED)
    seq_u = {"current": [], "proposed": []}
    seq_p_cell = {"current": [], "proposed": []}
    seq_p_pop = {"current": [], "proposed": []}
    per_cand = []
    for r in range(REPS):
        tot = {k: [0.0, np.zeros(len(CELLS)), 0.0] for k in seq_u}
        for i in range(SEQ_N):
            cls = CLASSES[int(rng.choice(len(CLASSES), p=SHARES))]
            cand = candidate(rng, cls, w)
            cell, pop = test(rng, cand, w)
            acc = {"current": current_rule(cell, pop), "proposed": proposed_rule(cell, pop)}
            for k, ok in acc.items():
                if ok:
                    tot[k][0] += cand["pu"]; tot[k][1] += cand["dp"]; tot[k][2] += cand["pp"]
            per_cand.append((cls, acc["current"], acc["proposed"], cand["pu"], float(cand["dp"].min()),
                             float(cand["du"].min())))
        for k in seq_u:
            seq_u[k].append(tot[k][0]); seq_p_cell[k].append(tot[k][1]); seq_p_pop[k].append(tot[k][2])
    du = np.array(seq_u["proposed"]) - np.array(seq_u["current"])
    dpc = np.array(seq_p_cell["proposed"]) - np.array(seq_p_cell["current"])
    dpp = np.array(seq_p_pop["proposed"]) - np.array(seq_p_pop["current"])
    harm = [(p - c) for cls, c, p, *_ in per_cand if cls in HARMFUL]
    res = {"reps": REPS, "seq_n": SEQ_N, "pop_weights_nonzero": int((w > 0).sum()),
           "criterion_1_post_seq_U_diff": mean_ci(du),
           "post_seq_U": {k: mean_ci(v) for k, v in seq_u.items()},
           "criterion_2_false_accept_diff": mean_ci(harm),
           "criterion_3_post_seq_P_pop_diff": mean_ci(dpp),
           "criterion_3_post_seq_P_cells_diff": {str(CELLS[c]): mean_ci(dpc[:, c]) for c in np.flatnonzero(PCELL)},
           "by_class": {}}
    for cls in CLASSES:
        rows = [x for x in per_cand if x[0] == cls]
        res["by_class"][cls] = {"n": len(rows), "accept_current": mean_ci([x[1] for x in rows]),
                                "accept_proposed": mean_ci([x[2] for x in rows]),
                                "true_pop_dU_mean": float(np.mean([x[3] for x in rows]))}
    harmful_acc = [x for x in per_cand if x[0] in HARMFUL and x[2]]
    res["harmful_accepted_by_proposed"] = [{"cls": x[0], "true_pop_dU": x[3], "min_cell_dP": x[4], "min_cell_dU": x[5]}
                                           for x in harmful_acc[:50]]
    res["harmful_accepted_by_proposed_count"] = len(harmful_acc)
    ok1 = res["criterion_1_post_seq_U_diff"][1] > 0
    ok2 = res["criterion_2_false_accept_diff"][2] <= 0
    ok3 = res["criterion_3_post_seq_P_pop_diff"][1] >= 0 and all(
        v[1] >= 0 for v in res["criterion_3_post_seq_P_cells_diff"].values())
    res["verdict"] = {"criterion_1": ok1, "criterion_2": ok2, "criterion_3": ok3, "pass": ok1 and ok2 and ok3}
    json.dump(res, open(out_path, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    vshare, n_runs, n_vol, med = vol_shares(sys.argv[2])
    w = pop_weights(vshare)
    if sys.argv[1] == "calibrate":
        print(json.dumps({"runs": n_runs, "runs_with_vol": n_vol, "median_vol": med,
                          "vol_shares_15_20_25": [round(float(x), 4) for x in vshare]}))
    elif sys.argv[1] == "selftest":
        selftest(w)
    else:
        run(w, sys.argv[3])
```

## 10. 结果（2026-12-19，按第 6 节规则判决）：**不通过**

**与预注册的偏离（只修错，不改任何参数）：** 第一次 `run` 在开始抽样前就崩溃，没有产生任何结果。原因是 `-PCELL * 1.0` 对布尔数组取负，numpy 不支持。改为 `-(PCELL * 1.0)` 后，其余与第 9 节逐字相同。一个进程，3.7 秒。

R_ni − R_cur 的配对差，括号内为 95% 区间：

| 判据 | R_cur | R_ni | 差 | 判定 |
|---|---:|---:|---|---|
| 1. U_seq（校准总体，15 个改动后） | 0.0009 | 0.0240 | +0.0231 [+0.0225, +0.0237] | 获得 |
| 2. 有害候选的误收率（17,487 个） | 0 | 0.057% | +0.057% [+0.022%, +0.093%] | **变差**（上端 > 0） |
| 3. P_seq，校准总体 | 0 | 0 | 0 | 不变差（双方恒为 0，见第 3 节） |
| 3. P_seq，12 个 P 格 | 0 | 0.117–0.130 | 区间下端最低 +0.113 | 获得 |

判据 2 不满足，所以**不通过**：两份规则文本都不改，方法文件仍是现行规则。按 `AGENTS.md` 口径（区间下端 > 0 才算失去），判据 2 也是失去（下端 +0.022%）。所以两种读法下结论相同。

各类候选的接受率（只报告）：

| 类 | 个数 | R_cur 接受 | R_ni 接受 | 校准总体真实 ΔU 均值 |
|---|---:|---:|---:|---:|
| BC 真有益、处处不差 | 5,026 | 2.9% | 85.8% | +0.0065 |
| BL 真有益、角格略差 | 7,508 | 0 | 51.4% | +0.0064 |
| N 中性 | 7,479 | 0 | 1.9% | 0 |
| HM 有害、有得有失 | 10,030 | 0 | 0.10%（10 个） | −0.0028 |
| HS 明显有害 | 5,003 | 0 | 0 | −0.118 |
| HP 少挡噪声、丢 P 5–7 个百分点 | 2,454 | 0 | 0 | +0.0065 |

读法（只作说明，不改判决）：

- 现行规则几乎什么都不接受：真有益、处处不差的改动只接受 2.9%；角格略差的一个都不接受。按方法文件原文，它要求 21 个非例外格每格都显著提高 U，而且每个 P 格的 ΔP 区间下端 ≥ 0。只要一个格子里两个方向都有不一致的路线，这一条就几乎过不了。
- 提议规则把有益改动的接受率提高到 86% / 51%。它拒绝了全部 HS 和全部 HP：所有者「不接受」的 5–7 个百分点 P 损失，被格子的非劣效检验全部挡住。
- R_ni 误收的 10 个都属于 HM 类。它们在校准总体上的真实 ΔU 在 −0.00023 到 −0.00001 之间，任何一格的真实损失都不超过 0.012（小于 δ）。也就是说，这些是实际影响接近 0 的改动，在总体检验上以约 2.5% 的单侧误判率被放过。它们使每个序列的 U_seq 平均减少不到 10⁻⁶，而判据 1 的获得是 +0.023。
- 判据 2 按现行标准的形式，要求"证明不比一个几乎什么都不接受的规则多收任何一个有害改动"。只要总体检验还有统计误差，任何接受有益改动的规则都满足不了。这一点第 6 节已事先写明。要让某种非劣效规则在这一形式下通过，有害的定义必须改成"实际有害"（例如真实损失超过 δ），而这本身就是对判定标准的改动，需要所有者决定，不能在本实验之后改。

结果记在 [#5573](https://github.com/qOeOp/trade/issues/5573)。#5393、#5521 不按新规则重判：新规则没有通过。

## 11. 同时报告：`AGENTS.md` 与方法文件不一致

`AGENTS.md`"Changing the research process"写的是"no criterion lost, at least one strictly gained"。方法文件写的是：每一格以及校准总体上 U 都要严格提高，每一格 P 的区间下端 ≥ 0。#5521 的实验按前者判，本实验按后者实现现行规则。两者对同一结果可能给出不同的判决，需要所有者决定以哪一份为准，然后再把另一份改成一致。

## 12. 之后（2026-12-19）

第 10、11 节照原样保留。之后所有者凭自己的决定权采用了规则 A（「开会话 按上面方案改吧」，见[方法文件](research-process-change-method-20261214.zh.md)"通过规则的来历"）；`AGENTS.md` 改为只指向方法文件（#5577），第 11 节的不一致因此不再存在；#5521 按补丁后的规则 A 重判，见[回退实验第 9 节](serial-factor-nonpositive-fallback-experiment-20261219.zh.md)。
