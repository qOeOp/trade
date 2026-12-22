# 粗到细（Euler）网格触及范围两端：规则 A 第三次尝试预注册（2026-12-23）

状态：**FAIL，不改**（第 9 节）。总体有很小的提高（每条线约 0.002 的 U），但 108 格里有一格越过 −δ。第 1–8 节在比较运行之前写定并推送（提交 942680368），之后没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Coarse-to-fine (Euler) grid refinement, each refinement counted in K"一行。只改一处：两组网格的摆法。按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 判。只做实验：不改技能、产品代码、账本结构或收盘门槛；通过也只记录。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

## 1. 已经看到过什么：这不是盲的检验

- [第一次尝试](euler-grid-rule-a-experiment-20261222.zh.md)（PR #5982）：校准没过，没有比较。
- [第二次尝试](euler-grid-rule-a-second-attempt-20261223.zh.md)（PR #6030）：校准通过，判 **FAIL**。总体 ΔU −0.0004 [−0.0009, +0.0001]，ΔP −0.0003 [−0.0007, +0.0001]；108 格里 7 格不过，全是平台、K = 9、D = 2，最差 −0.0345。
- **事后换摆法**（那份文档第 14.3 节）：所有网格拉到触及两端后，总体 ΔU **+0.0018 [+0.0012, +0.0025]**，ΔP +0.0011 [+0.0006, +0.0016]；36 个 K = 9 格都满足条款 2，ΔU、ΔP 下端最低 −0.0042。**本次的摆法就是看了这个结果才选的**，所以总体与 K = 9 格基本是换种子重复一遍，预期会重现。
- **K = 5 与 K = 25 的格子没有用新摆法重跑**。写本文时核对了摆法：K = 5、D = 1 是等距网格，K = 25、D = 2 的两组网格都是方格点阵，原来就触及两端，**新摆法不改变这 72 格**。它们在第二次尝试里已经读过，全部满足条款 2，但有一格贴着界限：真实优势 2、延续 0.3、波动 30%、尖峰、K = 25，ΔU 的下端为 −0.0190（界限 −0.02）。换种子后它可能只因抽样而越线。
- 冒烟只用人造账本，跑通了步骤，没有读比较数字。

写本文前没有用本文的种子跑过任何真实校准下的比较。

## 2. 唯一的改动

两组、两步的每个多维网格都逐维线性拉伸，使最小、最大坐标正好落在所在范围的两端（第一步与现行组的范围是 [0, 1]，第二步的范围是第一步最好点周围一个粗步长的盒子）。一维网格原来就触及两端；一维第二步的点仍在最好点与相邻粗点之间，不重复已试的点。

**理由**（与结果无关的部分）：账本坐标按定义以各自试过的最小值、最大值为 0 和 1，所以现行流程的网格总是触及两端。第二次尝试给两组用的 2×2 与最大最小距离网格却不碰边，而 3×3 碰边，两组的覆盖范围因此不同，混进了与"分不分两步"无关的差别。

其余全部照旧：两组定义、K1 与 K2 的分法、收盘规则、平台检查、U、P、规则 A、δ = 0.02、判决写法（第二次尝试第 2 节）、模型（第 3 节）、归类与 12 个起作用的段（第 4 节）、108 格与每格 40,000 条线、总体至少 400,000 条线、区间算法（第 6 节）。

## 3. 校准：沿用，不重拟合

- 校准用账本自己的坐标模拟，不读网格画法，所以摆法改变不影响它。沿用第二次尝试的 552 个不同的接受向量（`fit.npz`，SHA-256 `e127afed0364e266d9dede628dd965eab48bb94a2d0d3489ed8cc31886240c59`），两道关卡都已通过。
- 历史测量文件相同（`history.json` SHA-256 `9c49b3d8…55b5`）。不重新读账本。
- 12 段两组不同，例外条款不适用。

## 4. 现行组怎样模拟

账本里起作用的 12 段都分 2 到 12 个登记完成，不是一次跑完的。

- **判决用的现行组**：一次跑完的固定粗网格，K 与该段在账本里的点数相同。理由：`research-round` 对网格只写了"一批登记的点全部跑完才读，批内不加点"，没有写怎样跨批跟进；候选规则要取代的正是"一批固定网格"。与前两次相同，不改。
- **它的偏差**：真实的 Agent 会看了前一批再登记下一批，已经带有一些跟进。固定网格没有，所以新规则的好处可能被高估。
- **只报告的第二种现行组**：按账本自己的批次走。第一批用账本坐标；之后每批保持账本里"相对当时最好点的位移"，从模拟里当时的最好点出发，截到 [0, 1]。只用于坐标不超过 3 列的 8 段（其余 4 段有 5 到 12 列，按 24 个邻点做平台检查没有意义）；同样 8 段另报固定网格的结果作对照，两者用同样的种子。
- 如果判决是 PASS，而这一读数的 ΔU 区间没有整体高于 0，结果的第一段就要写明：好处只在"现行组不跟进"的假设下成立。

## 5. 样本量、种子、判决

- 样本量同前：80% 功效检出 δ 需要 19,600 条线；每格 40,000 条，半宽预计 ≤ 0.0063；总体半宽预计约 0.0006。
- 种子 **202612237**（前两次为 202612228、202612235，事后检查为 202612235 的 91–93 号）。用途：1 总体，2 格子，3 另计 250 个试验，4 只报告的 8 段，5 只报告的贴线格，9 自助法。
- 判决由总体与 108 格决定，一次跑定，不加样本、不换种子。
- **只报告**：三个最贴近界限的 K = 25 尖峰格各用 200,000 条新线再读。若其中一格在判决里越线，这一读数说明是抽样还是真的，但**不改判决**。

## 6. 预测

- 总体 ΔU 约 +0.002，区间高于 0；ΔP 约 +0.001。条款 1 会过。
- K = 9 格都过。72 个不受影响的格子中，贴线那一格约有三到四成的机会只因抽样越线；若越线，判决为 FAIL。
- 所以 PASS 的把握约六成。按批次走的现行组：ΔU 会小于固定网格的对照，可能与 0 分不开。

**即使 PASS，好处也很小**：每条线约 0.002 的 U，约为 δ 的十分之一。规则 A 的条款 1 只要求严格大于 0。

## 7. 局限（事先知道的）

- 摆法是看了结果后选的（第 1 节）；换种子只排除抽样运气，不排除选择。只看过这两种摆法。
- 第二步的点可能与第一步的最好点重合，浪费一次试验；仍计入 K，对新规则不利。
- 校准模型的局限同第二次尝试第 14.5 节：15 个参数对 13 项读数，结构是看过第一次的拟合后选的。

## 8. 脚本

目录 `/tmp/euler-rule-a3-20261223/scripts`，在仓库根目录运行 `euler_sim.py compare W`。`synth.py` 与第二次尝试相同，全文在那份文档。

- `euler_sim.py`：SHA-256 `47fe89402deed2c2ff2802663aed6a7784983d8a02f98fec9c2a4be50dcd87e2`
- `smoke.py`：SHA-256 `796d3195a3ffb1c060ff0690ec48d4457fde1b4df83704b27e6b89adbd81f8d6`

