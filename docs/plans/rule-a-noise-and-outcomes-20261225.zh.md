# 规则 A 的两处空白：模拟噪声怎么处理，没过时算 FAIL 还是 INCONCLUSIVE（2026-12-25）

状态：**第一轮已算，第二轮预注册（第 8 节）。** 第 1–7 节在算出任何比例之前写定并推送（提交 `4bd8584b5`），之后不改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)。规则正文只在 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)；要不要合并由协调会话决定。

所有者 2026-12-25：「我不懂了 你现在的修改超出我认知了 总之足够的研究社区论文和做法还有实验后你自己决定吧」；本轮：「完成的会话就清理并归档 继续派发新实验 或者重拾老实验」。

## 1. 两个问题

1. 历史范围是各参数向量均值差的 2.5%–97.5% 范围，正文要求"去掉模拟噪声，或噪声可忽略"，但没有说怎么去、多小算可忽略。
2. 条款 1 的 ΔU 没过、同时别的条款也没过时，正文有两句话都套得上："any clause fails"和"too small to detect"。

## 2. 写本文时已经知道的

- [修订说明](rule-a-history-range-draft-20261225.zh.md)里的全部数字：INCONCLUSIVE 82% 与 59%；N_eff 第四次扣噪声后 3 个设定通过、不扣 0 个；Euler 的噪声占 83% 和 85%，两次上端不扣噪声也低于 δ。
- 存下的账本只有各向量的分位数，没有逐向量值；每个向量 1,500 条线。
- 手算：噪声关于 0 对称且与真值独立时，P(g+e ≤ q) ≥ ½·P(g ≤ q)，所以不扣噪声的 2.5% 分位点之下最多有 5% 的真值。扣除公式没有这样的保证。下面要查的正是它，以及它不成立的情形（噪声偏斜、随效果变大、向量重复）。
- `noise.py selftest` 只算过均匀分布的一个小例子（答案有解析式），不在下面的格子里。本文的比例一个都没有算过。

## 3. 文献里的做法

检索记录在工作目录 `lit/log.txt`（OpenAlex、Crossref、网页搜索，2026-12-25）。

