# 有效独立观测数（tau_int 与 N_eff）：规则 A 配对实验预注册（2026-12-22）

状态：**INCONCLUSIVE（不定），不改**：模拟器没能按预注册的下限校准，两臂比较没有运行（第 13 节）。第 1–10 节与脚本在读取任何账本数据之前提交并推送（提交 338bbf0cb），之后不改；第 0 步（68e044f38）与校准关卡的裁定规则（8581c269f）也先于各自的结果提交。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)。

所有者原话（2026-12-22）：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」；当天派发：「B. 规则 A 重跑（class S）：N_eff（tau_int 有效独立观测数）；粗到细（Euler）网格」。

通过规则、U、P、δ 与校准要求只以 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 为准。只做实验并记录，不改技能、产品代码、账本结构或收盘门槛。

## 1. 两种做法

- **现行**：没有这条规则。Agent 对有自相关的序列算显著性时，按样本数 N 当作独立观测。
- **新**：候选规则（#5352 2026-12-13 评论）：凡在自相关序列上算显著性、功效或样本量，用 Geyer 初始正序列估计 tau_int，取 N_eff = N / tau_int；多合约合并的样本再除以横截面的 N / N_eff。

## 2. 规则作用在哪个决定上

只读代码与技能文字得出，未读数据：

| 决定 | 规则会不会改变它 | 本实验怎样处理 |
|---|---|---|
| 开发期与留出期门槛（紧缩夏普 ≥ 0.5） | 不会。紧缩夏普 = Φ((SR − SR0) / 标准误)，≥ 0.5 等价于 SR ≥ SR0，与标准误里的序列相关因子无关。随机序列上把因子换成 47.4，500 个判定改变 0 个 | 第 0 步在账本每个研究运行上再核对一遍，只报告 |
| 配对比较的可检出差异（`hypothesis_compare`） | 产品已用 7 天块的自助法算好，Agent 只读不算 | 第 0 步报告配对日差的 tau_int，不进模拟 |
| **不经回放的信号检验**：Agent 在开发期数据上检验一个信号，据此决定把哪个改动送去登记和回放 | 会。朴素 t = z·√D（D 是设计效应：tau_int，或合并样本的 N / N_eff），新规则的 t = z·√(D / D̂)，门槛变严，送去回放的改动随之不同 | **这是模拟的决定** |

技能要求 Agent 把自己算的、不经回放的看法记为 `search_exposure`，所以这个决定发生的次数可以从账本量出来。

## 3. 目标与通过规则

- U = E[1{推荐} × (被推荐者真实样本外夏普 − 0.5)]，不推荐记 0；P = P(推荐了真实样本外夏普 ≥ 1 的候选)。δ = 0.02。两臂用同一批随机数，差值都是新 − 现行，95% 区间。
- **规则 1**：校准总体上 ΔU 区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。若校准总体上每条线两臂推荐完全相同，改用例外：每格 ΔP 估计 ≥ 0 且下端 ≥ −δ，并且至少一个两臂确有不同的格子里 ΔU 区间整体 > 0。
- **规则 2**：每一格 ΔU、ΔP 下端都 ≥ −δ。
- **有功效**：区间半宽 ≤ δ × 1.96 / 2.80 = 0.014，即大小为 δ 的差别有 80% 的机会被检出（双侧 5%）。
- 判决：条件全满足 → **PASS**；有任何一条不满足而该条的区间有功效 → **FAIL**；不满足的条件都没有功效 → **INCONCLUSIVE**。模拟器不能校准（第 6 节）→ **INCONCLUSIVE**，不运行比较。

## 4. 模型

一条线有 R 次研究回放（用账本实测数循环取用）。第一次是起点，之后每次从迄今开发期夏普最高的运行出发改一处。

- 线的开发期真实夏普：以概率 π0 为纯噪声（恒 0，任何改动都无效）；否则 N(m, S²)。每次改动加 N(m_w, s_w²)。
- 只在开发期出现的成分：整条线 F ~ U(0, A_L)；单个改动以概率 p_f 带大小 a，不累积。
- 真实样本外夏普 = d × 开发期真实夏普。读数噪声：开发期 1,096 天、留出期 730 天、否决年 365 天；与出发点的噪声相关 ρ。
- 改规则的运行占 58%（[紧缩夏普门槛实验](dsr-closing-gate-experiment-20261219.zh.md)第 4.2 节实测 63.2% / 52.3%），其中比例 f 的改动由信号检验选出：逐个试信号，第一个单侧 5% 显著的送去回放；一个位置最多试 20 个，都不过就回放最后一个。其余运行两臂完全相同。
- 信号检验与回放读同一段开发期数据：z = κ × (该改动在开发期实现的效果 / 其标准误) + √(1 − κ²) × 独立噪声。κ 是信号对回放结果的代表程度。所以检验更严时，选中的既有真优势，也有开发期噪声和拟合成分；模型不预设新规则更好。
- 信号序列三类：**F** 资金费率一类的持续序列，tau_int 对数正态，中位 47.4、10–90 分位 15.1–101.1（2026-12-13 实测 114 个合约）；**P** 多合约合并的日收益，D = 114 / 3.84；**I** 其他，D = 1。tau_int 的估计误差取自模拟的 AR(1) 序列（F 每条 3,288 个 8 小时结算，I 与 P 1,096 天）：同一条序列给出朴素 t 与 Geyer 估计值，成对取用。
- 收盘与推荐按现行规则：开发期夏普 ≥ SR0（有效试验数取账本实测中位数，方差取本线各运行），留出期夏普 ≥ SR0（试验数 = 参与者数 + 此前看过留出期的试验数中位数），每个否决年收益 ≥ 0；通过者中推荐开发期夏普最高的。
- 两臂的回放次数相同；新规则较严，多试的是信号，不是回放。

## 5. 第 0 步：账本测量（只读）

数据：v0.4–v0.7 取自公开 DoltHub `vincent/trade-research` 的浅克隆；v0.8 取自 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的研究账本备份，在 /tmp 恢复。

- **配对读数**：每个研究候选的开发期夏普与留出期夏普（起于开发期结束日、至少 365 天、最长的 `history` 运行）。只用至少有 5 对的线。
- **f 与类别**：`search_exposure` 判断（已被更正的除外）里，正文匹配脚本中 `SIG` 正则的逐条人读，按下列顺序归类，逐条列出编号：
  1. `none`：没有自己算的显著性、标准误、置信区间或 p 值（正则误中，或引用产品的读数）；
  2. `adjusted`：有，且写明用了块自助、Newey-West、聚类、有效样本数，或按不重叠的独立事件、整天或整周期合并后再算；
  3. `naive`：有，且没有写明上面任何一种。拿不准的归 `naive`（使效应更大）。
  - `naive` 再归类：F（资金费率、溢价、持仓、波动水平，或重叠窗口的前瞻收益）、P（多合约日收益合并当独立样本）、I（其他）。拿不准的归 F。
  - f = min(1, `naive` 条数 / 有对照的非重试登记数)。所有正则命中都算时的 f_high 只报告。