### euler_sim.py

```python
"""Rule A experiment: two-stage (coarse, then local) grid against one fixed coarse grid at an equal trial budget K.
Specification: docs/plans/euler-grid-rule-a-full-range-20261223.zh.md. Usage: python euler_sim.py CMD W [PROCS]
  describe W   the measured history: grids, readings, eligibility             -> W/out/describe.json
  fit W        calibration (sequential Monte Carlo onto the acceptance region) -> W/out/fit.json, fit.npz
  compare W    population and cells (refuses unless the calibration gate held) -> W/out/compare.json, *.npz
"""
import json, math, os, sys
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1"); os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import numpy as np
from statistics import NormalDist

SEED, DELTA = 202612237, 0.02
NAMES = ["m", "s", "bF", "sF", "tau", "phi_c", "a", "lam", "phi_g", "rho_c", "kap", "T", "pb", "B", "h"]
LO = np.array([-1.0, 0.1, 0.0, 0.0, 0.05, 0.0, 0.0, 0.05, 0.0, 0.0, 0.0, -1.0, 0.0, 0.3, 0.0])
HI = np.array([1.0, 1.5, 3.0, 1.5, 1.2, 1.0, 1.0, 1.5, 1.0, 1.0, 1.0, 3.0, 0.5, 3.0, 1.0])
N_PART, INIT, MAX_GEN, LAST_GEN, KEEP, MOVES, LAST_MOVES, MIN_ACC = 800, 6, 45, 15, 0.6, 3, 8, 50
R_FIT, R_LAST = 100, 400          # simulated ledgers per vector: search generations, last generation
POP_LINES, CELL_LINES, BOOT = 400000, 40000, 2000
M, S = 32, 24          # Fourier features per field; coordinates of the return sketch the pairwise correlations are read on
YEAR = 365.0
ND = NormalDist(); EG = 0.5772156649015329
PPF = np.array([0.0, 0.0] + [ND.inv_cdf(1 - 1 / n) for n in range(2, 4000)])


# ------------------------------------------------------------------ designs
@lru_cache(None)
def design(n, D):
    """The registered layout: every grid (both arms, both stages) stretched to touch the ends of its range."""
    x = np.array(unstretched(n, D), float); return x if n == 1 else (x - x.min(0)) / (x.max(0) - x.min(0))


@lru_cache(None)
def unstretched(n, D):
    """n points of [0, 1]^D: evenly spaced (D = 1), a lattice (n = m^D), else a maximin design (fixed seed)."""
    if D == 1: return np.array([[0.5]]) if n == 1 else np.linspace(0, 1, n)[:, None]
    if n == 1: return np.full((1, D), 0.5)
    m = round(n ** (1 / D))
    if m ** D == n and m >= 2:
        ax = np.array([0.25, 0.75]) if m == 2 else np.linspace(0, 1, m)
        return np.stack(np.meshgrid(*[ax] * D, indexing="ij"), -1).reshape(-1, D)
    g = np.random.default_rng(1000 * n + D); best, score = None, -1
    for _ in range(4000):
        p = (np.argsort(g.random((D, n)), 1).T + 0.5) / n
        d = ((p[:, None] - p[None]) ** 2).sum(-1); d[np.diag_indices(n)] = 9
        if d.min() > score: best, score = p, d.min()
    return best


def step(n, D):
    if D == 1: return 1 / (n - 1)
    m = round(n ** (1 / D))
    if m ** D == n: return 0.5 if m == 2 else 1 / (m - 1)
    p = design(n, D); d = np.abs(p[:, None] - p[None]).max(-1); d[np.diag_indices(n)] = 9
    return float(d.min(1).mean())


def split(K, D):
    """Stage sizes of the rule: K1 = max(D + 2, round(0.36 K)) (9 of 25, as recorded), K2 = K - K1."""
    k1 = max(D + 2, round(0.36 * K)); return k1, K - k1


def refine(x1, read1, K2):
    """Stage 2 points [R, K2, D] around each line's stage-1 winner, inside one coarse step and the range."""
    R, K1, D = x1.shape; h = step(K1, D); w = read1.argmax(1); r = np.arange(R); xw = x1[r, w]
    if D == 1:
        lo, hi = np.maximum(xw[:, 0] - h, 0), np.minimum(xw[:, 0] + h, 1)
        left = np.where(w > 0, read1[r, np.maximum(w - 1, 0)], -np.inf); right = np.where(w < K1 - 1, read1[r, np.minimum(w + 1, K1 - 1)], -np.inf)
        nr = np.where(right >= left, (K2 + 1) // 2, K2 // 2); nr = np.where(w == 0, K2, np.where(w == K1 - 1, 0, nr)); nl = K2 - nr
        j = np.arange(1, K2 + 1)[None]
        rightside = xw + (hi[:, None] - xw) * j / (nr[:, None] + 1)
        jl = j - nr[:, None]
        leftside = xw - (xw - lo[:, None]) * jl / (nl[:, None] + 1)
        return np.where(j <= nr[:, None], rightside, leftside)[..., None]
    lo, hi = np.maximum(xw - h, 0), np.minimum(xw + h, 1)
    return lo[:, None] + (hi - lo)[:, None] * design(K2, D)[None]


# ------------------------------------------------------------------ one line structure, R lines
def sim(st, p, R, rng, arm, common=None):
    """R lines of structure `st` under parameters `p`. arm: 'hist' (the ledger's own coordinates, calibration),
    'cur' (eligible episodes on one fixed coarse design) or 'new' (eligible episodes in two stages). The draws do not
    depend on the arm. `common` [R, 2]: this line's persistent development and holdout errors, correlated between lines
    in the calibration; without it they are the line's own draws."""
    nv = st["n_veto"]; nn = 2 + nv + S
    se = np.concatenate([[math.sqrt(YEAR / st["dev_days"]), math.sqrt(YEAR / 730)], np.ones(nv)])
    L = p["m"] + p["s"] * rng.standard_normal(R); F = p["bF"] + p["sF"] * rng.standard_normal(R)
    inc_d, inc_o = L + F, L.copy(); inc_e = rng.standard_normal((R, nn)); ln = rng.standard_normal((R, nn)); inc_read = np.full(R, -np.inf); r = np.arange(R)
    if common is not None: ln[:, :2] = common
    hl, hs = math.sqrt(p["h"]), math.sqrt(1 - p["h"])          # line-persistent share of the error, and the rest
    T = sum(len(e["x"]) for e in st["episodes"])
    read, oos, sk, xs = np.empty((R, T, 2 + nv)), np.empty((R, T)), np.empty((R, T, S)), []
    at = 0
    for i, e in enumerate(st["episodes"]):
        K = len(e["x"]); z = rng.standard_normal((R, 3)); xi = rng.standard_normal((R, nn)); bad = (rng.random(R) < p["pb"]) * rng.exponential(size=R) * p["B"]
        if i == 0: d, o, ec = inc_d, inc_o, inc_e
        else:
            q = math.sqrt(p["phi_c"]); u = math.sqrt(1 - p["phi_c"])
            pull = p["kap"] * (p["T"] - inc_read)
            d = inc_d + pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 1]); o = inc_o + p["phi_c"] * pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 2])
            ec = p["rho_c"] * inc_e + math.sqrt(1 - p["rho_c"] ** 2) * xi
        et = hl * ln + hs * ec
        tuned = K > 1 and not e["flat"]
        split_it = tuned and e["eligible"] and arm != "hist"
        D = e["D"] if split_it or (tuned and arm != "hist" and e["eligible"]) else len(e["x"][0])
        if tuned and arm == "hist":       # exact fields at the ledger's fixed coordinates, the same kernel
            x = np.array(e["x"]); C = np.linalg.cholesky(np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)) + 1e-8 * np.eye(K))
            f = np.einsum("kj,rjf->rkf", C, rng.standard_normal((R, K, 3 + nn))); g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
            dd = d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); oo = o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2])
            ee = math.sqrt(1 - p["n"]) * et[:, None] + math.sqrt(p["n"]) * f[..., 3:]; x = np.broadcast_to(x, (R, *x.shape))
        elif tuned:
            follow = split_it and e.get("follow")      # report only: the current arm follows the ledger's own batches
            w = rng.standard_normal((R, M, len(e["x"][0]) if follow else D)) / p["lam"]; A = rng.standard_normal((R, 2 * M, 3 + nn)) / math.sqrt(M)
            def at_points(x):
                ang = np.einsum("rkd,rmd->rkm", x, w[..., :x.shape[2]]); f = np.concatenate([np.cos(ang), np.sin(ang)], 2) @ A
                g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
                dd = d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); oo = o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2])
                return dd, oo, math.sqrt(1 - p["n"]) * et[:, None] + math.sqrt(p["n"]) * f[..., 3:]
            if split_it and arm == "new":
                k1, k2 = split(K, D); x1 = np.broadcast_to(design(k1, D), (R, k1, D)); one = at_points(x1)
                x2 = refine(x1, one[0] + se[0] * one[2][..., 0], k2); two = at_points(x2)
                x = np.concatenate([x1, x2], 1); dd, oo, ee = (np.concatenate(v, 1) for v in zip(one, two))
            elif follow:      # later batches keep the ledger's moves, measured from the best point so far
                rec, reg = np.array(e["x"]), np.array(e["reg"]); done, parts, pts = np.zeros(K, bool), [], []
                for b in dict.fromkeys(reg.tolist()):
                    new = reg == b; at_b = np.broadcast_to(rec[new], (R, int(new.sum()), rec.shape[1]))
                    if pts:
                        rd = np.concatenate([q[0] + se[0] * q[2][..., 0] for q in parts], 1); best = np.concatenate(pts, 1)[r, rd.argmax(1)]
                        at_b = np.clip(best[:, None] + (rec[new] - rec[done][np.array(e["dev"])[done].argmax()]), 0, 1)
                    pts.append(at_b); parts.append(at_points(at_b)); done |= new
                x = np.concatenate(pts, 1); dd, oo, ee = (np.concatenate(v, 1) for v in zip(*parts))
            else:
                x = np.broadcast_to(design(K, D) if split_it else np.array(e["x"]), (R, K, D)); dd, oo, ee = at_points(x)
        else:
            x = np.broadcast_to(np.array(e["x"]), (R, K, D)); dd, oo = np.repeat(d[:, None], K, 1), np.repeat(o[:, None], K, 1); ee = np.repeat(et[:, None], K, 1)
        rd = np.concatenate([dd[..., None], np.repeat(oo[..., None], 1 + nv, 2)], 2) + se * ee[..., :2 + nv]
        read[:, at:at + K], oos[:, at:at + K], sk[:, at:at + K] = rd, oo, ee[..., 2 + nv:]; xs.append(x); at += K
        b = rd[..., 0].argmax(1); better = rd[r, b, 0] > inc_read
        inc_read = np.where(better, rd[r, b, 0], inc_read); inc_d = np.where(better, dd[r, b], inc_d); inc_o = np.where(better, oo[r, b], inc_o)
        inc_e = np.where(better[:, None], ec, inc_e)
    return read, oos, sk, xs


# ------------------------------------------------------------------ the closing rule (report.closing_rule) on Sharpe readings
def floor(V, N):
    """SR0 of report.measures.deflated_sharpe_of, annualized: a deflated Sharpe >= 0.5 is exactly a Sharpe >= SR0."""
    N = np.maximum(N, 1.0); inv = np.vectorize(lambda q: ND.inv_cdf(q) if 0 < q < 1 else 0.0)
    return np.maximum(0, np.sqrt(V) * ((1 - EG) * inv(1 - 1 / N) + EG * inv(1 - 1 / (N * math.e)))) * (N > 1)


def msc(sk):
    """Mean over pairs of r^2 - (1 - r^2) / (S - 2); the squared correlations summed as |Z'Z|^2 (ones on the diagonal)."""
    z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); T = sk.shape[1]
    r2 = (((z.transpose(0, 2, 1) @ z) ** 2).sum((1, 2)) - T) / (T * (T - 1)); return r2 - (1 - r2) / (S - 2)


def near(x):
    """Each point's grid neighbours: its 2 D nearest points (adjacent points for D = 1)."""
    R, K, D = x.shape
    if K == 1: return None
    if D == 1:
        o = x[..., 0].argsort(1, kind="stable"); rank = o.argsort(1, kind="stable"); r = np.arange(R)[:, None]
        return np.stack([o[r, np.maximum(rank - 1, 0)], o[r, np.minimum(rank + 1, K - 1)]], 2)
    d = ((x[:, :, None] - x[:, None]) ** 2).sum(-1); d[:, np.arange(K), np.arange(K)] = np.inf
    return d.argsort(2, kind="stable")[:, :, :min(2 * D, K - 1)]


def recommend(read, sk, xs, vol, prior=0):
    """Index of the recommended trial per line, -1 for none: highest development Sharpe among the trials that pass the
    development gate with every grid neighbour, every whole veto year and the holdout gate."""
    R, T, _ = read.shape; dev, hold = read[..., 0], read[..., 1]; r = np.arange(R)[:, None, None]
    ms = np.clip(msc(sk), 0, 1); neff = T / (1 + (T - 1) * ms)
    dp = dev >= floor(dev.var(1, ddof=1), neff)[:, None]; plat = dp.copy(); at = 0
    for x in xs:
        K = x.shape[1]
        if K > 1: plat[:, at:at + K] &= dp[:, at:at + K][r, near(x)].all(2)
        at += K
    ok = plat & (read[..., 2:] >= vol / 2).all(2) & (hold >= floor(hold.var(1, ddof=1), np.full(R, T + prior))[:, None])
    return np.where(ok.any(1), np.where(ok, dev, -np.inf).argmax(1), -1)


def score(read, oos, sk, xs, vol, prior=0):
    k = recommend(read, sk, xs, vol, prior); th = np.where(k >= 0, oos[np.arange(len(k)), k], 0.0)
    return (k >= 0) * (th - 0.5), (k >= 0) & (th >= 1), k, th


# ------------------------------------------------------------------ calibration readings, one function for ledger and simulation
def index(hist):
    ix = dict(line=[], ep=[], hold=[], tune=[], adj=[], allp=[]); at = 0; ep = 0
    for li, l in enumerate(hist):
        for e in l["episodes"]:
            K = len(e["x"]); tuned = K > 1 and not e["flat"]
            ix["line"] += [li] * K; ix["ep"] += [ep] * K; ix["hold"] += [h is not None for h in e["hold"]]; ix["tune"] += [tuned] * K
            if tuned and K >= 3:
                nb = near(np.array(e["x"])[None])[0]
                ix["adj"] += sorted({(at + min(i, j), at + max(i, j)) for i in range(K) for j in nb[i] if i != j})
                ix["allp"] += [(at + i, at + j) for j in range(K) for i in range(j)]
            at += K; ep += 1
    ix = {k: np.array(v) for k, v in ix.items()}
    hl = [li for li, l in enumerate(hist) if (ix["hold"] & (ix["line"] == li)).sum() >= 5]; ix["holdlines"] = hl
    return ix


def within(x, y, g):
    """Pooled within-group sums of products of [R, T] arrays and the degrees of freedom."""
    G = np.unique(g); I = (g[:, None] == G[None]).astype(float); c = I.sum(0)
    mx, my = x @ I / c, y @ I / c
    return ((x - mx @ I.T) * (y - my @ I.T)).sum(1), len(g) - len(G)


def stats(dev, hold, ix):
    t = ix["tune"]; h = t & ix["hold"]; hl = np.isin(ix["line"], ix["holdlines"]) & ix["hold"]; o = {}
    o["grid_sd_dev"] = np.sqrt(np.divide(*within(dev[:, t], dev[:, t], ix["ep"][t])))
    a, df = within(hold[:, h], hold[:, h], ix["ep"][h]); o["grid_sd_hold"] = np.sqrt(a / df)
    o["grid_slope"] = within(dev[:, h], hold[:, h], ix["ep"][h])[0] / within(dev[:, h], dev[:, h], ix["ep"][h])[0]
    sq = lambda q: ((dev[:, q[:, 0]] - dev[:, q[:, 1]]) ** 2).mean(1)
    o["grid_rough"] = sq(ix["adj"]) / sq(ix["allp"])
    a, df = within(dev, dev, ix["line"]); o["line_sd_dev"] = np.sqrt(a / df)
    o["line_slope"] = within(dev[:, hl], hold[:, hl], ix["line"][hl])[0] / within(dev[:, hl], dev[:, hl], ix["line"][hl])[0]
    ls = np.unique(ix["line"]); md = np.stack([dev[:, ix["line"] == l].mean(1) for l in ls], 1)
    mh = np.stack([hold[:, hl & (ix["line"] == l)].mean(1) for l in ix["holdlines"]], 1)
    o["mean_dev"], o["sd_dev"], o["mean_hold"], o["sd_hold"] = md.mean(1), md.std(1, ddof=1), mh.mean(1), mh.std(1, ddof=1)
    pct = []
    for l in ix["holdlines"]:
        q = hl & (ix["line"] == l); d, y = dev[:, q], hold[:, q]; b = d.argmax(1); pct.append((y < y[np.arange(len(y)), b][:, None]).mean(1))
    o["best_pct"] = np.median(np.stack(pct, 1), 1)
    return o


def cross_rho(sk, eps):
    z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); I = (eps[:, None] == np.unique(eps)[None]).astype(float); c = I.sum(0)
    pairs = (len(eps) ** 2 - (c ** 2).sum()) / 2     # pairs of runs in different episodes: |sum z|^2 less each episode's own
    return ((z.sum(1) ** 2).sum(1) - ((I.T @ z) ** 2).sum((1, 2))) / 2 / pairs if pairs else np.full(len(sk), np.nan)


GATED = ["grid_sd_dev", "grid_sd_hold", "grid_slope", "grid_rough", "line_sd_dev", "line_slope", "mean_dev", "sd_dev", "mean_hold", "sd_hold",
         "best_pct", "rho_cross", "rec_lines"]


# ------------------------------------------------------------------ history
def rank(x):
    x = np.array(x); return int(np.linalg.matrix_rank(x - x.mean(0), tol=0.05)) if len(x) > 1 else 0


def refined(e, wide=False):
    """The ledger's own episode already refined locally: after earlier registrations holding at least two points, every
    later point moves only constants those earlier points varied, by at most the best one's nearest earlier spacing.
    wide: the first attempt's rule, where a constant that had not varied yet counted as spaced over its whole range."""
    x, reg, dev = np.array(e["x"]), np.array(e["reg"]), np.array(e["dev"]); regs = list(dict.fromkeys(reg.tolist()))
    for cut in range(1, len(regs)):
        early = np.isin(reg, regs[:cut])
        if early.sum() < 2: continue
        w = x[early][dev[early].argmax()]; gap = np.abs(x[early] - w); gap = np.where(gap > 1e-9, gap, np.inf).min(0)
        gap = np.where(np.isfinite(gap), gap, 1.0 if wide else 0.0)
        if (np.abs(x[~early] - w) <= gap + 1e-9).all(): return True
    return False


def load(W):
    hist = json.load(open(f"{W}/data/history.json"))
    for l in hist:
        for e in l["episodes"]:
            K = len(e["x"]); e["D"] = min(3, max(1, rank(e["x"]))); e["refined"] = K > 1 and refined(e); e["refined_wide"] = K > 1 and refined(e, True)
            e["fits"] = K > 1 and not e["flat"] and split(K, e["D"])[1] >= 1; e["eligible"] = e["fits"] and not e["refined"]
    return hist


def between(C, h):
    """Correlation matrix of the lines' persistent errors that gives runs of two lines the measured correlation C:
    C / h, clipped to +-0.95 and to a positive semidefinite matrix with unit diagonal. Returns a square root."""
    A = np.clip(np.array(C) / max(h, 1e-6), -0.95, 0.95); np.fill_diagonal(A, 1.0); w, V = np.linalg.eigh(A); X = V * np.sqrt(np.maximum(w, 0))
    return X / np.linalg.norm(X, axis=1, keepdims=True)


def historical(hist, ix):
    f = lambda k: np.array([[np.nan if v is None else v for l in hist for e in l["episodes"] for v in e[k]]], float)
    o = {k: float(v[0]) for k, v in stats(f("dev"), f("hold"), ix).items()}
    tr = [e["rho"] for l in hist for e in l["episodes"] if len(e["x"]) > 1 and not e["flat"] and e["rho"] is not None]
    o["rho_grid"] = float(np.mean(tr)); o["rho_cross"] = float(np.mean([l["rho_cross"] for l in hist if l["rho_cross"] is not None]))
    rec = []
    for li in ix["holdlines"]:           # the current closing rule on the ledger's own readings (display-only re-read)
        l = hist[li]; ep = l["episodes"]; dev = np.array([v for e in ep for v in e["dev"]]); T = len(dev)
        hold = np.array([np.nan if v is None else v for e in ep for v in e["hold"]], float); veto = np.array([v for e in ep for v in e["veto"]])
        ms = min(max(l["msc"], 0), 1); dp = dev >= floor(np.array([dev.var(ddof=1)]), np.array([T / (1 + (T - 1) * ms)]))[0]; plat = dp.copy(); at = 0
        for e in ep:
            K = len(e["x"])
            if K > 1: plat[at:at + K] &= dp[at:at + K][near(np.array(e["x"])[None])[0]].all(1)
            at += K
        ok = plat & veto & (np.nan_to_num(hold, nan=-9) >= floor(np.array([np.nanvar(hold, ddof=1)]), np.array([float(T)]))[0]); rec.append(bool(ok.any()))
    o["rec_lines"] = float(sum(rec)); return o, rec


PAIRS = {}
def kbar(hist, lam):
    """Mean kernel correlation over the tuned episodes' pairs (episodes weighted equally, as rho_grid)."""
    if id(hist) in PAIRS: d, w = PAIRS[id(hist)]; return float((w * np.exp(-d / (2 * lam ** 2))).sum())
    v = []
    for l in hist:
        for e in l["episodes"]:
            if len(e["x"]) > 1 and not e["flat"] and e["rho"] is not None:
                x = np.array(e["x"]); d = ((x[:, None] - x[None]) ** 2).sum(-1)[np.triu_indices(len(x), 1)]; v.append(d)
    PAIRS[id(hist)] = np.concatenate(v), np.concatenate([np.full(len(d), 1 / len(d) / len(v)) for d in v]); return kbar(hist, lam)


def params(v, hist, rho_grid):
    p = dict(zip(NAMES, map(float, v))); p["n"] = (1 - rho_grid) / max(1 - kbar(hist, p["lam"]), 1e-9); return p


# ------------------------------------------------------------------ calibration
def ledgers(hist, ix, p, R, rng):
    dev, hold, rho, rec = [], [], [], np.zeros(R)
    com = np.stack([rng.standard_normal((R, len(hist))) @ between(C, p["h"]).T for C in G["cross"]], 2)   # [R, lines, 2]
    for li, l in enumerate(hist):
        read, oos, sk, xs = sim(l, p, R, rng, "hist", com[:, li]); dev.append(read[..., 0]); hold.append(read[..., 1])
        eps = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])])
        if l["rho_cross"] is not None: rho.append(cross_rho(sk, eps))
        if li in ix["holdlines"]: rec += recommend(read, sk, xs, l["vol"]) >= 0
    o = stats(np.concatenate(dev, 1), np.concatenate(hold, 1), ix); o["rho_cross"] = np.nanmean(np.stack(rho, 1), 1); o["rec_lines"] = rec
    return o


G = {}
def init(W):
    x = json.load(open(f"{W}/data/cross.json")); G["cross"] = [x["dev"], x["hold"]]; G["hist"] = load(W); G["ix"] = index(G["hist"]); G["obs"] = historical(G["hist"], G["ix"])[0]


def distance(job):
    """Scaled misfit of one vector per gated reading: |history - simulated median| over the simulated 95% interval's
    half on that side; <= 1 exactly when the history lies inside the interval. Accepted: every reading <= 1."""
    key, v, R = job; p = params(v, G["hist"], G["obs"]["rho_grid"])
    if p["n"] > 1: return np.full(len(GATED), np.inf), None
    o = ledgers(G["hist"], G["ix"], p, R, np.random.default_rng([SEED, *key])); d, med = [], []
    for k in GATED:
        lo, m, hi = np.quantile(o[k], [0.025, 0.5, 0.975]); x = G["obs"][k]; med.append(m)
        d.append((x - m) / max(hi - m, 1e-9) if x >= m else (m - x) / max(m - lo, 1e-9))
    return np.array(d), np.array(med)


def fit(W, procs):
    """ABC sequential Monte Carlo with Metropolis moves (Drovandi & Pettitt 2011): uniform prior on the box, thresholds
    falling to 1, no importance weights. First on R_FIT ledgers per vector, then the same descent on R_LAST, then
    LAST_MOVES moves at threshold 1. Accepted: vectors that also hold every reading on a second, fresh set of R_LAST."""
    init(W); g = np.random.default_rng([SEED, 0]); dim = len(LO); trace = []; calls = [0]
    with ProcessPoolExecutor(procs, initializer=init, initargs=(W,)) as ex:
        def run(V, R):
            calls[0] += 1; z = list(ex.map(distance, [((calls[0], i), v, R) for i, v in enumerate(V)], chunksize=5))
            return np.array([a for a, _ in z]).reshape(-1, len(GATED)), np.array([b if b is not None else [np.nan] * len(GATED) for _, b in z]).reshape(-1, len(GATED))
        def sweep(X, D, Q, eps, moves, R):
            """Refill the particles over the threshold from those under it, then move all: half by a random walk on the
            particles' covariance, half by a scaled difference of two particles (both symmetric)."""
            good = np.flatnonzero(D.max(1) <= eps); bad = np.flatnonzero(D.max(1) > eps); pick = g.choice(good, len(bad)); X[bad], D[bad], Q[bad] = X[pick], D[pick], Q[pick]
            took = 0; n = len(X)
            for _ in range(moves):
                L = np.linalg.cholesky(2.38 ** 2 / dim * np.cov(X.T) + 1e-8 * np.eye(dim))
                walk = (g.standard_normal(X.shape) @ L.T) * g.choice([0.2, 0.5, 1.0], (n, 1))
                diff = (X[g.integers(0, n, n)] - X[g.integers(0, n, n)]) * g.choice([0.3, 0.6, 1.0], (n, 1)) + 0.01 * (HI - LO) * g.standard_normal(X.shape)
                Y = X + np.where(g.random((n, 1)) < 0.5, walk, diff); inside = np.flatnonzero(((Y >= LO) & (Y <= HI)).all(1))
                E, P = run(Y[inside], R); ok = E.max(1) <= eps; k = inside[ok]; X[k], D[k], Q[k] = Y[k], E[ok], P[ok]; took += ok.sum()
            return X, D, Q, took / (moves * n)
        def descend(X, D, Q, R, gens, stage):
            for _ in range(gens):
                eps = max(1.0, float(np.quantile(D.max(1), KEEP))); X, D, Q, took = sweep(X, D, Q, eps, MOVES, R)
                trace.append(dict(stage=stage, generation=len(trace) + 1, threshold=round(eps, 3), moved=round(float(took), 3), distinct=len(np.unique(X, axis=0)))); print(trace[-1], flush=True)
                np.savez(f"{W}/out/fit_state.npz", X=X, D=D, Q=Q)
                if eps <= 1.0: return X, D, Q, True
            return X, D, Q, False
        X = LO + (HI - LO) * g.random((INIT * N_PART, dim)); D, Q = run(X, R_FIT); np.savez(f"{W}/out/fit_prior.npz", X=X, D=D, Q=Q)
        best = np.argsort(D.max(1))[:N_PART]; X, D, Q = X[best], D[best], Q[best]
        X, D, Q, reached = descend(X, D, Q, R_FIT, MAX_GEN, "search"); D, Q = run(X, R_LAST); took = 0.0
        if reached: X, D, Q, reached = descend(X, D, Q, R_LAST, LAST_GEN, "last")
        if reached: X, D, Q, took = sweep(X, D, Q, 1.0, LAST_MOVES, R_LAST)
        D2, _ = run(X, R_LAST); keep = (D.max(1) <= 1) & (D2.max(1) <= 1) if reached else np.zeros(len(X), bool)
    A, QA = X[keep], Q[keep]; distinct = len(np.unique(A, axis=0)); obs = G["obs"]; worst = np.maximum(D, D2); top = worst.max(1).argmin()
    res = dict(trace=trace, reached=reached, last_moved=round(float(took), 3), particles=len(X), vectors=len(A), distinct=distinct, observed=obs,
               missed_first=dict(zip(GATED, (D > 1).sum(0).tolist())), missed_second=dict(zip(GATED, (D2 > 1).sum(0).tolist())), median_misfit=dict(zip(GATED, np.median(D2, 0).round(3).tolist())),
               closest=dict(misfit=float(worst[top].max()), vector=dict(zip(NAMES, X[top].round(3).tolist())), per_reading=dict(zip(GATED, worst[top].round(3).tolist())), simulated_median=dict(zip(GATED, Q[top].round(3).tolist()))))
    if distinct:
        wq = lambda x: np.quantile(x, [.1, .5, .9]).round(3).tolist()
        n = np.array([params(v, G["hist"], obs["rho_grid"])["n"] for v in A]); res["quantiles"] = {k: wq(A[:, i]) for i, k in enumerate(NAMES)}; res["quantiles"]["n"] = wq(n)
        res["simulated_median"] = {k: wq(QA[:, j]) for j, k in enumerate(GATED)}; res["real_surface_share"] = float((A[:, NAMES.index("a")] * np.sqrt(A[:, NAMES.index("phi_g")]) >= 0.1).mean())
    res["differing_episodes"] = sum(e["eligible"] for l in G["hist"] for e in l["episodes"])
    res["gate_calibrated"] = distinct >= MIN_ACC; res["gate_effect"] = bool(distinct and res["real_surface_share"] >= 0.1)
    np.savez(f"{W}/out/fit.npz", accepted=A, X=X, D=D, D2=D2, Q=Q); json.dump(res, open(f"{W}/out/fit.json", "w"), indent=1); print(json.dumps(res, indent=1))


# ------------------------------------------------------------------ comparison
def pair(job):
    """One batch of lines, both arms on the same draws: per line dU, dP, differ, and each arm's readings."""
    st, p, R, key, prior = job; out = []
    for arm in ("cur", "new"):
        read, oos, sk, xs = sim(st, p, R, np.random.default_rng(key), arm); out.append(score(read, oos, sk, xs, st["vol"], prior))
    (u0, p0, k0, t0), (u1, p1, k1, t1) = out
    return np.stack([u1 - u0, p1.astype(float) - p0, ((k0 >= 0) != (k1 >= 0)) | (t0 != t1), u0, u1, p0, p1, k0 >= 0, k1 >= 0,
                     (k0 >= 0) & (t0 <= 0), (k1 >= 0) & (t1 <= 0)], 1).astype(np.float32)


def ci(x): h = 1.96 * x.std(ddof=1) / math.sqrt(len(x)); return [float(x.mean()), float(x.mean() - h), float(x.mean() + h)]


def cells(med):
    out = {}
    for edge in (0.0, 1.0, 2.0):
        for keep in (0.3, 0.9):
            for vol in (0.15, 0.30):
                for surf, (a, lam) in dict(flat=(0.0, 0.5), plateau=(0.5, 0.5), spike=(0.5, 0.1)).items():
                    for K, D in ((5, 1), (9, 2), (25, 2)):
                        p = dict(med, m=edge, s=0.0, a=a, lam=lam, phi_c=keep, phi_g=keep)
                        one = dict(x=[[0.0]], flat=False, eligible=False, D=1); g = dict(x=[[0.0] * D] * K, flat=False, eligible=True, D=D)
                        st = dict(episodes=[one] * 4 + [g] + [one] * 4 + [g] + [one] * 2, n_veto=1, dev_days=1096, vol=vol)
                        out[f"edge={edge} keep={keep} vol={vol} {surf} K={K} D={D}"] = (st, p)
    return out


def population(ex, W, hist, ps, tag, prior=0, use=1, acts=None):
    """Every accepted vector on every ledger line, equally often: differences with a two-level bootstrap interval."""
    per = math.ceil(POP_LINES / len(ps) / len(hist)); H = [dict(l, episodes=[dict(e, **(acts(e) if acts and e["eligible"] else {})) for e in l["episodes"]]) for l in hist]
    x = np.stack(list(ex.map(pair, [(l, p, per, [SEED, use, i, j], prior) for i, p in enumerate(ps) for j, l in enumerate(H)], chunksize=16))).reshape(len(ps), len(hist) * per, -1)
    np.savez_compressed(f"{W}/out/{tag}.npz", x=x); g = np.random.default_rng([SEED, 9]); vm = x.mean(1); vs = x.std(1, ddof=1) / math.sqrt(x.shape[1])
    ii = g.integers(0, len(ps), (BOOT, len(ps))); bs = (vm[ii] + vs[ii] * g.standard_normal((*ii.shape, vm.shape[1]))).mean(1); m = vm.mean(0)
    q = lambda k: [float(m[k]), *map(float, np.quantile(bs[:, k], [0.025, 0.975]))]
    return dict(lines=int(x.shape[0] * x.shape[1]), dU=q(0), dP=q(1), differ=float(m[2]), U=[float(m[3]), float(m[4])], P=[float(m[5]), float(m[6])],
                recommended=[float(m[7]), float(m[8])], recommended_oos_le_0=[float(m[9]), float(m[10])], differing_lines=int(x[..., 2].sum()))


def compare(W, procs):
    f = json.load(open(f"{W}/out/fit.json")); init(W); hist = G["hist"]
    if not (f["gate_calibrated"] and f["gate_effect"]): print("calibration gate not met: INCONCLUSIVE, no comparison"); return
    A = np.load(f"{W}/out/fit.npz")["accepted"]; ps = [params(v, hist, G["obs"]["rho_grid"]) for v in A]; res = {}
    med = {k: f["quantiles"][k][1] for k in [*NAMES, "n"]}; cs = cells(med); res["cell_base"] = med; few = lambda e: len(e["x"][0]) <= 3
    row = lambda y: dict(lines=len(y), dU=ci(y[:, 0]), dP=ci(y[:, 1]), differ=float(y[:, 2].mean()), U=[float(y[:, 3].mean()), float(y[:, 4].mean())], P=[float(y[:, 5].mean()), float(y[:, 6].mean())])
    with ProcessPoolExecutor(procs) as ex:
        res["population"] = population(ex, W, hist, ps, "population")
        B = 20; jobs = [(st, p, CELL_LINES // B, [SEED, 2, c, b], 0) for c, (st, p) in enumerate(cs.values()) for b in range(B)]
        x = np.stack(list(ex.map(pair, jobs, chunksize=1))).reshape(len(cs), CELL_LINES, -1); np.savez_compressed(f"{W}/out/cells.npz", x=x, names=list(cs))
        res["cells"] = {n: row(y) for n, y in zip(cs, x)}; res.update(judge(res)); json.dump(res, open(f"{W}/out/compare.json", "w"), indent=1)
        # report only, after the verdict is fixed
        res["report_prior250"] = population(ex, W, hist, ps, "population_prior250", 250, 3)
        res["report_few_fixed"] = population(ex, W, hist, ps, "population_few_fixed", 0, 4, lambda e: dict(eligible=few(e)))
        res["report_few_follow"] = population(ex, W, hist, ps, "population_few_follow", 0, 4, lambda e: dict(eligible=few(e), follow=few(e)))
        near_limit = [n for n in cs if n in ("edge=2.0 keep=0.3 vol=0.3 spike K=25 D=2", "edge=2.0 keep=0.9 vol=0.15 spike K=25 D=2", "edge=1.0 keep=0.3 vol=0.3 spike K=25 D=2")]
        x = np.stack(list(ex.map(pair, [(*cs[n], 2000, [SEED, 5, c, b], 0) for c, n in enumerate(near_limit) for b in range(5 * CELL_LINES // 2000)]))).reshape(len(near_limit), -1, 11)
        res["report_near_limit"] = {n: row(y) for n, y in zip(near_limit, x)}
    json.dump(res, open(f"{W}/out/compare.json", "w"), indent=1); print(json.dumps({k: v for k, v in res.items() if k != "cells"}, indent=1))


def judge(res):
    pop, cs = res["population"], res["cells"]; half = lambda c: (c[2] - c[1]) / 2; bad = []   # (clause, resolved)
    keeps = lambda c: c[0] >= 0 and c[1] >= -DELTA
    if pop["differing_lines"] == 0:
        if not all(keeps(c["dP"]) for c in cs.values()): bad.append(("exception: P in a cell", all(half(c["dP"]) <= DELTA for c in cs.values())))
        if not any(c["differ"] > 0 and c["dU"][1] > 0 for c in cs.values()): bad.append(("exception: no cell improves U", True))
    else:
        if not pop["dU"][1] > 0: bad.append(("rule 1: U", pop["dU"][2] < DELTA))
        if not keeps(pop["dP"]): bad.append(("rule 1: P", half(pop["dP"]) <= DELTA))
    for n, c in cs.items():
        for k in ("dU", "dP"):
            if c[k][1] < -DELTA: bad.append((f"rule 2: {k} {n}", half(c[k]) <= DELTA))
    return dict(failed_clauses=bad, verdict="PASS" if not bad else "FAIL" if any(r for _, r in bad) else "INCONCLUSIVE")


def describe(W):
    init(W); hist = G["hist"]; ix = index(hist); obs, rec = historical(hist, ix); E = [(l, e) for l in hist for e in l["episodes"]]; from_k = {}
    for _, e in E: key = f"K={len(e['x'])} D={e['D'] if len(e['x']) > 1 else 0}"; from_k[key] = from_k.get(key, 0) + 1
    win = [np.array(e["x"])[np.argmax(e["dev"])][0] for _, e in E if len(e["x"]) >= 3 and not e["flat"] and e["D"] == 1]
    res = dict(lines=[dict(gen=l["gen"], name=l["name"], closed=l["closed"], runs=sum(len(e["x"]) for e in l["episodes"]), cores=len(l["episodes"]), tuned=sum(len(e["x"]) > 1 for e in l["episodes"]),
                           flat=sum(e["flat"] for e in l["episodes"]), fits=sum(e["fits"] for e in l["episodes"]), refined=sum(e["fits"] and e["refined"] for e in l["episodes"]), refined_wide=sum(e["fits"] and e["refined_wide"] for e in l["episodes"]),
                           eligible=sum(e["eligible"] for e in l["episodes"]), dev_days=l["dev_days"], vol=round(l["vol"], 3), n_veto=l["n_veto"], rho_cross=l["rho_cross"],
                           holdouts=sum(h is not None for e in l["episodes"] for h in e["hold"])) for l in hist],
               episodes=from_k, unaligned=sum(not e["aligned"] for _, e in E), observed=obs, reread_recommends=rec, winner_position=[round(float(w), 2) for w in win],
               large_enough=[dict(line=l["name"], gen=l["gen"], K=len(e["x"]), D=e["D"], batches=len(set(e["reg"])), refined=e["refined"], refined_wide=e["refined_wide"]) for l, e in E if e["fits"]],
               lines_with_eligible=sum(any(e["eligible"] for e in l["episodes"]) for l in hist),
               cross={k: dict(zip(("min", "median", "mean", "max"), [round(float(f(np.array(C)[np.triu_indices(len(hist), 1)])), 3) if len(hist) > 1 else None for f in (np.min, np.median, np.mean, np.max)])) for k, C in zip(("dev", "hold"), G["cross"])})
    json.dump(res, open(f"{W}/out/describe.json", "w"), indent=1); print(json.dumps(res, indent=1))


if __name__ == "__main__":
    cmd, W = sys.argv[1:3]; procs = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    dict(describe=lambda: describe(W), fit=lambda: fit(W, procs), compare=lambda: compare(W, procs))[cmd]()
```

