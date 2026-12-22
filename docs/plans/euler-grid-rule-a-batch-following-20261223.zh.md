# 粗到细（Euler）网格对"按批次跟进"的现行组：规则 A 第四次尝试预注册（2026-12-23）

状态：预注册，比较尚未运行。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Coarse-to-fine (Euler) grid refinement, each refinement counted in K"一行。只改一处：现行组怎样模拟。按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 判。只做实验：不改技能、产品代码、账本结构或收盘门槛；通过也只记录。

所有者原话（2026-12-23）：「run a fourth attempt against the batch-following arm」；「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

## 1. 已经看到过什么：这不是盲的检验

- [第一次](euler-grid-rule-a-experiment-20261222.zh.md)：校准没过，没有比较。
- [第二次](euler-grid-rule-a-second-attempt-20261223.zh.md)：FAIL，总体 ΔU −0.0004 [−0.0009, +0.0001]；网格不碰边。
- [第三次](euler-grid-rule-a-full-range-20261223.zh.md)：FAIL，总体 ΔU +0.0019 [+0.0012, +0.0025]，108 格里一格因抽样越线。现行组是一次跑完的固定网格。
- **第三次的只报告读数**：同样 8 段，对固定网格 ΔU +0.0010 [+0.0005, +0.0015]，对按账本批次跟进的现行组 +0.0004 [−0.0002, +0.0009]。**本次就是把后一种现行组定为判决用的**，扩到全部 12 段和 108 格。
- 这是同一行的第四次判决。跟进的现行组下，其余 4 段和所有格子都没有读过。冒烟只在人造账本上读过总体数字；真实校准下只核对过新旧代码逐位相同。

## 2. 唯一的改动：现行组按批次跟进

**理由**：账本里起作用的 12 段全都先登记 1 个点，再分 1 到 11 批登记，每批从当时最好的点出发。`research-round` 要求一批跑完才读，并不禁止看完再登记下一批。所以这才是今天的流程，固定网格不是。

**总体（12 段）**：

- 第一批用账本坐标。之后每批保持账本里"相对当时最好点的位移"，从模拟里当时开发期夏普最高的点出发。
- 位移出界或落在已试的点上时，依次改用反向位移，再试二分之一、四分之一、八分之一；都不行才截到 [0, 1]。第三次是直接截断，会重复已试的点，白费现行组的试验；真实的 Agent 不会这样登记。这一改动对现行组有利，另报截断的结果。

**多列坐标怎样做平台检查**（第三次留下的问题）：每点的邻点取全部坐标上最近的 2·D 个点，D = min(3, 该段坐标的秩)，与新规则那组的邻点数相同。第三次那 8 段的邻点不变。技能的原文是每个常数各走一步的邻点；最大最小距离网格没有这种邻点，两组只能用同一近似。另报"2·列数"的结果。

**格子**：现行组按账本的常见画法走：先跑中心点，之后每批 2 点，只动一个常数，往两边各一步，各常数轮流。第一次动它走 0.5，每再动一次减半，不小于 0.125。依据是这 12 段：首批全是 1 点；38 个后续批次中 28 个为 2 点；86 个后续点中 52 个只动一个常数；首次位移的中位数 0.5，再次 0.3，最小 0.14。

其余照旧：新规则的两步（K1 = max(D+2, round(0.36K))，触及两端的网格，D 最多 3）、收盘规则、U、P、规则 A、δ = 0.02、判决写法、模型、归类、108 格的参数、区间算法。

## 3. 校准：沿用，不重拟合

校准用账本自己的坐标，不读两组的画法。沿用第二次的 552 个接受向量（`fit.npz`，SHA-256 `e127afed0364e266d9dede628dd965eab48bb94a2d0d3489ed8cc31886240c59`），两道关卡都已通过。不重新读账本。12 段两组不同，例外条款不适用。

## 4. 样本量、种子、判决