- 若 `naive` 为 0，账本自己的测量就说明校准世界里没有这条规则作用的序列。按 experiment-acceptance.md，不改校准去制造效应，两臂在总体上相同，走规则 1 的例外。
- 分类与测量结果在拟合之前单独提交并推送。

## 6. 校准

- 11 个自由参数均匀随机取 8,000 个向量：π0 [0, 0.9]，m [−1, 1.5]，S [0, 2]，s_w [0, 1]，m_w [−0.5, 0]，ρ [0, 0.98]，p_f [0, 1]，a [0, 2]，A_L [0, 3]，d [0, 1]，κ [0, 1]。
- 目标是账本的 9 个量：线均值开发期夏普的均值、线间标准差、线内标准差；留出期同样三个；线内留出期对开发期的斜率；开发期夏普对运行顺序的斜率；按现行门槛重读时有候选通过的线数。
- 容差：每个向量模拟 300 份与账本同结构的历史（现行臂），9 个量都落在模拟的 2.5%–97.5% 区间内才接受。不放宽。
- 接受少于 50 个：不能校准，INCONCLUSIVE，不运行比较，也不换模型再试。
- κ 账本定不住，接受集保留它的全部可行范围，结果按 κ 分段另报。

## 7. 格子与样本量

- 36 格：线的开发期真实夏普 {0（纯噪声）, 1.0, 2.0} × 衰减 d {1.0, 0.6, 0.3} × 年化波动 {账本中位, 50%} × 信号序列 {全部 F, 全部 I}。格子里 f = 1，其余参数每 100 条线取一个接受向量。波动通过否决年收益 ≥ 0 起作用；其他门槛与波动无关。
- 样本量按 δ = 0.02、80% 功效、双侧 5%：n = 2.80² × Var(D) / δ²。取 Var(D) ≤ 1、向量之间 ΔU 标准差 ≤ 0.1：每格 400 个向量 × 100 条线 = 40,000 条，半宽 1.96 × √(0.1² / 400 + 1 / 40,000) = 0.0139 ≤ 0.014。
- 总体：最多 400 个接受向量，每个 4,000 条线（至少 50 个向量时为 200,000 条）。
- 区间按向量聚类：各向量均值差的 1.96 × 标准误。不事后加样本。

## 8. 只报告

推荐率、推荐噪声的概率、推荐中样本外 ≤ 0 的比例、每条线试过的信号数；f_high 下的总体；f = 1 且全为 F 时的总体；第 2 节前两种决定的核对。

## 9. 预测（运行前写下）

- 收盘门槛与配对比较：规则不改变任何判定。
- f 很小（< 0.1），因为账本里多数看法是计数与描述，不是检验。
- 总体上 ΔU 的大小 < 0.005，区间很可能含 0 或略高于 0。
- 有真优势、不衰减的 F 格里 ΔU、ΔP 为正：把随机放行约四成的检验换成约 5%–9%，回放名额更多给了有效的改动。纯噪声格与强衰减格里 ΔU 接近 0。
- I 格两臂几乎相同。
- 总判断：FAIL 与 PASS 都有可能，偏向 FAIL（总体上 U 提高不显著）。不能校准的可能性约三成：同门类的两种结构（紧缩夏普实验第 11、13 节）都没能校准，这里的目标更少、容差按抽样误差给定。

## 10. 执行

- `extract.sh`、`neff.py`、`check.py` 全文在下，种子 5352122。顺序：`bank`、`views`、人读、`measure`（在仓库根目录用 `uv run --frozen`，产品函数只读调用）、提交第 0 步、`fit`、`compare`。
- 预注册前只在编造的常数与随机假账本上检查脚本能跑，以及 `check.py` 的不变量：不做信号检验时两臂相同；D = 1 且估计无误差时两臂相同；脚本的夏普门槛与产品紧缩夏普 ≥ 0.5 在 500 个随机序列上一致。
- 旧代账本列名不同时只改 SELECT 的列名，并在结果里写明。
- 原始输出：`/tmp/neff-rule-a/`。

SHA-256：

    381bafa5121f6f9ab696cd999cf9e7b5dc2bcc219aaa70df20b034742477d05b  extract.sh
    39f1bcbf513f7487c8f5426ee5f4f8d2b390b535147b4306470331524d32658e  neff.py
    07dacba85d09363d710beda83b18ede381cfbc48b3384ecaae1a915c7d5f946e  check.py

### 脚本 extract.sh

```sh
#!/bin/zsh
# Read-only SELECTs. Usage: extract.sh CLONE_DIR GEN OUT_DIR. Column names follow v0.8; an older generation without a
# column gets the same rows without it.
set -e
cd $1; g=$2; o=$3
q() { dolt sql -r json -q "$2" > $o/$g-$1.json }
q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end, l.created_at, (SELECT MIN(c.created_at) FROM line_close c WHERE c.line_id = l.line_id) AS closed_at FROM research_line l ORDER BY l.line_id"
q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256, t.research_registration_id, t.trade_start, t.trade_end, t.created_at, r.status FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id ORDER BY t.trial_id"
q returns "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY rt.trial_id, rt.ts_event_ns"
q registrations "SELECT registration_id, line_id, control_trial_id, retry_of, block_days, alpha, minimum_effect, created_at FROM research_registration ORDER BY registration_id"
q views "SELECT judgment_id, line_id, supersedes, body, created_at FROM judgment WHERE kind = 'search_exposure' ORDER BY judgment_id"
```

### 脚本 neff.py