### smoke.py

```python
"""Smoke checks on synthetic data only: python smoke.py W"""
import sys, numpy as np, euler_sim as S
if __name__ == "__main__":
    W = sys.argv[1]
    for K, D in ((5, 2), (6, 3), (8, 3), (9, 2), (9, 3), (21, 3), (25, 2)):
        for n in (K, *S.split(K, D)):
            x = S.design(n, D); assert n == 1 or (x.min(0) == 0).all() and (x.max(0) == 1).all()
    for K, D in ((5, 1), (25, 2)): assert all(np.allclose(S.design(n, D), S.unstretched(n, D)) for n in (K, S.split(K, D)[0]))
    print("every grid reaches both ends; K = 5, D = 1 and the K = 25 lattices are unchanged")
    H = [dict(l) for l in S.load(W)]; e = dict(x=[[0, .5], [.5, .5], [1, .5], [.5, 0], [.5, 1]], reg=[1, 1, 1, 2, 2], dev=[0, 1, 0, 0, 0], flat=False, eligible=True, D=2, follow=True)
    truth = dict(zip(S.NAMES, (0.0, 0.7, 1.2, 0.5, 0.4, 0.4, 0.4, 0.4, 0.5, 0.7, 0.4, 1.2, 0.15, 1.5, 0.4)), n=.1); st = dict(H[0], episodes=[H[0]["episodes"][0], e, H[0]["episodes"][0]])
    read, _, _, xs = S.sim(st, truth, 1000, np.random.default_rng(1), "cur"); k = len(st["episodes"][0]["x"]); b = read[:, k:k + 3, 0].argmax(1)
    want = np.clip(np.array([0, .5, 1])[b][:, None], 0, 1); print("a later batch moves from the simulated best point:", np.allclose(xs[1][:, 3:, 0], want), "and keeps the recorded steps:", np.allclose(xs[1][:, 3:, 1], [0, 1]))
    S.POP_LINES, S.CELL_LINES, S.BOOT = 4000, 400, 200; S.compare(W, 4)
```

