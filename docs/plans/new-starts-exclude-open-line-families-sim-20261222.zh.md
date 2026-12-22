# 新起点排除未关闭路线的机制族：规则 A 校准模拟预注册（2026-12-22）

状态：**FAIL，不改**。预注册在运行前写定并推送（提交 8b4385206）。关联 [#5583](https://github.com/qOeOp/trade/issues/5583)。上一次（[2026-12-19](new-starts-exclude-open-line-families-20261219.zh.md)）用"不同族起点比例"作 U 的代理，校准检验没过，结论不定。这次不用代理：按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 的 U 和 P 直接模拟，按账本历史校准。只做实验，不改技能、产品代码或账本。

## 候选规则（与上次相同）

research-start `SKILL.md` "… or is not offered." 之后加一句：

> A start in the mechanism family of a line in `open_lines` is not offered either: that line already researches it.

## 规则作用在哪里

两组只在一种决定上不同：现行流程把新起点放进一条未关闭路线的族 f0（Agent 心中排第一的族），新规则把它放进 Agent 排第二、不同于 f0 的族。其他起点两组完全相同，差值为 0。

## 模型（运行前写定）

- 一条线的真实样本外夏普 θ = μ_f + η：族成分 μ_f ~ N(m, ρs²)，线成分 η ~ N(0, (1−ρ)s²)。
- 读数：留出期 730 天，夏普读数 = θ + e，e ~ N(0, SE²)，SE = √(365/730) = 0.707。
- 推荐：读数 ≥ h 时推荐（现行收盘门槛的简化；两组共用同一 h）。
- U = 1{推荐}·(θ − 0.5)，P = 1{推荐且 θ ≥ 1}。
- Agent 选族：在 M = 5 个族里按 κ·z(μ) + √(1−κ²)·ξ 排序。κ 是 Agent 排族的本事，κ = 0 为随机。现行组取第一名（即 f0），新规则取第二名。新线的 η、e 两组共用（公共随机数）。
- 重复比例 Q = 1/5：v0.8 五条线里有一条（`cs-funding-carry-v08`）与未关闭路线同族。总体上的差值 = Q × 重复事件上的平均差值。

## 校准（拟合前写定，拟合中不放宽）

- 账本测量（v0.8 归档，只读，2026-12-22）：五条线各自候选的留出期（2024-10-01 至 2026-10-01）夏普均值为 +0.05、−1.64、+0.65、+0.41、+0.79。线间均值 0.05、标准差 0.985；同族对（cs-funding-carry / -v08）之差 2.43。已关闭的 8 条线（v0.4/v0.5 六条、v0.8 两条）无一推荐。
- 自由参数，均匀随机取 4,000 个向量：m ∈ [−1, 1]，s ∈ [0.2, 1.5]，ρ ∈ [0, 1]，κ ∈ [0, 1]，h ∈ [0.5, 2]。
- 接受条件：每个向量模拟 2,000 个与 v0.8 同结构的五线账本（族 0,1,2,3,1）。三项测量（均值、标准差、同族差的绝对值）都落在模拟的 2.5%–97.5% 区间内；并且 8 条线全不推荐的概率 ≥ 0.05。
- 接受的向量少于 50 个：模拟器无法校准，结论**不定**。
- κ 不能由账本确定，接受集按校准保留它的全部可行范围；结果分 κ 段另行报告。

## 格子（规则 2）

- 消息 {无, 坏, 好} × ρ {0, 0.5, 0.9} × κ {0, 0.5}，共 18 格；m、s、h 取接受集中位。
- "坏/好"：f0 那条未关闭路线自己的读数低于/高于 m ∓ 0.5 个总标准差时才重复它的族。账本唯一一次重复是两条线相隔 20 分钟开出、彼此都还没有读数，属"无"。
- 每格 40,000 个重复事件。

## 判定（规则 A，δ = 0.02）

1. 总体：ΔU（新 − 现行）的 95% 区间整体高于 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。区间用对向量和事件的两级自助法（400 次）。
2. 每格：ΔU、ΔP 下端都 ≥ −δ（正态近似或自助法 2,000 次）。
- 都满足 → **PASS**，开技能 PR。
- 不满足，且总体 ΔU 上端 < δ（排除了 δ 的改进）或某格 ΔU/ΔP 上端 < −δ（证实了损失）→ **FAIL**，不改。
- 其他 → **不定**。

## 功效（运行前算好）

- 重复事件上每个差值 |D| ≤ 约 3，方差约 0.3 以下。总体约 4,000 × 接受向量数个事件；接受 ≥ 50 个向量时有 200,000 个以上事件，按向量聚类后乘 Q，ΔU 的半宽约 0.2 × 1.96 × √(0.3/200,000) × 聚类因子 ≈ 0.001–0.005，远小于 δ。格子里 40,000 个事件，半宽约 0.005。所以 δ = 0.02 的改进或损失都分辨得出，不会因样本小而不定。

## 预测（运行前写下）

- 族的真实优势在族之间可交换，重复又不依赖已有读数时，排除 f0 换来的只是 Agent 排第二的族：κ = 0 时期望差值为 0，κ > 0 时为负。所以预测总体 ΔU ≤ 0，规则 1 不过，结论 FAIL。
- 只有"坏消息"格且 ρ 大时，排除 f0 才会提高 U。
- U 只计每条线自己推荐的价值，不计两条线重复研究的成本。规则想省的正是这种冗余；要让它算数得改 U（M 类，所有者决定），不在本实验内。

## 执行

- 脚本 `sim.py`（下文全文），sha256 `86712e67cb4814ecb9a83ec02b0f47592adfdab1ec8b2cf98092cdb0d1753bfb`，种子 5583：`python sim.py`；`python sim.py --report-M 10` 只报告。
- 预注册前只用 `--smoke --seed 1` 检查脚本能跑，没有读结果。
- 不读写现行账本；读数取自 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的备份在 /tmp 恢复出的副本。

## 结果：FAIL，不改

- 校准：4,000 个向量接受 2,226 个。接受集 10%/50%/90% 分位：m −0.78/−0.18/+0.57，s 0.55/0.98/1.39，ρ 0.09/0.42/0.81，κ 0.11/0.50/0.91，h 0.73/1.38/1.88。账本定不住 ρ 和 κ，与预期一致。
- **总体**：ΔU = −0.0138 [−0.0145, −0.0129]，ΔP = −0.0081 [−0.0085, −0.0077]。规则 1 不过：U 没有提高，而且 δ = 0.02 的改进被排除（上端 −0.013 < 0.02）。半宽 0.0008，不是功效不足。
- 按 κ 分段的总体 ΔU：κ < 0.25 为 −0.002，0.25–0.5 为 −0.008，0.5–0.75 为 −0.017，≥ 0.75 为 −0.027。
- **格子**（ΔU 估计 [95%]）：

  | 消息 | ρ | κ = 0 | κ = 0.5 |
  |---|---|---|---|
  | 无 | 0 | 0 | 0 |
  | 无 | 0.5 | −0.000 [−0.004, +0.003] | **−0.051** [−0.055, −0.047] |
  | 无 | 0.9 | +0.003 [−0.001, +0.007] | **−0.082** [−0.088, −0.077] |
  | 坏 | 0.5 | +0.051 [+0.046, +0.056] | +0.052 [+0.045, +0.060] |
  | 坏 | 0.9 | +0.070 [+0.064, +0.075] | +0.095 [+0.086, +0.104] |
  | 好 | 0.5 | **−0.078** [−0.085, −0.070] | **−0.136** [−0.144, −0.129] |
  | 好 | 0.9 | **−0.149** [−0.159, −0.140] | **−0.226** [−0.235, −0.217] |

  ρ = 0 的格子差值恒为 0（族之间没有差别）。粗体格子证实损失超过 δ，规则 2 也不过。ΔP 方向相同。
- 只报告：M = 10 时总体 ΔU −0.0141 [−0.0150, −0.0133]，结论相同。
- 预测成立：只有在"坏消息"格（未关闭路线已读到差结果，族成分又大）里，排除它的族才有收益；账本里唯一一次重复不属于这种情况。

处置：规则不加。#5583 按 FAIL 关闭。若要以"不重复研究"为目标，需要在 U 里计入重复的代价，那是改验收机制（M 类），由所有者决定。

## 脚本 sim.py

```python
"""#5583 rule A simulation: exclude open lines' mechanism families from new starts.
Usage: python sim.py [--report-M 10]. Seed 5583. Reads nothing; constants are the v0.8 measurements."""
import json, sys
import numpy as np

SEED = int(sys.argv[sys.argv.index('--seed') + 1]) if '--seed' in sys.argv else 5583
SE = np.sqrt(365 / 730)          # SE of an annualized Sharpe read over the 730-day holdout
Q = 1 / 5                        # share of new starts repeating an open line's family (v0.8: 1 of 5 lines)
M = int(sys.argv[sys.argv.index('--report-M') + 1]) if '--report-M' in sys.argv else 5  # families the agent weighs
OBS = dict(mean=0.05, sd=0.985, pair=2.43)   # v0.8 line-mean holdout Sharpe: mean, SD over 5 lines, same-family |diff|
CLOSED, RECS = 8, 0              # closed lines (v0.4/v0.5 6 + v0.8 2), recommendations among them
N_VEC, N_LEDGER, N_EVENT, N_CELL, B = (4000, 2000, 4000, 40000, 2000) if '--smoke' not in sys.argv else (200, 500, 200, 2000, 200)
DELTA = 0.02
rng = np.random.default_rng(SEED)
from math import erf
ncdf = lambda x: 0.5 * (1 + erf(x / np.sqrt(2)))


def lines(rng, k, m, s, rho, fam):
    """k simulated ledgers: true OOS Sharpe of lines whose family ids are fam (shared family component)."""
    mu = m + np.sqrt(rho) * s * rng.standard_normal((k, fam.max() + 1))
    return mu[:, fam] + np.sqrt(1 - rho) * s * rng.standard_normal((k, fam.size))


def accept(v, rng):
    m, s, rho, kappa, h = v
    fam = np.array([0, 1, 2, 3, 1])   # v0.8: liq, carry, momentum, trend, carry-v08
    r = lines(rng, N_LEDGER, m, s, rho, fam) + SE * rng.standard_normal((N_LEDGER, 5))
    st = np.column_stack([r.mean(1), r.std(1, ddof=1), abs(r[:, 1] - r[:, 4])])
    lo, hi = np.quantile(st, [0.025, 0.975], axis=0)
    ok = all(lo[j] <= x <= hi[j] for j, x in enumerate(OBS.values()))
    p_rec = 1 - ncdf((h - m) / np.sqrt(s * s + SE * SE))
    return ok and (1 - p_rec) ** CLOSED >= 0.05


def events(rng, n, m, s, rho, kappa, h, news=None):
    """n new-start decisions where the current process repeats the open family f0 (the agent's top family)
    and the rule sends the start to the agent's best other family. Common random numbers for the new line."""
    sf = np.sqrt(rho) * s
    mu = m + sf * rng.standard_normal((n, M + 1))
    z = (mu - m) / sf if sf > 0 else np.zeros_like(mu)
    score = kappa * z + np.sqrt(1 - kappa * kappa) * rng.standard_normal((n, M + 1))
    order = np.argsort(-score, axis=1)
    mu0 = np.take_along_axis(mu, order[:, :1], 1)[:, 0]
    mu1 = np.take_along_axis(mu, order[:, 1:2], 1)[:, 0]
    keep = np.ones(n, bool)
    if news:
        r0 = mu0 + np.sqrt(1 - rho) * s * rng.standard_normal(n) + SE * rng.standard_normal(n)
        cut = 0.5 * np.sqrt(s * s + SE * SE)
        keep = r0 < m - cut if news == 'bad' else r0 > m + cut
    eta = np.sqrt(1 - rho) * s * rng.standard_normal(n)
    e = SE * rng.standard_normal(n)
    out = []
    for mu_ in (mu0, mu1):
        th = mu_ + eta
        rec = th + e >= h
        out.append((rec * (th - 0.5), rec & (th >= 1)))
    dU = (out[1][0] - out[0][0])[keep]
    dP = (out[1][1].astype(float) - out[0][1])[keep]
    return dU, dP


def ci(x, rng):
    bs = rng.choice(x, (B, x.size)).mean(1) if x.size < 2e5 else x.mean() + x.std() / np.sqrt(x.size) * rng.standard_normal(B)
    return float(x.mean()), *map(float, np.quantile(bs, [0.025, 0.975]))


# 1. calibration
u = rng.random((N_VEC, 5))
vec = np.column_stack([-1 + 2 * u[:, 0], 0.2 + 1.3 * u[:, 1], u[:, 2], u[:, 3], 0.5 + 1.5 * u[:, 4]])
acc = np.array([v for v in vec if accept(v, rng)])
res = dict(M=M, accepted=len(acc), quantiles={k: np.quantile(acc[:, i], [.1, .5, .9]).round(3).tolist()
           for i, k in enumerate(['m', 's', 'rho', 'kappa', 'h'])})
if len(acc) < 50:
    res['verdict'] = 'not calibrated (<50 vectors): inconclusive'; print(json.dumps(res, indent=1)); sys.exit()

# 2. population: two-level bootstrap over vectors and events
per = [events(rng, N_EVENT, *v) for v in acc]
dU = np.array([Q * d.mean() for d, _ in per]); dP = np.array([Q * p.mean() for _, p in per])
idx = rng.integers(0, len(acc), (B, len(acc)))
def two_level(k):
    est = np.mean([Q * x[k].mean() for x in per])
    reps = []
    for row in idx[:400]:
        reps.append(np.mean([Q * rng.choice(per[i][k], N_EVENT).mean() for i in row]))
    return float(est), *map(float, np.quantile(reps, [0.025, 0.975]))
res['population'] = dict(dU=two_level(0), dP=two_level(1),
                         dU_by_kappa={f'{a:.1f}-{a+.25:.2f}': float(dU[(acc[:, 3] >= a) & (acc[:, 3] < a + .25)].mean())
                                      for a in (0, .25, .5, .75)})

# 3. cells
m, s, h = np.median(acc[:, [0, 1, 4]], 0)
cells = {}
for news in (None, 'bad', 'good'):
    for rho in (0.0, 0.5, 0.9):
        for kappa in (0.0, 0.5):
            d, p = events(rng, N_CELL, m, s, rho, kappa, h, news)
            cells[f'news={news or "none"} rho={rho} kappa={kappa}'] = dict(n=int(d.size), dU=ci(d, rng), dP=ci(p, rng))
res['cells'] = cells

# 4. rule A
pu, pp = res['population']['dU'], res['population']['dP']
c1 = pu[1] > 0 and pp[0] >= 0 and pp[1] >= -DELTA
c2 = all(c['dU'][1] >= -DELTA and c['dP'][1] >= -DELTA for c in cells.values())
half = max(pu[2] - pu[0], pu[0] - pu[1])
res['halfwidth_dU'] = half
shown_loss = any(c['dU'][2] < -DELTA or c['dP'][2] < -DELTA for c in cells.values())
res['verdict'] = ('PASS' if c1 and c2 else 'FAIL' if (pu[2] < DELTA or shown_loss) else 'INCONCLUSIVE (underpowered)')
res['clauses'] = dict(rule1=bool(c1), rule2=bool(c2))
print(json.dumps(res, indent=1))
```