```python
"""#5352 row "Effective independent observations (tau_int, N_eff)": rule A experiment.
Usage: python neff.py CMD W [--smoke]   (W holds data/ and out/)
  bank W      (naive t, Geyer IPS tau) of zero-mean AR(1) series -> out/bank.npz
  views W     search_exposure texts that match SIG, for hand reading -> out/views_hits.json
  measure W   ledger measurements (needs out/views_read.json) -> out/measured.json
  fit W       calibration -> out/fit.npz, out/fit.json
  compare W   population and cells -> out/compare.json, out/vectors.csv, verdict
"""
import csv, json, math, os, re, sys
from collections import defaultdict
from datetime import datetime, timezone
from multiprocessing import Pool
from statistics import NormalDist
import numpy as np

SEED, DELTA, WORKERS = 5352122, 0.02, 6
SMOKE = '--smoke' in sys.argv
N_VEC, N_LEDGER, MIN_ACC = (8000, 300, 50) if not SMOKE else (60, 40, 2)
POP_VEC, POP_LINES = (400, 4000) if not SMOKE else (4, 200)
CELL_VEC, CELL_LINES = (400, 100) if not SMOKE else (4, 50)
TRIES = 20                       # signals tried for one replay slot; the last one is replayed whatever its test says
RULE_SHARE = 0.58                # share of runs that change a rule (dsr-closing-gate-experiment section 4.2: 63.2% / 52.3%)
CRIT = NormalDist().inv_cdf(0.95)
TAU_GRID = np.array([1., 3, 7, 15, 25, 35, 47, 65, 90, 130, 200])
TAU_MED, TAU_LOGSD = 47.4, math.log(101.1 / 15.1) / (2 * 1.2816)   # funding tau_int, #5352 comment of 2026-12-13
PANEL = 114 / 3.84               # pooled daily returns of the 114-contract pool: N over cross-sectional N_eff
OBS_F, OBS_D = 3288, 1096        # 8h settlements and days in a 3-year development window
NAMES = ['pi0', 'm', 'S', 's_w', 'm_w', 'rho', 'p_f', 'a', 'A_L', 'd', 'kappa']
LOW = np.array([0., -1, 0, 0, -0.5, 0, 0, 0, 0, 0, 0])
HIGH = np.array([0.9, 1.5, 2, 1, 0, 0.98, 1, 2, 3, 1, 1])
STATS = ['dev_mean', 'dev_sd_lines', 'dev_sd_within', 'ho_mean', 'ho_sd_lines', 'ho_sd_within', 'slope_within',
         'dev_order_slope', 'lines_recommending']
SIG = re.compile(r"\bt[- ]?(stat|value|test)|\bt\s*(=|≈|~|of)\s*[-−+]?\d|\bp\s*(=|<|≤|≈|~)\s*0?\.\d|p-value|signific|"
                 r"standard error|\bs\.?e\.?\b|confidence|95\s?%|bootstrap|newey|\bHAC\b|\bsigma\b|z\s*=\s*[-−+]?\d", re.I)


# ------------------------------------------------------------------------------------------------ Geyer IPS
def geyer_tau(x):
    """Rows of x: tau = max(1, 1 + 2 sum rho_k), cut by the initial positive sequence of rho_2m + rho_2m+1."""
    n = x.shape[1]
    y = x - x.mean(1, keepdims=True)
    f = np.fft.rfft(y, 2 * n)
    acf = np.fft.irfft(f * np.conj(f), 2 * n)[:, :n]
    rho = acf / acf[:, :1]
    m = n // 2
    pair = rho[:, 0:2 * m:2] + rho[:, 1:2 * m:2]
    alive = np.cumprod(pair > 0, axis=1)
    return np.maximum(1.0, 2 * (pair * alive).sum(1) - 1)


def ar1(rng, n, days, tau):
    phi = (tau - 1) / (tau + 1)
    x = np.empty((n, days)); x[:, 0] = rng.standard_normal(n)
    s = math.sqrt(1 - phi * phi)
    e = rng.standard_normal((n, days))
    for t in range(1, days):
        x[:, t] = phi * x[:, t - 1] + s * e[:, t]
    return x


def bank(W):
    rng = np.random.default_rng(SEED)
    k = 20000 if not SMOKE else 200
    z, th = [], []
    for tau in TAU_GRID:
        zs, ts = [], []
        for _ in range(0, k, 200):
            x = ar1(rng, 200, OBS_D if tau == 1 else OBS_F, tau)
            zs.append(x.mean(1) / x.std(1, ddof=1) * math.sqrt(x.shape[1]) / math.sqrt(tau)); ts.append(geyer_tau(x))
        z.append(np.concatenate(zs)); th.append(np.concatenate(ts))
    z, th = np.array(z), np.array(th)
    np.savez(f'{W}/out/bank.npz', z=z, tau_hat=th)
    print('tau, median tau_hat, one-sided 5% false positives naive / adjusted')
    for i, tau in enumerate(TAU_GRID):
        t = z[i] * math.sqrt(tau)
        print(tau, round(float(np.median(th[i])), 2), round(float((t > CRIT).mean()), 3), round(float((t / np.sqrt(th[i]) > CRIT).mean()), 3))


# ------------------------------------------------------------------------------------------------ one batch of lines
def sr0_factor(n):
    """E[max] of n independent standard normals as deflated_sharpe_of writes it (0 for n <= 1)."""
    n = np.asarray(n, float); nd = NormalDist(); g = 0.5772156649015329
    f = np.vectorize(lambda v: 0.0 if v <= 1 else max(0.0, (1 - g) * nd.inv_cdf(1 - 1 / v) + g * nd.inv_cdf(1 - 1 / (v * math.e))))
    return f(n)


def simulate(rng, v, runs, meas, bk, f, mix, edge=None, sigma=None, arms=('naive', 'neff')):
    """Lines with `runs` replays each under both arms on the same draws. f: share of rule changes chosen by a
    significance test of an offline signal; mix: shares of its series classes (F persistent, P panel, I independent).
    edge: a fixed line-level development Sharpe (0: pure noise) instead of the calibrated distribution.
    Returns per arm: recommended, true out-of-sample Sharpe of the recommendation, and the run tables."""
    p = dict(zip(NAMES, v)); n, R = len(runs), int(runs.max())
    sigma = meas['vol'] if sigma is None else sigma
    noise = rng.random(n) < p['pi0'] if edge is None else np.full(n, edge == 0)
    base = p['m'] + p['S'] * rng.standard_normal(n) if edge is None else np.full(n, float(edge))
    base = np.where(noise, 0.0, base)
    F = p['A_L'] * rng.random(n)
    shape = (n, R, TRIES)
    w = (p['m_w'] + p['s_w'] * rng.standard_normal(shape)) * ~noise[:, None, None]
    eps = rng.standard_normal(shape)
    fit = p['a'] * (rng.random(shape) < p['p_f'])
    screened = rng.random((n, R)) < RULE_SHARE * f
    screened[:, 0] = False
    cls = rng.choice(3, size=shape, p=mix)
    tau = np.exp(math.log(TAU_MED) + TAU_LOGSD * rng.standard_normal(shape))
    ti = np.where(cls == 0, np.abs(np.log(tau)[..., None] - np.log(TAU_GRID)).argmin(-1), 0)
    j = rng.integers(0, bk['z'].shape[1], shape)
    xi, tau_hat = bk['z'][ti, j], bk['tau_hat'][ti, j]
    D = np.where(cls == 1, PANEL, TAU_GRID[ti])
    Dhat = np.where(cls == 1, PANEL, 1.0) * tau_hat
    eta_h, eta_v = rng.standard_normal((n, R)), rng.standard_normal((n, R, meas['veto_years']))
    q = math.sqrt(1 - p['rho'] ** 2)
    se_d, se_h = math.sqrt(365 / OBS_D), math.sqrt(365 / 730)
    # the signal test reads, with fidelity kappa, the change's realised development effect in its own standard errors
    z = p['kappa'] * ((w + fit) / (se_d * q) + eps) + math.sqrt(1 - p['kappa'] ** 2) * xi
    t = {'naive': z * np.sqrt(D), 'neff': z * np.sqrt(D / Dhat)}
    rows = np.arange(n)
    e0, h0, v0 = rng.standard_normal(n), rng.standard_normal(n), rng.standard_normal((n, meas['veto_years']))
    live = np.arange(R)[None, :] < runs[:, None]
    out = {}
    for arm in arms:
        ok = (t[arm] > CRIT) | ~screened[:, :, None]
        ok[:, :, -1] = True
        pick = ok.argmax(2)
        g = lambda x: np.take_along_axis(x, pick[..., None], 2)[..., 0]
        W_, E_, A_ = g(w), g(eps), g(fit)
        theta = base.copy(); e, h, vv = e0, h0, v0
        dev, ho, true = np.empty((n, R)), np.empty((n, R)), np.empty((n, R)); vet = np.empty((n, R), bool)
        best = np.full(n, -np.inf)
        for s in range(R):
            th = theta + W_[:, s] if s else theta
            en = p['rho'] * e + q * E_[:, s]; hn = p['rho'] * h + q * eta_h[:, s]; vn = p['rho'] * vv + q * eta_v[:, s]
            dev[:, s] = th + F + A_[:, s] + se_d * en
            true[:, s] = p['d'] * th
            ho[:, s] = true[:, s] + se_h * hn
            vet[:, s] = (true[:, s, None] + vn >= sigma / 2).all(1)
            up = dev[:, s] > best                       # the next change starts from the best development run so far
            best = np.where(up, dev[:, s], best)
            theta = np.where(up, th, theta); e = np.where(up, en, e); h = np.where(up, hn, h)
            vv = np.where(up[:, None], vn, vv)
        var = lambda x: np.nanvar(np.where(live, x, np.nan), axis=1, ddof=1)
        pas = (dev >= (np.sqrt(var(dev)) * meas['f_dev'])[:, None]) & vet & live
        pas &= ho >= (np.sqrt(var(ho)) * sr0_factor_of(runs, meas))[:, None]
        score = np.where(pas, dev, -np.inf); b = score.argmax(1); rec = pas.any(1)
        out[arm] = dict(rec=rec, pick=np.where(rec, b, -1), src=pick[rows, b], true=np.where(rec, true[rows, b], np.nan),
                        noise=noise, dev=dev, ho=ho, tried=(np.where(screened, pick + 1, 1) * live).sum(1), live=live)
    return out


_cache = {}
def sr0_factor_of(runs, meas):
    for r in np.unique(runs):
        if r not in _cache:
            _cache[r] = float(sr0_factor(r + meas['prior']))
    return np.array([_cache[r] for r in runs])


def ledger_stats(dev, ho, live, rec, k):
    """STATS of simulated ledgers of k lines each: arrays (ledgers * k, R)."""
    nan = lambda x: np.where(live, x, np.nan)
    d, h = nan(dev), nan(ho)
    dm, hm = np.nanmean(d, 1), np.nanmean(h, 1)
    ds, hs = np.nanstd(d, 1, ddof=1), np.nanstd(h, 1, ddof=1)
    cd, ch = np.nan_to_num(d - dm[:, None]), np.nan_to_num(h - hm[:, None])
    runs = live.sum(1); o = np.arange(dev.shape[1])[None, :] / (runs[:, None] - 1.0); co = np.where(live, o - 0.5, 0.0)
    L = lambda x: x.reshape(-1, k)
    return np.column_stack([L(dm).mean(1), L(dm).std(1, ddof=1), L(ds).mean(1), L(hm).mean(1), L(hm).std(1, ddof=1),
                            L(hs).mean(1), L((cd * ch).sum(1)).sum(1) / np.maximum(L((cd * cd).sum(1)).sum(1), 1e-12),
                            L((co * cd).sum(1)).sum(1) / L((co * co).sum(1)).sum(1), L(rec).sum(1)])


# ------------------------------------------------------------------------------------------------ ledger measurements
def rows(W, g, name):
    return json.load(open(f'{W}/data/{g}-{name}.json')).get('rows', [])


GENS = ('v04', 'v05', 'v06', 'v07', 'v08')
ns = lambda s: int(datetime.fromisoformat(str(s).replace('Z', '')).replace(tzinfo=timezone.utc).timestamp() * 1e9)


def current_views(W, g):
    v = rows(W, g, 'views'); dead = {x.get('supersedes') for x in v}
    return [x for x in v if x['judgment_id'] not in dead]


def views(W):
    hits, total = [], {}
    for g in GENS:
        v = current_views(W, g); total[g] = len(v)
        hits += [dict(gen=g, id=x['judgment_id'], line=x['line_id'], body=x['body']) for x in v if SIG.search(x['body'])]
    json.dump(dict(total=total, hits=hits), open(f'{W}/out/views_hits.json', 'w'), indent=1, ensure_ascii=False)
    print(total, len(hits))


def measure(W):
    sys.path.insert(0, os.getcwd())
    from report import correlation, measures
    read = json.load(open(f'{W}/out/views_read.json'))         # [{gen, id, inference, series}]
    sr = lambda x: float(x.mean() / x.std(ddof=1) * math.sqrt(365))
    per, eff, prior, vols, q_same, q_all, pair_tau, detect = [], [], [], [], 0, 0, [], []
    derived = closed = 0
    for g in GENS:
        lines = {l['line_id']: l for l in rows(W, g, 'lines')}; trials = rows(W, g, 'trials')
        regs = {r['registration_id']: r for r in rows(W, g, 'registrations')}
        derived += sum(r.get('control_trial_id') is not None and r.get('retry_of') is None for r in regs.values())
        closed += sum(l.get('closed_at') is not None for l in lines.values())
        ret = defaultdict(dict)
        for r in rows(W, g, 'returns'):
            ret[r['trial_id']][int(r['ts_event_ns'])] = float(r['native_return'])
        for t in trials:
            a, b = ns(t['trade_start']), ns(t['trade_end'])
            if t['trial_id'] in ret:
                ret[t['trial_id']] = {k: x for k, x in sorted(ret[t['trial_id']].items()) if a <= k < b}
        val = lambda t: np.array(list(ret[t].values()))
        for lid, l in lines.items():
            ds, de = ns(str(l['dev_start'])[:10]), ns(str(l['dev_end'])[:10])
            mine = [t for t in trials if t['line_id'] == lid and t['status'] == 'passed' and t['trial_id'] in ret]
            hist = [t for t in mine if t['purpose'] == 'history']
            res, seen = [], set()
            for t in mine:
                if t['purpose'] != 'research' or t['source_sha256'] in seen or val(t['trial_id']).std() == 0:
                    continue
                seen.add(t['source_sha256'])
                same = [h for h in hist if h['source_sha256'] == t['source_sha256'] and val(h['trial_id']).std() > 0]
                hold = [h for h in same if ns(h['trade_start']) == de and len(ret[h['trial_id']]) >= 365]
                hold = max(hold, key=lambda h: (len(ret[h['trial_id']]), h['trial_id'])) if hold else None
                veto = {h['trade_start']: float(np.prod(1 + val(h['trial_id'])) - 1) for h in same
                        if ns(h['trade_end']) <= ds and len(ret[h['trial_id']]) >= 360}
                x = val(t['trial_id'])
                res.append(dict(t=t['trial_id'], dev=sr(x), ho=sr(val(hold['trial_id'])) if hold else None,
                                veto=list(veto.values()), x=x, vol=float(x.std(ddof=1) * math.sqrt(365)),
                                reg=t['research_registration_id'], hv=val(hold['trial_id']) if hold else None))
            if len(res) < 2:
                continue
            msc = correlation.mean_squared_correlation([ret[r['t']] for r in res])
            ne = correlation.effective_trials(msc, len(res)); eff.append(ne)
            own = {t['trial_id'] for t in trials if t['line_id'] == lid and t['purpose'] == 'history'}
            before = ns(l['closed_at']) if l.get('closed_at') else 2 ** 62
            pr = sum(ns(t['trade_start']) < de + 730 * 86400 * 10 ** 9 and ns(t['trade_end']) > de and t['trial_id'] not in own
                     and t['status'] != 'invalid' and ns(t['created_at']) < before for t in trials)
            vols += [r['vol'] for r in res]
            # D3: the closing gates read with q = Geyer tau instead of serial_factor
            V = float(np.var([r['dev'] / math.sqrt(365) for r in res], ddof=1))
            saved = measures.serial_factor
            for r in res:
                old = measures.deflated_sharpe(r['x'].tolist(), ne, V)
                measures.serial_factor = lambda y: float(geyer_tau(np.asarray(y)[None, :])[0])
                new = measures.deflated_sharpe(r['x'].tolist(), ne, V); measures.serial_factor = saved
                q_all += 1; q_same += (None if old is None else old >= .5) == (None if new is None else new >= .5)
                c = regs.get(r['reg'], {}).get('control_trial_id')
                if c in ret and list(ret[c]) == list(ret[r['t']]):
                    y = np.log1p(r['x']) - np.log1p(val(c))
                    if y.std() > 0:
                        pair_tau.append(float(geyer_tau(y[None, :])[0]))
            pairs = [r for r in res if r['ho'] is not None]
            if len(pairs) >= 5:
                prior.append(pr)
                dv, hv = np.array([r['dev'] for r in pairs]), np.array([r['ho'] for r in pairs])
                gate_d = dv >= dv.std(ddof=1) * sr0_factor(ne); gate_h = hv >= hv.std(ddof=1) * sr0_factor(len(pairs) + pr)
                gate_v = np.array([all(y >= 0 for y in r['veto']) for r in pairs])
                per.append(dict(gen=g, line=l['name'], runs=len(res), pairs=len(pairs), dev=dv.tolist(), ho=hv.tolist(),
                                eff=ne, prior=pr, veto_years=int(np.median([len(r['veto']) for r in pairs])),
                                closed=l.get('closed_at') is not None, passes=int((gate_d & gate_h & gate_v).sum())))
    k = len(per); R = max(p['pairs'] for p in per)
    pad = lambda key: np.array([p[key] + [0.0] * (R - p['pairs']) for p in per])
    live = np.arange(R)[None, :] < np.array([p['pairs'] for p in per])[:, None]
    obs = ledger_stats(pad('dev'), pad('ho'), live, np.array([p['passes'] > 0 for p in per]), k)[0]
    ncount = [x for x in read if x['inference'] == 'naive']
    mix = np.array([sum(x['series'] == s for x in ncount) for s in 'FPI'], float)
    m = dict(lines=per, stats=dict(zip(STATS, obs.tolist())), runs=[p['pairs'] for p in per], vol=float(np.median(vols)),
             veto_years=max(1, int(np.median([p['veto_years'] for p in per]))), eff=float(np.median(eff)),
             f_dev=float(sr0_factor(np.median(eff))), prior=float(np.median(prior)), closed_lines=closed,
             derived_registrations=derived, naive_views=len(ncount), hits=len(read),
             f=min(1.0, len(ncount) / derived), f_high=min(1.0, len(read) / derived),
             mix=(mix / mix.sum()).tolist() if mix.sum() else [1.0, 0.0, 0.0],
             gate_same=[q_same, q_all], paired_tau=np.percentile(pair_tau, [10, 50, 90, 100]).tolist() if pair_tau else None)
    json.dump(m, open(f'{W}/out/measured.json', 'w'), indent=1, default=float)
    print(json.dumps({k_: x for k_, x in m.items() if k_ != 'lines'}, indent=1, default=float))
    print([(p['gen'], p['line'], p['runs'], p['pairs'], p['passes'], round(p['eff'], 1), p['prior'], p['veto_years']) for p in per])


# ------------------------------------------------------------------------------------------------ calibration
def load(W):
    global MEAS, BANK
    MEAS = json.load(open(f'{W}/out/measured.json')); b = np.load(f'{W}/out/bank.npz')
    BANK = dict(z=b['z'], tau_hat=b['tau_hat'])


def fit_one(job):
    i, v = job
    rng = np.random.default_rng([SEED, 1, i]); runs = np.tile(MEAS['runs'], N_LEDGER); k = len(MEAS['runs'])
    o = simulate(rng, v, runs, MEAS, BANK, MEAS['f'], MEAS['mix'], arms=('naive',))['naive']
    s = ledger_stats(o['dev'], o['ho'], o['live'], o['rec'], k)
    return np.concatenate([np.quantile(s, [0.025, 0.5, 0.975], axis=0).ravel(), [o['rec'].mean()]])


def fit(W):
    load(W)
    vec = LOW + (HIGH - LOW) * np.random.default_rng([SEED, 0]).random((N_VEC, len(NAMES)))
    with Pool(WORKERS, initializer=load, initargs=(W,)) as pool:
        r = np.array(pool.map(fit_one, list(enumerate(vec)), chunksize=10))
    q = r[:, :-1].reshape(N_VEC, 3, len(STATS)); obs = np.array([MEAS['stats'][s] for s in STATS])
    inside = (q[:, 0] <= obs) & (obs <= q[:, 2]); acc = inside.all(1)
    np.savez(f'{W}/out/fit.npz', vec=vec, q=q, inside=inside, acc=acc, rec=r[:, -1])
    med = q[acc][:, 1] if acc.any() else np.full((1, len(STATS)), np.nan)
    rep = dict(vectors=N_VEC, accepted=int(acc.sum()), calibrated=bool(acc.sum() >= MIN_ACC),
               each_alone={s: int(inside[:, j].sum()) for j, s in enumerate(STATS)},
               all_but={s: int(np.delete(inside, j, 1).all(1).sum()) for j, s in enumerate(STATS)},
               observed_vs_simulated={s: [float(obs[j]), float(np.median(med[:, j]))] for j, s in enumerate(STATS)},
               parameters={nm: np.quantile(vec[acc][:, j], [.1, .5, .9]).round(3).tolist() for j, nm in enumerate(NAMES)} if acc.any() else None,
               line_recommend_rate=np.quantile(r[acc, -1], [.1, .5, .9]).tolist() if acc.any() else None)
    json.dump(rep, open(f'{W}/out/fit.json', 'w'), indent=1); print(json.dumps(rep, indent=1))


# ------------------------------------------------------------------------------------------------ comparison
def score(o):
    u = np.where(o['rec'], o['true'] - 0.5, 0.0); u = np.nan_to_num(u)
    return dict(U=u, P=(o['rec'] & (np.nan_to_num(o['true'], nan=-9) >= 1)).astype(float), rec=o['rec'].astype(float),
                noise_rec=(o['rec'] & o['noise']).astype(float), nonpos=(o['rec'] & (np.nan_to_num(o['true'], nan=9) <= 0)).astype(float),
                tried=o['tried'].astype(float))


def compare_one(job):
    key, vi, v, n, f, mix, edge, decay, sigma, seed = job
    rng = np.random.default_rng(seed); runs = np.resize(np.array(MEAS['runs']), n)
    v = np.array(v, float)
    if decay is not None:
        v[NAMES.index('d')] = decay
    o = simulate(rng, v, runs, MEAS, BANK, f, mix, edge, sigma)
    a, b = score(o['naive']), score(o['neff'])
    # a different recommendation: whether to recommend, or which run (slot, and the signal that filled it)
    x, y = o['naive'], o['neff']
    diff = (x['rec'] != y['rec']) | (x['rec'] & y['rec'] & ((x['pick'] != y['pick']) | (x['true'] != y['true']) | (x['src'] != y['src'])))
    return key, vi, {k: (float(a[k].mean()), float(b[k].mean())) for k in a}, int(diff.sum()), n


def interval(d):
    d = np.asarray(d); h = 1.96 * d.std(ddof=1) / math.sqrt(len(d))
    return [float(d.mean()), float(d.mean() - h), float(d.mean() + h)]


def compare(W):
    load(W); z = np.load(f'{W}/out/fit.npz'); acc = z['vec'][z['acc']]
    if len(acc) < MIN_ACC:
        print('INCONCLUSIVE: not calibrated'); return
    rng = np.random.default_rng([SEED, 2])
    pv = acc[rng.permutation(len(acc))[:POP_VEC]]; cv = acc[rng.integers(0, len(acc), CELL_VEC)]
    jobs, F, I = [], [1.0, 0, 0], [0, 0, 1.0]
    for i, v in enumerate(pv):
        jobs.append(('population', i, v, POP_LINES, MEAS['f'], MEAS['mix'], None, None, None, [SEED, 3, i]))
        jobs.append(('report: population f_high', i, v, POP_LINES // 4, MEAS['f_high'], MEAS['mix'], None, None, None, [SEED, 4, i]))
        jobs.append(('report: population f=1 funding', i, v, POP_LINES // 4, 1.0, F, None, None, None, [SEED, 5, i]))
    c = 0
    for edge in (0, 1.0, 2.0):
        for decay in (1.0, 0.6, 0.3):
            for sg in (MEAS['vol'], 0.5):
                for nm, mix in (('funding', F), ('independent', I)):
                    c += 1
                    jobs += [(f'edge={edge} decay={decay} vol={sg:.2f} {nm}', i, v, CELL_LINES, 1.0, mix, edge, decay, sg, [SEED, 10 + c, i])
                             for i, v in enumerate(cv)]
    with Pool(WORKERS, initializer=load, initargs=(W,)) as pool:
        res = pool.map(compare_one, jobs, chunksize=8)
    by = defaultdict(list)
    for r in res:
        by[r[0]].append(r)
    with open(f'{W}/out/vectors.csv', 'w', newline='') as fh:
        wr = csv.writer(fh); wr.writerow(['set', 'vector', 'lines', 'different', *(f'{k}_{a}' for k in res[0][2] for a in ('naive', 'neff'))])
        for r in res:
            wr.writerow([r[0], r[1], r[4], r[3], *(x for k in r[2] for x in r[2][k])])
    np.savetxt(f'{W}/out/population_vectors.csv', pv, delimiter=',', header=','.join(NAMES))
    table = {}
    for key, rs in by.items():
        t = dict(vectors=len(rs), lines=sum(r[4] for r in rs), different=sum(r[3] for r in rs))
        for k in ('U', 'P', 'rec', 'noise_rec', 'nonpos', 'tried'):
            t[k] = [float(np.mean([r[2][k][0] for r in rs])), float(np.mean([r[2][k][1] for r in rs]))]
        t['dU'] = interval([r[2]['U'][1] - r[2]['U'][0] for r in rs]); t['dP'] = interval([r[2]['P'][1] - r[2]['P'][0] for r in rs])
        table[key] = t
    pop = table['population']; cells = {k: t for k, t in table.items() if k.startswith('edge')}
    kap = pv[:, NAMES.index('kappa')]; du = np.array([r[2]['U'][1] - r[2]['U'][0] for r in by['population']])
    bykappa = {f'{a:.2f}-{a + .25:.2f}': float(du[(kap >= a) & (kap < a + .25)].mean()) for a in (0, .25, .5, .75) if ((kap >= a) & (kap < a + .25)).any()}
    fine = lambda t: t['dP'][0] >= 0 and t['dP'][1] >= -DELTA
    half = lambda x: x[2] - x[0]
    powered = lambda x: half(x) <= DELTA * 1.96 / 2.80       # delta is detected with 80% power (two-sided 5%)
    identical = pop['different'] == 0
    unmet = []                                               # (clause, set, whether its interval has the power)
    if identical:
        unmet += [('rule 1 P', k, powered(t['dP'])) for k, t in cells.items() if not fine(t)]
        differ = {k: t for k, t in cells.items() if t['different']}
        if not any(t['dU'][1] > 0 for t in differ.values()):
            unmet.append(('rule 1 U in some cell', 'cells', all(powered(t['dU']) for t in differ.values())))
    else:
        unmet += [('rule 1 U', 'population', powered(pop['dU']))] if pop['dU'][1] <= 0 else []
        unmet += [('rule 1 P', 'population', powered(pop['dP']))] if not fine(pop) else []
    unmet += [('rule 2 ' + d, k, powered(t[d])) for k, t in cells.items() for d in ('dU', 'dP') if t[d][1] < -DELTA]
    verdict = 'PASS' if not unmet else 'FAIL' if any(u[2] for u in unmet) else 'INCONCLUSIVE'
    out = dict(verdict=verdict, unmet=unmet, identical_on_population=identical, dU_by_kappa=bykappa,
               largest_halfwidth=max(half(t[d]) for t in [pop, *cells.values()] for d in ('dU', 'dP')), table=table)
    json.dump(out, open(f'{W}/out/compare.json', 'w'), indent=1)
    print({k: x for k, x in out.items() if k != 'table'})
    for k, t in table.items():
        print(k, 'lines', t['lines'], 'different', t['different'], 'U', np.round(t['U'], 4), 'dU', np.round(t['dU'], 4), 'P', np.round(t['P'], 4), 'dP', np.round(t['dP'], 4))


if __name__ == '__main__':
    dict(bank=bank, views=views, measure=measure, fit=fit, compare=compare)[sys.argv[1]](sys.argv[2])
```