## 9. 结果：FAIL，不改

条款 1 过：总体 U 有提高，P 没有变差。条款 2 不过：108 格里 **1 格**的 ΔU 下端是 -0.0209，越过 −0.02；半宽 0.0059 ≤ δ，按预注册的写法算分辨得清，判 FAIL。规则不加。

| 总体（新 − 现行） | 线数 | 两组不同的线 | ΔU [95%] | ΔP [95%] |
|---|---|---|---|---|
| **校准总体** | 404,768 | 7.6% | **+0.0019 [+0.0012, +0.0025]** | **+0.0011 [+0.0006, +0.0016]** |
| 只报告：留出期另计 250 个试验 | 404,768 | 4.4% | +0.0014 [+0.0008, +0.0021] | +0.0006 [+0.0002, +0.0010] |
| 只报告：8 段，现行组为固定网格 | 404,768 | 4.4% | +0.0010 [+0.0005, +0.0015] | +0.0004 [-0.0000, +0.0007] |
| 只报告：8 段，**现行组按账本批次跟进** | 404,768 | 4.3% | +0.0004 [-0.0002, +0.0009] | +0.0002 [-0.0002, +0.0006] |

**每条线的收益**：U 由 0.2150 升到 0.2169，约 +0.002，是 δ 的十分之一；区间上端 +0.0025，排除了更大的好处。

