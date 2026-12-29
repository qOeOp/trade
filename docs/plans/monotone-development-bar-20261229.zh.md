# 开发期门槛会因为重跑相似变体而降低：预登记（#6584，2026-12-29）

状态：**第一次按登记停下，INCONCLUSIVE，没有比较（第 8 节）；第二次也按登记停下，INCONCLUSIVE，没有比较（第 10 节）。产品不改，#6584 保持打开。** 第 1–6 节、第 9 节是两次的预登记，提交后没有改。变更类别 S3（多重检验的计数与紧缩夏普），按[规则 A](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 判。只做实验，不改产品；采用还要所有者同意。
关联 [#6584](https://github.com/qOeOp/trade/issues/6584)、[#6585](https://github.com/qOeOp/trade/issues/6585)、[#6378](https://github.com/qOeOp/trade/issues/6378)、[#5352](https://github.com/qOeOp/trade/issues/5352)。
所有者：「你的任务是想办法处理issue并关闭 不能因为麻烦或者有其他阻塞就直接不尝试」。

## 1. 问题

[收盘规则](sharpe-closing-rule-20261220.zh.md)的理由是「试得越多门槛越高」。产品的开发期门槛等于 √V × f(N)：V 是全部运行的夏普方差，N 是有效试验数（`report/correlation.py`、`report/testing.py`）。围着一个运行补跑相似的变体，V 和 N 都变小，门槛下降，原来没过的同一个运行就过了。

**账本里发生过。** 用产品自己的函数，按登记次序重算存档的 6 条线（v0.4 的 1 条、v0.8 的 5 条，210 个运行；只读开发期收益，`ledger_bar.py`；只算线自己已通过的研究运行：没有算别的线的重叠运行，没有去掉失去经济证据的运行，试验数也不含没通过的研究运行，所以不等于产品当时的读数）：

| 线 | 运行 | 登记后门槛下降的次数 | 最高门槛 | 最后门槛 | 跑完时没过、最后变成过的运行 |
|---|---|---|---|---|---|
| dow-theory-btc-eth | 44 | 14 / 27 | 0.115 | 0.085 | 0 |
| liq-funding-dislocation | 72 | 36 / 55 | **1.922** | **0.787** | **8** |
| cs-funding-carry | 17 | 6 / 16 | 0.581 | 0.485 | 0 |
| cs-vol-managed-momentum | 17 | 8 / 17 | 0.595 | 0.513 | 0 |
| cs-ctrend-ranker | 19 | 5 / 18 | 0.790 | 0.716 | 0 |
| cs-funding-carry-v08 | 41 | 3 / 22 | 0.237 | 0.237 | 0 |

门槛常降，多数降得很少，一条线降了一大半。

## 2. 三组做法

| 组 | 门槛 |
|---|---|
| `cur` | 产品现在的：全部运行 |
| `ratchet`（issue 提的） | 同一公式，但不低于这条线此前任何一次登记之后的值 |
| `leaders`（只报告） | 同一公式，只算"不相似"的运行：按次序，与此前任一已算的运行日收益相关 ≥ 0.9 的，不算新的一次试验；已算的不足两个时用 `cur` |

- `leaders` 直接去掉原因：相似变体既不增加试验数，也不压低方差。文献里的同类做法是先把相似的试验聚成类，再数有效的独立试验（[López de Prado 与 Lewis 2019](https://doi.org/10.1080/14697688.2019.1622311)，只核对了摘要；类间方差怎样进入公式没有核对原文）。
- **0.9 怎么定的**：先在那 6 条线的开发期收益上看过 0.8、0.9、0.95 三个值，再选中间一个；调参网格内部的平均相关中位约 0.94，不同规则之间 0.36–0.73。0.9 时 liq-funding-dislocation 的最后门槛是 2.06（没有塌），其余 5 条与 `cur` 相差 0.05–0.13。模拟里没有试过别的值。
- **只判 `ratchet`，s = 1**；`leaders` 用同样的读数报告，写明"若判会是什么"，不进判决，也不能据此采用。
- **第三次尝试，j = 3。** 算过差别的有两次：[2026-12-13 的有效试验数实验](research-process-experiments-20261213.zh.md)（按相似度 0.7 聚类、原始计数、有效秩，对当时的公式；门槛 0.95，目标不同，只换 N 不换 V），和 issue 的审计（`ratchet` 误过 17 对 17，原始计数 5）。第一次问的不完全是同一件事，从严计入。水平 a = 5% ÷ 1 ÷ 4 = 1.25%，要 400 个不同向量，现有 470 个；两个设定都判就要 800 个，所以只判一个。

## 3. 模型、总体与格子

- `bar_sim.py` 由 `mkbar.py` 从 [#6235 第二次实验](closing-candidates-experiment-20261224.zh.md)的 `grid_sim.py`（sha256 `c9420b6c…`，配 `ready_sim.py` `44910056…`、`euler_sim.py` `80ac5b18…`）生成；抽取、曲面、改规则的过程一字不改，只换门槛（`cur` 与 `grid_sim.walk` 逐位相同，已核对）。三组用同一串随机数。
- **邻点网格在里面**：每个过了门槛的新最好者立刻跑一圈 6 个邻点，计入线的运行数，成立才在它上面继续改。门槛变高的组因此少跑邻点、多改规则，这也是效果的一部分。
- **关线照产品**：至少两个运行时，每个运行看自己的开发期门槛（门槛为 0 时夏普 ≥ 0 就过）、否决年和留出期门槛，不要求平台（[#6449 第三次](plateau-any-registration-20261227.zh.md)查明）；过关者里推荐开发期夏普最高的。留出期之前的搜索按 0 算。
- 总体：470 个校准向量 × 上面 6 条线 × 每处 300 条线，每组约 85 万条。32 个格子（真实夏普 0 / 0.8 / 1.3 / 2.0 × 延续 0.3 / 0.9 × 波动 × 改动 20 / 40 次），每格 20,000 条。种子 202612296。
- 收益草图从 24 维加到 640 维，约等于最短一条线的共同天数，让 `leaders` 的 0.9 读得和产品一样准；平均平方相关本来就按维数修正过。

**先验收，不过就是 INCONCLUSIVE，不看比较：**

1. `known`：旧实验的"今天"和 `save` 在这 6 条线上重跑，U、P 在公布值 0.0602、0.0638 的 1/1.5 到 1.5 倍之内，且 `save` 的 ΔU < 0。（#6449 已在这 6 条线上过了一次，这里主要查加宽的草图没有改变它。）
2. `fall`：校准过程里门槛也要像账本那样下降。两个读数，"最后门槛 ÷ 最高门槛"和"跑完时没过、最后变成过的运行占比"，各取 6 条线的平均；两边都按同一次序、逐条规则读（与第 1 节按登记读的数不同）。账本值要落在模拟账本的中间 95% 之内（每个向量 40 个账本）；模拟的第一个读数中位 ≤ 0.95；第二个读数的模拟均值 ≥ 账本值的一半。账本的第二个读数几乎全来自一条线，所以这一条很松。"不相似的运行占比"只报告。
3. 比较时 `cur` 自己也要有这个缺陷：总体里变成过的运行占比 ≥ 账本值的一半，且至少 16 个格子 ≥ 0.5%。

前两条写进文件，不过时 `judge` 拒绝运行；它也拒绝不完整的向量、格子或抽取数。

## 4. 判决

规则 A 原文，L = 0.02，w = 0.02，P 的联合下端按 j = 3 取 0.95 分位。`judge` 打印三条、范围、噪声占比、每个估计为负的格子。能测到的增益 g 预期约 0.03，判决用这个数（旧实验在同一总体上，各向量均值的标准差约 0.013）。格子的标准误约 0.003。

- PASS：另开草稿 PR 改产品，等所有者同意。不 PASS：产品不改，结果照记。**FAIL 只说明按 U 和 P 这个改法不划算，不说明缺陷无害，也不关闭 #6584。**INCONCLUSIVE：写明再试需要多大。
- 只报告、不判：没有真策略的线过开发期门槛的比例，有真策略（夏普 ≥ 1）的线仍有真策略过门槛的比例，变成过的运行数；`direct` 在日收益上重做 issue 自己的例子（12 个不相干的想法，再把最好的重调 0 / 8 / 16 次；另做真实夏普 1 与 1.5 的）。

## 5. 预测（看结果之前）

两组多半让门槛变高。误过减少，但留出期门槛本来就挡住大部分误过，所以 U 的好处很小；真策略被多挡掉一些，P 略降。预计不 PASS：`ratchet` 的 ΔU 约 −0.005，`leaders` 接近 0。把握约七成。

## 6. 局限（事先写明）

- 只用原来 14 条线里的 6 条。模型只有一条线自己的运行；别的线补跑相似变体（#6585）没有模拟。
- U 与 P 只看关线的推荐。门槛还用于"可以关线"的提示和 Live 的研究检查，误过在那里的代价不在 U 里。
- `ratchet` 与次序有关：早期只有两三个运行时方差读得很不准，偶然的高值会一直留着。这是候选规则本身的性质，照原样测。
- 有真策略的线，"真"按样本外夏普算，开发期的假象由模型的 bF、延续程度给出。

## 7. 脚本

没有在校准向量或格子上跑过比较；看过的组间差别只有第 1、2 节里那 6 条线的门槛本身。第一版的冒烟在一个编造的参数上打印过三组的平均门槛、U 与 P（100 条线），独立评审前；现在的冒烟只打印正确性。独立评审后改了：门槛为 0 时照产品放行、j、判决用的 g、草图宽度、第 2 条验收、输入检查。sha256：mkbar.py `f92c2c5a53cee50c44395850338ca79e3e0ac4ea702d7f4f9675d045ef0de258`；bar_sim.py `24d1d012fad520b1bb24abd8f64f1d4c9534d1985453a3ef72d3174416160d68`；ledger_bar.py `79a12e44da27426f1fd4d324cc661eb789e5591bed1e2a2cd1c31ff282afc460`；measure_c.py 由下面的 mk 文件从 measure.py `0b2f98bd…`（[原文](https://github.com/qOeOp/trade/blob/cf81de075102a1ac3a1217522583ed8bafa1228b/docs/plans/plateau-any-registration-20261227.zh.md)）；向量 vectors.npz `316f33516fb048a16b89bddbda20289a27e645200b6ac056138c2b20b42d6331`。

## 8. 第一次的结果：INCONCLUSIVE，没有比较

`known` 过了（U 0.0593、P 0.0616、`save` ΔU −0.0271）；**`fall` 没过**，按登记停下，`ratchet` 与 `cur` 的 U、P 差没有算过。

| 6 条线的平均 | 账本 | 模拟账本中位（中间 95%） |
|---|---|---|
| 最后门槛 ÷ 最高门槛 | 0.802 | 0.984（0.934–1.000） |
| 跑完时没过、最后变成过的运行 | 1.6% | 0（0–0.8%） |
| 不相似的运行占比（只报告） | 47% | 90%（89%–90%） |

**原因**：旧模型里每次改规则都一样大，子规则与父规则的相关约 0.86，几乎每个运行都算"不相似"；账本里各线父子相关的中位是 0.85–1.00，多半是小改。没有相似变体，门槛就不会塌。

## 9. 第二次的预登记（拟合与比较之前提交，之后不改）

- **模型只加一件事**：改规则分大小两种。占比 `ps`（0–1）的是小改，效果、新误差、在曲面上的移动都是大改的 `es` 倍（0.02–0.6）。`ps = 0` 就是旧模型。依据是账本里父子规则的相关，和一次只看 `cur` 的试探（6 个旧向量、8 组 `ps`、`es`：小改占四到七成时"不相似占比"落到账本附近，门槛开始下降）。
- **重新拟合**：原来的 18 项读数，加上第 8 节的三项，共 21 项，全部落在模拟账本中间 95% 之内才接受；两次独立重读都要成立。只用这 6 条线（其中 4 条有留出期读数），所以比 14 条线的校准松，范围会更宽。留出期收益取自 v0.4 与 v0.8 的存档副本，只看汇总读数，只用于校准。
- **第四次尝试，j = 4，s = 1**：第一次停在一个与结果有关的读数上，从严计入。水平 5% ÷ 8 = 0.625%，P 的联合下端取 0.975 分位，**要至少 800 个不同向量；拟合停不下来或不足 800 个，就是 INCONCLUSIVE，不比较**。
- 三组门槛、关线、条数、格子、判决规则、只报告的读数都同第一次；格子的中心用新向量的中位数。`known` 与 `fall` 不再用：模型变了，`fall` 已在拟合里。新种子 202612297（拟合）、202612298（比较）。
- 若两组在总体上从不给出不同推荐，记 INCONCLUSIVE，格子照报，交所有者。
- **预测**：不 PASS，把握约七成；ΔU 在 −0.01 至 +0.01 之间。
- FAIL 的含义同第 4 节。再一次 INCONCLUSIVE 时，写明还缺什么；这 6 条线上不再试第五次（要 1,600 个向量）。

脚本：grid2_sim.py `6133fe0b9e6c3f3591b0f9ee2c53f1bc18e6810c1b46ecccea60d267a979b8e1`、bar2_sim.py `684798bd94192244ab094e19811edf7fa78f3f781ebf58848dc2f0d283aeee42` 由 mk2.py（用到 small.py）从 grid_sim.py 与 bar_sim.py 生成；历史数据由 measure_h.py `2aed0d294d3fee86edc5a3f2c0d6dd083580e81d3f852ea4796e1d1a14ddc386` 量得，它是[旧的 measure.py](https://github.com/qOeOp/trade/blob/0f2ec4f28/docs/plans/euler-grid-rule-a-second-attempt-20261223.zh.md) 加上每条线的相关矩阵，并跳过没有波动的运行（改动见下面的 measure_h.diff）；history.json `3e44c49f82032c547e15cc3f83a13503d4c19959db3f7bed12699447d93f8947`、cross.json `13987ad0cec143ada637854652b82b0ac8416171d2a7a7acb138e80c1c5f5b4e`，由 extract_h.sh 导出的数据算得。独立评审后改了：账本的 gate_raises 改用运行自己的相关矩阵（与模拟一致），上一条的写法。拟合开始后不放宽任何一项读数。

<details><summary>mkbar.py</summary>

```python
"""bar_sim.py from grid_sim.py's walk: the same lines, draws and surface; only which development bar the line meets differs."""
t=open('grid_sim.py').read(); w=t[t.index('def walk('):t.index('def job(')]
def r(a,b,n=1):
    global w
    assert w.count(a)==n,(a,w.count(a)); w=w.replace(a,b)
r('def walk(st, p, R, key, each, plan=None, step=.5):','def walk(st, p, R, key, mode, step=.5):\n    each, plan = True, None')
r('One line\'s research. each: today\'s rule','One line\'s research (grid_sim.walk with each = True: today\'s rule) under the bar `mode`. each: today\'s rule')
r('used, ns, on, did, mid =','bar, lead, lrun, own = np.zeros(R), np.zeros((R, X), bool), np.zeros((R, 4)), np.zeros((R, X)); used, ns, on, did, mid =')
r('np.stack([np.full(len(s), K), rd[..., 0].sum(1), (rd[..., 0] ** 2).sum(1), 2 * c.sum((1, 2)) - own], 1); return rd[..., 0]',
  'np.stack([np.full(len(s), K), rd[..., 0].sum(1), (rd[..., 0] ** 2).sum(1), 2 * c.sum((1, 2)) - o_, ], 1); settle(s, slots, rd[..., 0]); return rd[..., 0]')
r('own = np.take_along_axis(','o_ = np.take_along_axis(')
r('    def gate(): return Q.gate_of(*run.T)\n','''    def settle(s, slots, x):
        """The bar after one registration: cur, on all runs; ratchet, never below an earlier one; leaders, on the runs unlike every earlier leader."""
        now = Q.gate_of(*run[s].T)
        if mode == "ratchet": now = np.maximum(bar[s], now)
        if mode == "leaders":
            c = zz[s[:, None], slots] @ zz[s].transpose(0, 2, 1)
            for j in range(slots.shape[1]):
                a = lead[s]; new = ~(a & (c[:, j] >= SAME)).any(1); q = s[new]; v = x[new, j]
                lrun[q] += np.stack([np.ones(len(q)), v, v ** 2, 1 + 2 * (a[new] * c[new, j] ** 2).sum(1)], 1); lead[q, slots[new, j]] = True
            now = np.where(lrun[s, 0] >= 2, Q.gate_of(*lrun[s].T), now)
        bar[s] = now; own[s[:, None], slots] = now[:, None]

    def gate(): return bar.copy()
''')
r('out.update(changes=did.sum(1), grids=mid, spike=spike, after=np.maximum(after, 0), lost=go); return out, did','out.update(bar=bar, own=own, grids=mid, leads=lrun[:, 0]); return out')
head='''"""#6584: which development bar a line meets. Three processes on the calibrated model of grid_sim (its lines, draws and surface unchanged).
  cur      the product's: the deflated Sharpe's bar from all the line's runs (their variance, their participation ratio)
  ratchet  the same, never below its value after an earlier registration of the line
  leaders  the same formula on the leaders only: a run that correlates SAME or more with an earlier leader is no new trial (with
           fewer than two leaders, cur)
The line runs neighbourhoods around each new best that passes its bar, as the plateau rule asks. Closing is the product's: each run's own
development bar, veto years and holdout, no plateau.
ratchet is judged; leaders is reported only.
usage: bar_sim.py run W STAGE PART PARTS OUT  (STAGE population | cells | known);  bar_sim.py calibrated W KNOWN...;  bar_sim.py judge W OUT...;  bar_sim.py direct"""
import json, math, os, sys
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1"); os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
import numpy as np, euler_sim as S, ready_sim as Q, grid_sim as G
from grid_sim import star, change, surface, points, SD, STARS, TRIES, NB
SEED = 202612296; MODES = ("cur", "ratchet", "leaders"); SETTINGS = 1; SAME = .9; PER, CELL, CHUNK = 300, 20000, 100; L_, W_, G_ = .02, .02, .03; ATTEMPT = 3
COLS = ["U", "P", "rec", "rec_true<=0", "runs", "bar", "noise_line", "noise_line_passes_dev", "edge_line", "edge_line_passes_dev", "turned", "leaders", "stars"]
S.S = 640           # a return sketch as wide as the shortest line's common days, not the calibration's 24: a run's correlation with a leader is read as sharply as the product would; the mean squared one is unbiased at any width


'''
tail='''def closing(L):
    """The product's closing test: highest development Sharpe among the runs that pass their own bar, every veto year and the holdout."""
    n = L["act"].sum(1).astype(float); f = L["act"].astype(float); mu = (L["hold"] * f).sum(1) / n; hv = (((L["hold"] - mu[:, None]) ** 2) * f).sum(1) / np.maximum(n - 1, 1)
    dev = L["act"] & (L["dev"] >= L["bar"][:, None]) & (n >= 2)[:, None]; ok = dev & L["veto"] & (L["hold"] >= Q.floor(hv, n)[:, None])
    return np.where(ok.any(1), np.where(ok, L["dev"], -np.inf).argmax(1), -1), dev


def job(st, p, R, key):
    """[modes, R, COLS]. noise_line: no run of the line has a true Sharpe above 0; edge_line: one has at least 1, and it is one of those that passes."""
    out = []
    for m in MODES:
        L = walk(st, p, R, key, m); k, dev = closing(L); u, q, t = Q.value(L, k); a = L["act"]; no = ~(a & (L["oos"] > 0)).any(1); good = a & (L["oos"] >= 1); yes = good.any(1)
        turned = (a & (L["dev"] < L["own"]) & (L["dev"] >= L["bar"][:, None])).sum(1)
        out.append(np.stack([u, q, k >= 0, (k >= 0) & (t <= 0), a.sum(1), L["bar"], no, no & dev.any(1), yes, (good & dev).any(1), turned, L["leads"], L["grids"]], 1))
    return np.stack(out).astype("f4")


def setup(W):
    H = S.load(W); rho = float(np.mean([e["rho"] for l in H for e in l["episodes"] if len(e["x"]) > 1 and not e["flat"] and e["rho"] is not None])); A = np.load(f"{W}/vectors.npz")["accepted"]; return H, A, [S.params(v, H, rho) for v in A]


def fallen(dev, c, ends, width):
    """[R, 3] of each line read after each rule: its last bar over its highest one (1 without a bar), the share of its runs below the bar when run but not
    at the end, and leaders over runs. c: the runs' correlations; width: the days, or sketch numbers, behind each."""
    R, T = dev.shape; b = np.zeros((R, len(ends))); keep, S.S = S.S, width; c2 = c ** 2
    for j, e in enumerate(ends): f = slice(0, e + 1); b[:, j] = Q.gate_of(np.full(R, e + 1.), dev[:, f].sum(1), (dev[:, f] ** 2).sum(1), c2[:, f, f].sum((1, 2)))
    S.S = keep; at = np.searchsorted(ends, np.arange(T)); top = b.max(1); lead = np.zeros((R, T), bool)
    for i in range(T): lead[:, i] = ~(lead & (c[:, i] >= SAME)).any(1)
    return np.stack([np.where(top > 0, b[:, -1] / np.maximum(top, 1e-9), 1), ((dev < b[:, at]) & (dev >= b[:, -1:])).mean(1), lead.mean(1)], 1)


def calibrated(W, known):
    """The two gates before the comparison -> W/gates.json. fall: does the calibrated process let the bar fall as the ledger's six lines did, both read in
    the same order, rule by rule? known: grid_sim's own arms on these lines against their published readings."""
    H, A, ps = setup(W); ends = lambda l: np.cumsum([len(e["x"]) for e in l["episodes"]]) - 1; y = []
    obs = np.array([fallen(np.array([[v for e in l["episodes"] for v in e["dev"]]]), np.array(l["c"])[None], ends(l), l["days"])[0] for l in H]); print("ledger, line by line", obs.round(3).tolist()); obs = obs.mean(0)
    for i, p in enumerate(ps):
        z = []
        for j, l in enumerate(H):
            read, _, sk, _ = G.sim(l, p, 40, np.random.default_rng([SEED, 5, i, j])); v = sk - sk.mean(2, keepdims=True); v /= np.linalg.norm(v, axis=2, keepdims=True); z.append(fallen(read[..., 0], v @ v.transpose(0, 2, 1), ends(l), S.S))
        y.append(np.mean(z, 0))
    y = np.concatenate(y); lo, m, hi = np.quantile(y, [.025, .5, .975], 0); inside = (lo <= obs) & (obs <= hi)
    for k, n in enumerate(("last bar over highest", "runs turned into passes", "leaders over runs (reported)")): print(n, "ledger %.3f simulated %.3f [%.3f, %.3f] mean %.3f" % (obs[k], m[k], lo[k], hi[k], y[:, k].mean()), "inside" if inside[k] else "OUTSIDE")
    fall = bool(inside[:2].all() and m[0] <= .95 and y[:, 1].mean() >= obs[1] / 2)
    x = np.concatenate([np.load(f)["x"] for f in known]).mean(0); U, P, save = x[0, 3], x[0, 5], x[0, 0]; print("known: U %.4f P %.4f save dU %+.4f" % (U, P, save)); old = bool(1 / 1.5 <= U / .0602 <= 1.5 and 1 / 1.5 <= P / .0638 <= 1.5 and save < 0)
    json.dump(dict(fall=fall, known=old, turned=float(obs[1])), open(f"{W}/gates.json", "w")); print("gates: fall", fall, "known", old)


def main():
    cmd = sys.argv[1]
    if cmd == "calibrated": return calibrated(sys.argv[2], sys.argv[3:])
    if cmd == "direct": return direct()
    if cmd == "judge": return judge(sys.argv[2], sys.argv[3:])
    W, stage, part, parts, out = sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]; H, A, ps = setup(W)
    if stage == "known":        # grid_sim's own arms on these lines, against the published readings, with this sketch
        x = [G.job((l, p, 12, [SEED, 3, i, j], 0, "ledger")).mean(1) for i, p in enumerate(ps) if i % parts == part for j, l in enumerate(H)]; np.savez(out, x=np.array(x)); return
    if stage == "population":
        ix = [i for i in range(len(ps)) if i % parts == part]; x = np.stack([np.stack([np.concatenate([job(l, ps[i], CHUNK, [SEED, 1, i, j, b]) for b in range(PER // CHUNK)], 1) for j, l in enumerate(H)]) for i in ix]); np.savez_compressed(out, x=x, ix=ix); return
    med = {k: float(np.median(A[:, i])) for i, k in enumerate(S.NAMES)}; med["n"] = float(np.median([p["n"] for p in ps])); cs = list(Q.cells(med).items()); mine = [c for c in range(len(cs)) if c % parts == part]
    x = np.stack([np.concatenate([job(*cs[c][1], CHUNK, [SEED, 2, c, b]) for b in range(CELL // CHUNK)], 1) for c in mine]); np.savez_compressed(out, x=x, names=[cs[c][0] for c in mine])


def judge(W, files):
    """Rule A as written for ratchet against cur (s = 1); leaders read the same way, reported only and out of the verdict."""
    gates = json.load(open(f"{W}/gates.json")); assert gates["fall"] and gates["known"], "a gate did not hold: INCONCLUSIVE, no comparison"
    pop = [np.load(f) for f in files if "pop" in f]; cel = [np.load(f) for f in files if "cell" in f]; x = np.concatenate([d["x"] for d in pop]).astype(float); c = np.concatenate([d["x"] for d in cel]).astype(float); names = np.concatenate([d["names"] for d in cel])
    ix = np.concatenate([d["ix"] for d in pop]); assert sorted(ix) == list(range(470)) and x.shape[3] == PER and len(set(names)) == len(names) == 32 and c.shape[2] == CELL; V = len(x); s = SETTINGS; a = .05 / s / 2 ** (ATTEMPT - 1); need = 100 * s * 2 ** (ATTEMPT - 1); z = S.ND.inv_cdf(1 - a / 2); zc = S.ND.inv_cdf(1 - .05 / (2 * len(c)) / 2); print("vectors", V, "needed", need, "lines an arm", V * x.shape[1] * x.shape[3], "cells", len(c))
    for title, y in (("population", x.mean((0, 1, 3))), ("cells", c.mean((0, 2)))):
        for m, v in zip(MODES, y):
            d = dict(zip(COLS, v)); print(title, m, {k: round(float(q), 4) for k, q in d.items()}, "noise lines passing dev %.3f" % (d["noise_line_passes_dev"] / max(d["noise_line"], 1e-9)), "edge lines passing dev %.3f" % (d["edge_line_passes_dev"] / max(d["edge_line"], 1e-9)))
    t = x[:, :, 0, :, COLS.index("turned")].sum() / x[:, :, 0, :, COLS.index("runs")].sum(); tc = c[:, 0, :, COLS.index("turned")].sum(1) / c[:, 0, :, COLS.index("runs")].sum(1); there = t >= gates["turned"] / 2 and (tc >= .005).sum() >= 16
    print("runs turned under cur: population %.4f, cells %s; the defect is there: %s" % (t, tc.round(3).tolist(), there))
    D = [x[:, :, i, :, :2] - x[:, :, 0, :, :2] for i in range(1, len(MODES))]; vms = [d.mean((1, 2)) for d in D]
    P = np.stack([v[:, 1] for v in vms[:s]], 1); sd = P.std(0, ddof=1); live = sd > 0; worst = ((P.mean(0) - P)[:, live] / sd[live]).max(1) if live.any() else np.zeros(V); q = np.quantile(worst, 1 - .20 / 2 ** (ATTEMPT - 1)); joint = P.mean(0) - np.where(live, q * sd, 0); verdicts = []
    for i, (d, vm) in enumerate(zip(D, vms), 1):
        end = joint[i - 1] if i <= s else vm[:, 1].mean() - np.quantile((vm[:, 1].mean() - vm[:, 1]) / vm[:, 1].std(ddof=1), 1 - .20 / 2 ** (ATTEMPT - 1)) * vm[:, 1].std(ddof=1)
        e, se = vm.mean(0), vm.std(0, ddof=1) / V ** .5; nz = (d.var(2, ddof=1).mean(1) / (d.shape[1] * d.shape[2])).mean(0); tv = vm.var(0, ddof=1); tau = np.sqrt(np.maximum(tv - nz, 0)); rg = lambda l: np.quantile(vm, [l / 2, 1 - l / 2], axis=0); g = 1.96 * tv[0] ** .5 + .84 * tau[0]; r, r95 = rg(a), rg(.05)
        cd = c[:, i, :, :2] - c[:, 0, :, :2]; cm, cs = cd.mean(1), cd.std(1, ddof=1) / cd.shape[1] ** .5; low, top = cm - z * cs, cm + zc * cs
        one = V >= need and e[0] - z * se[0] > 0 and r[0][0] > 0; two = e[1] >= 0 and e[1] - z * se[1] >= -L_ and end >= -L_; three = (low >= -L_).all(); proven = e[0] - 1.96 * se[0] > 0 and r95[0][0] > 0
        lost = (r95[1] < -L_).any(); cell = (top < -L_).any(); v = "PASS" if one and two and three else "FAIL" if (r95[1][0] < min(G_, W_) and not proven) or lost or cell else "INCONCLUSIVE"; v = v if there else "INCONCLUSIVE"; verdicts += [v] if i <= s else []
        print("==", MODES[i], v if i <= s else "reported only, would read " + v, "clauses U %s P %s cells %s; loss confirmed: population %s, cell %s" % (one, two, three, lost, cell))
        for k, n in enumerate("UP"): print("  d%s %+.4f [%+.4f, %+.4f] history %+.4f to %+.4f, 95%% %+.4f to %+.4f, noise share %.2f" % (n, e[k], e[k] - z * se[k], e[k] + z * se[k], *r[:, k], *r95[:, k], nz[k] / max(tv[k], 1e-12)))
        print("  own g %.4f (expected %.2f)  P joint lower end %+.4f" % (g, G_, end))
        for j in np.flatnonzero((cm < 0).any(1)): print("   ", names[j], "dU %+.4f [%+.4f, %+.4f] dP %+.4f [%+.4f, %+.4f]" % (cm[j, 0], low[j, 0], top[j, 0], cm[j, 1], low[j, 1], top[j, 1]))
    print("EXPERIMENT", "PASS" if "PASS" in verdicts else "FAIL" if set(verdicts) == {"FAIL"} else "INCONCLUSIVE")


def direct(n=4000, days=1096):
    """Reported only, the issue's own case on daily returns: 12 unlike ideas without an edge, the best then retuned 0, 8 or 16 times (correlation .95,
    no better on average); again with one idea of true Sharpe 1 or 1.5, read as the chance that this very idea passes."""
    y = math.sqrt(365); rows = {}
    for edge in (0., 1., 1.5):
        got = {}
        for b in range(n // 200):
            g = np.random.default_rng([SEED, 9, b]); X = g.standard_normal((200, 12, days)); X[:, 0] += edge / y; sr = lambda A: A.mean(2) / A.std(2, ddof=1) * y; s0 = sr(X); k = np.zeros(200, int) if edge else s0.argmax(1); r = np.arange(200)
            c = X[r, k]; m, sd = c.mean(1, keepdims=True), c.std(1, keepdims=True); e = g.standard_normal((200, 16, days)); near = .95 * ((c - m) / sd)[:, None] + math.sqrt(1 - .95 ** 2) * (e - e.mean(2, keepdims=True)); near += (s0[r, k][:, None] / y + g.normal(0, .15 / y, (200, 16)))[..., None]
            A = np.concatenate([X, near], 1); s = sr(A); Z = A - A.mean(2, keepdims=True); Z /= np.linalg.norm(Z, axis=2, keepdims=True); C = Z @ Z.transpose(0, 2, 1); adj = C ** 2 - (1 - C ** 2) / (days - 2)
            def bar(mask):
                f = mask.astype(float); N = f.sum(1); mu = (s * f).sum(1) / N; v = ((s - mu[:, None]) ** 2 * f).sum(1) / np.maximum(N - 1, 1); q = (np.einsum("rij,ri,rj->r", adj, f, f) - N) / np.maximum(N * (N - 1), 1); return Q.floor(v, N / (1 + (N - 1) * np.clip(q, 0, 1)))
            top = np.zeros(200); lead = np.zeros((200, 28), bool)
            for i in range(28):
                lead[:, i] = ~(lead & (C[:, i] >= SAME)).any(1); full = np.zeros((200, 28), bool); full[:, :i + 1] = True
                if i: cur = bar(full); top = np.maximum(top, cur)
                if i in (11, 19, 27):
                    for m_, v in zip(MODES, (cur, top, bar(lead))): got.setdefault((i - 11, m_), []).append(s0[r, k] >= v)
        for (t, m_), v in got.items(): print("edge", edge, "retunes", t, m_, "the first run passes %.3f" % np.concatenate(v).mean())


if __name__ == "__main__": main()
'''
open('bar_sim.py','w').write(head+w+tail)
```

</details>

<details><summary>ledger_bar.py</summary>

```python
"""The development bar (annual Sharpe at which the deflated Sharpe is 0.5) of each archived line after each registration, by the product's own
functions on the line's own passed research runs. Development returns only. Usage (repository root): python ledger_bar.py W"""
import csv,json,math,statistics,sys
from collections import defaultdict
from datetime import datetime,timezone
import numpy as np
from report import correlation,measures
csv.field_size_limit(10**9); W=sys.argv[1]; out=[]
day=lambda s:datetime.fromisoformat(s.strip()[:10]).replace(tzinfo=timezone.utc).timestamp()*1e9
E=.5772156649015329; N=statistics.NormalDist()
def bar(v,n): return 0. if not n or n<=1 else math.sqrt(v*365)*max(0,(1-E)*N.inv_cdf(1-1/n)+E*N.inv_cdf(1-1/(n*math.e)))
for g in("v04","v08"):
    rd=lambda n:list(csv.DictReader(open(f"{W}/data/{g}.{n}.csv"))); ret=defaultdict(dict)
    for r in rd("ret"): ret[r["trial_id"]][int(r["ts_event_ns"])]=float(r["native_return"])
    tr=[t for t in rd("trials") if t["purpose"]=="research"]
    for l in rd("lines"):
        T=[]
        for t in tr:
            if t["line_id"]!=l["line_id"]: continue
            s={k:v for k,v in sorted(ret[t["trial_id"]].items()) if day(t["s"])<=k<day(t["e"])}; x=measures.sharpe_365(list(s.values())) if len(s)>2 else None
            if x is not None: T.append((t,s,x))
        if len(T)<5: continue
        path=[]; ends=[i for i in range(len(T)) if i+1==len(T) or T[i+1][0]["reg"]!=T[i][0]["reg"]]
        for i in ends:
            q=correlation.mean_squared_correlation([s for _,s,_ in T[:i+1]]) if i else None; n=correlation.effective_trials(q,i+1); v=statistics.variance([x/365**.5 for *_,x in T[:i+1]]) if i else 0
            path.append(bar(v,n))
        S=np.array([x for *_,x in T]); F=path[-1]; M=max(path); C=None
        now=np.array([next(p for p,e in zip(path,ends) if e>=i) for i in range(len(T))])
        out.append(dict(line=l["name"],runs=len(T),registrations=len(ends),falls=int((np.diff(path)<-1e-9).sum()),final=round(F,3),top=round(M,3),top_from5=round(max([p for p,e in zip(path,ends) if e>=4]),3),
            pass_final=int((S>=F).sum()),pass_top=int((S>=M).sum()),turned=int(((S<now)&(S>=F)).sum()),best=round(S.max(),3),path=[round(p,2) for p in path]))
        print(json.dumps(out[-1]))
json.dump(out,open(f"{W}/ledger_bar.json","w"))
```

</details>

<details><summary>measure_c.py.mk</summary>

```python
t=open('measure.py').read(); a='            m = np.triu(ids[:, None] != ids[None, :], 1)\n'
assert t.count(a)==1; t=t.replace(a,'            line["c"], line["days"] = C.tolist(), len(days)          # the runs\' own correlations, in this order\n'+a); open('measure_c.py','w').write(t)
```

</details>

<details><summary>extract.sh</summary>

```sh
#!/bin/zsh
# Read-only SELECTs from one ledger copy; the daily returns of research trials alone (no holdout return is read). extract.sh LEDGER_DIR GEN OUT_DIR
set -e
cd $1; G=$2; O=$3
q() { dolt sql -r csv -q "$2" > $O/$G.$1.csv }
q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end FROM research_line l ORDER BY l.line_id"
q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256 AS c, t.research_registration_id AS reg, t.trade_start AS s, t.trade_end AS e FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY t.trial_id"
q ret "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose = 'research' AND r.status = 'passed' ORDER BY rt.trial_id, rt.ts_event_ns"
q cands "SELECT source_sha256 AS c, parent_source_sha256 AS parent, TO_BASE64(source) AS b64 FROM candidate"
```

</details>

<details><summary>plat/mk2.py</summary>

```python
"""Second attempt. grid2_sim.py from grid_sim.py: rule changes of two sizes and three more readings to fit. bar2_sim.py from bar_sim.py: the same three bars on it."""
t=open('grid_sim.py').read()
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(a,t.count(a)); t=t.replace(a,b)
i=t.index('def change('); j=t.index('def points('); s=open('small.py').read()
t=t[:i]+'''SIZE = 1.
def rho(p, e): return np.sqrt(1 - e ** 2 * (1 - p["rho_c"] ** 2))


'''+s[s.index('def change('):s.index('def install(')].replace('G.SIZE','SIZE').replace('G.drift','drift').replace('def change(p, i, R, rng, bd, bo, be, br, nn):\n','def change(p, i, R, rng, bd, bo, be, br, nn):\n    """Rule change i built on (bd, bo, be). A share ps are small: es of a full one in effect, new error and move on the surface."""\n    global SIZE\n')+'\n\n'+t[j:]
r('S.NAMES = [*S.NAMES, "gam"]; S.LO = np.append(S.LO, -1.0); S.HI = np.append(S.HI, 1.5)','S.NAMES = [*S.NAMES, "gam", "ps", "es"]; S.LO = np.append(S.LO, [-1.0, 0.0, 0.02]); S.HI = np.append(S.HI, [1.5, 1.0, 0.6]); S.S = 128; SAME = .9')
r('SEED = 202612247','SEED = 202612297'); r('N_PART, INIT, MAX_GEN, LAST_GEN, KEEP, MOVES, LAST_MOVES, MIN_ACC = 800, 6, 70, 40, 0.6, 3, 8, 50','N_PART, INIT, MAX_GEN, LAST_GEN, KEEP, MOVES, LAST_MOVES, MIN_ACC = 2000, 3, 70, 40, 0.6, 3, 8, 800')
r('ADDED = ["gate_raises", "late_raises", "late_gain", "peak_drop", "late_hold"]','ADDED = ["gate_raises", "late_raises", "late_gain", "peak_drop", "late_hold", "last_over_top", "turned", "lead"]')
b=open('bar_sim.py').read(); f=b[b.index('def fallen('):b.index('def calibrated(')].replace('Q.gate_of','Q.gate_of')
r('raw = (min(max(l["msc"], 0), 1) * (S.S - 2) + 1) / (S.S - 1); c2 = np.full((1, T, T), raw); c2[0, np.arange(T), np.arange(T)] = 1; parts.append(line_readings(dev, order(l), c2, grids(l)))',
  'keep, S.S = S.S, l["days"]; parts.append(line_readings(dev, order(l), np.array(l["c"])[None] ** 2, grids(l))); S.S = keep')
r('def merge(parts, hold, ix):',f+'def ends(l): return np.cumsum([len(e["x"]) for e in l["episodes"]]) - 1\n\n\ndef merge(parts, hold, ix):')
r('OBS.update(zip(ADDED, map(float, a[0])))','fell = np.mean([fallen(np.array([[v for e in l["episodes"] for v in e["dev"]]], float), np.array(l["c"])[None], ends(l), l["days"])[0] for l in H], 0); OBS.update(zip(ADDED, map(float, [*a[0], *fell])))')
r('a, s = merge(parts, np.concatenate([x[0][..., 1] for _, x in kept], 1), S.G["ix"]); lo','a, s = merge(parts, np.concatenate([x[0][..., 1] for _, x in kept], 1), S.G["ix"]); a = np.concatenate([a, np.mean(fell, 0)], 1); lo')
r('d, med = S.distance(job); parts = []','d, med = S.distance(job); parts, fell = [], []')
r('parts.append(line_readings(read[..., 0], order(l), (z @ z.transpose(0, 2, 1)) ** 2, grids(l)))','c = z @ z.transpose(0, 2, 1); parts.append(line_readings(read[..., 0], order(l), c ** 2, grids(l))); fell.append(fallen(read[..., 0], c, ends(l), S.S))')
r('old = np.load(f"{W}/data/start.npz")["X"]; X = np.concatenate([X, np.column_stack([old, g.uniform(LO[-1], HI[-1], len(old))])])','old = np.repeat(np.load("vectors.npz")["accepted"], 4, 0); X = np.concatenate([X, np.column_stack([old, g.uniform(LO[-2:], HI[-2:], (len(old), 2))])])')
r('late_hold(hold, ix)[:, None]], 1), np.mean([s for','late_hold(hold, ix)[:, None]], 1), np.mean([s for')
r('S.sim = keep; d, med','S.sim = keep; d, med')
r('z = list(ex.map(misfit, [((calls[0], i), v, R) for i, v in enumerate(V)], chunksize=5))','z = turn(lambda: list(ex.map(misfit, [((calls[0], i), v, R) for i, v in enumerate(V)], chunksize=5)))')
r('def fit(W, procs):','''def turn(work):
    """One batch under the machine's test-suite lock, after every other session waiting for it."""
    import fcntl, subprocess, time
    while subprocess.run(["pgrep", "-f", "^lockf -k /tmp/trade-full-suite.lock"], capture_output=True).returncode == 0: time.sleep(15)
    with open("/tmp/trade-full-suite.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX); return work()


def fit(W, procs):''')
open('grid2_sim.py','w').write(t)
t=b
r('grid_sim as G','grid2_sim as G'); r('from grid_sim import','from grid2_sim import'); r('SEED = 202612296','SEED = 202612298'); r('ATTEMPT = 3','ATTEMPT = 4')
r('A = np.load(f"{W}/vectors.npz")["accepted"]','A = np.load(f"{W}/out/vectors.npz")["accepted"]')
r('gates = json.load(open(f"{W}/gates.json")); assert gates["fall"] and gates["known"], "a gate did not hold: INCONCLUSIVE, no comparison"','gates = json.load(open(f"{W}/out/fit.json")); assert gates["gate"], "calibration gate not met: INCONCLUSIVE, no comparison"')
r('list(range(470))','list(range(gates["accepted"]))'); r('there = t >= gates["turned"] / 2 and (tc >= .005).sum() >= 16','there = (D0 != 0).any()'); r('; the defect is there: %s"','; the arms differ on the population: %s"')
r('    t = x[:, :, 0, :, COLS.index("turned")]','    D0 = x[:, :, 1, :, :2] - x[:, :, 0, :, :2]; t = x[:, :, 0, :, COLS.index("turned")]')
i=t.index('def fallen('); j=t.index('def main():'); t=t[:i]+t[j:]; r('    if cmd == "calibrated": return calibrated(sys.argv[2], sys.argv[3:])\n','')
i=t.index('    if stage == "known":'); j=t.index('    if stage == "population":'); t=t[:i]+t[j:]
r('  bar_sim.py calibrated W KNOWN...;',''); r('cells | known)','cells)'); t=t.replace('bar_sim.py','bar2_sim.py')
open('bar2_sim.py','w').write(t)
```

</details>

<details><summary>plat/small.py</summary>

```python
"""grid_sim with rule changes of two sizes: a share ps are small, es of a full one in every respect (its effect, its new error, its move on the
surface), so a small change stays close to its parent. ps = 0 is grid_sim itself in law."""
import math, numpy as np, grid_sim as G, euler_sim as S
def rho(p, e): return np.sqrt(1 - e ** 2 * (1 - p["rho_c"] ** 2))
def change(p, i, R, rng, bd, bo, be, br, nn):
    z = rng.standard_normal((R, 3)); xi = rng.standard_normal((R, nn)); bad = (rng.random(R) < p["pb"]) * rng.exponential(size=R) * p["B"]; e = np.where(rng.random(R) < p["ps"], p["es"], 1.); G.SIZE = e
    if i == 0: return bd, bo, be
    q, u = math.sqrt(p["phi_c"]), math.sqrt(1 - p["phi_c"]); pull = p["kap"] * (p["T"] - np.where(np.isfinite(br), br, 0)) + G.drift(p, i); c = rho(p, e)[:, None]
    return bd + e * (pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 1])), bo + e * (p["phi_c"] * pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 2])), c * be + np.sqrt(1 - c ** 2) * xi
def surface(p, x, flat, rng, bf, i):
    K = len(x); f = rng.standard_normal((len(bf), K, bf.shape[1])); r = rho(p, G.SIZE) if i else np.zeros(len(bf))
    if K == 1 or flat: c = r[:, None, None]; return np.repeat(c * bf[:, None] + np.sqrt(1 - c * c) * f[:, :1], K, 1)
    C = np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)); k = C[((x - x.mean(0)) ** 2).sum(1).argmin()]; out = np.empty_like(f)
    for c in np.unique(r): q = r == c; out[q] = c * k[:, None] * bf[q][:, None] + np.einsum("kj,rjf->rkf", np.linalg.cholesky(C - c * c * np.outer(k, k) + 1e-8 * np.eye(K)), f[q])
    return out
def install(): G.change, G.surface = change, surface
```

</details>

<details><summary>fit2/extract_h.sh</summary>

```python
#!/bin/zsh
# Read-only SELECTs from one ledger copy; the daily returns of research and history trials (the holdout's among them). extract.sh LEDGER_DIR GEN OUT_DIR
set -e
cd $1; G=$2; O=$3
q() { dolt sql -r csv -q "$2" > $O/$G.$1.csv }
q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end, (SELECT MIN(c.created_at) FROM line_close c WHERE c.line_id = l.line_id) AS closed_at FROM research_line l ORDER BY l.line_id"
q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256 AS c, t.research_registration_id AS reg, t.trade_start AS s, t.trade_end AS e FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY t.trial_id"
q ret "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY rt.trial_id, rt.ts_event_ns"
q cands "SELECT source_sha256 AS c, parent_source_sha256 AS parent, TO_BASE64(source) AS b64 FROM candidate"
```

</details>

<details><summary>fit2/measure_h.diff</summary>

```python
--- measure.py
+++ measure_h.py
@@ -55 +55 @@
-        for d, q in r.items(): z[d // 86_400_000_000_000] += (q - v.mean()) / s / len(runs)
+        for d, q in r.items() if s > 0 else (): z[d // 86_400_000_000_000] += (q - v.mean()) / s / len(runs)
@@ -131,0 +132 @@
+            line["c"], line["days"] = C.tolist(), len(days)
```

</details>

## 10. 第二次的结果：INCONCLUSIVE，没有比较（2026-12-30）

拟合自己停下了，但两次重读都成立的不同向量只有 **731 个，少于登记的 800 个**。按第 9 节不比较：`ratchet` 与 `cur` 的 U、P 差没有算过，不知道哪个更好。没有加抽样补足，也没有放宽读数。

最后的 2,000 组参数里，第二次重读落在中间 95% 之外最多的几项：

| 读数 | 落在外面的组数 | 账本 | 通过的向量的中位（10%–90%） |
|---|---|---|---|
| 各线开发期夏普均值之间的散布 `sd_dev` | 615 | 0.185 | 0.392（0.360–0.424） |
| `late_hold` | 361 | 1.351 | 0.049（−0.088–0.200） |
| `grid_sd_hold` | 313 | 0.156 | 0.216（0.212–0.224） |
| 最后门槛 ÷ 最高门槛 | 21 | 0.802 | 0.892（0.868–0.912） |
| 跑完时没过、最后变成过的运行 | 0 | 1.6% | 0.4%（0–0.4%） |
| 不相似的运行占比 | 50 | 47% | 46%（42%–51%） |

- **能说的**：加上小改之后，模型里的门槛也会塌，第一次没过的三项这次都能落进范围，但中位仍比账本塌得少。挡住拟合的是别的读数，主要是 `sd_dev`：账本 6 条线的平均水平彼此很近，模型里散得开。
- **不能说的**：800 是为 0.625% 这个水平要的向量数。差的 69 个也受拟合规模（2,000 组）影响，不能全算作账本数据不够；但看过结果再补抽样，水平就不成立了。
- **还缺什么**：下一次是第五次（j = 5），水平减半到 0.3125%，要至少 1,600 个不同向量。按这次的留存比例（731 / 2,000），拟合至少要约 4,400 组，留余量取 6,000 组，拟合的计算量约为这次的 3 倍。第 9 节已登记不在这 6 条线上试第五次，所以还要新的已关闭的线，带每日收益；新线也直接检验 `sd_dev` 是否真这么小。
- 门槛会下降这件事本身（第 1 节的账本重算）不受影响，#6584 保持打开。

fit.json `d9ffab3417bbf013a4b4b391b313f7707e0c833dd572584f6940ae723351eafa`、vectors.npz `f36171ca20b17b3ab25d8b31574298d4aff1beca80bd94fd94607a96dcb98b17`。