### 脚本 check.py

```python
"""Invariants (no results): no signal test, or tau_hat = D = 1, gives identical arms; the deflated Sharpe gate at 0.5
does not depend on the serial factor and equals the script's Sharpe floor. Run at the repository root."""
import json, sys
import numpy as np
sys.path.insert(0, sys.path[0]); import neff
from report import measures
W = sys.argv[1]
M = json.load(open(f'{W}/out/measured.json')); b = np.load(f'{W}/out/bank.npz'); B = dict(z=b['z'], tau_hat=b['tau_hat'])
v = (neff.LOW + neff.HIGH) / 2; runs = np.resize([10, 30], 400)
def same(f, mix, B):
    o = neff.simulate(np.random.default_rng(3), v, runs, M, B, f, mix)
    return bool((np.nan_to_num(o['naive']['true']) == np.nan_to_num(o['neff']['true'])).all())
print('f=0', same(0, [1, 0, 0], B), 'D=1', same(1, [0, 0, 1], dict(z=B['z'], tau_hat=np.ones_like(B['z']))))
r = np.random.default_rng(0); bad = moved = 0
for _ in range(500):
    x = r.standard_t(4, 1096) * .01 + r.normal(0, .0006); V = r.uniform(0, .002); n = r.uniform(1, 60)
    d = measures.deflated_sharpe(x.tolist(), n, V); bad += (d >= .5) != (x.mean() / x.std(ddof=1) >= np.sqrt(V) * neff.sr0_factor(n))
    s = measures.serial_factor; measures.serial_factor = lambda y: 47.4
    moved += (measures.deflated_sharpe(x.tolist(), n, V) >= .5) != (d >= .5); measures.serial_factor = s
print('gate vs floor mismatches', bad, '; gate moved by a serial factor of 47.4:', moved)
```