### 9.1 越线的那一格

真实优势 1、延续 0.3、波动 15%、尖峰、K = 25、D = 2：

| 读数 | 线数 | ΔU [95%] |
|---|---|---|
| 判决所用 | 40,000 | -0.0150 [-0.0209, -0.0092] |
| 第二次尝试的同一格（摆法相同） | 40,000 | -0.0052 [-0.0110, +0.0006] |
| 事后：全新的线（`breach.py`，不改判决） | 200,000 | -0.0094 [-0.0120, -0.0068] |

- 损失是真的，约 −0.009，但在允许的 0.02 之内。这次越线主要是抽样。
- 它不是第 1 节点名的那一格。预先安排多读的三个贴线格，各 200,000 条线，ΔU 为 −0.0083、−0.0095、−0.0092，下端都高于 −0.02。
- 每格 40,000 条线够检出 0.02 的差别，却不够让真实损失约 0.01 的格子稳定通过：这种格子每次约有 8% 的机会越线，而尖峰、K = 25 的格子有好几个。这是预注册的样本量设计的不足。

### 9.2 更重要的读数：现行组若会跟进，好处就看不出来

同样只让 8 段起作用时，对固定网格 ΔU 为 +0.0010 [+0.0005, +0.0015]；对按账本批次跟进的现行组，为 +0.0004 [-0.0002, +0.0009]，与 0 分不开。第 4 节说过，账本里这 12 段全都是分批完成的。所以总体上那点提高，可能有一部分只是因为判决用的现行组不会跟进。两份区间有重叠，这只是提示，没有证明。

