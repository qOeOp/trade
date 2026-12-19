# 紧缩夏普序列相关因子只在 q ≤ 0 时改用 Bartlett 权重的预注册配对实验（#5521 后续，2026-12-19）

关联议题：[#5521](https://github.com/qOeOp/trade/issues/5521)。前一个实验：[整体改用 Bartlett 权重](serial-factor-bartlett-experiment-20261219.zh.md)（不通过）。方法与通过规则：[研究流程变更的验收方法](research-process-change-method-20261214.zh.md)（规则 A，所有者 2026-12-19 采用）。

所有者决定（原话）：2026-12-19 关于 #5521「2做实验」；2026-12-19 关于其余议题「其他open issue能做的也发出去」。

状态：**预注册**（本节在任何比较运行之前提交，之后不改；结果另起一节追加）。

## 1. 要比较的两种做法

- **旧（现行 `main`）**：q = 1 + 2 Σ_{k=1..L} ρ_k，L = floor(4 (T/100)^(2/9))；q ≤ 0 时没有读数（`deflated_sharpe()` 为空）。
- **新（回退）**：旧 q > 0 时取旧 q；旧 q ≤ 0 时取 Bartlett 加权和 1 + 2 Σ (1 − k/(L+1)) ρ_k（它仍 ≤ 0 时没有读数）。

构造上，凡旧做法有读数的序列，两臂读数完全相同；两臂只在旧做法没有读数的序列上可能不同。要回答的问题：给这些序列一个读数，推荐结果是否更好，还是没有读数更安全。

## 2. 目标、格子与校准：沿用前一个实验

为使两次结果可比，以下全部与[前一个实验](serial-factor-bartlett-experiment-20261219.zh.md)第 2–4、6–7 节相同，不另设：

- 推荐代理：K = 6 个变体取夏普最高者，紧缩夏普（试验数 K、方差为 K 个变体日夏普的样本方差）≥ 0.95 即推荐。
- U = E[1{推荐} × (真实夏普 − 0.5)]，P = P(推荐了真实夏普 ≥ 1 的变体)。
- 16 格：零优势 / 真优势（变体 0 年化夏普 1.5）× φ ∈ {+0.5, 0, −0.5, −0.8} × T ∈ {365, 1096}；每格 2,000 条路线。
- 校准总体：8,000 条路线，每条取一个账本运行的 ρ_1（截到 ±0.95）与天数；π 由同一拟合规则选定（前一次为 0.5；该规则只看旧臂，旧臂不变，结果必然相同）。
- 日收益：AR(1)，残差从账本 94 个已通过研究运行的标准化 AR(1) 残差池有放回抽取。残差池用前一个实验从账本（提交 `eqm76hdbpg7qg8iuugt3nc7rje9j34cv`，经 `python -m cli.main` 只读）取出的同一批 94 个日收益文件，文件内容按名称顺序拼接的 SHA-256 为 `5ac4c3730574d1814cd9d3c954d7d40dc8c06b6cfadf61e8727cc4584e81e2f1`。
- 种子与前一次相同：格子 i 的第 j 条路线 20261219 + 100000·i + j；总体 20261219 + 9000000 + j，总体抽样种子 20261219。两臂读同一批随机数。2 个工作进程。

## 3. 通过规则（规则 A，按方法文件原文）

每个差值（新 − 旧）取配对均值的正态 95% 区间（1.96 × 标准误）。δ = 0.02。

1. 校准总体：U 严格提高（区间下端 > 0）；P 不变差（差值估计 ≥ 0，且区间下端 ≥ −δ）。
2. 其他 16 格的每一格：U 与 P 差值的区间下端都 ≥ −δ。

判决：
- 1、2 全部满足 → **通过**。
- 否则，若每一条不满足的条件，其区间半宽都 > δ（实验分辨不了）→ **功效不足（不定）**。
- 否则 → **不通过**。

通过：PR 修改 `serial_factor()`，加 #5521 探针的测试（φ = −0.8 给出有限的紧缩夏普），加 `changelog.d/` 条目，`Fixes #5521`。不通过或不定：不改代码，结果记在 #5521 与本文件。

## 4. 只报告、不作关卡的读数

- 每格与总体：U、P、推荐纯噪声的概率、紧缩夏普有读数的比例（两臂）。
- **两臂可能不同的那部分**：旧臂被推荐变体没有读数的路线数，以及只在这些路线上的 ΔU、ΔP（均值与 95% 区间）和新臂在其中推荐纯噪声的次数；再加一个核对数：旧臂有读数却有差异的路线数（构造上必须为 0）。

## 5. 功效与事先可知的情形

- 两臂只在旧 q ≤ 0 的路线上不同。前一个实验测得：旧做法在账本 94 个运行上全部有读数；账本 ρ_1 的 p5–p95 为 −0.087…0.093，天数都是 1096；旧做法没有读数的比例只在 T = 365、φ = −0.8 两格明显（6–8% 有读数，即约 92–94% 没有），T = 365、φ = −0.5 有 0.1%。
- **校准总体**：按上述测量，旧 q ≤ 0 的路线预计为 0 或极少，ΔU 的区间预计为 [0, 0] 或贴近 0。差值至多为"不同路线比例 × 1.5"，所以不论样本多大，校准总体上都检不出严格提高——这不是样本量不足，而是校准世界里没有这个改动作用的序列。按第 3 节，这种结果判为**不通过**（条件 1 不满足，且区间半宽 ≤ δ）。方法文件要求"校准出来的世界要含有改动想找的那种效应"；这里账本测量本身决定了它不含，事先写明，不在事后作为理由，也不为凑效应而改校准。
- **其他格**：每格 n = 2,000。不同路线比例 ≤ 10% 的格，|D| ≤ 1.5 时 Var(D) ≤ 0.10 × 1.5² = 0.225，区间半宽 ≤ 1.96 × √(0.225/2000) = 0.021，约为 δ（前一次的方差上界取 1.0，得 0.014）。T = 365、φ = −0.8 两格不同比例约 93%，半宽最坏 1.96 × 1.5/√2000 = 0.066 > δ；这两格只需区间下端 ≥ −δ，若损失真实存在且大于 δ 会被检出，若区间下端 < −δ 而半宽 > δ，按第 3 节计为"分辨不了"。
- 不事后加样本。

## 6. 运行前的核对

只做了一次不读比较结果的冒烟检查：`line()` 对一条路线返回两臂各 4 个读数；`fallback()` 在一个旧做法为空的交替序列上返回有限值。

## 7. 实验脚本

与前一个实验第 9 节的脚本相比只改：新臂由 `bartlett` 换成 `fallback`；汇总里加第 4 节"两臂可能不同的那部分"。`uv run --frozen python exp5521_fallback.py run DR_DIR OUT.json`（在仓库根目录、`PYTHONPATH=.` 下）。

```python
"""#5521 follow-up preregistered paired experiment: serial_factor() of main vs a fallback that keeps main's value
when it is positive and otherwise takes the Bartlett-weighted sum 1 + 2 sum (1 - k/(L+1)) rho_k.

Usage: uv run --frozen python exp5521_fallback.py calibrate DR_DIR       # ledger-measured quantities
       uv run --frozen python exp5521_fallback.py run DR_DIR OUT.json      # both arms, same seeds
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


MAIN = measures.serial_factor


def fallback(returns):
    """Main's factor when it is positive; otherwise the Bartlett-weighted sum (None if that is not positive)."""
    factor = MAIN(returns)
    return factor if factor is not None else bartlett(returns)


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
              (("main", MAIN), ("fallback", fallback))}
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
    for arm in (MAIN, fallback):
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


def ci_or_none(d):
    return ci(d) if len(d) > 1 else (float(np.mean(d)) if len(d) else None, None, None)


def ci(d):
    d = np.asarray(d, float)
    half = 1.96 * d.std(ddof=1) / math.sqrt(len(d)) if d.std() > 0 else 0.0
    return float(d.mean()), float(d.mean() - half), float(d.mean() + half)


def summarize(rows):
    a = np.asarray([r[0] for r in rows], float); b = np.asarray([r[1] for r in rows], float)
    res = {}
    for i, name in enumerate(("U", "P", "noise_recommended", "dsr_finite")):
        res[name] = {"main": float(a[:, i].mean()), "fallback": float(b[:, i].mean()), "diff_ci": ci(b[:, i] - a[:, i]),
                     "discordant": int((a[:, i] != b[:, i]).sum())}
    # Where the arms can differ: lines whose best variant has no DSR on main (main's factor <= 0).
    none = a[:, 3] == 0
    res["main_none"] = {"lines": int(none.sum()),
                        "U_diff_ci": ci_or_none(b[none, 0] - a[none, 0]),
                        "P_diff_ci": ci_or_none(b[none, 1] - a[none, 1]),
                        "noise_recommended_fallback": int(b[none, 2].sum()),
                        "differs_outside": int(((a[~none] != b[~none]).any(axis=1)).sum())}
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

## 8. 结果（2026-12-19，按第 3 节规则判决）：**不通过**

脚本与第 7 节逐字相同（预注册提交 `3d5889b68` 之后运行）；2 个工作进程，35 秒。π = 0.5（旧臂推荐率 6.95%，"4 条路线都不推荐"概率 0.75），与前一次相同；旧臂各格数字与前一次旧臂逐一相同。

新减旧的配对差，括号内为 95% 区间。"旧无读数"为旧臂被推荐变体没有紧缩夏普的路线数，其后为只在这些路线上的差值。核对数"旧有读数却有差异"在每格与总体上都是 0。

| 格 | U 旧/新 | ΔU | P 旧/新 | ΔP | 有读数 旧/新 | 旧无读数 | 其中 ΔU | 其中新臂推荐噪声 |
|---|---|---|---|---|---|---:|---|---:|
| T365 φ−0.5 零 | −0.0025/−0.0025 | 0 | 0/0 | 0 | 0.999/1.000 | 2 | 0 | 0 |
| T365 φ−0.5 真 | 0.1565/0.1565 | 0 | 0.1575/0.1575 | 0 | 1.000/1.000 | 1 | 0 | 0 |
| T365 φ−0.8 零 | −0.0022/−0.0022 | 0 | 0/0 | 0 | 0.077/1.000 | 1,846 | 0 | 0 |
| T365 φ−0.8 真 | 0.0555/0.4160 | +0.3605 [+0.3395, +0.3815] | 0.0555/0.4160 | +0.3605 [+0.3395, +0.3815] | 0.061/1.000 | 1,878 | +0.3839 [+0.3619, +0.4059] | 0 |
| 其余 12 格 | 两臂相同 | 0 | 两臂相同 | 0 | 1.000/1.000 | 0 | — | — |
| **校准总体**（8,000 条） | 0.0645/0.0645 | 0 [0, 0] | 0.0651/0.0651 | 0 [0, 0] | 1.000/1.000 | 0 | — | — |

判决：

- 条件 2（16 格非劣效）：满足。没有一格有损失；T365 φ−0.8 真优势格 U 与 P 都提高 0.36。新臂在 3,727 条旧无读数的路线上没有推荐过一次纯噪声。
- 条件 1（校准总体 U 严格提高）：**不满足**。校准总体里没有一条路线旧臂无读数，两臂完全相同，ΔU = 0，区间 [0, 0]，半宽 0 ≤ δ，不是"分辨不了"。
- 所以按规则 A **不通过**：`serial_factor()` 不改，#5521 保持打开。

读法（只作说明，不改判决）：结果与第 5 节事先写明的情形一致。回退在它作用的序列上（T ≤ 365、强负自相关）只有收益、没有发现害处；但账本研究运行全是 1096 天、ρ_1 在 ±0.1 内，校准世界里没有这种序列，规则 A 要求的"校准总体严格提高"对这个改动不可能满足，加样本也不会变。若账本日后出现短窗口或强负自相关的运行（例如收线历史检验的 365 天保留段被纳入校准），可以按同一脚本重新校准再比较。

## 9. 按补丁后的规则重新判决（2026-12-19）：**通过**

所有者 2026-12-19 以「补上规则 A 的漏洞」采用了方法文件通过规则第 1 条的例外（两臂在校准总体上完全相同时改看格子）。用第 8 节的预注册数字重新判决，不重跑、不改数字：

- 两臂在校准总体上完全相同：8,000 条校准路线中旧臂无读数的为 0，"旧有读数却有差异"为 0，所以每一条路线两臂的推荐结果相同。例外适用。
- 每一格 P 不变差：各格 ΔP 为 0，或为 T365 φ−0.8 真优势格的 +0.3605 [+0.3395, +0.3815]。满足。
- 两臂确有不同的一格 U 严格提高：T365 φ−0.8 真优势格有 1,878 条旧臂无读数的路线，两臂只可能在这些路线上不同；ΔU = +0.3605 [+0.3395, +0.3815] 大于 0，说明两臂确有不同的路线。满足。
- 第 2 条（16 格非劣效）：第 8 节已判满足。

判决：**通过**。这是所有者补丁后的规则下的判决；第 8 节按当时规则 A 的"不通过"照原样保留。`serial_factor()` 按第 1 节的"新"做法修改（#5521）。