- **每格 200,000 条线**，半宽预计 ≤ 0.0027。第三次每格 40,000 条，真实损失约 0.01 的格子每次约有 8% 的机会只因抽样越线；现在这种格子几乎不会。
- **总体至少 4,000,000 条线**，半宽预计约 0.0002，能分辨约 0.0004 的差别。
- 种子 **202612239**，没有用过。用途：1 总体，2 格子，3 另计 250 个试验，4 其余只报告的总体，9 自助法。
- 判决由总体与 108 格决定，一次跑定，不加样本、不换种子。判决写法照旧：条款不过且半宽 ≤ δ（总体 ΔU 则为区间上端 < δ）为 FAIL，否则为 INCONCLUSIVE。

**只报告，不改判决**（各至少 1,600,000 条线）：留出期另计 250 个试验；现行组换回固定网格（12 段）；同一种子下的跟进组；截断而不避开重复；平台邻点取 2·列数；新规则的 D 取完整的秩而不是最多 3。

## 5. 预测

- 总体 ΔU 在 −0.001 与 +0.001 之间，最可能与 0 分不开或略低于 0：多列的 4 段里，现行组会动 4 到 12 个常数，新规则只动 3 个。
- 换回固定网格会重现约 +0.002。
- 格子：平曲面约为 0；尖峰 K = 25 最可能越过 −δ，因为现行组自己就是逐步减半的。
- PASS 的把握约一成。

**每种结果的意思**：FAIL 且总体区间上端很小，说明对今天的流程，这条规则没有值得要的好处，不再是"功效不够"。PASS 只记录，并写明每条线的收益。

## 6. 局限（事先知道的）

- 现行组的选择来自看过的结果（第 1 节）。
- 账本的位移是当时的 Agent 看着真实读数定的；模拟里照搬位移的方向和大小，只换了出发点。真实 Agent 会更灵活，所以仍可能低估现行组。
- 格子的批次画法是概括出来的一种，不是账本的抽样。
- 校准模型的局限同第二次尝试第 14.5 节。

## 7. 脚本

目录 `/tmp/euler-rule-a4-20261223/scripts`，运行 `euler_sim.py compare W`。冒烟结果：关掉新增部分后，与第三次保存的三份总体输出抽查 420 批逐位相同；没有曲面时两组相同；随机出发点下重复点的比例最高 4.3%（K = 25 的格子）。

- `euler_sim.py`：SHA-256 `c3a629e166ca956c0729ec671ff7341020fec091fa867d4fcd05d538bd616a62`
- `smoke.py`：SHA-256 `993aee4b2a6ac0c8b0cb807bdab6ff9fa7e79e33c29d300e30d4aa71afb0b3f5`

### euler_sim.py