### 9.3 各曲面与预算（12 格平均的 ΔU；括号内为最低到最高）

| 曲面 | K = 5, D = 1 | K = 9, D = 2 | K = 25, D = 2 |
|---|---|---|---|
| 平 | -0.0001（-0.0006 到 +0.0002）| -0.0003（-0.0037 到 +0.0016）| +0.0005（-0.0016 到 +0.0022）|
| 平台 | +0.0007（-0.0008 到 +0.0028）| +0.0079（+0.0011 到 +0.0149）| +0.0019（-0.0046 到 +0.0102）|
| 尖峰 | +0.0022（-0.0003 到 +0.0046）| +0.0080（+0.0010 到 +0.0142）| -0.0057（-0.0150 到 +0.0058）|

每格 40,000 条线，半宽最大 0.0059。K = 9 的 36 格都过，第二次尝试的失败确实来自网格不碰边。预算大、曲面尖时，第二步全押在一处，平均有损失。

### 9.4 对预测的核对

- 说中：总体 ΔU 约 +0.002、ΔP 约 +0.001，条款 1 过；K = 9 格都过；按批次跟进的现行组使差别与 0 分不开。
- PASS 的把握估了约六成，结果是 FAIL。原因与预想的相同（只因抽样越线），但越线的是另一格：我只估了一格的风险，没有把其他尖峰、K = 25 格的风险加起来。

