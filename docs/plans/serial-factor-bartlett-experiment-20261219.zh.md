# 紧缩夏普序列相关因子改用 Bartlett 权重的预注册配对实验（#5521，2026-12-19）

关联议题：[#5521](https://github.com/qOeOp/trade/issues/5521)。方法：[研究流程变更的验收方法](research-process-change-method-20261214.zh.md)；通过规则以 [`AGENTS.md`](../../AGENTS.md#changing-the-research-process) 为准。范例：[#5352 第 6 条](research-process-experiments-20261213.zh.md)、#5393（有效试验数改为有效秩，PR #5510）。

所有者决定（原话，2026-12-19，关于 #5521）：「2做实验」。

状态：**预注册**（本节在任何比较运行之前提交，之后不改；结果另起一节追加）。

## 1. 要比较的两种做法

紧缩夏普（deflated Sharpe）里，日夏普方差的序列相关因子 q：

- **旧（现行 `main`）**：q = 1 + 2 Σ_{k=1..L} ρ_k，L = Newey-West (1994) 的截断参数 floor(4 (T/100)^(2/9))；q ≤ 0 时没有读数（紧缩夏普为空）。
- **新（Bartlett）**：q = 1 + 2 Σ_{k=1..L} (1 − k/(L+1)) ρ_k，L 相同；q ≤ 0 时同样没有读数。

其余一切（夏普、偏度、峰度、试验数、方差、SR0）两臂相同。

## 2. 目标与读数

研究者读 `research status` 和收线历史检验里的紧缩夏普。模拟里用 #5352 第 6 条和 #5393 的同一代理：一条路线有 K 个变体，取夏普最高的一个；它的紧缩夏普（试验数 K、方差为这 K 个变体日夏普的样本方差）≥ 0.95 就算"推荐"，没有读数算"不推荐"。

- **主目标 U**（方法文件原定义，门槛 0.5）：U = E[1{推荐} × (被推荐变体的真实夏普 − 0.5)]；推荐纯噪声变体记 −0.5。
- **底线 P**：P = P(推荐了真实夏普 ≥ 1 的变体)。
- 只报告、不作关卡：推荐纯噪声的概率；紧缩夏普有读数的比例。

真实夏普即植入的年化夏普，没有衰减（衰减 = 1）：本改动只改变同一序列的读数，不改变开发期与样本外的关系。

## 3. 格子

每格 K = 6 个变体（账本 `research status` 的 `effective_trials` = 6.33），日收益为 AR(1)：x_t = φ x_{t−1} + e_t，e_t 从账本运行的标准化 AR(1) 残差池中有放回抽取（保留厚尾），预热 200 天，再缩放到边际日波动 1%（紧缩夏普与尺度无关）。

- 优势：**零优势**（6 个变体真实夏普都为 0）；**真优势**（变体 0 的年化真实夏普 1.5，其余为 0）。
- 序列相关 φ：**+0.5、0、−0.5、−0.8**（正、零、负；−0.8 是 #5521 的原始情形）。
- 天数 T：**365**（收线历史检验的一个年度保留段）和 **1096**（账本研究运行的开发窗口长度）。

共 2 × 4 × 2 = 16 格，另加一个按账本校准的路线总体（第 4 节）。

## 4. 按账本校准

账本只通过 `python -m cli.main` 只读：`research runs`、`research multiple-testing --line …`、`replay report --trial-id … --tables`（每个运行的日收益）。账本提交 `eqm76hdbpg7qg8iuugt3nc7rje9j34cv`。

直接测量并固定：

- 运行天数、每个运行的一阶自相关 ρ_1 与截断自相关和 Σρ_k、残差峰度（见第 8 节的测量值）。
- 路线的有效试验数 6.33 → K = 6。

自由参数：路线中带真优势（年化夏普 1.5）的比例 π。账本里 4 条开放路线的紧缩夏普（有效试验数一端）最高 0.64，没有一条路线有可推荐的运行。拟合目标与容差（拟合前写定）：在模拟的旧做法下，"4 条路线都不推荐"的概率 ≥ 0.05。π 取满足该容差的 {0.1, 0.25, 0.5} 中的最大值，使校准后的世界尽量含有改动想找的效应（真优势被 q 的读数挡住或放过）；若三者都满足，取 0.5。

校准后的路线总体：每条路线随机取一个账本运行，用它的 ρ_1（截到 ±0.95）作为 φ、用它的天数作为 T；以概率 π 带真优势。8,000 条路线。

**效应是否在校准世界中**：本改动想找的效应是 q 在负自相关或强自相关序列上读数失真（尤其 q ≤ 0 导致没有读数）。若账本运行的 ρ_1 都接近 0、旧做法在全部账本运行上都有读数，则校准世界里这一效应很弱，路线总体上两臂几乎相同；那时总体一项预期为"有功效、无差别"，能否通过取决于各格。这一点在运行前写明，不在事后作为理由。

## 5. 通过规则（`AGENTS.md`："no criterion lost, at least one strictly gained"）

判据：16 格与路线总体各自的 U 和 P，共 34 个判据。每个判据取新减旧的配对差（同一批随机数、同一条路线），算均值的正态 95% 区间（1.96 × 标准误）。

- **失去**：区间上端 < 0。
- **严格获得**：区间下端 > 0。
- **有功效的无差别**：区间含 0 且半宽 ≤ δ（最小可检出改进，第 6 节）。
- **不定**：区间含 0 且半宽 > δ。

判决：任一判据失去 → **不通过**；否则任一判据不定 → **功效不足（不定）**；否则至少一个严格获得 → **通过**；否则 → **不通过**（没有改进）。

不通过或不定：不改代码，结果记在 #5521 与本文件，议题保持打开。通过：PR 修改 `serial_factor()`、`tests/report/test_numerics.py` 和 `changelog.d/`。

## 6. 最小可检出改进与样本量

δ_U = 0.02（夏普单位/路线），δ_P = 0.02（2 个百分点）。

功效计算（双侧 α = 0.05，功效 0.8，z 和 = 2.80）：n = 2.80² · Var(D) / δ²。D 只在两臂判决不同的路线上非零；真优势格里 |D_U| ≤ 1.5、|D_P| ≤ 1，零优势格里 |D_U| = 0.5。按判决不同的比例至多 10% 取上界：Var(D_U) ≤ 0.10 × 1.0（真优势变体被推荐与否，D = ±1.0；被推荐的变体在真优势与噪声之间切换 D = ±1.5 的情形很少，计入 0.10 的上界内留出余量）、Var(D_P) ≤ 0.10，得 n ≥ 7.84 × 0.10 / 0.0004 = 1,960。

**每格 n = 2,000 条路线**；路线总体 8,000 条。判决不同的比例若超过 10%，实际区间半宽按第 5 节的"不定"规则处理，不事后加样本。

## 7. 运行

- 两臂对同一条路线读同一批随机数（同一个种子生成 K 个序列，两臂只换 q）。
- 种子：格子 i 的第 j 条路线为 20261219 + 100000·i + j；路线总体为 20261219 + 9000000 + j，总体抽样用种子 20261219。
- 2 个工作进程（本机还有其他 Agent 的进程在运行）。
- 脚本附在第 9 节，只放在本文件与 `/tmp`，不进产品代码。

## 8. 校准测量值（比较运行之前测得）

账本 94 个有经济证据的已通过研究运行（`research runs`，4 条开放路线），每个的日收益取自 `replay report --tables`：

| 量 | p5 | p25 | p50 | p75 | p95 |
|---|---:|---:|---:|---:|---:|
| 天数 T | 1096 | 1096 | 1096 | 1096 | 1096 |
| 一阶自相关 ρ_1 | −0.087 | −0.023 | 0.016 | 0.042 | 0.093 |
| 截断自相关和 Σρ_k（L = 6） | −0.235 | −0.093 | −0.025 | 0.028 | 0.093 |
| 年化夏普 | −0.44 | 0.25 | 0.81 | 1.27 | 1.51 |

- 标准化 AR(1) 残差池峰度 30.0（厚尾）。
- 两种 q 在 94 个运行上都有读数（94/94 与 94/94）。
- 4 条路线共用一个多重检验读数：`research_trials` 186，`effective_trials` 6.33，`trials_with_sweeps` 769，`daily_sharpe_variance` 0.00294；各运行紧缩夏普（有效试验数一端）最高 0.64。

可见账本运行的序列相关很弱，旧做法在全部账本运行上都有读数：第 4 节所说的情形成立，校准总体里本改动想找的效应很弱。

## 9. 实验脚本

`uv run --frozen python exp5521.py run DR_DIR OUT.json`，DR_DIR 为每个运行一个 `<trial_id>.json`（日收益列表）。

```python
"""#5521 preregistered paired experiment: serial_factor() unweighted (main) vs Bartlett weights 1 - k/(L+1).

Usage: uv run --frozen python exp5521.py calibrate DR_DIR       # ledger-measured quantities
       uv run --frozen python exp5521.py run DR_DIR OUT.json      # both arms, same seeds
"""
import glob, json, math, os, sys
from multiprocessing import Pool
import numpy as np
from report import measures

SEED, LINES, K, EDGE_SR, THRESHOLD = 20261219, 2000, 6, 1.5, 0.95
PHIS, DAYS = (0.5, 0.0, -0.5, -0.8), (365, 1096)
WORKERS = 2


def bartlett(returns):
    lags = measures.lag_selection(len(returns))
    rho = measures.autocorrelations(returns, lags)
    factor = 1 + 2 * sum((1 - k / (lags + 1)) * value for k, value in enumerate(rho, 1))
    return factor if factor > 0 else None


def ledger(dr_dir):
    runs = {}
    for path in glob.glob(f"{dr_dir}/*.json"):
        r = np.asarray(json.load(open(path)), float)
        if len(r) > 30 and r.std() > 0:
            runs[int(os.path.basename(path)[:-5])] = r
    return runs


def residual_pool(runs):
    """Standardized AR(1) residuals of the ledger's runs: their fat tails, without their own serial correlation."""
    pool = []
    for r in runs.values():
        x = (r - r.mean()) / r.std()
        phi = float(x[1:] @ x[:-1] / (x @ x))
        e = x[1:] - phi * x[:-1]
        pool.append(e / e.std())
    return np.concatenate(pool)


def calibrate(runs):
    rho1, lagsum, lengths, sr = [], [], [], []
    for r in runs.values():
        L = measures.lag_selection(len(r))
        rho = measures.autocorrelations(r.tolist(), L)
        rho1.append(rho[0]); lagsum.append(sum(rho)); lengths.append(len(r))
        sr.append(r.mean() / r.std(ddof=1) * math.sqrt(365))
    q = lambda v: [round(float(x), 3) for x in np.percentile(v, [5, 25, 50, 75, 95])]
    pool = residual_pool(runs)
    finite = {name: sum(f(r.tolist()) is not None for r in runs.values()) for name, f in
              (("main", measures.serial_factor), ("bartlett", bartlett))}
    return {"runs": len(runs), "rho1_p5_25_50_75_95": q(rho1), "lag_sum_p5_25_50_75_95": q(lagsum),
            "days_p5_25_50_75_95": q(lengths), "sharpe_365_p5_25_50_75_95": q(sr),
            "residual_kurtosis": round(float((pool ** 4).mean()), 2), "finite_serial_factor": finite,
            "rho1": [float(x) for x in rho1], "days": [int(x) for x in lengths]}


def series(rng, pool, phi, days, n):
    """n AR(1) series of `days` with ledger residuals, unit marginal variance, 200 burn-in days."""
    e = rng.choice(pool, size=(n, days + 200))
    x = np.empty_like(e); x[:, 0] = e[:, 0]
    for t in range(1, days + 200):
        x[:, t] = phi * x[:, t - 1] + e[:, t]
    return x[:, 200:] * math.sqrt(1 - phi * phi) * 0.01


def line(args):
    """One line: K variants; variant 0 carries the edge in a real-edge line. Both arms read the same draws."""
    seed, pool, phi, days, edge = args
    rng = np.random.default_rng(seed)
    x = series(rng, pool, phi, days, K)
    if edge:
        x[0] += EDGE_SR / math.sqrt(365) * 0.01
    sharpe = x.mean(1) / x.std(1, ddof=1)
    best = int(np.argmax(sharpe))
    variance = float(np.var(sharpe, ddof=1))
    r = x[best].tolist()
    out = []
    for arm in (measures.serial_factor, bartlett):
        saved = measures.serial_factor
        measures.serial_factor = arm
        try:
            dsr = measures.deflated_sharpe(r, K, variance)
        finally:
            measures.serial_factor = saved
        recommend = dsr is not None and dsr >= THRESHOLD
        true_sr = EDGE_SR if (edge and best == 0) else 0.0
        out.append((recommend * (true_sr - 0.5), int(recommend and true_sr >= 1), int(recommend and true_sr == 0),
                    int(dsr is not None)))
    return out


def ci(d):
    d = np.asarray(d, float)
    half = 1.96 * d.std(ddof=1) / math.sqrt(len(d)) if d.std() > 0 else 0.0
    return float(d.mean()), float(d.mean() - half), float(d.mean() + half)


def summarize(rows):
    a = np.asarray([r[0] for r in rows], float); b = np.asarray([r[1] for r in rows], float)
    res = {}
    for i, name in enumerate(("U", "P", "noise_recommended", "dsr_finite")):
        res[name] = {"main": float(a[:, i].mean()), "bartlett": float(b[:, i].mean()), "diff_ci": ci(b[:, i] - a[:, i]),
                     "discordant": int((a[:, i] != b[:, i]).sum())}
    return res


def population(pool, cal, pi, n):
    """Each line takes a random ledger run's lag-1 autocorrelation (clipped to +-0.95) and length; an edge with
    probability pi."""
    rng = np.random.default_rng(SEED)
    pop = []
    for i in range(n):
        j = int(rng.integers(len(cal["rho1"])))
        phi = float(np.clip(cal["rho1"][j], -0.95, 0.95))
        pop.append((SEED + 9000000 + i, pool, phi, cal["days"][j], int(rng.random() < pi)))
    return pop


def choose_pi(p, pool, cal):
    """The largest pi in (0.5, 0.25, 0.1) whose simulated old process leaves all 4 ledger lines unrecommended
    with probability >= 0.05 (old arm only)."""
    fit = {}
    for pi in (0.5, 0.25, 0.1):
        rows = p.map(line, population(pool, cal, pi, LINES), chunksize=50)
        rate = float(np.mean([r[0][0] != 0 for r in rows]))
        fit[pi] = {"old_line_recommend_rate": rate, "p_none_of_4": (1 - rate) ** 4}
        if (1 - rate) ** 4 >= 0.05:
            return pi, fit
    return None, fit


def run(runs, out_path):
    pool = residual_pool(runs)
    cal = calibrate(runs)
    jobs, keys = [], []
    for days in DAYS:
        for phi in PHIS:
            for edge in (0, 1):
                key = f"T{days} phi{phi:+.1f} {'edge' if edge else 'zero'}"
                keys.append(key)
                jobs.append([(SEED + 100000 * len(keys) + i, pool, phi, days, edge) for i in range(LINES)])
    # Calibrated population: each line takes a ledger run's lag-1 autocorrelation and length; edge per line with
    # probability PI (preregistered, see the plan).
    with Pool(WORKERS) as p:
        pi, fit = choose_pi(p, pool, cal)
        pop = population(pool, cal, pi, LINES * 4)
        result = {"calibration": {k: v for k, v in cal.items() if k not in ("rho1", "days")}, "fit": fit, "pi": pi,
                  "cells": {}}
        print("fit", fit, "pi", pi, flush=True)
        for key, job in zip(keys, jobs):
            result["cells"][key] = summarize(p.map(line, job, chunksize=50))
            print(key, json.dumps(result["cells"][key]), flush=True)
        result["population"] = summarize(p.map(line, pop, chunksize=50))
        print("population", json.dumps(result["population"]), flush=True)
    json.dump(result, open(out_path, "w"), indent=1)


if __name__ == "__main__":
    runs = ledger(sys.argv[2])
    if sys.argv[1] == "calibrate":
        c = calibrate(runs)
        print(json.dumps({k: v for k, v in c.items() if k not in ("rho1", "days")}, indent=1))
    else:
        run(runs, sys.argv[3])
```

## 10. 结果（2026-12-19，按第 5 节规则判决）：**不通过**

脚本与第 9 节逐字相同；2 个工作进程，36 秒。校准：π = 0.5 时旧做法每条路线的推荐率 6.95%，"4 条路线都不推荐"的概率 0.75 ≥ 0.05，故 π = 0.5。

新减旧的配对差，括号内为 95% 区间；判定：获得 / 失去 / 无差别（区间含 0 且半宽 ≤ 0.02）。

| 格 | U 旧 | U 新 | ΔU | 判定 | P 旧 | P 新 | ΔP | 判定 | 噪声推荐 旧/新 | 有读数 旧/新 |
|---|---:|---:|---|---|---:|---:|---|---|---|---|
| T365 φ+0.5 零 | −0.0022 | −0.0040 | −0.0018 [−0.0030, −0.0005] | **失去** | 0 | 0 | 0 | 无差别 | 0.45%/0.80% | 1.000/1.000 |
| T365 φ+0.5 真 | 0.0075 | 0.0095 | +0.0020 [−0.0016, +0.0056] | 无差别 | 0.0095 | 0.0140 | +0.0045 [+0.0013, +0.0077] | 获得 | 0.40%/0.90% | 1.000/1.000 |
| T365 φ0 零 | −0.0008 | −0.0008 | 0 | 无差别 | 0 | 0 | 0 | 无差别 | 0.15%/0.15% | 1.000/1.000 |
| T365 φ0 真 | 0.0265 | 0.0227 | −0.0037 [−0.0074, −0.0001] | **失去** | 0.0290 | 0.0250 | −0.0040 [−0.0077, −0.0003] | **失去** | 0.50%/0.45% | 1.000/1.000 |
| T365 φ−0.5 零 | −0.0025 | −0.0003 | +0.0022 [+0.0008, +0.0037] | 获得 | 0 | 0 | 0 | 无差别 | 0.50%/0.05% | 0.999/1.000 |
| T365 φ−0.5 真 | 0.1565 | 0.0680 | −0.0885 [−0.1011, −0.0759] | **失去** | 0.1575 | 0.0680 | −0.0895 [−0.1020, −0.0770] | **失去** | 0.20%/0 | 1.000/1.000 |
| T365 φ−0.8 零 | −0.0022 | 0 | +0.0022 [+0.0008, +0.0037] | 获得 | 0 | 0 | 0 | 无差别 | 0.45%/0 | 0.077/1.000 |
| T365 φ−0.8 真 | 0.0555 | 0.3855 | +0.3300 [+0.3067, +0.3533] | 获得 | 0.0555 | 0.3855 | +0.3300 [+0.3067, +0.3533] | 获得 | 0/0 | 0.061/1.000 |
| T1096 φ+0.5 零 | −0.0010 | −0.0025 | −0.0015 [−0.0027, −0.0003] | **失去** | 0 | 0 | 0 | 无差别 | 0.20%/0.50% | 1.000/1.000 |
| T1096 φ+0.5 真 | 0.0165 | 0.0267 | +0.0103 [+0.0054, +0.0151] | 获得 | 0.0175 | 0.0290 | +0.0115 [+0.0068, +0.0162] | 获得 | 0.20%/0.45% | 1.000/1.000 |
| T1096 φ0 零 | −0.0005 | −0.0005 | 0 | 无差别 | 0 | 0 | 0 | 无差别 | 0.10%/0.10% | 1.000/1.000 |
| T1096 φ0 真 | 0.1355 | 0.1353 | −0.0003 [−0.0064, +0.0059] | 无差别 | 0.1365 | 0.1360 | −0.0005 [−0.0066, +0.0056] | 无差别 | 0.20%/0.15% | 1.000/1.000 |
| T1096 φ−0.5 零 | −0.0010 | −0.0008 | +0.0003 [−0.0002, +0.0007] | 无差别 | 0 | 0 | 0 | 无差别 | 0.20%/0.15% | 1.000/1.000 |
| T1096 φ−0.5 真 | 0.6365 | 0.5570 | −0.0795 [−0.0920, −0.0670] | **失去** | 0.6365 | 0.5570 | −0.0795 [−0.0920, −0.0670] | **失去** | 0/0 | 1.000/1.000 |
| T1096 φ−0.8 零 | 0 | 0 | 0 | 无差别 | 0 | 0 | 0 | 无差别 | 0/0 | 1.000/1.000 |
| T1096 φ−0.8 真 | 0.8485 | 0.9890 | +0.1405 [+0.1253, +0.1557] | 获得 | 0.8485 | 0.9890 | +0.1405 [+0.1253, +0.1557] | 获得 | 0/0 | 1.000/1.000 |
| **校准总体**（8,000 条） | 0.0645 | 0.0607 | −0.0038 [−0.0058, −0.0019] | **失去** | 0.0651 | 0.0614 | −0.0037 [−0.0057, −0.0018] | **失去** | 0.13%/0.14% | 1.000/1.000 |

34 个判据中 9 个失去（含校准总体的 U 和 P），所以**不通过**：`serial_factor()` 不改，#5521 保持打开。

读法（只作说明，不改判决）：

- Bartlett 只在 φ = −0.8 处获得：那里旧做法的 q 在 T = 365 时多半 ≤ 0（有读数 6–8%），在 T = 1096 时偏大（L = 6 时旧 q ≈ 0.34、新 q ≈ 0.20，真值 0.11）。
- 在 φ = −0.5 处 Bartlett 反而离真值更远（旧 q ≈ 0.34 接近真值 0.33，新 q ≈ 0.40），真优势的检出率 T = 365 时从 15.7% 降到 6.8%，T = 1096 时从 63.7% 降到 55.7%。
- 在 φ = +0.5 处 Bartlett 低估 q（旧 2.97、新 2.43，真值 3），多推荐噪声，零优势格的 U 失去。
- 校准总体（账本运行的 ρ_1 中位 0.016）上两臂差别很小，但方向一致对 Bartlett 不利。
- 只有 q ≤ 0 时没有读数这一部分（T ≤ 365、强负自相关）是 Bartlett 的明确收益；账本 94 个运行里没有一个出现这种情形。若要处理它，需要一个单独的、只改 q ≤ 0 情形的方案，并另走这套方法。