```python
"""Rule A experiment: two-stage (coarse, then local) grid against batches that follow the best point so far, at an equal trial budget K.
Specification: docs/plans/euler-grid-rule-a-batch-following-20261223.zh.md. Usage: python euler_sim.py CMD W [PROCS]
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

SEED, DELTA = 202612239, 0.02
NAMES = ["m", "s", "bF", "sF", "tau", "phi_c", "a", "lam", "phi_g", "rho_c", "kap", "T", "pb", "B", "h"]
LO = np.array([-1.0, 0.1, 0.0, 0.0, 0.05, 0.0, 0.0, 0.05, 0.0, 0.0, 0.0, -1.0, 0.0, 0.3, 0.0])
HI = np.array([1.0, 1.5, 3.0, 1.5, 1.2, 1.0, 1.0, 1.5, 1.0, 1.0, 1.0, 3.0, 0.5, 3.0, 1.0])
N_PART, INIT, MAX_GEN, LAST_GEN, KEEP, MOVES, LAST_MOVES, MIN_ACC = 800, 6, 45, 15, 0.6, 3, 8, 50
R_FIT, R_LAST = 100, 400          # simulated ledgers per vector: search generations, last generation
POP_LINES, REPORT_LINES, CELL_LINES, BOOT = 4000000, 1600000, 200000, 2000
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


def moves(e):
    """The ledger's batches: the first one's points, then each later batch's moves from the best point registered before it."""
    x, reg, dev = np.array(e["x"], float), np.array(e["reg"]), np.array(e["dev"]); done, out = np.zeros(len(x), bool), []
    for b in dict.fromkeys(reg.tolist()):
        new = reg == b; out.append(x[new] - (x[done][dev[done].argmax()] if done.any() else 0)); done |= new
    return out


def ledger_like(K, D):
    """The cells' batches, in the ledger's usual pattern: the centre alone, then pairs that move one constant both ways,
    the constants in turn, by 0.5 on the first visit and half the last step on each return, never under 0.125."""
    out = [np.full((1, D), 0.5)]
    for b in range((K - 1) // 2): m = np.zeros((2, D)); m[:, b % D] = np.array([-1, 1]) * max(0.5 / 2 ** (b // D), 0.125); out.append(m)
    return out


def place(best, move, tried):
    """[R, D] points: `move` from `best`; where that leaves the range or repeats a tried point, the mirrored move, then
    both at a half, a quarter and an eighth; clipped to the range when all eight fail."""
    x = np.clip(best + move, 0, 1); todo = np.ones(len(best), bool)
    for c in (1, -1, .5, -.5, .25, -.25, .125, -.125):
        y = best + c * move; ok = todo & ((y >= -1e-9) & (y <= 1 + 1e-9)).all(1) & (np.abs(tried - y[:, None]).max(2) > 1e-6).all(1)
        x[ok] = np.clip(y[ok], 0, 1); todo &= ~ok
    return x


# ------------------------------------------------------------------ one line structure, R lines
def sim(st, p, R, rng, arm, common=None):
    """R lines of structure `st` under parameters `p`. arm: 'hist' (the ledger's own coordinates, calibration),
    'cur' (eligible episodes in batches that follow the best point so far; on one fixed coarse design without 'moves') or 'new' (eligible episodes in two stages). The draws do not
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
            follow = split_it and e.get("moves") is not None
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
            elif follow:      # every batch is placed from the best development reading so far
                parts, pts = [], np.zeros((R, 0, len(e["x"][0])))
                for b, mv in enumerate(e["moves"]):
                    if b:
                        rd = np.concatenate([q[0] + se[0] * q[2][..., 0] for q in parts], 1); best = pts[r, rd.argmax(1)]; at_b = np.zeros((R, 0, mv.shape[1]))
                        for m in mv: at_b = np.concatenate([at_b, (np.clip(best + m, 0, 1) if e.get("clip") else place(best, m, np.concatenate([pts, at_b], 1)))[:, None]], 1)
                    else: at_b = np.broadcast_to(mv, (R, *mv.shape))
                    pts = np.concatenate([pts, at_b], 1); parts.append(at_points(at_b))
                x = pts; dd, oo, ee = (np.concatenate(v, 1) for v in zip(*parts))
            else:
                x = np.broadcast_to(design(K, D) if split_it else np.array(e["x"]), (R, K, D)); dd, oo, ee = at_points(x)
        else:
            x = np.broadcast_to(np.array(e["x"]), (R, K, D)); dd, oo = np.repeat(d[:, None], K, 1), np.repeat(o[:, None], K, 1); ee = np.repeat(et[:, None], K, 1)
        rd = np.concatenate([dd[..., None], np.repeat(oo[..., None], 1 + nv, 2)], 2) + se * ee[..., :2 + nv]
        read[:, at:at + K], oos[:, at:at + K], sk[:, at:at + K] = rd, oo, ee[..., 2 + nv:]; at += K
        xs.append((x, min(3, D)) if tuned and arm == "cur" and split_it and e.get("moves") is not None and not e.get("all_columns") else (x, x.shape[2]))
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


def near(x, n=None):
    """Each point's grid neighbours: its 2 n nearest points, n the constants the grid varies (adjacent points for D = 1)."""
    R, K, D = x.shape; n = n or D
    if K == 1: return None
    if D == 1:
        o = x[..., 0].argsort(1, kind="stable"); rank = o.argsort(1, kind="stable"); r = np.arange(R)[:, None]
        return np.stack([o[r, np.maximum(rank - 1, 0)], o[r, np.minimum(rank + 1, K - 1)]], 2)
    d = ((x[:, :, None] - x[:, None]) ** 2).sum(-1); d[:, np.arange(K), np.arange(K)] = np.inf
    return d.argsort(2, kind="stable")[:, :, :min(2 * n, K - 1)]


def recommend(read, sk, xs, vol, prior=0):
    """Index of the recommended trial per line, -1 for none: highest development Sharpe among the trials that pass the
    development gate with every grid neighbour, every whole veto year and the holdout gate."""
    R, T, _ = read.shape; dev, hold = read[..., 0], read[..., 1]; r = np.arange(R)[:, None, None]
    ms = np.clip(msc(sk), 0, 1); neff = T / (1 + (T - 1) * ms)
    dp = dev >= floor(dev.var(1, ddof=1), neff)[:, None]; plat = dp.copy(); at = 0
    for x, n in xs:
        K = x.shape[1]
        if K > 1: plat[:, at:at + K] &= dp[:, at:at + K][r, near(x, n)].all(2)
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
                        one = dict(x=[[0.0]], flat=False, eligible=False, D=1); g = dict(x=[[0.0] * D] * K, flat=False, eligible=True, D=D, moves=ledger_like(K, D))
                        st = dict(episodes=[one] * 4 + [g] + [one] * 4 + [g] + [one] * 2, n_veto=1, dev_days=1096, vol=vol)
                        out[f"edge={edge} keep={keep} vol={vol} {surf} K={K} D={D}"] = (st, p)
    return out


def population(ex, W, hist, ps, tag, prior=0, use=1, acts=lambda e: dict(moves=moves(e)), lines=None):
    """Every accepted vector on every ledger line, equally often: differences with a two-level bootstrap interval."""
    per = math.ceil((lines or POP_LINES) / len(ps) / len(hist)); H = [dict(l, episodes=[dict(e, **(acts(e) if e["eligible"] else {})) for e in l["episodes"]]) for l in hist]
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
    med = {k: f["quantiles"][k][1] for k in [*NAMES, "n"]}; cs = cells(med); res["cell_base"] = med
    row = lambda y: dict(lines=len(y), dU=ci(y[:, 0]), dP=ci(y[:, 1]), differ=float(y[:, 2].mean()), U=[float(y[:, 3].mean()), float(y[:, 4].mean())], P=[float(y[:, 5].mean()), float(y[:, 6].mean())])
    with ProcessPoolExecutor(procs) as ex:
        res["population"] = population(ex, W, hist, ps, "population")
        B = CELL_LINES // min(2000, CELL_LINES); jobs = [(st, p, CELL_LINES // B, [SEED, 2, c, b], 0) for c, (st, p) in enumerate(cs.values()) for b in range(B)]
        it = ex.map(pair, jobs, chunksize=4)      # one cell in memory at a time; the lines themselves are not kept
        res["cells"] = {n: row(np.concatenate([next(it) for _ in range(B)])) for n in cs}; res.update(judge(res)); json.dump(res, open(f"{W}/out/compare.json", "w"), indent=1)
        # report only, after the verdict is fixed
        rep = lambda tag, acts, prior=0, use=3: res.update({f"report_{tag}": population(ex, W, hist, ps, f"population_{tag}", prior, use, acts, REPORT_LINES)})
        rep("prior250", lambda e: dict(moves=moves(e)), 250)
        rep("fixed", lambda e: {}, use=4); rep("follow", lambda e: dict(moves=moves(e)), use=4)      # the same seeds: how much a current arm that follows matters
        rep("clip", lambda e: dict(moves=moves(e), clip=True), use=4); rep("all_columns", lambda e: dict(moves=moves(e), all_columns=True), use=4)
        rep("full_rank", lambda e: dict(moves=moves(e), D=max(1, rank(e["x"])), eligible=split(len(e["x"]), max(1, rank(e["x"])))[1] >= 1), use=4)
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
"""Smoke checks: python smoke.py W OLD. OLD is the third attempt's folder; its saved lines must come out bit for bit
when this script's additions are switched off. Everything else runs on synthetic data in W/smoke."""
import sys, numpy as np, euler_sim as S
if __name__ == "__main__":
    W, OLD = sys.argv[1:3]; S.init(W); hist = S.G["hist"]; ps = [S.params(v, hist, S.G["obs"]["rho_grid"]) for v in np.load(f"{W}/out/fit.npz")["accepted"]]; now, S.SEED = S.SEED, 202612237
    few = lambda e: len(e["x"][0]) <= 3
    for tag, use, acts in (("population", 1, lambda e: {}), ("population_few_fixed", 4, lambda e: dict(eligible=few(e))), ("population_few_follow", 4, lambda e: dict(eligible=few(e), moves=S.moves(e) if few(e) else None, clip=True))):
        old = np.load(f"{OLD}/out/{tag}.npz")["x"]; per = old.shape[1] // len(hist); same = []
        H = [dict(l, episodes=[dict(e, **(acts(e) if e["eligible"] else {})) for e in l["episodes"]]) for l in hist]
        for i in range(0, len(ps), 60): same += [np.array_equal(S.pair((l, ps[i], per, [S.SEED, use, i, j], 0)), old[i, j * per:(j + 1) * per]) for j, l in enumerate(H)]
        print(tag, "bit for bit the same as the third attempt:", all(same), len(same), "batches of", per)
    S.SEED = now
    for K, D in ((5, 1), (9, 2), (25, 2)): m = S.ledger_like(K, D); assert sum(map(len, m)) == K; print(K, D, [float(np.abs(b).max()) for b in m[1:]])
    g = np.random.default_rng(1); worst = 9; out = 0
    E = [S.moves(e) for l in hist for e in l["episodes"] if e["eligible"]] + [S.ledger_like(K, D) for K, D in ((5, 1), (9, 2), (25, 2))]; dup = []
    for m in E:       # a random best point at every batch
        R = 2000; t = np.broadcast_to(m[0], (R, *m[0].shape))
        for b in m[1:]:
            best = t[np.arange(R), g.integers(0, t.shape[1], R)]
            for q in b: t = np.concatenate([t, S.place(best, q, t)[:, None]], 1)
        d = np.abs(t[:, :, None] - t[:, None]).max(-1) + 9 * np.eye(t.shape[1]); dup.append(round(float((d.min((1, 2)) < 1e-6).mean()), 4)); assert t.min() >= 0 and t.max() <= 1
    print("lines with a repeated point under random best points, per episode then per cell design:", dup)
    p = dict(ps[0], a=0.0, n=0.0); H = [dict(l, episodes=[dict(e, **(dict(moves=S.moves(e)) if e["eligible"] else {})) for e in l["episodes"]]) for l in hist]
    print("without a surface the best reading is the same in both arms:", all(np.allclose(S.sim(l, p, 200, np.random.default_rng(3), "cur")[0].max(1), S.sim(l, p, 200, np.random.default_rng(3), "new")[0].max(1)) for l in H))
    S.POP_LINES, S.REPORT_LINES, S.CELL_LINES, S.BOOT = 4000, 4000, 400, 200; S.compare(f"{W}/smoke", 4)
```