## 11. 第 0 步：账本测量（拟合前提交）

数据头：v0.4 `rah0i0u9ehq2besq95isujpun0lkqerm`、v0.5 `fdui41v1djgecbfhd02k46me8knl99qr`、v0.6 `jme298r9mot6kaqjhst7uhrger9lpnop`、v0.7 `3ip2ldi6cra2997f39evqhs3lpaodjkv`、v0.8（归档备份）`l8f5hcn67vsigdskqro7hj7vurcjunv4`。

**规则作用的决定在账本里没有出现过。** 五代共 107 条有效的 `search_exposure`，正则命中 2 条：v0.4 判断 146、156，都写明用循环块自助法算区间，按第 5 节归 `adjusted`。`naive` = 0，所以 f = 0（分母是 397 个有对照的登记；f_high = 0.005）。正则没命中的 105 条也另用更宽的词表查过，没有发现漏掉的显著性检验：它们是已回放运行的平仓分组、计数和规则变体的收益对比。

按第 5 节，两臂在校准总体上由测量决定完全相同，规则 1 走例外条款，效应在格子里检验。

其他测量：

| 量 | 值 |
|---|---|
| 有 5 对以上读数的线 / 候选 | 10 / 409（与[滚动稳定性检验](rolling-stability-dev-reading-20261222.zh.md)的计数相同） |
| 每线配对数 | 44、37、28 / 34、83、62 / 70、17、19、15 |
| 线均值开发期夏普：均值、线间标准差、线内标准差 | 1.017、0.450、0.914 |
| 线均值留出期夏普：同上 | −0.121、0.636、0.647 |
| 线内斜率：留出期对开发期；开发期对运行顺序 | 0.512；1.895 |
| 按现行门槛重读有候选通过的线 | 2 / 10（`pa-sweep-reclaim` 1 个，`cs-funding-carry-v08` 15 个） |
| 年化波动中位；有效试验数中位；此前看过留出期的试验中位 | 14.5%；2.04；69 |
| 开发期门槛：序列相关因子换成 Geyer tau_int 后判定不变 | 531 / 531 个研究运行 |
| 候选减对照的配对日差，Geyer tau_int 的 10 / 50 / 90 / 100 分位 | 1.00 / 1.12 / 1.92 / 7.20（产品的自助块长 7 天） |