### 9.5 局限

- 摆法是看了第二次尝试的结果后选的；总体结果基本是换种子重复。
- 按批次跟进的读数只覆盖 8 段；其中一段有 3 列坐标而网格只用 2 维，两份 8 段报告的随机数在那条线上因此不完全相同。
- 校准模型的局限同第二次尝试第 14.5 节。

### 9.6 下一步

不建议再用同样的现行组、只把每格样本加大重跑。那样多半会 PASS，但只说明新规则胜过一个不会跟进的现行组，而且是同一问题的第四次判决。

真正没回答的问题是第 9.2 节：若继续，新的预注册应把**按账本批次跟进**定为判决用的现行组，让 12 段都能模拟（先写定多列坐标怎样做平台检查），格子用同样的现行组，每格至少 200,000 条线。依现有读数，预期 ΔU 不超过约 0.001，多半与 0 分不开。

三种读法下，每条线的收益上端都不超过约 0.0025。是否还值得做，由所有者决定。

原始输出：`/tmp/euler-rule-a3-20261223/`（`out/compare.json`、`population*.npz`、`cells.npz`、`compare.log`、`breach.json`；`scripts/`）。临时目录会被清理，脚本全文在本文。

### 9.7 事后脚本 breach.py（不在预注册内）

SHA-256 `77bb77b91751002aee903f9b4a0c3539dc9eba159d353af37499dfccc7a28899`。

```python
"""POST HOC, reported only: the one cell that crossed the limit, read on 200,000 fresh lines. python breach.py W [PROCS]"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, euler_sim as S
NAME = "edge=1.0 keep=0.3 vol=0.15 spike K=25 D=2"
if __name__ == "__main__":
    W = sys.argv[1]; st, p = S.cells(json.load(open(f"{W}/out/compare.json"))["cell_base"])[NAME]
    with ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 6) as ex: x = np.concatenate(list(ex.map(S.pair, [(st, p, 2000, [S.SEED, 6, b], 0) for b in range(100)])))
    res = {NAME: dict(lines=len(x), dU=S.ci(x[:, 0]), dP=S.ci(x[:, 1]))}; json.dump(res, open(f"{W}/out/breach.json", "w"), indent=1); print(json.dumps(res))
```
