# 线内逐个提议随机（D4）：现有数据能不能证明它稳，以及更正后的误判与功效（2026-12-25）

状态：**预注册，更正后的数字未算。** 第 1–5 节先推送，之后不改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)。起因是[独立复核与决定](https://github.com/qOeOp/trade/issues/5352#issuecomment-8055735634)：#6363 的记录被判为 WEAKENED，D4 现在不采用。不改技能、产品代码、账本结构、门槛或 `experiment-acceptance.md`。

所有者 2026-12-25：「我不懂了 你现在的修改超出我认知了 总之足够的研究社区论文和做法还有实验后你自己决定吧」

## 1. 已经知道的

- 复核的全部数字；#6363 的全部结果；预备试验已公布的离散度（配对标准差 0.523 [0.383, 0.826]）和各线的对数。
- 预备 16 对的每日收益还在磁盘上，所以能按年拆。**还没有拆，也没有看。** 账本的保留期读数也没有按年取过。
- 下面第 3 节的宽度只由已公布的离散度和对数算出（`design.py`），没有打开任何一对。

## 2. 想法家族（计算前定）

| 家族 | 线 |
|---|---|
| 时间序列的突破与趋势 | `v0.4` 1、`v0.5` 1、`main` 5 |
| VWAP 回归 | `v0.4` 2、`v0.4` 3 |
| 扫单后收回 | `v0.5` 2 |
| 短线衰竭 | `v0.5` 3 |
| 清算与资金费率错位 | `v0.8` 1 |
| 横截面动量与趋势 | `v0.8` 3、`v0.8` 4 |
| 横截面资金费率 | `v0.8` 2、`v0.8` 5 |

12 条线剩 **7 个**独立单位。预备的 4 条线是 VWAP 回归两条、扫单后收回、短线衰竭，剩 **3 个**。

## 3. 事先定的线，以及现有数据够不够

**"有利"** 要同时满足：

- 所有线共有的一次性时段冲击（标准差），95% 上端不超过 D4 容得下的量：14、30、60 条线是 **0.038、0.026、0.020**。超过它，2.5% 的检验误判就高于 5%。不用"与 0 分不开"当标准，因为数据越少越容易满足。
- 效果在线间、在家族间的标准差，95% 上端都 ≤ 0.10。

**"不利"**：时段冲击的 95% 下端高于上面的量，或线间标准差的下端 > 0.10。其余是 **"分不清"**。

**够不够的条件**：真相有利时，判"有利"的机会 ≥ 80%；或真相明显不利（时段冲击 0.10，或线间标准差 0.20）时，判"不利"的机会 ≥ 80%。两头都不到，就停在"分不清"，不拆那 16 对。

| 预备的 16 对，配对标准差取 | 0.383 | 0.523 | 0.826 |
|---|---|---|---|
| 时段冲击的 95% 区间半宽，4 条线 / 3 个家族 | 0.30 / 0.43 | 0.42 / 0.59 | 0.66 / 0.94 |
| 时段冲击真是 0.10 时，看得出它不为 0 的机会，4 条线 | 0.12 | 0.09 | 0.06 |
| 线间标准差真是 0 时，上端 ≤ 0.10 的机会，4 条线 | 0.03 | 0.03 | 0.03 |
| 线间标准差真是 0.20 时，下端 > 0.10 的机会，4 条线 | 0.13 | 0.08 | 0.04 |

这已是乐观的算法：两条规则合在一起、各对独立、两年之间没有别的依赖。

**结论（先于任何读数）：不够，差一个数量级。按上面的条件停在"分不清"，不拆那 16 对。**

- 两年只有两个时段，一次差值只有 1 个自由度。即使两年恰好相同，也推不出冲击小。
- **账本的读数代替不了。** 账本里没有"新做法对旧做法"的随机分组，只有提议对自己对照的增益；它随时段整体升降时，D4 的两组同升同降，正好抵消，所以说明不了 D4 的风险。即使硬拿来当代替，7 个家族的半宽约 0.07，也大于 0.02–0.04。所以也不算。

## 4. 更正后的误判与功效（推送后算）

用 #6363 冻结的 `sim.py` 的抽样与检验，只改线与线之间的关系（`corrected.py`）。无共享时与原 D4 一致，这一点已用 `check` 核对过两格，没有算过新的格。

| 部分 | 设定 | 次数 |
|---|---|---|
| 误判 | 平均效果 0；整份偏离由全部线共享、由 6 个或 10 个等大家族共享、由第 2 节的 7 个家族共享；τ = 0.05、0.10、0.20、混合 | 20,000 |
| 误判 | 平均效果 0；线间偏离独立（混合 τ），另加全部线共有的冲击 0.01、0.02、0.03、0.05、0.10 | 20,000 |
| 误判 | 提前兑现：受试提议 +a，紧接着的提议 −a，净效果 0；a = 0.05、0.10、0.20 | 20,000 |
| 功效 | 效果 0.10、0.20；τ = 0、0.10、0.20、0.32；残留 0、25%、50%；提议数照旧或每条线 12 个；另加 7 个家族共享 | 8,000 |

都算 14、30、60 条线，单侧 2.5%，给精确 95% 区间。这里没有判定，只有范围：记录里今后写"误判最低到最高"和"功效最低到最高"，不再只写混合 τ 的一个数。

**预测**：全部线共享时误判 0.10–0.35；7 个家族共享时 0.05–0.20；冲击 0.02、60 条线时约 0.05；提前兑现 a = 0.10 时误判超过 0.5；0.10 的功效在 60 条线时从约 0.15 到 0.97。

## 5. 同一个 PR 里更正 #6363 的记录

大白话第 6、7、10 条；没有标出的区间覆盖失败；登记过却没有报告的"查出有害的比例"；没有登记过的内容逐条标明；t 检验那篇论文的读取状态。原来登记的第 1–7 节和脚本不动。

工作目录 `/tmp/process-method-followup-5352-20261225/`；至多 2 个进程，只用 CPU。

| 文件 | sha256 |
|---|---|
| `scripts/design.py` | `44b9a946a2acdaff4b8924a00b9a9b07949935af7960abdf5659ea861362c181` |
| `scripts/corrected.py` | `a98ed22c7bc384073119b6eac648f4adbe2d9b2934a4bcc0bb718bca1efa83af` |
| `out/design.txt` | `99d2d77d9991a3b201da9ec8d208563d666432b6fc7d05f791e7ba2139facea1` |

<details>
<summary>design.py</summary>

```python
"""Design analysis only: how wide intervals from the existing data would be. Inputs are published spreads (pair sd 0.523 [0.383, 0.826]; clipped
within-line gain sd 0.370; counts) and stored D4 power. Opens no pair, no ledger reading."""
import json, math
import numpy as np
from scipy import stats as s, optimize as o
rng = np.random.default_rng(53521); W = "/tmp/process-method-5352-20261225/out/"
print("1. shared window shock (sd) that D4 tolerates: false pass <= 5% when each verdict's nominal level is 2.5%")
P = {(r["n"], r["e"]): r for r in map(json.loads, open(W + "D4.jsonl")) if r["tau"] == "mix"}; tol = {}
for n in (14, 30, 60):
    se = P[n, .1]["est"] / (s.norm.ppf(P[n, .1]["passed"]) + 1.96); tol[n] = se * math.sqrt((1.96 / 1.645) ** 2 - 1); print("  lines", n, "standard error of D4 %.3f" % se, "tolerated %.3f" % tol[n])
def year(sd, sizes, groups, label):
    """Year-1 minus year-2 of the effect; window shock w (mean of two independent year shocks) gives the difference an sd of 2w."""
    d = 2 * sd  # one unit's two-year sd -> each year sqrt(2) sd -> their difference 2 sd
    line = d / np.sqrt(np.array(sizes, float)); g = [math.sqrt(sum(line[i] ** 2 for i in q)) / len(q) for q in groups]; k = len(g); se = math.sqrt(sum(x * x for x in g)) / k; h = s.t.ppf(.975, k - 1) * se
    R = 200000; pw = {}
    for w in (0, .02, .05, .1, .2): z = rng.standard_normal((R, k)) * g + 2 * w * rng.standard_normal((R, 1)); t = z.mean(1) / (z.std(1, ddof=1) / math.sqrt(k)); pw[w] = round(float((abs(t) > s.t.ppf(.975, k - 1)).mean()), 3)
    print(f"  {label}: units {k}, half-width of the 95% interval of the year difference {h:.2f}, as a window shock {h / 2:.2f}; chance to detect a window shock", pw)
print("2. period component, best case (no other dependence)")
for sd in (.383, .523, .826): year(sd, [4] * 4, [[0], [1], [2], [3]], f"pilot, both rules pooled, pair sd {sd}, 4 lines"); year(sd, [4] * 4, [[0, 1], [2], [3]], f"pilot, pair sd {sd}, 3 ideas")
n = [43, 18, 15, 21, 65, 31, 51, 15, 3, 17, 6, 25]; year(.37, n, [[0, 3, 11], [1, 2], [4], [5], [6], [7, 10], [8, 9]], "ledger, a proposal's gain over its control, 7 families")
print("3. between-line spread of the effect, pilot: 95% Q-profile interval, 4 lines of 4 pairs")
def upper(x, v, df): Q = lambda t: ((x - x.mean()) ** 2).sum() / (t * t + v); c = s.chi2.ppf(.025, df); return 0. if Q(0) < c else o.brentq(lambda t: Q(t) - c, 0, 1e4)
def lower(x, v, df): Q = lambda t: ((x - x.mean()) ** 2).sum() / (t * t + v); c = s.chi2.ppf(.975, df); return 0. if Q(0) < c else o.brentq(lambda t: Q(t) - c, 0, 1e4)
for sd in (.383, .523, .826):
    for k in (4, 3):
        v = sd * sd / (16 / k); z = [rng.normal(0, math.sqrt(v), k) for _ in range(4000)]; u = np.array([upper(x, v, k - 1) for x in z]); y = [rng.normal(0, math.sqrt(v + .04), k) for _ in range(4000)]; l = np.array([lower(x, v, k - 1) for x in y])
        print(f"  pair sd {sd}, units {k}: spread truly 0 -> median upper end {np.median(u):.2f}, chance upper end <= 0.10: {(u <= .1).mean():.3f}; spread truly 0.20 -> chance lower end > 0.10: {(l > .1).mean():.3f}")
```

</details>

<details>
<summary>corrected.py</summary>

```python
"""D4 re-expressed when lines are not independent, with the frozen simulator's own pieces. usage: corrected.py check|null|power -> out/<part>.jsonl"""
import sys, json
PART = sys.argv[1]; sys.argv = ["sim.py", "selftest"]; exec(open("/tmp/process-method-5352-20261225/scripts.frozen/sim.py").read())
O = "/tmp/process-method-followup-5352-20261225/out/"; SEQ = I["seq"]
FAM = {"v0.4/1": 0, "v0.5/1": 0, "main/5": 0, "v0.4/2": 1, "v0.4/3": 1, "v0.5/2": 2, "v0.5/3": 3, "v0.8/1": 4, "v0.8/3": 5, "v0.8/4": 5, "v0.8/2": 6, "v0.8/5": 6}
def d4c(rng, R, n, e, tau, keep=0., short=None, share=None, shock=0., pull=0.):
    """share: None = independent line effects; k = the whole deviation is shared inside k equal families (1 = all lines); "own" = inside the seven
    named families, following the resampled line. shock: sd of an extra shock common to all lines. pull: +pull on a treated proposal, -pull on the next."""
    S = [np.array(q["hold"][:short]) for q in SEQ]; B = max(len(x) // 2 for x in S); A = np.zeros((len(S), B, 2)); M = np.zeros((len(S), B), bool)
    for i, x in enumerate(S): b = len(x) // 2; A[i, :b] = x[:2 * b].reshape(b, 2); M[i, :b] = True
    i = pick(rng, R, n, len(S)); y = A[i]; m = M[i]; t, _ = draw(rng, R, tau)
    if share is None: g = rng.standard_normal((R, n))
    else: k = 7 if share == "own" else share; f = np.array([FAM[q["line"]] for q in SEQ])[i] if share == "own" else rng.integers(0, k, (R, n)); g = np.take_along_axis(rng.standard_normal((R, k)), f, 1)
    L = (e + t[:, None] * g + shock * rng.standard_normal((R, 1)))[:, :, None]; z = rng.integers(0, 2, (R, n, B)); a = np.stack([z == 1, z == 0], -1)
    v = y + np.where(a, L[..., None], keep * L[..., None])
    if pull: before = np.zeros_like(a); before[..., 1] = a[..., 0]; before[:, :, 1:, 0] = a[:, :, :-1, 1]; v = v + pull * a - pull * before
    c = np.clip(v, -1, 1); d = np.where(m, np.where(z == 1, 1, -1) * (c[..., 0] - c[..., 1]), 0); k = m.sum(2); return verdicts(*ttest(d.sum(2) / np.maximum(k, 1), k >= 3), e)
def go(f, tag, R, **c):
    p = [d4c(seed(53522, tag, b), 4000, **c) for b in range(R // 4000)]; x = np.concatenate([q["passed"] for q in p]); k = int(x.sum())
    f.write(json.dumps(dict(c, passed=k / len(x), ci=exact(k, len(x)), est=float(np.mean([q["est"].mean() for q in p])), R=len(x))) + "\n"); f.flush()
N = (14, 30, 60)
if PART == "check":  # with nothing shared this must be the frozen d4, draw for draw is not needed: same rate within simulation error
    for e in (0., .1): a = np.concatenate([d4c(seed(1, b), 4000, n=30, e=e, tau="mix")["passed"] for b in range(5)]).mean(); b = [r for r in map(json.loads, open(W + "/out/D4.jsonl")) if (r["n"], r["e"], r["tau"]) == (30, e, "mix")][0]["passed"]; assert abs(a - b) < 4 * (2 * b * (1 - b) / 20000) ** .5; print("check ok, e", e)
if PART == "null":
    C = [dict(n=n, e=0., tau=t, share=s) for s in (1, 6, 10, "own") for t in (.05, .1, .2, "mix") for n in N] + [dict(n=n, e=0., tau="mix", shock=s) for s in (.01, .02, .03, .05, .1) for n in N] + [dict(n=n, e=0., tau=0., pull=q) for q in (.05, .1, .2) for n in N]
    with open(O + "null.jsonl", "w") as f: [go(f, i, 20000, **c) for i, c in enumerate(C)]
if PART == "power":
    C = [dict(n=n, e=e, tau=t, keep=k, short=h) for e in (.1, .2) for t in (0., .1, .2, .32) for k in (0., .25, .5) for h in (None, 12) for n in N] + [dict(n=n, e=e, tau="mix", share="own") for e in (.1, .2) for n in N]
    with open(O + "power.jsonl", "w") as f: [go(f, 1000 + i, 8000, **c) for i, c in enumerate(C)]
```

</details>