与预注册脚本的差别，都在拟合之前作出，都不改变选择：

1. 五代账本的登记表都没有 `block_days`、`alpha`、`minimum_effect` 三列（v0.8 归档也没有），SELECT 去掉这三列；脚本从不读它们。
2. dolt 的 JSON 省略空列，读取时把缺的列当空值。
3. f = 0 时每个位置只抽 1 个信号而不是 20 个。没有信号检验时总是取第一个，分布完全相同，只是少抽用不到的随机数。

```diff
--- neff.py
+++ neff.py
@@ -95,7 +95,7 @@
     base = p['m'] + p['S'] * rng.standard_normal(n) if edge is None else np.full(n, float(edge))
     base = np.where(noise, 0.0, base)
     F = p['A_L'] * rng.random(n)
-    shape = (n, R, TRIES)
+    shape = (n, R, TRIES if f > 0 else 1)            # without a signal test the first signal is always taken
     w = (p['m_w'] + p['s_w'] * rng.standard_normal(shape)) * ~noise[:, None, None]
     eps = rng.standard_normal(shape)
     fit = p['a'] * (rng.random(shape) < p['p_f'])
@@ -170,8 +170,14 @@
 
 
 # ------------------------------------------------------------------------------------------------ ledger measurements
+class Row(dict):
+    """dolt's JSON leaves a NULL column out of the row."""
+    def __missing__(self, key):
+        return None
+
+
 def rows(W, g, name):
-    return json.load(open(f'{W}/data/{g}-{name}.json')).get('rows', [])
+    return [Row(r) for r in json.load(open(f'{W}/data/{g}-{name}.json')).get('rows', [])]
 
 
 GENS = ('v04', 'v05', 'v06', 'v07', 'v08')
```

