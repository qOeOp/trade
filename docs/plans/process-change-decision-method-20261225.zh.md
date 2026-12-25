# 线很少时，怎样判断一项研究流程改动有没有用（2026-12-25）

状态：**预注册，结果未算。** 第 1–7 节在算出任何通过率之前写定并推送，之后不改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)。只测量、只提议：不改 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)、技能、产品代码、账本结构或收盘门槛。

所有者 2026-12-25：「我不懂了 你现在的修改超出我认知了 总之足够的研究社区论文和做法还有实验后你自己决定吧」

## 1. 问题

约 14 条研究线、每月再多几条时，用哪种设计判断一项流程改动？比较四种，各算没有效果时的误判率、有效果时的功效、要等多久、花多少。

## 2. 写本文时已经知道的

- 账本（公开 DoltHub 副本，v0.4–v0.8 与 main，2026-12-25 读）：18 条线，9 条已关，跨 39 天；460 个有结果的登记（下称"提议"）。
- 12 条线的 310 个提议有完整两年保留期的读数：提议减去它自己对照的保留期夏普。截到 ±1 后线内标准差 0.370。开发期增益与保留期增益的线内相关 0.44。
- 11 条线的最终推荐在保留期的夏普，标准差 0.560。
- 每条线换过对照的次数，中位 8.5。
- [预备试验](cross-lineage-bold-idea-replay-pilot-20261223.zh.md)的 16 对（没有看两组之差的均值或方向）：配对标准差的后验均值 0.549；效果在线间的标准差 τ 的后验均值 0.129，95% 分位 0.32（先验半正态 0.2，似然只来自 4 条线，所以先验起作用）。
- 关线历史测试现在先跑**所有**候选的保留期（[#6251](https://github.com/qOeOp/trade/pull/6251)），所以每个提议的保留期读数在关线时本来就有。
- 手算过的正态近似：设计三在 0.20 上约要 240 条线；设计四在 14 条线上的标准误约 0.04–0.05。没有跑过模拟。设计一 0 与 0.02 的通过率（0.027、0.040）已发表。

## 3. 四种设计

| | 单位 | 效果加在哪里 | 判定 |
|---|---|---|---|
| D1 规则 A（[#6361](https://github.com/qOeOp/trade/pull/6361) 修订后） | 校准模拟的参数向量 | ΔU | 历史范围下端 > 0，加其余条款 |
| D2 同一时刻的成对回放 | 线；快线 8 对，慢线 4 对 | 每个提议的保留期夏普 | 每条线取均值，线间 t 检验 |
| D3 整条新线随机分到两组 | 线 | 最终推荐的保留期夏普 | Welch t 检验 |
| D4 **线内逐个提议随机** | 线；每两个相邻提议各分一组 | 每个提议相对自己对照的保留期夏普增益（截到 ±1） | 每条线取组间差，线间 t 检验；不足 3 组的线不用 |

都是单侧 2.5%。D4 来自微随机试验与线内交叉试验的做法。三种单位的 0.10 不是同一件事：D2、D4 是每个提议的，D3 是整条线的，D1 是 U 的。若每个提议的效果沿换对照的步骤累加，D3 的效果会被放大，所以 D3 另算 ×3 与 ×8；×8 假设完全累加，是对 D3 最有利的上限。

## 4. 模拟

- **每次重复**：先对真实的线做贝叶斯自助（抽一个"线的总体"），再从中抽 n 条线；τ 与配对标准差从后验抽。所以线间离散度、线内依赖和它们的不确定性都进入每次重复。D4 用每条线真实的提议序列，保留次序、自相关和厚尾；D3 用真实的 11 个线结果；D2 的噪声是 t(5) 形状。完成率：快线 Beta(17,3)，慢线 Beta(1,3)。
- **效果** e = −0.20、−0.10、0、0.02、0.05、0.10、0.20 直接加到真实读数上，每条线再加 N(0, τ²)。**线数** 6、14、30、60。τ 固定为 0、0.05、0.10、0.20，和从后验抽（"混合"）。
- 每格 20,000 次（D4 的敏感性 8,000 次，不分线的对照 4,000 次）；通过率给精确 95% 区间。
- **D1** 不重新校准：用 2026-12-25 存下的 14 条与 56 条线的模拟账本。全部条款的通过率只在 0 与 0.02 有；其余效果只平移历史范围、并当作别的条款都过，所以是**功效的上限**。平移法先对照 0.02 的实际结果检验。30 条线不单独模拟。

**怎样避开独立复核列出的陷阱**

| 陷阱 | 做法 |
|---|---|
| 世界按"能复现历史且效果为 0"挑出 | D2–D4 不挑世界：真实读数加已知效果，没有接受或拒绝。D1 沿用旧账本，陷阱仍在，所以只当上限，不拿它的误判率作比较 |
| 比例随没有固定的向量个数变 | 每次重复只抽一个参数，次数只影响模拟误差 |
| 只有噪声的世界按构造就通过 | 零效果也在 τ > 0 时算（平均为 0、各线有正有负）；并放一个应当失败的对照：D4 改用不分线的随机化检验，τ = 0.20 时误判应明显高于 2.5%。它不高，说明模拟查不出坏设计 |
| 没有查过能否认回已知答案 | 每格报告 95% 区间含真效果的比例，应为 94%–96% |

## 5. 事先定的线

- **可用**：零效果时通过率的 95% 上端 ≤ 5%，在 τ 的五种设定下都成立。
- **判得了效果 e**：可用，并且混合 τ 下功效的 95% 下端 ≥ 80%。
- **推荐**：对 0.02、0.10、0.20 各选"判得了"里等得最短的；同样长时选花费少的。一个都没有，就写"判不了"，不挑一个充数。D1 只有上限，不能因上限被选中。
- **等待**：关线速度取 Gamma(9.5, 39 天)，另按每月 3 条报告。D2 可用已有的线，不计等待，但计回放小时数。

## 6. 次读数（不改结论）

1. **看三次**：14、30、60 条线各看一次，每次 2.5%/3。
2. **带护栏的放行**：估计 > 0 且单侧 90% 下端 ≥ −0.10 就采用。报告各效果下的采用率；它不控制"没有效果"的误判，只防有害。
3. D4 的敏感性：换组后旧做法残留 25%、50%；每条线只取前 12 个提议；不截尾；改用开发期增益。
4. 查出有害的比例。

## 7. 预测与执行

**预测**：D4 可用，14 条线时 0.20 约 90%、0.10 约 45%，30 条线时 0.10 约 75%；D3 在 60 条线时 0.20 约 30%；D2 在 14 条线时 0.20 约 70%；没有设计判得了 0.02；不分线的对照在 τ = 0.20 时超过 8%。

- 工作目录 `/tmp/process-method-5352-20261225/`（账本副本、脚本、原始输出、文献检索记录）。至多 2 个进程。种子 5352。
- `selftest` 用一个有解析答案的正态小例子查过检验代码；没有用本文的任何世界。
- 脚本报错只修到能按本文运行，逐条记下。

| 文件 | sha256 |
|---|---|
| `scripts/sim.py` | `fefbdcba68e11dbb5154883c619371aceb4d7d4ba1456315b47cce9e12ace9b6` |
| `scripts/inputs.py` | `fcea899b358d2c952d28f640c8f218a02f79149c510c518e6f5b127fcf869059` |
| `scripts/eda2.py` | `777092d29a0a506312cc617c1b96ffa28b969661d0df5f2c723f7cd58dbc87e4` |
| `scripts/eda3.py` | `dd9ae00f6080c34134ba5790e010d18443f00f4fec5aa272a1cc0410449fbea4` |
| `out/inputs.json` | `4b8d62773a1f6e16a2c79eca4d5d9e5d15294590d5f231672852e5e1995e1703` |
| `out/gains.json` | `e027e6aad897c8022f1470601e4c2a3e103d816d127f07e022042417cf1c0f3d` |
| `out/ledger.json` | `e952afcef5b0a0b645d9447c89cad3e3e13febdea3089b56656bdcd6ee638ed7` |

<details>
<summary>sim.py</summary>

```python
"""False-pass and power of the candidate designs. usage: sim.py selftest | D1 | D2 | D3 | D4 | D4x | looks | time   -> out/<name>.jsonl, one row per cell.
Every replicate draws its own parameters (line population by Bayesian bootstrap over the real lines, tau and pair sd from their posterior);
the true effect e is added to real outcomes, never obtained by choosing worlds. Tests are one-sided 2.5%."""
import json, math, sys
import numpy as np
from scipy import stats as s
W = "/tmp/process-method-5352-20261225"; I = json.load(open(W + "/out/inputs.json")); NAME = sys.argv[1]
NS, EFF, TAUS = (6, 14, 30, 60), (-.2, -.1, 0., .02, .05, .1, .2), (0., .05, .1, .2, "mix")
POST = np.array(I["post"]); GRID = np.array(I["tau_grid"]); SDS = np.array(I["sd_grid"])
def seed(*a): return np.random.default_rng([5352, *[int(x) for x in a]])
def exact(k, n): return (float(s.beta.ppf(.025, k, n - k + 1)) if k else 0., float(s.beta.ppf(.975, k + 1, n - k)) if k < n else 1.)
def draw(rng, R, tau):
    j = rng.choice(POST.size, R, p=POST.ravel()); t = GRID[j // len(SDS)]; return (t if tau == "mix" else np.full(R, tau)), SDS[j % len(SDS)]
def pick(rng, R, n, k):  # Bayesian bootstrap: a population of lines per replicate, then n lines from it
    w = rng.dirichlet(np.ones(k), R).cumsum(1); w[:, -1] = 1; return (rng.random((R, n, 1)) > w[:, None, :]).sum(2)
def ttest(m, ok):  # m: R x n line estimates, ok: usable lines -> estimate, se, df
    k = ok.sum(1); x = np.where(ok, m, 0); a = x.sum(1) / np.maximum(k, 1); v = (np.where(ok, m - a[:, None], 0) ** 2).sum(1) / np.maximum(k - 1, 1); return a, np.sqrt(v / np.maximum(k, 1)), k - 1
def verdicts(a, se, df, e):
    good = (df >= 2) & (se > 0); d = np.maximum(df, 1); t = np.where(good, a / np.where(se > 0, se, 1), 0); p = np.where(good, s.t.sf(t, d), 1.); c = s.t.ppf(.975, d) * se
    return dict(passed=p < .025, look=p < .025 / 3, cover=good & (abs(a - e) <= c), guard=good & (a > 0) & (a - s.t.ppf(.9, d) * se >= -.10), harm=good & (a + c < 0), est=a)
def row(f, v, R, **k):
    r = dict(k, R=R)
    for q in ("passed", "cover", "guard", "harm"): c = int(v[q].sum()); r[q] = c / R; r[q + "_ci"] = exact(c, R)
    r["est"] = float(v["est"].mean()); r.update({"lines_used": float(v["first"].mean())} if "first" in v else {}); f.write(json.dumps(r) + "\n"); f.flush(); return r
def effects(rng, R, n, e, tau): t, sd = draw(rng, R, tau); return e + t[:, None] * rng.standard_normal((R, n)), sd
# D4: each proposal inside a live line is assigned; consecutive pairs of proposals hold one of each arm
def d4(rng, R, n, e, tau, key="hold", clip=1., keep=.0, short=None, flips=0, minimum=3):
    S = [np.array(q[key][:short]) for q in I["seq"]]; B = max(len(x) // 2 for x in S); A = np.zeros((len(S), B, 2)); M = np.zeros((len(S), B), bool)
    for i, x in enumerate(S): b = len(x) // 2; A[i, :b] = x[:2 * b].reshape(b, 2); M[i, :b] = True
    i = pick(rng, R, n, len(S)); y = A[i]; m = M[i]; el, _ = effects(rng, R, n, e, tau); z = rng.integers(0, 2, (R, n, B)); lift = el[:, :, None]
    y0 = y[..., 0] + np.where(z == 1, lift, keep * lift); y1 = y[..., 1] + np.where(z == 0, lift, keep * lift)
    d = np.where(z == 1, 1, -1) * (np.clip(y0, -clip, clip) - np.clip(y1, -clip, clip)); d = np.where(m, d, 0); k = m.sum(2); ok = k >= minimum
    v = verdicts(*ttest(d.sum(2) / np.maximum(k, 1), ok), e)
    if flips:  # negative control: randomization test that ignores lines
        d = d.reshape(R, -1); o = d.sum(1); c = np.zeros(R)
        for _ in range(flips): c += (d * rng.choice((-1., 1.), d.shape)).sum(1) >= o
        v["pooled"] = (c + 1) / (flips + 1) <= .025
    return v
# D3: each new line is assigned as a whole; outcome = holdout Sharpe of its recommended candidate; mult = steps through which a per-proposal effect accumulates
def d3(rng, R, n, e, tau, mult=1):
    x = np.array(I["line"]); y = x[pick(rng, R, n, len(x))]; el, _ = effects(rng, R, n, e, tau); z = np.argsort(rng.random((R, n // 2, 2)), 2).reshape(R, n) == 0
    y = y + z * el * mult; a1, s1, d1 = ttest(y, z); a0, s0, d0 = ttest(y, ~z); se = np.hypot(s1, s0); df = se ** 4 / np.maximum(s1 ** 4 / np.maximum(d1, 1) + s0 ** 4 / np.maximum(d0, 1), 1e-12)
    return verdicts(a1 - a0, se, df, e * mult)
# D2: replayed pairs at the same decision point; noise = pilot pair sd, t(5) shape
def d2(rng, R, n, e, tau, fast=8, slow=4):
    q = np.array([x["fast"] for x in I["seq"]]); f = q[pick(rng, R, n, len(q))]; el, sd = effects(rng, R, n, e, tau); c = np.where(f, rng.beta(17, 3, (R, 1)), rng.beta(1, 3, (R, 1)))
    k = rng.binomial(np.where(f, fast, slow), c); top = max(fast, slow); g = rng.standard_t(5, (R, n, top)) / math.sqrt(5 / 3) * sd[:, None, None]; m = np.arange(top) < k[..., None]
    return verdicts(*ttest(el + (g * m).sum(2) / np.maximum(k, 1), k > 0), e)
# D1: rule A as corrected by #6361, from the 14- and 56-line ledgers simulated on 2026-12-25; the history range is shifted by the effect
def d1():
    sys.path.insert(0, "/tmp/rule-a-null-20261225/src"); from rule_a import clauses, DELTA
    out = open(f"{W}/out/D1.jsonl", "w")
    def at(r): p = r["pop"]; g = lambda x: [(x[0][2][j], x[1][2][j], x[2][2][j]) for j in (0, 1)]; return g(p), [g(x) for x in r["cells"]]
    for n in (14, 56):
        N, D = ([json.loads(l) for l in open(f"/tmp/rule-a-null-20261225/out/H{n}{w}.jsonl")] for w in ("null", "delta"))
        for w, Q, e0 in (("null", N, 0.), ("delta", D, .02)):
            ok = [r["gate"] >= .5 and all(clauses(*at(r)).values()) for r in Q]; lo = np.array([r["history"][0][2][0] for r in Q])
            k = int(sum(a and b > 0 for a, b in zip(ok, lo))); out.write(json.dumps(dict(n=n, e=e0, kind="as stored, all clauses", passed=k / len(Q), ci=exact(k, len(Q)), R=len(Q))) + "\n")
            for e in EFF: k = int((lo + e - e0 > 0).sum()); out.write(json.dumps(dict(n=n, e=e, kind=f"history range alone, shifted from {w}", passed=k / len(Q), ci=exact(k, len(Q)), R=len(Q))) + "\n")
def run(fn, name, cells, R):
    with open(f"{W}/out/{name}.jsonl", "w") as f:
        for i, c in enumerate(cells):
            c = dict(c); r = c.pop("R", R); parts = [fn(seed(sum(map(ord, name)), i, b), min(4000, r), **c) for b in range(max(1, r // 4000))]; v = {q: np.concatenate([p[q] for p in parts]) for q in parts[0]}; n = len(v["est"])
            x = row(f, v, n, **c)
            if "pooled" in v: k = int(v["pooled"].sum()); x.update(pooled=k / n, pooled_ci=exact(k, n)); f.write(json.dumps(dict(c, only="pooled", pooled=k / n, pooled_ci=x["pooled_ci"], R=n)) + "\n")
def grid(**k): return [dict(n=n, e=e, tau=t, **k) for n in NS for e in EFF for t in TAUS if t == "mix" or e in (0., .1)]
# three looks at 14, 30 and 60 lines on the same accumulating lines, 2.5%/3 each: d4's line estimates are recomputed on the first k lines
def looks(rng, R, n, e, tau):
    S = [np.array(q["hold"]) for q in I["seq"]]; B = max(len(x) // 2 for x in S); A = np.zeros((len(S), B, 2)); M = np.zeros((len(S), B), bool)
    for i, x in enumerate(S): b = len(x) // 2; A[i, :b] = x[:2 * b].reshape(b, 2); M[i, :b] = True
    i = pick(rng, R, 60, len(S)); y = A[i]; m = M[i]; el, _ = effects(rng, R, 60, e, tau); z = rng.integers(0, 2, (R, 60, B)); lift = el[:, :, None]
    d = np.where(z == 1, 1, -1) * (np.clip(y[..., 0] + (z == 1) * lift, -1, 1) - np.clip(y[..., 1] + (z == 0) * lift, -1, 1)); d = np.where(m, d, 0); k = m.sum(2); x = d.sum(2) / np.maximum(k, 1); ok = k >= 3
    V = [verdicts(*ttest(x[:, :q], ok[:, :q]), e) for q in (14, 30, 60)]; hit = np.array([v["look"] for v in V]); v = V[-1]; v["passed"] = hit.any(0); v["first"] = np.where(hit.any(0), np.array((14, 30, 60))[hit.argmax(0)], 60); return v
if NAME == "selftest":  # toy normal world with a closed-form answer; no registered world is used
    rng = seed(1); R = 40000; n = 14; x = .5 + rng.standard_normal((R, n)); v = verdicts(*ttest(x, np.ones((R, n), bool)), .5); want = s.nct.sf(s.t.ppf(.975, 13), 13, .5 * math.sqrt(14))
    assert abs(v["passed"].mean() - want) < .01 and abs(v["cover"].mean() - .95) < .005; assert draw(rng, 10, "mix")[0].shape == (10,); i = pick(rng, 2000, 30, 12); assert i.min() == 0 and i.max() == 11; print("selftest ok")
elif NAME == "D1": d1()
elif NAME == "D2": run(d2, "D2", grid(), 20000)
elif NAME == "D3": run(d3, "D3", grid() + [dict(n=n, e=e, tau="mix", mult=m) for m in (3, 8) for n in NS for e in (0., .02, .05, .1, .2)], 20000)
elif NAME == "D4": run(d4, "D4", grid(), 20000)
elif NAME == "D4x": run(d4, "D4x", [dict(n=n, e=e, tau="mix", **k) for n in (14, 30, 60) for e in (0., .05, .1, .2) for k in (dict(keep=.25), dict(keep=.5), dict(short=12), dict(clip=9.), dict(key="dev"))] + [dict(n=n, e=0., tau=t, flips=199, R=4000) for n in (14, 60) for t in (0., .1, .2)], 8000)
elif NAME == "looks": run(looks, "looks", [dict(n=60, e=e, tau=t) for e in EFF for t in TAUS if t == "mix" or e == 0.], 20000)
elif NAME == "time":  # months until n lines have closed, from 9 closings in the ledger's 39 days, and at 3 a month
    rng = seed(7); rate = rng.gamma(9.5, 1 / 39, 200000) * 30.4; out = {n: [round(float(x), 1) for x in np.quantile(rng.gamma(n, 1, 200000) / rate, (.1, .5, .9))] for n in NS}; out["lines closed after months, 10/50/90%"] = {m: [int(x) for x in np.quantile(rng.poisson(rate * m), (.1, .5, .9))] for m in (3, 6, 12)}; json.dump(out, open(W + "/out/time.json", "w")); print(out)
```

</details>

<details>
<summary>inputs.py</summary>

```python
"""Inputs of the simulation, from the ledger pull and stored outputs. Prints spreads and counts only; no pass rate, no arm mean.
gains.json (eda3.py) -> per-line sequences of holdout and development gain of each proposal over its own control."""
import json, math, sys, os, collections
import numpy as np
from scipy import stats as s
W = "/tmp/process-method-5352-20261225"
P = json.load(open(W + "/out/gains.json")); L = json.load(open(W + "/out/ledger.json"))["lines"]
G = collections.defaultdict(list)
for l, reg, c, dg, hc, hg, k in sorted(P, key=lambda p: (p[0], p[1])): G[l].append((dg, hg))
fast = {x["b"] + "/" + x["l"]: x["med"] < .5 for x in L}
seq = [dict(line=l, fast=bool(fast[l]), dev=[a for a, _ in v], hold=[b for _, b in v]) for l, v in G.items()]
line = [x["hold"] for x in L if x["hold"] is not None and x["hn"] >= 700]
steps = {}
for b in ["v0.4", "v0.5", "v0.6", "v0.7", "v0.8", "main"]:
    g = collections.defaultdict(set)
    for r in json.load(open(f"{W}/ledger/g.{b}.json"))["rows"]:
        if r["control_trial_id"]: g[b + "/" + r["line_id"]].add(r["control_trial_id"])
    steps.update({k: len(v) - 1 for k, v in g.items()})
# between-line sd of an effect: likelihood from the pilot's 16 blinded pairs (rule means removed; no arm mean printed), prior half-normal(0.2)
sys.path.insert(0, "/tmp/bold-pilot-5160-20261223/scripts"); import pilot
Q = "/tmp/bold-pilot-5160-20261223"; D = collections.defaultdict(list)
for c in pilot.PAIRS:
    if c["slow"]: continue
    f = [f"{Q}/runs/{pilot.key(c, b)}-holdout" for b in (0, 1)]
    if all(os.path.exists(x + ".json") and json.load(open(x + ".json"))["status"] == "passed" for x in f) and all(json.load(open(f"{Q}/runs/{pilot.key(c, b)}-{w}.json"))["status"] == "passed" for b in (0, 1) for w in ("dev", "holdout") if os.path.exists(f"{Q}/runs/{pilot.key(c, b)}-{w}.json")):
        h = [pilot.sharpe([v for _, v in pilot.returns(x, c, "holdout")]) for x in f]; a = c["blind"]["A"]; D[c["line"]].append((c["rule"], h[1 - a] - h[a]))
rules = sorted({r for v in D.values() for r, _ in v}); y = np.array([x for v in D.values() for _, x in v]); X = np.array([[r == q for q in rules] for v in D.values() for r, _ in v], float); z = [i for i, v in enumerate(D.values()) for _ in v]
grid = np.arange(0, .801, .02); sds = np.arange(.25, 1.21, .05); lp = np.zeros((len(grid), len(sds)))
for i, t in enumerate(grid):
    for j, e in enumerate(sds):
        V = e * e * np.eye(len(y)) + t * t * np.equal.outer(z, z); Vi = np.linalg.inv(V); A = X.T @ Vi @ X; r = y - X @ np.linalg.solve(A, X.T @ Vi @ y)
        lp[i, j] = -.5 * (np.linalg.slogdet(V)[1] + np.linalg.slogdet(A)[1] + r @ Vi @ r) - math.log(e) - .5 * (t / .2) ** 2
post = np.exp(lp - lp.max()); post /= post.sum()
json.dump(dict(seq=seq, line=line, steps=steps, tau_grid=grid.tolist(), sd_grid=sds.tolist(), post=post.tolist()), open(W + "/out/inputs.json", "w"))
print("pairs", len(y), "lines", len(D)); m = post.sum(1); print("tau posterior: mean %.3f, P(tau>0.1) %.2f, 95%% point %.2f" % (m @ grid, m[grid > .1].sum(), grid[np.searchsorted(m.cumsum(), .95)])); n = post.sum(0); print("pair sd posterior mean %.3f" % (n @ sds))
print("proposals with a valid holdout gain", sum(len(q["hold"]) for q in seq), "in", len(seq), "lines; per line", {q["line"]: len(q["hold"]) for q in seq}, "fast", sum(q["fast"] for q in seq))
print("holdout gain sd clipped at 1, within line: %.3f" % math.sqrt(sum((len(q["hold"]) - 1) * np.var(np.clip(q["hold"], -1, 1), ddof=1) for q in seq) / sum(len(q["hold"]) - 1 for q in seq)), "dev %.3f" % math.sqrt(sum((len(q["dev"]) - 1) * np.var(np.clip(q["dev"], -1, 1), ddof=1) for q in seq) / sum(len(q["dev"]) - 1 for q in seq)))
print("line outcomes", len(line), "sd %.3f" % np.std(line, ddof=1), "; control changes per line, median", np.median(list(steps.values())), sorted(steps.values()))
```

</details>

<details>
<summary>eda2.py</summary>

```python
import json,math,collections,statistics as st
def rows(n,b): return json.load(open(f'ledger/{n}.{b}.json'))['rows']
from datetime import datetime as D
p=lambda s:D.fromisoformat(s[:26])
out=[];props=[]
for b in ['v0.4','v0.5','v0.6','v0.7','v0.8','main']:
    ret={r['trial_id']:r for r in rows('r' if b=='v0.8' else 'rets',b)}
    T={t['trial_id']:t for t in rows('t',b)};U={u['trial_id']:u for u in rows('u',b)}
    N={r['trial_id']:int(r['k']) for r in rows('n',b)}
    cl={c['line_id']:c['created_at'] for c in rows('closes',b)}
    J={j['judgment_id']:j for j in rows('j',b)}
    def S(t):
        r=ret.get(t)
        if not r or U.get(t,{}).get('status')!='passed' : return None
        s=float(r['s'] or 0); return float(r['m'])/s*math.sqrt(365) if s>0 else 0.
    def hold(src,l,end):
        for t in T.values():
            if t['purpose']=='history' and t['src']==src and t['line_id']==l and t['trade_start'][:10]>=end and t['trial_id'] in ret: 
                return S(t['trial_id']),int(ret[t['trial_id']]['n'])
        return None,0
    recs=collections.defaultdict(list)
    for s in rows('js',b):
        if s['role'] and s['src'] : recs[J[s['judgment_id']]['line_id']].append((int(s['judgment_id']),s['role'],s['src'],s['trial_id']))
    G={g['registration_id']:g for g in rows('g',b)}
    for l in rows('lines',b):
        i=l['line_id'];tt=[t for t in T.values() if t['line_id']==i]
        res=[t for t in tt if t['purpose']=='research']
        dev=[x for x in (S(t['trial_id']) for t in res) if x is not None]
        dur=sorted((p(U[t['trial_id']]['sealed_at'])-p(t['created_at'])).total_seconds()/3600 for t in res if t['trial_id'] in U)
        r=sorted(recs[i]); last=r[-1] if r else None
        ds=None;h=(None,0)
        if last:
            m=[S(t['trial_id']) for t in res if t['src']==last[2]]; m=[x for x in m if x is not None]; ds=m[-1] if m else None
            h=hold(last[2],i,l['dev_end'])
        end=cl.get(i); acts=sorted(t['created_at'] for t in tt)
        days=(p(end or acts[-1])-p(l['created_at'])).total_seconds()/86400
        regs=[g for g in G.values() if g['line_id']==i]
        f=lambda x:'  - ' if x is None else f'{x:+.2f}'
        print(f"{b:5}{i:2} {l['name'][:32]:32} regs {len(regs):3} res {len(res):3} sealed {len(dev):3} inst {max([N.get(t['trial_id'],0) for t in res] or [0]):4} med_h {st.median(dur) if dur else 0:5.2f} days {days:5.1f} {'closed' if end else 'open  '} max {f(max(dev) if dev else None)} rec {f(ds)} hold {f(h[0])} n{h[1]} role {last and last[1]}")
        out.append(dict(b=b,l=i,name=l['name'],regs=len(regs),dev=dev,rec=ds,hold=h[0],hn=h[1],med=st.median(dur) if dur else None,opened=l['created_at'],closed=end))
        for g in regs:
            c=S(g['control_trial_id']) if g['control_trial_id'] else None
            k=[(t['trial_id'],S(t['trial_id'])) for t in res if t['reg']==g['registration_id']]; k=[x for x in k if x[1] is not None]
            if not k: continue
            b0=max(k,key=lambda x:x[1]); 
            hc=hold(T[g['control_trial_id']]['src'],i,l['dev_end'])[0] if g['control_trial_id'] else None
            hb=hold(T[b0[0]]['src'],i,l['dev_end'])[0]
            props.append(dict(b=b,l=i,name=l['name'],reg=int(g['registration_id']),at=g['created_at'],ctl=c,best=b0[1],mean=st.mean(x[1] for x in k),k=len(k),hc=hc,hb=hb))
json.dump(dict(lines=out,props=props),open('out/ledger.json','w'))
print('proposals',len(props))
import math
for key,f in [('dev best-control',lambda x:x['best']-x['ctl'] if x['ctl'] is not None else None),('dev best',lambda x:x['best']),('hold best-control',lambda x:x['hb']-x['hc'] if x['hb'] is not None and x['hc'] is not None else None)]:
    g=collections.defaultdict(list)
    for x in props:
        v=f(x)
        if v is not None: g[x['b'],x['l']].append(v)
    g={a:v for a,v in g.items() if len(v)>1}
    n=sum(map(len,g.values()));k=len(g);mw=sum((len(v)-1)*st.variance(v) for v in g.values())/(n-k)
    gm=sum(sum(v) for v in g.values())/n
    mb=sum(len(v)*(st.mean(v)-gm)**2 for v in g.values())/(k-1);n0=(n-sum(len(v)**2 for v in g.values())/n)/(k-1)
    print(key,'n',n,'lines',k,'within sd %.3f between sd %.3f'%(mw**.5,max(0,(mb-mw)/n0)**.5),{a[0]+'/'+a[1]:(len(v),round(st.stdev(v),2)) for a,v in g.items()})
```

</details>

<details>
<summary>eda3.py</summary>

```python
import json,math,collections,statistics as st
import sys
# valid 2-year holdouts only (n>=700 days), v0.6 excluded (invalid on its recorded build)
d=json.load(open('out/ledger.json'))
exec(open('scripts/eda2.py').read().split("out=[];props=[]")[0])
P=[]
for b in ['v0.4','v0.5','v0.8','main']:
    ret={r['trial_id']:r for r in rows('r' if b=='v0.8' else 'rets',b)};T=rows('t',b);TD={t['trial_id']:t for t in T};U={u['trial_id']:u for u in rows('u',b)}
    end={l['line_id']:l['dev_end'] for l in rows('lines',b)}
    def S(t):
        r=ret.get(t)
        if not r or U.get(t,{}).get('status')!='passed': return None
        s=float(r['s'] or 0); return float(r['m'])/s*math.sqrt(365) if s>0 else 0.
    H={}
    for t in T:
        if t['purpose']=='history' and t['trade_start'][:10]>=end[t['line_id']] and t['trial_id'] in ret and int(ret[t['trial_id']]['n'])>=700: H[t['line_id'],t['src']]=S(t['trial_id'])
    for g in rows('g',b):
        if not g['control_trial_id']: continue
        l=g['line_id'];c=TD[g['control_trial_id']];k=[(S(t['trial_id']),t['src']) for t in T if t['reg']==g['registration_id'] and t['purpose']=='research']
        k=[x for x in k if x[0] is not None]
        if not k: continue
        m=max(k,key=lambda x:x[0]);cd=S(g['control_trial_id']);hc=H.get((l,c['src']));hb=H.get((l,m[1]))
        if None in(cd,hc,hb): continue
        P.append((b+'/'+l,int(g['registration_id']),cd,m[0]-cd,hc,hb-hc,len(k)))
P.sort(); json.dump(P,open('out/gains.json','w'))
def corr(x,y):
    mx,my=st.mean(x),st.mean(y);return sum((a-mx)*(b-my) for a,b in zip(x,y))/math.sqrt(sum((a-mx)**2 for a in x)*sum((b-my)**2 for b in y))
def rk(v):
    o=sorted(range(len(v)),key=lambda i:v[i]);r=[0]*len(v)
    for a,i in enumerate(o): r[i]=a
    return r
G=collections.defaultdict(list)
for p in P: G[p[0]].append(p)
allx=[];ally=[];lag=[];lev=[]
for l,v in G.items():
    dg=[p[3] for p in v];hg=[p[5] for p in v];q=sorted(hg)
    print(l,len(v),'dev gain mean %.2f sd %.2f | hold gain mean %.2f sd %.2f median %.2f IQR %.2f | pearson %.2f spearman %.2f | lag1 %.2f | dev gain vs control level %.2f'%(st.mean(dg),st.stdev(dg),st.mean(hg),st.stdev(hg),st.median(hg),q[3*len(q)//4]-q[len(q)//4],corr(dg,hg),corr(rk(dg),rk(hg)),corr(dg[:-1],dg[1:]),corr([p[2] for p in v],dg)))
    m1,m2=st.mean(dg),st.mean(hg);allx+=[max(-1.5,min(1.5,a-m1)) for a in dg];ally+=[max(-1.5,min(1.5,a-m2)) for a in hg]
print('pooled within-line, clipped 1.5: corr %.2f slope %.2f'%(corr(allx,ally),sum(a*b for a,b in zip(allx,ally))/sum(a*a for a in allx)),len(allx))
r=[x['hold'] for x in d['lines'] if x['hold'] is not None and x['hn']>=700];print('line outcome hold of recommended',len(r),[round(a,2) for a in r],'mean %.2f sd %.2f'%(st.mean(r),st.stdev(r)))
```

</details>