| 做法 | 来源 | 读到哪里 |
|---|---|---|
| 各单位均值的分布比真值的分布宽；用密度反卷积修正 | [Bias-corrected Estimation of the Density of a Conditional Expectation in Nested Simulation Problems, 2021](https://doi.org/10.1145/3462201) | 只读摘要 |
| 方差分量（ANOVA）估计向量间方差，无偏；每个向量不必跑很多次。它估的是方差，不是分位数 | [Sun, Apley, Staum 2011](https://doi.org/10.1287/opre.1110.0932)；公式见 [Goda 2016](https://arxiv.org/abs/1605.05454) 式 (4) | 前者只读摘要；后者读了相关段落（转述，不算读过原文） |
| 病人层面模拟的参数不确定性用 ANOVA 分开，并给出样本量公式 | [O'Hagan 等 2006](https://doi.org/10.1002/hec.1199) | 只读摘要 |
| 收缩后的单位均值，合起来的分布太窄；要按"整体分布"另选权重 | [Louis 1984](https://doi.org/10.1080/01621459.1984.10478062)、[Shen 与 Louis 1998](https://doi.org/10.1111/1467-9868.00135) | 只读摘要 |
| 原始估计的分布太宽；可靠度（1 − 噪声占比）是决定结果的首要因素，先提高每个单位的样本；可靠度低于 0.20 时，灵活的先验不比正态好 | [Lee 等 2023，v2](https://arxiv.org/abs/2308.06913) 第 2.2、3.1 节与结论 | 读了这些段落 |
| 按方差分量重新缩放，形状不是正态时会被拉向正态 | [CARES 博客](https://cares-blog.gse.harvard.edu/post/plotting-distributions) | 读了相关段落；二手 |
| 参数不确定性的区间：先让模拟误差相对小，再谈覆盖率 | [Barton, Nelson, Xie 2013](https://doi.org/10.1287/ijoc.2013.0548) | 只读摘要 |

没有找到以"分位数范围够不够当判决门槛"为题的来源（限于这些检索词）。

## 4. 第一处：模拟（`noise.py`）

- **真值**：从已知形状抽 V 个向量的真实 ΔU，标准差为 1；它们的 2.5%–97.5% 就是真实范围。8 种形状：正态、右偏、左偏、t(3)、八成近 0 加尾巴、两群；另两种是**压力形状**：4% 的向量单独落在一侧，正好在分位点旁边，专为让不扣噪声的做法出错。
- **噪声占比** s = 噪声方差 ÷ 带噪声均值的方差：0、0.05、0.1、0.2、0.3、0.5、0.8、0.9。每个向量重复 R = 4、16 次，噪声方差从重复里估。V = 30、100、300。
- **噪声的样子**：正态；随效果变大；一半向量是重复抽到的；偏斜。
- **条款 1**：历史的真值是同一朵云的另一次抽样，所以校准没有错时，无噪声的范围误判约 2.5%。这一点是构造出来的，不当作发现；要量的是噪声和各种修正让它变多少。
- 每格 4,000 次。

| 候选 | 做法 |
|---|---|
| 不扣 | 直接取带噪声均值的分位数 |
| 方差分量 | 各均值向总均值收缩，乘 √(1 − 噪声占比) |
| 方差分量，谨慎 | 同上，噪声占比用偏低的一端 |
| 正态模型 | 总均值 ± 1.96 × 扣噪声后的标准差 |
| 极大似然反卷积 | 非参数，V = 100 的一部分格子，400 次 |
| 后验均值 | **应当失败的对照**：已知太窄。它不超标，说明模拟查不出坏做法 |

**读数**：含住真实范围的比例；误通过（真实 ΔU = 0 而范围整体 > 0）；误排除（真实 ΔU = δ 而范围整体 < δ）；无噪声时功效为 0.8 与 0.5 的效果下的通过率。

**事先定的线**（只看 V ≥ 100 的六种常规形状；压力形状和 V = 30 另列）：

1. 某格误通过或误排除的 95% 区间下端 > 5%，记"偏高"。一格都不偏高的候选才**可用**。
2. "不扣"可用就用它，除非某个修正也可用，并且在 s = 0.1–0.5 上平均功效至少高 0.10。
3. **噪声上限**：取"不扣"相对无噪声平均少不超过 0.05、最差少不超过 0.10 功效的最大 s。超过它的 INCONCLUSIVE 说明重复次数不够，不说明历史太短。
4. "不扣"只在 s 小于某值时可用的，该值就成为门槛：超过它，范围记"无法估计"。

**在真实模拟器上再查一次**（`real.py recover`）：取存下账本的前 16 份 E14 与前 16 份 H14（按编号，不挑），重新得到它们的 100 个向量，每个跑 9,000 条线，再用其中 300、800、1,500、3,000 条估范围，与其余线算的范围比。

## 5. 第二处：枚举与存下的账本（`outcomes.py`）

- **枚举**：ΔU 的区间 × 历史范围（对 0、对 δ、没有范围）× 总体 ΔP × 各格，后两项各分"满足、没满足、没满足且已确认超过 δ 的损失"。校准总体 72 种，成对案例 27 种，例外条款 36 种。脚本写出现行正文给什么、提议给什么。枚举不含比例，已经跑过：现行正文在 72 种里有 15 种两个结果都套得上、2 种没有写；成对案例 6 种、例外 10 种两个都套得上。
- **提议**：都满足为 PASS；否则，历史范围整体低于 δ，或某个 ΔU、ΔP 区间整体低于 −δ，为 FAIL；其余为 INCONCLUSIVE。原则：FAIL 要有反面证据，缺证据是 INCONCLUSIVE。
- **比较五种读法**：提议；"别的条款没过就 FAIL"；"没过且半宽 ≤ δ 就 FAIL"（Euler、网格、sizing 的判决代码）；只看范围低于 δ；提议但总体损失改用历史范围确认。
- **读数**：各读法的 PASS、FAIL、INCONCLUSIVE 比例；**误称排除** = 真实 ΔU ≥ δ 且没有一格真实损失超过 δ 的账本里判 FAIL 的比例。真实值由 `real.py truth` 用每个世界自己的向量大样本量出（总体 60,000 条线，每格 20,000 条）。
- **新账本**：另模拟第二次尝试的两个世界各 40 份："big"（真实 ΔU 约 0.06）和"bad"（明显有害）。它们写在历史读数之前，没有按历史挑选。"bad"应多数判 FAIL；做不到，说明提议认不出坏改动。

**事先定的线**：提议的误称排除在各组有 δ 的账本里 95% 上端 ≤ 10%，并且"bad"里 FAIL 多于一半，才提议写进正文。达不到就照实写，不换读法凑数。

## 6. 怎样避开审查列出的陷阱

| 陷阱 | 做法 |
|---|---|
| 世界按"能复现历史"挑出 | 第一处不用历史，不接受也不拒绝任何世界；第二处的旧账本仍有此病，所以加 big、bad 两组，H 的数字只说明那些世界 |
| 向量个数没有固定 | V 事先定为 30、100、300，逐个报告；重复抽到的单列 |
| 零效果按构造就通过 | 无噪声的 2.5% 不当作发现；用后验均值作应当失败的对照，用压力形状专找反例 |
| 没有查过能否认回已知答案 | 真实范围已知，直接报告含住它的比例；自检有解析答案；真实模拟器上再查 |

## 7. 预测与执行

**预测**：不扣噪声在常规形状里都可用，压力形状最高约 5%–7%；方差分量在 s ≥ 0.8 时偏高；后验均值在 s ≥ 0.3 时偏高；噪声上限约 0.1。提议的 INCONCLUSIVE 最多，误称排除最低。

- 工作目录 `/tmp/rule-a-gaps-5352-20261225/`（`lit/`、`scripts/`、`out/`；`w2`、`w3` 是模拟器的副本）。至多 2 个进程，只用 CPU，不读账本、不读凭据。种子 5352。
- 脚本报错只修到能按本文运行，逐条记下。
- 最后把 #5352 上已有的判决按提议重算成一张表，只作说明，不改任何判决；算不出的写明。

| 文件 | sha256 |
|---|---|
| `scripts/noise.py` | `0e7c11c1accdacc512fd5f08875897a65e37d60ce08f5d9dac284471462c6740` |
| `scripts/read_noise.py` | `1cf46dd5414653a4853880eea4ad8f10909b7c7493dc935924df4a55bc7a08be` |
| `scripts/outcomes.py` | `8ffe7e9491ca26f84c313b7440b7ab3c0c53aa968034ed43d7a9dd92995bf2d6` |
| `scripts/real.py` | `c4efecc043ecaa9d2ee38ff4b13c6d74c983259429cb80541c1021f0434672e3` |
| `scripts/rule_a.py` | `72da554db4d35f8b8036762c13403671f6f2903db8557eeba0ff9ef05777da20` |

<details>
<summary>noise.py</summary>

```python
"""Point 1. A cloud of true vector means whose percentile range is known, plus simulation noise of a known share, read by each candidate.
usage: noise.py selftest | noise.py run SLICE OUT.json   (SLICE = V: 30|100|300; one process each)"""
import json, sys
import numpy as np
SHAPES = ("normal", "skew right", "skew left", "t3", "spike and tail", "two groups", "lump left", "lump right")   # the two lumps are the stress shapes
STRESS = ("lump left", "lump right"); SHARES = (0, .05, .1, .2, .3, .5, .8, .9); NOISE = ("normal", "grows with effect", "repeated draws", "skewed"); REPS = (4, 16); N = 4000
def cloud(shape, size, g):
    if shape == "normal": return g.standard_normal(size)
    if shape in ("skew right", "skew left"): x = np.exp(.8 * g.standard_normal(size)); return x if shape == "skew right" else -x
    if shape == "t3": return g.standard_t(3, size)
    if shape == "spike and tail": return np.where(g.random(size) < .8, .05 * g.standard_normal(size), g.standard_normal(size))
    if shape == "two groups": return np.where(g.random(size) < .5, -1., 1.) + .3 * g.standard_normal(size)
    x = (g.random(size) < .04) * 1. + .001 * g.standard_normal(size); return x if shape == "lump right" else -x      # 4% of the vectors far out on one side
REF = {}
def ref(shape):                                                                                                     # the shape's own sd and quantiles, 4 million draws
    if shape not in REF:
        x = cloud(shape, 4_000_000, np.random.default_rng(1)); x -= x.mean(); REF[shape] = (x.std(), np.quantile(x, [.025, .2, .5, .8, .975]))
    return REF[shape]
def draw(shape, V, s, R, kind, n, g):
    """true [n,V]: the cloud, sd 1; mean [n,V]: read from R repetitions; noise [n,V]: the noise variance of each mean, estimated from them; truth [n]: one more draw of the cloud."""
    sd, _ = ref(shape); D = V // 2 if kind == "repeated draws" else V; t = cloud(shape, (n, D), g) / sd; v = np.full((n, D), s / (1 - s))   # s = noise variance / variance of the noisy means
    if kind == "grows with effect": c = (t - t.mean(1, keepdims=True)) ** 2; v = v * (.2 + .8 * c / c.mean(1, keepdims=True))
    e = (g.gamma(4, 1, (n, D)) - 4) / 2 if kind == "skewed" else g.standard_normal((n, D)); m = t + np.sqrt(v) * e; w = v * g.chisquare(R - 1, (n, D)) / (R - 1)
    if D < V: i = g.integers(0, D, (n, V)); t, m, w = (np.take_along_axis(x, i, 1) for x in (t, m, w))
    return t, m, w, cloud(shape, n, g) / sd
Q = lambda x: np.quantile(x, [.025, .975], axis=1)
def methods(m, w, V, R):
    a = m.mean(1); d = m - a[:, None]; b = d.var(1, ddof=1); nv = w.mean(1); keep = np.clip(1 - nv / b, 0, 1); raw = Q(m)
    # upper 97.5% limit of the variance between true means: noise variance taken off a variance ratio's lower limit (Satterthwaite-free, F by simulation of its two chi-squares)
    f = FCUT[V, R]; cons = np.clip(1 - f * nv / b, 0, 1); c = lambda k: a + np.sqrt(k) * (raw - a)
    return {"raw": raw, "variance components": c(keep), "variance components, cautious": c(cons), "normal model": np.stack([a - 1.96 * np.sqrt(keep * b), a + 1.96 * np.sqrt(keep * b)]), "posterior means (control, too narrow)": a + keep * (raw - a)}, nv / b
FCUT = {}
def fcut(V, R, g): FCUT[V, R] = float(np.quantile((g.chisquare(V - 1, 200_000) / (V - 1)) / (g.chisquare(V * (R - 1), 200_000) / (V * (R - 1))), .025))   # b/nv under no true spread
def npmle(m, w, grid=120, steps=300):
    """Kiefer-Wolfowitz maximum likelihood of the cloud by EM on a grid, noise variance pooled; its 2.5 and 97.5 percentiles. One row at a time."""
    out = []
    for x, v in zip(m, w.mean(1)):
        z = np.linspace(x.min(), x.max(), grid); L = np.exp(-(x[:, None] - z) ** 2 / (2 * max(v, 1e-12))); L /= L.max(1, keepdims=True); p = np.full(grid, 1 / grid)
        for _ in range(steps): r = L * p; r /= r.sum(1, keepdims=True); p = r.mean(0)
        c = np.cumsum(p); out.append([z[np.searchsorted(c, .025)], z[min(np.searchsorted(c, .975), grid - 1)]])
    return np.array(out).T
def read(t, r, truth, shape):
    """r (2,n) the range a method reports. The history truth is one more draw of the same cloud, so a change with true dU = 0 has the cloud moved by -truth."""
    _, q = ref(shape); sd = REF[shape][0]; q = q / sd; T = Q(t); W = T[1] - T[0]; lo, hi = r; ok = lambda x: float(np.mean(x))
    return dict(false_pass=ok(lo - truth > 0), false_excluded=ok(hi - truth < 0), pass80=ok(q[3] - q[0] + lo - truth > 0), pass50=ok(q[2] - q[0] + lo - truth > 0), excluded80=ok(hi - truth < q[4] - q[1]), holds_true_range=ok((lo <= T[0] + 1e-9) & (hi >= T[1] - 1e-9)),
                holds_within_5pct=ok((lo <= T[0] + .05 * W) & (hi >= T[1] - .05 * W)), width=float(np.median((hi - lo) / W)))
def run(V, out):
    g = np.random.default_rng([5352, V]); rows = []; [fcut(V, R, g) for R in REPS]
    for shape in SHAPES:
        for kind in NOISE:
            for s in SHARES:
                for R in REPS if s else REPS[:1]:
                    if not s and kind in ("grows with effect", "skewed"): continue
                    t, m, w, truth = draw(shape, V, s, R, kind, N, g); M, sh = methods(m, w, V, R); base = dict(V=V, shape=shape, noise=kind, share=s, reps=R, share_read=np.quantile(sh, [.05, .5, .95]).round(3).tolist())
                    for k, r in M.items(): rows.append(dict(base, method=k, n=N, **read(t, r, truth, shape)))
                    if V == 100 and kind == "normal" and R == 16 and s in (.1, .3, .5, .8): k = 400; rows.append(dict(base, method="maximum likelihood deconvolution", n=k, **read(t[:k], npmle(m[:k], w[:k]), truth[:k], shape)))
    json.dump(rows, open(out, "w"))
if __name__ == "__main__":
    if sys.argv[1] == "selftest":      # an analytic case outside the grid: uniform cloud, no noise; and the noise share comes back
        g = np.random.default_rng(0); x = g.random((4000, 199)); lo, hi = Q(x); u = g.random(4000); print("P(new draw below the 2.5% point), exact (0.025*198+1)/200 =", round((.025 * 198 + 1) / 200, 4), "got", (u < lo).mean(), (u > hi).mean())
        x = g.random((300, 199)) * 12 ** .5; w = np.full(x.shape, .25); m = x + .5 * g.standard_normal(x.shape); fcut(199, 8, g); M, sh = methods(m, w, 199, 8); print("noise share, exact 0.2, got", sh.mean().round(3)); a = Q(x); print("width / true: exact near 1 for the corrected one;", {k: round(float(np.median((r[1] - r[0]) / (a[1] - a[0]))), 3) for k, r in M.items()}, "ML", np.median(np.subtract(*npmle(m[:40], w[:40])[::-1]) / (a[1] - a[0])[:40]).round(3))
    else: run(int(sys.argv[2]), sys.argv[3])
```

</details>

<details>
<summary>read_noise.py</summary>

```python
"""Registered readings of point 1. usage: read_noise.py out/noise_V.json ... ; read_noise.py real out/recover_*.npz"""
import json, sys
import numpy as np
from noise import SHARES, STRESS, Q, methods, fcut
from rule_a import exact
LO = {}
def lo95(p, n):
    k = round(p * n); LO[k, n] = LO[k, n] if (k, n) in LO else exact(k, n)[0]; return LO[k, n]
if sys.argv[1] != "real":
    A = [r for f in sys.argv[1:] for r in json.load(open(f))]; M = list(dict.fromkeys(r["method"] for r in A))
    for k in M:
        R = [r for r in A if r["method"] == k]; std = [r for r in R if r["V"] >= 100 and r["shape"] not in STRESS]; bad = [r for r in std if max(lo95(r["false_pass"], r["n"]), lo95(r["false_excluded"], r["n"])) > .05]; st = [r for r in R if r["V"] >= 100 and r["shape"] in STRESS]
        print("##", k, "| cells", len(std), "too high in", len(bad), "| worst false pass %.3f, false exclusion %.3f" % tuple(max(r[q] for r in std) for q in ("false_pass", "false_excluded")), "| stress shapes, worst %.3f" % max(max(r["false_pass"], r["false_excluded"]) for r in st), "| fails in:", sorted({(r["shape"], r["share"]) for r in bad})[:14])
        for s in SHARES:
            c = [r for r in std if r["share"] == s]
            if c: print("   share %.2f" % s, " ".join(f"{q} {np.mean([r[q] for r in c]):.3f} ({min(r[q] for r in c):.3f}-{max(r[q] for r in c):.3f})" for q in ("false_pass", "false_excluded", "pass80", "pass50", "excluded80", "holds_true_range", "holds_within_5pct", "width")))
    raw = {(r["V"], r["shape"], r["noise"], r["share"], r["reps"]): r for r in A if r["method"] == "raw"}; print("## raw, power lost against no noise (same V and shape; pass80)")
    for s in SHARES[1:]:
        l = [raw[k[0], k[1], "normal", 0, 4]["pass80"] - r["pass80"] for k, r in raw.items() if k[3] == s and k[0] >= 100 and k[1] not in STRESS]; print("   share", s, "mean %.3f, worst %.3f" % (np.mean(l), max(l)))
    print("## raw, by number of vectors, no noise:", {V: ["%.3f" % np.mean([max(r["false_pass"], r["false_excluded"]) for k, r in raw.items() if k[0] == V and k[3] == 0 and k[1] not in STRESS])] for V in sorted({k[0] for k in raw})})
else:
    g = np.random.default_rng(5352); rows = {}
    for f in sys.argv[2:]:
        z = np.load(f)
        for i in range(len(z.files) // 2):
            y, ix = z[f"y{i}"], z[f"ix{i}"]; full = (y.var(1, ddof=1) / 90)[ix].mean() / y.mean(1)[ix].var(ddof=1)
            for b in (3, 8, 15, 30):
                for _ in range(20):
                    p = g.permutation(90); a, r = y[:, p[:b]], y[:, p[b:]]; T = Q(r.mean(1)[ix][None])[:, 0]; W = T[1] - T[0]; fcut(100, b, np.random.default_rng(1)) if (100, b) not in __import__("noise").FCUT else 0
                    m, sh = methods(a.mean(1)[ix][None], (a.var(1, ddof=1) / b)[ix][None], 100, b)
                    for k, q in m.items(): q = q[:, 0]; rows.setdefault((b * 100, k), []).append((sh[0], (q[1] - q[0]) / W, (q[0] - T[0]) / W, (T[1] - q[1]) / W, full))
    for (b, k), v in rows.items(): v = np.array(v); print(b, "lines per vector |", k, "| noise share %.2f (%.2f-%.2f)" % (np.median(v[:, 0]), *np.quantile(v[:, 0], [.1, .9])), "| width / many-line width %.2f" % np.median(v[:, 1]), "| an end inside the many-line range by over 5%% of its width: %.3f" % (v[:, 2:4].max(1) > .05).mean(), "| noise left in the many-line range %.3f" % np.median(v[:, 4]))
```

</details>

<details>
<summary>outcomes.py</summary>

```python
"""Point 2. Every combination of clause outcomes, what the present text gives, and three readings on the stored simulated ledgers.
usage: outcomes.py enumerate | outcomes.py ledgers RAWDIR TRUTH.json [NEW.jsonl ...]"""
import itertools, json, sys
D = .02
# ---- enumeration, calibrated population. U interval above 0 or not; history range against 0 and delta; P, cells: met, missed, or missed with a loss beyond delta confirmed
HR = {"above 0, reaches delta": (1, 0), "above 0, all below delta": (1, 1), "holds 0, reaches delta": (0, 0), "all below delta, not above 0": (0, 1), "none (one vector)": (0, None)}
def present(u, h, p, c):
    """What the text of c50b7bb67 gives: the set of outcomes its sentences support. Empty: no sentence applies."""
    up, below = HR[h]; U = u and up; ok = U and p == "met" and c == "met"
    if ok: return {"PASS"}
    out = set()
    if not U and p == "met" and c == "met": out.add("INCONCLUSIVE" if below == 0 else "FAIL" if below else "none named")     # 'short only on rule 1's U'
    else: out |= {"FAIL", "INCONCLUSIVE"} if "loss" not in (p, c) and not below else {"FAIL"}                                # 'any clause fails' against 'too small to detect': both sentences fit
    return out
def proposed(u, h, p, c):
    up, below = HR[h]
    return "PASS" if u and up and p == c == "met" else "FAIL" if below or "loss" in (p, c) else "INCONCLUSIVE"
def enumerate_():
    n = {}; rows = []
    for u, h, p, c in itertools.product((1, 0), HR, ("met", "missed", "loss"), ("met", "missed", "loss")):
        if HR[h][0] and not u: continue                       # the mean's interval lies inside a range that is above 0
        a = "/".join(sorted(present(u, h, p, c))); b = proposed(u, h, p, c); rows.append((u, h, p, c, a, b)); n[a, b] = n.get((a, b), 0) + 1
    [print(r) for r in rows]; print(len(rows), "combinations, calibrated population"); [print(k, v) for k, v in n.items()]
    for route in ("paired cases", "exception"):                 # no range: the cases' or cells' own interval decides. In the exception, 'reaches' may hold in one cell and not in another
        m = {}
        for u, p, c in itertools.product(("improves", "does not, reaches delta", "does not, all below delta") + (("does not, some cells reach delta, others are below",) if route == "exception" else ()), ("met", "missed", "loss"), ("met", "missed", "loss")):
            ok = p == c == "met"; below = "all below" in u; a = "PASS" if u == "improves" and ok else "FAIL" if below or "loss" in (p, c) else "FAIL/INCONCLUSIVE" if not ok or "others" in u else "INCONCLUSIVE"; b = "PASS" if u == "improves" and ok else "FAIL" if below or "loss" in (p, c) else "INCONCLUSIVE"; m[a, b] = m.get((a, b), 0) + 1
        print(route, sum(m.values()), "combinations", m)
# ---- ledgers
def parts(r, c=2):
    p = [[r["pop"][k][c][j] for k in range(3)] for j in (0, 1)]; h = r["history"]; H = [(h[0][c][j], h[4][c][j]) for j in (0, 1)]; C = [[[x[k][c][j] for k in range(3)] for j in (0, 1)] for x in r["cells"]]
    miss = [x for g in C for x in g if x[1] < -D]
    return dict(U=p[0][1] > 0 and H[0][0] > 0, P=p[1][0] >= 0 and p[1][1] >= -D, cells=not miss, below=H[0][1] < D, reach=H[0][1] >= D, loss_pop=p[0][2] < -D or p[1][2] < -D, loss_pop_range=H[0][1] < -D or H[1][1] < -D, loss_cell=any(x[2] < -D for g in C for x in g),
                tight=(not (p[1][0] >= 0 and p[1][1] >= -D) and (p[1][2] - p[1][1]) / 2 <= D) or any((x[2] - x[1]) / 2 <= D for x in miss), gate=r["gate"] >= .5)
def readings(q):
    ok = q["U"] and q["P"] and q["cells"]; f = lambda bad: "INCONCLUSIVE" if not q["gate"] else "PASS" if ok else "FAIL" if bad else "INCONCLUSIVE"; other = not (q["P"] and q["cells"])
    return {"evidence against (proposed)": f(q["below"] or q["loss_pop"] or q["loss_cell"]), "any other clause missed is FAIL": f(q["below"] or other), "missed with a half-width within delta is FAIL": f(q["below"] or q["tight"]), "range below delta only": f(q["below"]),
            "proposed, population loss by its range": f(q["below"] or q["loss_pop_range"] or q["loss_cell"])}
def ledgers(raw, truth, new):
    sys.path.insert(0, raw + "/src"); from rule_a import exact
    T = json.load(open(truth)); files = [f"{raw}/out/{w}.jsonl" for w in ("E14null", "H14null", "H56null", "E14delta", "H14delta", "H56delta")] + new
    for f in files:
        R = [json.loads(l) for l in open(f)]; name = f.split("/")[-1][:-6]; t = T[("E" if name[0] == "E" else "H") + ("null" if "null" in name else "delta" if "delta" in name else name[3:])]; n = len(R); print("##", name, n, "ledgers,", R[0]["lines"], "lines")
        W = [t[r["k"] % len(t)] for r in R]; harm = [min(min(a) for a in w["cells"]) < -D for w in W]; dead = [w["pop"][0] < D - .003 for w in W]; Z = [readings(parts(r)) for r in R]; print("   ledgers whose world truly has a cell loss beyond delta:", sum(harm))
        for k in Z[0]:
            v = [z[k] for z in Z]; e = lambda a, b: f"{a}/{b} = {a / b:.3f} [{exact(a, b)[0]:.3f}, {exact(a, b)[1]:.3f}]" if b else "-"
            print("  ", k, "|", *(f"{x} {v.count(x) / n:.3f}" for x in ("PASS", "FAIL", "INCONCLUSIVE")), "| FAIL where the true gain is delta or more and no true loss passes delta:", e(sum(x == "FAIL" and not h and not d for x, h, d in zip(v, harm, dead)), sum(not h and not d for h, d in zip(harm, dead))))
if __name__ == "__main__": enumerate_() if sys.argv[1] == "enumerate" else ledgers(sys.argv[2], sys.argv[3], sys.argv[4:])
```

</details>

<details>
<summary>real.py</summary>

```python
"""The real simulator of the stored ledgers (copied to w2/scripts or w3/scripts under the work directory, whose code it imports).
real.py truth SHARD OUT       true dU, dP of each world, whole population and 18 cells, on the world's own vector, 20,000 lines each
real.py recover FIRST LAST OUT   point 1 on real clouds: stored ledger k's vectors again, 9,000 lines each in blocks of 100, to hold small budgets against the many-line range
real.py new WORLD FIRST LAST OUT  more ledgers, worlds 'big' and 'bad' of the second attempt (w2 only)"""
import json, os, sys
import numpy as np
from world_sim import *
if __name__ == "__main__":
    a = sys.argv; H = "/w3/" in os.getcwd()
    if a[1] == "truth":
        out = {}
        for name in (("null", "delta") if H else ("null", "delta", "big", "bad")):
            n = len(np.load(f"../out/worlds_{name}.npz")["vec"]) if H else 1; out[("H" if H else "E") + name] = [dict(k=k, pop=mean(world(name, k), 77_000_000 + k, 60000)[2].tolist(), cells=[mean(world(name, k), 78_000_000 + 100 * k + c, 20000, *CELLS[c])[2].tolist() for c in range(18)]) for k in range(n) if k % 2 == int(a[2])]
        json.dump(out, open(a[3], "w"))
    elif a[1] == "recover":
        em = train(); res = []
        for k in range(int(a[2]), int(a[3])):
            name = "null"; obs = ledgers(world(name, k), 1, pool(1, BASE_SEED + k, S[0]), *S)[0]; vec, ess = posterior(obs, em, BASE_SEED + k, out=V); u, ix = np.unique(vec, axis=0, return_inverse=True); Ts, sed, pobs, ncum, kcum, psi, h, v = st
            y = []
            for i, t in enumerate(u): o, _ = compare(t, 9000, 88_000_000 + 1000 * k + i, Ts, sed, pobs, ncum, kcum, psi, h, v, CS, np.nan, 1.0); y.append((o[:, 3, 0] - o[:, 0, 0]).reshape(90, 100).mean(1))
            res.append((np.array(y), ix.ravel()))
        np.savez(a[4], **{f"y{i}": r[0] for i, r in enumerate(res)}, **{f"ix{i}": r[1] for i, r in enumerate(res)})
    else:
        em = train()
        with open(a[5], "a") as f:
            for k in range(int(a[3]), int(a[4])): f.write(json.dumps(one(a[2], k, em)) + "\n"); f.flush()
```

</details>

`rule_a.py` 与[误判率模拟](rule-a-false-pass-simulation-20261225.zh.md)的相同。

## 8. 第二处的第二轮（看过第一轮存下的账本之后写定，新账本一份都没有算）

**第一轮：提议没有过事先定的线。** 真实 ΔU = δ 且没有一格真实损失超过 δ 时，提议仍判 FAIL：E14 0.120 [0.073, 0.183]，H14 0.171 [0.114, 0.242]，H56 0.226 [0.161, 0.303]，要求上端 ≤ 0.10。原因与条款 1 当初的问题相同：格子的损失用蒙特卡洛区间"确认"，这个区间看不见历史把参数定得多松。只看 ΔU 范围低于 δ 时是 0.013、0.027、0.055。"bad" 与 "big" 两组写本节时还没有看。

不从看过的数据里换一个读法，用新账本再试一次：

- **甲**：损失也按各向量均值的 2.5%–97.5% 范围确认（总体与各格，ΔU 与 ΔP），范围整体低于 −δ 才算；其余同提议。格子的逐向量值以前没有存，只能重算。
- **乙**：只有 ΔU 的历史范围整体低于 δ 才是 FAIL，不看损失。
- 每个向量在每格只有 100 条线，范围因噪声偏宽；按第一处的结果只会更难确认，不会更松。
- **账本**：新种子（编号从 1000 起），E14δ、H14δ、H56δ 各 100 份，E14 "bad" 60 份。模拟器、向量个数、线数与存下的相同。

**事先定的线**：误称排除（同第 5 节）三组合计的 95% 上端 ≤ 10%，且没有一组的下端 > 5%；另外 "bad" 里判 FAIL 的比例 95% 下端 > 10%，说明它认得出坏改动。甲达到就用甲；甲没有达到、乙达到前一条就用乙；都没有达到，第二处就不提议正文，照实写。

**预测**：甲合计约 0.04，"bad" 里约 0.5；乙合计约 0.03。

`scripts/round2.py`，SHA-256 `1579bd50370a4fb251d45f632e8b8943abf7fd1c407873d928e9cbfe1bc4a774`。

<details>
<summary>round2.py</summary>

```python
"""Round 2 of point 2: fresh ledgers with the range over vectors kept for every cell too. In w2/scripts or w3/scripts: round2.py run WORLD FIRST LAST OUT ; anywhere: round2.py read TRUTH.json OUT..."""
import json, sys
import numpy as np
D = .02
def run(name, a, b, out):
    from world_sim import world, mean, train, ledgers, posterior, pool, fits, ci, S, BASE_SEED, V, NL, NC, CELLS
    em = train()
    with open(out, "a") as f:
        for k in range(a, b):
            obs = ledgers(world(name, k), 1, pool(1, BASE_SEED + k, S[0]), *S)[0]; vec, ess = posterior(obs, em, BASE_SEED + k, out=V); r = 20000 * (k + 1); gate = float(np.mean([fits(v, obs, S)[0] >= .05 for v in vec[::5]]))
            X = [np.array([mean(v, r + i, NL)[2] for i, v in enumerate(vec)])] + [np.array([mean(v, r + 1000 * (c + 1) + i, NC, *CELLS[c])[2] for i, v in enumerate(vec)]) for c in range(len(CELLS))]     # full compliance only
            f.write(json.dumps(dict(world=name, k=k, lines=len(S[0]), gate=gate, ci=[np.array(ci(x)).tolist() for x in X], range=[np.quantile(x, [.025, .975], axis=0).tolist() for x in X])) + "\n"); f.flush()   # [0] population, then 18 cells; ci (m,lo,hi) x (U,P)
def verdicts(r):
    c, q = np.array(r["ci"]), np.array(r["range"]); ok = c[0, 1, 0] > 0 and q[0, 0, 0] > 0 and c[0, 0, 1] >= 0 and c[0, 1, 1] >= -D and (c[1:, 1] >= -D).all(); below = q[0, 1, 0] < D
    f = lambda bad: "INCONCLUSIVE" if r["gate"] < .5 else "PASS" if ok else "FAIL" if bad else "INCONCLUSIVE"
    return {"A: losses by the range over vectors": f(below or (q[:, 1] < -D).any()), "B: range of U below delta only": f(below), "round 1's: losses by the interval": f(below or (c[:, 2] < -D).any())}
if __name__ == "__main__":
    if sys.argv[1] == "run": run(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]); sys.exit()
    sys.path.insert(0, "/tmp/rule-a-gaps-5352-20261225/scripts"); from rule_a import exact
    T = json.load(open(sys.argv[2])); pool_ = {}; e = lambda a, b: f"{a}/{b} = {a / b:.3f} [{exact(a, b)[0]:.3f}, {exact(a, b)[1]:.3f}]"
    for f in sys.argv[3:]:
        n = f.split("/")[-1].split(".")[0]; R = [json.loads(l) for l in open(f)]; t = T[n[0] + n[3:]]; H = [min(min(a) for a in t[r["k"] % len(t)]["cells"]) < -D for r in R]; Z = [verdicts(r) for r in R]; print("##", n, len(R), "lines", R[0]["lines"], "worlds with a true cell loss beyond delta", sum(H))
        for k in Z[0]:
            v = [z[k] for z in Z]; print("  ", k, "|", " ".join(f"{w} {e(v.count(w), len(v))}" for w in ("PASS", "FAIL", "INCONCLUSIVE")))
            if "delta" in n: g = [x == "FAIL" for x, h in zip(v, H) if not h]; pool_.setdefault(k, []).extend(g); print("      false FAIL", e(sum(g), len(g)))
    for k, g in pool_.items(): print("pooled false FAIL |", k, "|", e(sum(g), len(g)))
```

</details>