运行脚本 SHA-256：`83d6404a5382a84b73d6e926ef8477c140d1b04a4c13116c0bec7a08df224891`。

## 12. 校准关卡由预注册的随机数流决定（在看到其结果之前写下）

按第 11 节第 3 条改过随机数用量的脚本拟合，8,000 个向量里接受 50 个，正好等于第 6 节的下限。我改动的随机数流不应决定一个刚好压线的关卡，所以：

- 用预注册脚本原来的随机数流（每个位置抽 20 个信号）重跑同一拟合。`fit_frozen.py` 抽取完全相同的数组、只计算用到的第一个，已核对与冻结脚本逐位相同。
- **以这次的接受数为准**：≥ 50 则用它的接受集继续比较；< 50 则判为不能校准，结论 INCONCLUSIVE，不运行比较。
- 两次的接受数都报告。

## 13. 结果：INCONCLUSIVE（不定），不改

**校准没有达到下限，比较没有运行。** 预注册的随机数流上 8,000 个向量接受 **45** 个，第 6 节要求至少 50 个。所以没有 ΔU、ΔP 和它们的区间：总体 0 条线，36 格各 0 条线。

- 另一条随机数流（第 11 节第 3 条的省算版本）接受 50 个，两次共同接受 37 个。接受率约 0.6%，关卡恰好落在抽样误差之内；按第 12 节在看到结果之前写下的规则，以 45 为准。
- 不加向量、不放宽容差、不换模型，也没有拿任何一个接受集试跑比较。

拟合（9 个目标，接受集的模拟中位）：

| 目标 | 账本 | 模拟中位 | 单独满足 | 除它以外全满足 |
|---|---|---|---|---|
| 开发期：线均值的均值 | 1.017 | 1.249 | 2,784 | 100 |
| 开发期：线间标准差 | 0.450 | 0.843 | 2,048 | 73 |
| 开发期：线内标准差 | 0.914 | 0.770 | 3,048 | 55 |
| 留出期：线均值的均值 | -0.121 | 0.166 | 4,764 | 62 |
| 留出期：线间标准差 | 0.636 | 0.743 | 5,156 | 45 |
| 留出期：线内标准差 | 0.647 | 0.698 | 3,979 | 87 |
| 线内斜率（留出期对开发期） | 0.512 | 0.357 | 1,668 | 89 |
| 开发期夏普对运行顺序的斜率 | 1.895 | 1.239 | 3,390 | 45 |
| 按现行门槛有候选通过的线数 | 2.000 | 2.000 | 7,150 | 45 |

接受集参数 10/50/90 分位：pi0 0.67/0.82/0.88；m -0.77/-0.28/1.13；S 0.29/1.22/1.79；s_w 0.53/0.74/0.89；m_w -0.44/-0.24/-0.06；rho 0.43/0.59/0.82；p_f 0.06/0.35/0.80；a 0.08/0.59/1.49；A_L 0.10/0.43/1.04；d 0.57/0.81/0.97；kappa 0.12/0.47/0.87。模拟的现行流程每条线推荐率中位 0.21（10–90 分位 0.16–0.29）。最难同时满足的是线均值开发期夏普和线内斜率：账本的线内差别延续到留出期的程度高，而线的整体水平塌掉，与紧缩夏普门槛实验第 13 节看到的形状相同。

**不依赖模拟就能说的**：

1. **收盘门槛不受这条规则影响。** 门槛是紧缩夏普 ≥ 0.5，与标准误无关；账本 531 个研究运行换成 Geyer tau_int 后，开发期判定改变 0 个。留出期用同一公式，但没有逐个核对。
2. **账本里没有记录过这条规则要纠正的做法。** 107 条 `search_exposure` 里，按独立观测算显著性的为 0 条。这不等于 Agent 从没这样算过，只说明没有记录。
3. **单看检验本身，修正有效。** 在模拟的零均值 AR(1) 上（tau_int = 47），单侧 5% 检验的误报率由 40.9% 降到 5.7%，与 2026-12-13 的 37% → 9% 一致。这是检验的性质，不是 U。

**对照第 9 节的预测**：f < 0.1 与收盘门槛不变成立；不能校准（事先估三成）发生了；关于 ΔU、ΔP 的预测没有检验。

**局限**：

- 总体上两臂由测量决定相同（f = 0），所以即使校准成功，结论也只会来自格子（规则 1 的例外），格子里的 f = 1 是假设，不是历史。
- 有配对读数的线只有 10 条，其中 v0.8 的两条同族；各线之间的噪声当作独立。
- `search_exposure` 的归类由做实验的 Agent 自己完成；命中的两条与理由在 `views_read.json`。
- tau_int 的分布引自 2026-12-13 的评论，没有重测。

**若要重跑**：需要新的预注册。这次差在接受向量太少（接受率约 0.6%），向量数应按预期接受率来定；是否值得，要先看第 2 条：历史上没有这条规则能改变的决定。

处置：候选规则不加，#5352 这一行保持打开，由所有者决定。

原始输出在 `/tmp/neff-rule-a/out/`：`fit.npz` 是逐向量的模拟区间与接受标记，`fast_stream/` 是另一条流，`measured.json` 是第 0 步，`bank.npz` 是检验误差。临时目录会被清理，脚本全文在本文。

### 脚本 fit_frozen.py

```python
"""The preregistered fit on the preregistered random stream: draws the same (n, R, 20) arrays as the frozen script and
keeps the first signal of each slot, the only one used when f = 0. `--check` compares it with the frozen script."""
import sys
from multiprocessing import Pool
sys.path.insert(0, sys.path[0])
import numpy as np
import neff


class Frozen:
    def __init__(self, rng): self.r, self.wide = rng, True
    def _big(self, size): return self.wide and isinstance(size, tuple) and len(size) == 3
    def _do(self, call, size): return call((*size[:2], 20))[..., :1] if self._big(size) else call(size)
    def random(self, size): return self._do(self.r.random, size)
    def standard_normal(self, size): return self._do(self.r.standard_normal, size)
    def choice(self, a, size, p): return self._do(lambda s: self.r.choice(a, size=s, p=p), size)
    def integers(self, lo, hi, size):
        out = self._do(lambda s: self.r.integers(lo, hi, s), size); self.wide = False
        return out


make = np.random.default_rng
def one(job):
    np.random.default_rng = lambda s: Frozen(make(s))
    try:
        return neff.fit_one(job)
    finally:
        np.random.default_rng = make


if __name__ == '__main__':
    W = sys.argv[1]
    if '--check' in sys.argv:
        import neff_prereg as old
        neff.load(W); old.load(W); vec = neff.LOW + (neff.HIGH - neff.LOW) * make([neff.SEED, 0]).random((8000, 11))
        print('identical to the frozen script:', [bool((one((i, vec[i])) == old.fit_one((i, vec[i]))).all()) for i in (0, 1, 4321)])
    else:
        neff.fit_one = one
        neff.fit(W)
```
