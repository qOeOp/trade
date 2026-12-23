# 邻点网格只在最后跑：规则 A 第二次尝试（2026-12-24）

状态：**FAIL，不改**。校准通过（470 个向量），两组都不过规则 A，结果见第 10 节。第 1–9 节在拟合之前写定并推送（提交 `d1bf7bae6`），之后不改。关联 [#6235](https://github.com/qOeOp/trade/issues/6235)、[#5352](https://github.com/qOeOp/trade/issues/5352)。变更类别 S（网格何时跑）。通过规则只用 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A），不放宽。只做实验：不改技能、产品代码、账本或关线门槛。

所有者原话（2026-12-24）：「你说说什么算到位 给个标准 不至于错过好的策略 也不至于局部大量调参浪费算力 造成close line的压力」；「开会话做实验，两个分开测」。[第一次尝试](ready-to-close-experiment-20261224.zh.md)因校准不过为不定。协调会话决定：只继续测网格；停线部分（N、D）暂不继续。

## 1. 问题

今天的技能：候选只有在平台上才算过开发期门槛，即它与每个常数上下各一步的邻点全部通过。于是每出现一个过门槛的新最好者，就要跑一圈邻点。提议：中间不跑，只在线结束时对要推荐的候选查一次。会不会变好？

## 2. 网格问题真正需要哪些读数（拟合之前定）

推迟网格只改变四件事。每件事要有账本读数约束它；不改变这四件事的读数不作关卡。

| 推迟网格改变什么 | 由什么决定 | 关卡读数 |
|---|---|---|
| 省下多少运行 | 今天会触发多少圈：改规则既抬高最好者、又过当时门槛的比例 | `gate_raises`（新） |
| 省下的运行换来什么 | 线的后半程改规则多常抬高、抬高多少、样本外是否也更好 | `late_raises`、`late_gain`、`late_hold`（新），`line_sd_dev`、`line_slope` |
| 少了什么保护 | 最好者比最差的邻点高多少，即有多像尖峰；曲面的起伏与样本外延续 | `peak_drop`（新），`grid_sd_dev`、`grid_sd_hold`、`grid_slope`、`grid_rough` |
| 最后推荐谁、过不过关 | 各线的开发期与留出期水平、运行之间的相关、按今天规则有推荐的线数 | `mean_dev`、`sd_dev`、`mean_hold`、`sd_hold`、`best_pct`、`rho_cross`、`rec_lines` |

共 18 项：原 13 项加 5 项。新 5 项的定义：
- `gate_raises`：抬高最好开发期夏普、且当时过开发期门槛的改规则所占比例，各线平均。
- `late_raises`：线后半程的改规则里抬高最好者的比例，各线平均。
- `late_gain`：后半程把最好开发期夏普抬高了多少，各线平均。
- `peak_drop`：3 点以上的调参网格里，最好点减去它最差的邻点，各网格平均。
- `late_hold`：线内留出期夏普对规则先后位置的斜率（#6236 的定义）。

**不作关卡，只报告**：`best_position`、`raises`、`longest_wait`。最好者的早晚只通过上表前两行起作用，已由 `gate_raises`、`late_raises`、`late_gain` 直接约束；最长停滞与会被停下的线数只与停线规则有关。**如实说明**：上次拟合没中的正有 `raises` 与 `ready_lines`，去掉它们看上去像放宽；上次的 `best_position` 是中的。理由是上表而不是上次的结果，读者可用报告值自己判断。

## 3. 模型

在 `euler_sim.py`（v0.4–v0.8 的 14 条线、531 个运行）的模型上改三处，其余不变：

1. **改规则的平均质量随次序变化**：第 i 次改规则的均值加 `gam` × min(i, 30) / 30，样本外得到其中 `phi_c` 的份额。`gam` 由拟合定，范围 −1 到 1.5，可以为 0 或负。参数由 15 个变 16 个。
2. **单个运行也是调参曲面上的一点**。原模型里单点永远在曲面中心，它的邻点平均和它一样好，因此没有查过邻点的最好者不可能是尖峰，迟查网格的坏处测不出来。
3. **尖峰沿链消退**：在某候选上再改规则时，规则水平全部继承，它在曲面上的高度只按两条规则的相似程度 `rho_c` 继承（已有参数，不另加）。否则尖峰的高度会原样传给所有后代，"建在尖峰上"反而有利。

## 4. 两组怎样做，推荐谁，接着改谁

两组用同一串随机数，改规则的次序相同，账本线自己的调参网格两组都照跑。一圈邻点 = 3 个常数各上下一步，共 6 个运行，一步是试过范围的一半。总运行数上限都是该线在账本里的运行数。

| | 今天 | 新 |
|---|---|---|
| 单点成为新最好者且过门槛 | 立刻跑一圈邻点 | 不跑 |
| 邻点成立 | 从中心与邻点里开发期最高的一点继续改 | — |
| 邻点不成立（尖峰） | 算没过：不推荐，回到原来的最好者继续改 | — |
| 中途推荐谁 | 最高的、邻点成立的候选 | **没有已通过的推荐**：今天的门槛要求平台，没查过就不算过。Agent 只能称它为"开发期最高、邻点未查"的暂定候选，并在它上面继续改 |
| 没过门槛的新最好者 | 在它上面继续改，不跑邻点 | 同左 |
| 线自己的调参网格里，过门槛但平台不成立的最好点 | 不作为继续改的起点 | 同左 |
| 线结束时 | 查要推荐的候选；不成立就查下一个，最多 3 个；已成立的不重查 | 同左 |

- **`save`**：停在与今天同样多次改规则处，省下的运行不用。
- **`reuse`**：省下的运行用于更多次改规则，总运行数上限与今天相同。它是能抬高 U 的一组。
- **链建在尖峰上**（新做法特有的坏处）：最后查的第一个候选平台不成立的线的比例（`spike1`）；这时已在它之后跑了多少个运行（`after1`）；3 个都不成立、以无推荐收场的比例（`lost1`）。今天那组同列。它们的损失已计入 U 与 P。

## 5. 目标、判决、能分辨多小的改进

U = E[1{推荐}·(真实样本外夏普 − 0.5)]，P = P(推荐了真实样本外夏普 ≥ 1 的候选)，单位一条线，新 − 今天。**规则 A 原文**，δ = 0.02：

- 条款 1（校准总体）：ΔU 的 95% 区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。条款 2（每一格）：ΔU、ΔP 下端 ≥ −δ。
- **PASS**：全部条款在 95% 区间上成立，并在按 2 组做 Bonferroni 修正的 97.5% 区间上也成立。**FAIL**：有条款不成立且至少一条分辨得清。其余 **INCONCLUSIVE**。两组都 PASS 取 P 较高者；都不 PASS 就如实报告。
- **最小可分辨改进：ΔU = 0.02**（即 δ）。估算：每条线 ΔU 的标准差在人造账本上约 0.3–0.4，40 万条线的抽样标准误约 0.0006；若各向量之间的 ΔU 相差 0.03、只有 50 个向量，合计标准误约 0.0045，八成把握能分辨约 0.013。每格 4 万条线，区间半宽约 0.004–0.006。
- **与上次的不同，事先说明**：上次我另加了一条，14 条线重抽后 ΔU 仍 > 0 才算 PASS。它不在规则 A 里，按人造账本估算要约 0.06 的改进才过得去，等于让 `reuse` 几乎不可能通过。这次改为与判决并列报告，不作条件；若 PASS 而该区间含 0，结论写明"在校准总体上成立，14 条线不足以说明对别的线也成立"。

## 6. 总体、格子、只报告的项

- 总体：14 条线 × 通过关卡的全部向量，共 40 万条线。
- 32 格：优势 0 / 0.8 / 1.3 / 2.0 × 延续 0.3 / 0.9 × 波动 15% / 30% × 改规则 20 / 40 次，每 10 次带一个 4 点调参网格；其余参数取通过向量的中位。
- 只报告：每线运行数、改规则次数、关线段数（每个参与者 5 段）、中间网格数、推荐噪声（真实样本外夏普 ≤ 0）的比例、每 1,000 个运行的 U 与 P。
- 只报告的敏感性：留出期另计 250 个先前试验（`prior250`）；线里没有自己的调参网格、全是单点改规则（`singles`）；一步是范围的四分之一（`step25`）。
- 若校准总体里今天那组几乎不触发中间网格，就说明这个总体不含要测的作用，不把"没有差别"当成"没有损失"。

## 7. 校准关卡

- 搜索程序同前（ABC 序贯蒙特卡洛），容差不变：账本值落在该向量模拟的 95% 区间内。每向量先 100 份、后 400 份模拟账本。接受的向量必须两次独立重读都 18 项全中。
- **至少 50 个不同向量**，且阈值降到 1。不够 → 两组都是 **INCONCLUSIVE**，不运行比较。**只拟合这一次。**
- 搜索的改动（为解决上次预算用尽与阈值停滞）：搜索最多 70 代、最后阶段最多 40 代；阈值与上一代持平时改取下一个更小的值；起点除 4,800 个均匀抽样外，加入上次留下的 800 个粒子（`gam` 均匀抽）。
- 容差、读数、模型都不因结果改动。
- **若再不过**：结果里回答 14 条线能不能由任何模拟器回答这个问题；若需要新的前瞻数据，要什么、要多少、花多少。

## 8. 已经看到过什么，预测

- 已看过：上次的全部读数，包括账本的 `late_gain` 0.457、`late_hold` 0.898（#6236）、`best_position` 0.789、`raises` 0.385、`longest_wait` 0.311；14 条线各自的结构。
- **没有看过**：账本的 `gate_raises`、`late_raises`、`peak_drop`；本模型在任何真实校准下的读数；两组的任何真实差值。
- 冒烟只用人造账本：关线规则与 `euler_sim` 在 2,400 条线上全部一致；去掉曲面、次序与常数误差后与原模型逐位置一致；后来查的最好者真实样本外比邻点高 0.152（原模型为 0）；两组的改规则相同。正对照（曲面平、后来的改规则好）：`reuse` 的 ΔU 为 +1.78，能测出。负对照（只在开发期存在的窄尖峰）：ΔU 约 0，`reuse` 的 ΔP −0.0035。约 60 秒的玩具全流程里两组 ΔU 为 −0.011 与 −0.002；看到后没有改组、步长或格子。冒烟中发现并改掉的正是第 3 节第 3 条。
- **预测**：关卡能过约五成。`save` 会损失少量 U（少了邻点里更高的点），FAIL。`reuse` 的 ΔU 接近 0，ΔP 略负，最可能 FAIL；PASS 的把握约 15%。

## 9. 执行、成本、局限

- 不回放策略、不调用模型、不碰现行账本与凭据。`nice 15`、4 个进程。拟合预计 1.5–3 小时，比较约 1 小时以内。工作目录 `/tmp/grid-end-6235-20261224/`。脚本报错只修到能按本文运行，逐条写进结果。
- v0.4–v0.8 的线没有执行过今天的平台规则，"今天"那组是按技能原文走出来的，不是账本记录的行为。校准过程本身总在开发期最高者上继续改。
- 尖峰按 `rho_c` 消退是假设，账本里没有直接读数。
- 真人与 Agent 看到迟查的尖峰后可以再研究下去；模拟里线就此结束，因此新做法的损失可能高估。
- 盘口回放没有涉及。

SHA-256：

    c9420b6c8ea9312abdcc94aa7f86d47ab685f14f02548067f80d387f3e5098d3  scripts/grid_sim.py
    80ac5b18596ad35e3b8b079a4930962df709cf5367a4cbe94b71e00434944b60  scripts/euler_sim.py
    44910056498a2ab9ddbecd1c820f83e8792741408d0062e7dfdb3aa973cfc71a  scripts/ready_sim.py
    b3e55f560f193d842475c52a99108488f8edfd396b663344fd54bd4ab86455d9  scripts/smoke2.py
    f0f5702148c0f4f7cf58cb0a8909f4f6e72b8d6ad30b04ff6cc164bb5e01ce26  scripts/toy.py
    956f49c6e8c2c59f8f5c56ae9aa64a1fa59169f6d32208313282f49df75d8672  scripts/synth.py
    9c49b3d869362a4d132cc9c1da8a1562de0abae939584095c3dd11c5712d55b5  data/history.json
    6b02611d8ff4a43fc06790ebe7976d3b8a738228a6a11d0efcc2810314490c13  data/cross.json
    3830a42921163d1754023f26742749c592764e9eed12efc5722569c05f1fa694  data/start.npz

`euler_sim.py`、`ready_sim.py`、`synth.py` 与[第一次尝试](ready-to-close-experiment-20261224.zh.md)相同（`ready_sim.py` 全文见该文）。

### grid_sim.py

```python
"""Rule A experiment, second attempt of #6235: neighbourhood grids only once, at the end of a line. Specification:
docs/plans/grids-at-the-end-experiment-20261224.zh.md. python grid_sim.py CMD W [PROCS] [STAGE]
  fit W PROCS             calibration -> W/out/fit.json, vectors.npz (the gate: MIN_ACC distinct vectors)
  compare W PROCS STAGE   population, cells, then judge; prior250, singles, step25 are reported only. Refuses unless the gate held
euler_sim gives the readings and the closing rule on Sharpes, ready_sim the masks, intervals and the judge; both unchanged on disk."""
import json, math, os, sys
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1"); os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
from concurrent.futures import ProcessPoolExecutor
import numpy as np, euler_sim as S, ready_sim as Q

SEED = 202612247; S.SEED = Q.SEED = SEED
S.NAMES = [*S.NAMES, "gam"]; S.LO = np.append(S.LO, -1.0); S.HI = np.append(S.HI, 1.5)      # drift of a rule change's mean with its order
RAMP = 30                                    # rule changes over which the drift reaches gam; constant after
ARMS = ["save", "reuse"]; Q.Z_ALL = S.ND.inv_cdf(1 - 0.05 / len(ARMS) / 2)
SD, STARS, TRIES = 3, 10, 3; NB = 2 * SD
N_PART, INIT, MAX_GEN, LAST_GEN, KEEP, MOVES, LAST_MOVES, MIN_ACC = 800, 6, 70, 40, 0.6, 3, 8, 50
EXTRA = ["changes0", "changes1", "grids0", "spike0", "spike1", "after1", "lost0", "lost1"]; Q.COLS = Q.COLS + EXTRA


def drift(p, i): return p["gam"] * min(i, RAMP) / RAMP


# ------------------------------------------------------------------ the ledger's own process, for calibration
def sim(st, p, R, rng, arm="hist", common=None):
    """euler_sim.sim's 'hist' arm with three changes: a rule change's mean drifts with its order; a single run is one point of its rule's
    tuning surface (level + surface), as a grid's points already were; and a rule built on another inherits that rule's level whole but
    its place on the surface only as far as the two rules are alike (rho_c), so a peak fades along the chain built on it."""
    nv = st["n_veto"]; nn = 2 + nv + S.S; se = np.concatenate([[math.sqrt(S.YEAR / st["dev_days"]), math.sqrt(S.YEAR / 730)], np.ones(nv)])
    L = p["m"] + p["s"] * rng.standard_normal(R); F = p["bF"] + p["sF"] * rng.standard_normal(R); bd, bo = L + F, L.copy(); be = rng.standard_normal((R, nn)); bf = rng.standard_normal((R, 3 + nn)); ln = rng.standard_normal((R, nn)); br = np.full(R, -np.inf); r = np.arange(R)
    if common is not None: ln[:, :2] = common
    hl, hs = math.sqrt(p["h"]), math.sqrt(1 - p["h"]); T = sum(len(e["x"]) for e in st["episodes"]); read, oos, sk, xs = np.empty((R, T, 2 + nv)), np.empty((R, T)), np.empty((R, T, S.S)), []; at = 0
    for i, e in enumerate(st["episodes"]):
        K = len(e["x"]); d, o, ec = change(p, i, R, rng, bd, bo, be, br, nn); x = np.array(e["x"]); f = surface(p, x, e["flat"], rng, bf, i)
        dd, oo, ee = points(p, d, o, hl * ln + hs * ec, f); rd = np.concatenate([dd[..., None], np.repeat(oo[..., None], 1 + nv, 2)], 2) + se * ee[..., :2 + nv]
        read[:, at:at + K], oos[:, at:at + K], sk[:, at:at + K] = rd, oo, ee[..., 2 + nv:]; xs.append(np.broadcast_to(x, (R, *x.shape))); at += K
        b = rd[..., 0].argmax(1); up = rd[r, b, 0] > br; br = np.where(up, rd[r, b, 0], br); bd = np.where(up, d, bd); bo = np.where(up, o, bo); be = np.where(up[:, None], ec, be); bf = np.where(up[:, None], f[r, b], bf)
    return read, oos, sk, xs


def change(p, i, R, rng, bd, bo, be, br, nn):
    """Level and error of rule change i built on (bd, bo, be), whose development reading is br."""
    z = rng.standard_normal((R, 3)); xi = rng.standard_normal((R, nn)); bad = (rng.random(R) < p["pb"]) * rng.exponential(size=R) * p["B"]
    if i == 0: return bd, bo, be
    q, u = math.sqrt(p["phi_c"]), math.sqrt(1 - p["phi_c"]); pull = p["kap"] * (p["T"] - np.where(np.isfinite(br), br, 0)) + drift(p, i)
    return bd + pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 1]), bo + p["phi_c"] * pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 2]), p["rho_c"] * be + math.sqrt(1 - p["rho_c"] ** 2) * xi


def surface(p, x, flat, rng, bf, i):
    """Standard normal field at the grid's points x, whose point nearest the middle carries rho_c of the parent's value bf."""
    K = len(x); f = rng.standard_normal((len(bf), K, bf.shape[1])); c = 0. if i == 0 else p["rho_c"]
    if K == 1 or flat: return np.repeat(c * bf[:, None] + math.sqrt(1 - c * c) * f[:, :1], K, 1)
    C = np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)); k = C[((x - x.mean(0)) ** 2).sum(1).argmin()]
    return c * k[:, None] * bf[:, None] + np.einsum("kj,rjf->rkf", np.linalg.cholesky(C - c * c * np.outer(k, k) + 1e-8 * np.eye(K)), f)


def points(p, d, o, et, f):
    g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
    return d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]), o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2]), math.sqrt(1 - p["n"]) * et[:, None] + math.sqrt(p["n"]) * f[..., 3:]


# ------------------------------------------------------------------ what moving the grids changes, read on ledger and simulation alike
ADDED = ["gate_raises", "late_raises", "late_gain", "peak_drop", "late_hold"]; SHOWN = ["best_position", "raises", "longest_wait"]


def line_readings(dev, eps, c2, xs):
    """[R, 3] gate_raises, late_raises, late_gain; [R, grids] drop from a grid's best to its lowest neighbour; [R, 3] reported only."""
    R, T = dev.shape; E = int(eps.max()) + 1; L = dict(dev=dev, act=np.ones((R, T), bool), ep=np.broadcast_to(eps, (R, T)), E=E, c2=c2); fl = Q.prefix(L)
    top = np.stack([dev[:, eps == i].max(1) for i in range(E)], 1); run = np.maximum.accumulate(top, 1); up = np.concatenate([np.ones((R, 1), bool), top[:, 1:] > run[:, :-1]], 1); half = E // 2; at = 0; drop = []
    for K, x in xs:
        if K >= 3 and x is not None:
            y = dev[:, at:at + K]; b = y.argmax(1); r = np.arange(R); drop.append(y[r, b] - y[r[:, None], S.near(x[None])[0][b]].min(1))
        at += K
    gap = np.arange(E) - np.maximum.accumulate(np.where(up, np.arange(E), 0), 1)
    return (np.stack([(up & (top >= fl)).mean(1), up[:, half:].mean(1), run[:, -1] - run[:, half - 1]], 1), np.stack(drop, 1) if drop else np.zeros((R, 0)),
            np.stack([top.argmax(1) / (E - 1), up[:, 1:].mean(1), gap.max(1) / (E - 1)], 1))


def late_hold(hold, ix):
    """Pooled within-line slope of the holdout Sharpe on a rule change's place in its line (0 to 1)."""
    pos = np.zeros(len(ix["line"]))
    for l in np.unique(ix["line"]): q = ix["line"] == l; e = ix["ep"][q]; pos[q] = (e - e.min() + .5) / (e.max() - e.min() + 1)
    hl = np.isin(ix["line"], ix["holdlines"]) & ix["hold"]; g = ix["line"][hl]; x = np.broadcast_to(pos[hl], (len(hold), int(hl.sum()))); return S.within(x, hold[:, hl], g)[0] / S.within(x, x, g)[0]


def merge(parts, hold, ix):
    m = np.mean([a for a, _, _ in parts], 0); return np.concatenate([m, np.concatenate([d for _, d, _ in parts], 1).mean(1)[:, None], late_hold(hold, ix)[:, None]], 1), np.mean([s for _, _, s in parts], 0)


def grids(l): return [(len(e["x"]), None if e["flat"] else np.array(e["x"])) for e in l["episodes"]]


def order(l): return np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])])


OBS, SHOW = {}, {}
def start(W):
    S.init(W); H, ix = S.G["hist"], S.G["ix"]; parts = []
    for l in H:
        dev = np.array([[v for e in l["episodes"] for v in e["dev"]]], float); T = dev.shape[1]; raw = (min(max(l["msc"], 0), 1) * (S.S - 2) + 1) / (S.S - 1); c2 = np.full((1, T, T), raw); c2[0, np.arange(T), np.arange(T)] = 1; parts.append(line_readings(dev, order(l), c2, grids(l)))
    hold = np.array([[np.nan if v is None else v for l in H for e in l["episodes"] for v in e["hold"]]], float); a, s = merge(parts, hold, ix); OBS.update(zip(ADDED, map(float, a[0]))); SHOW.update(zip(SHOWN, map(float, s[0])))


def names(): return S.GATED + ADDED


def misfit(job):
    """euler_sim.distance on this model, with the added readings taken from the same simulated ledgers. Also the reported-only medians."""
    key, v, R = job; kept = []; p = S.params(v, S.G["hist"], S.G["obs"]["rho_grid"])
    if p["n"] > 1: return np.full(len(names()), np.inf), None, None
    def keep(*a, **k): x = sim(*a, **k); kept.append((a[0], x)); return x
    S.sim = keep; d, med = S.distance(job); parts = []
    for l, (read, _, sk, xs) in kept:
        z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); parts.append(line_readings(read[..., 0], order(l), (z @ z.transpose(0, 2, 1)) ** 2, grids(l)))
    a, s = merge(parts, np.concatenate([x[0][..., 1] for _, x in kept], 1), S.G["ix"]); lo, m, hi = np.quantile(a, [.025, .5, .975], 0); o = np.array([OBS[k] for k in ADDED])
    e = np.where(o >= m, (o - m) / np.maximum(hi - m, 1e-9), (m - o) / np.maximum(m - lo, 1e-9)); return np.concatenate([d, e]), np.concatenate([med, m]), np.median(s, 0)


def fit(W, procs):
    """euler_sim.fit's search (sequential ABC with Metropolis moves, thresholds down to 1, two fresh reads of R_LAST ledgers to be accepted)
    with more generations, a threshold that cannot stand still on tied misfits, and #6235's last particles added to the uniform start."""
    start(W); g = np.random.default_rng([SEED, 0]); LO, HI = S.LO, S.HI; dim = len(LO); nm = names(); trace = []; calls = [0]
    with ProcessPoolExecutor(procs, initializer=start, initargs=(W,)) as ex:
        def run(V, R):
            calls[0] += 1; z = list(ex.map(misfit, [((calls[0], i), v, R) for i, v in enumerate(V)], chunksize=5)); w = lambda b, n: b if b is not None else np.full(n, np.nan)
            return np.array([a for a, _, _ in z]), np.array([np.concatenate([w(b, len(nm)), w(c, len(SHOWN))]) for _, b, c in z])
        def sweep(X, D, M, eps, moves, R):
            good = np.flatnonzero(D.max(1) <= eps); bad = np.flatnonzero(D.max(1) > eps); k = g.choice(good, len(bad)); X[bad], D[bad], M[bad] = X[k], D[k], M[k]; took = 0; n = len(X)
            for _ in range(moves):
                C = np.linalg.cholesky(2.38 ** 2 / dim * np.cov(X.T) + 1e-8 * np.eye(dim)); walk = (g.standard_normal(X.shape) @ C.T) * g.choice([.2, .5, 1.], (n, 1))
                diff = (X[g.integers(0, n, n)] - X[g.integers(0, n, n)]) * g.choice([.3, .6, 1.], (n, 1)) + .01 * (HI - LO) * g.standard_normal(X.shape); Y = X + np.where(g.random((n, 1)) < .5, walk, diff)
                k = np.flatnonzero(((Y >= LO) & (Y <= HI)).all(1)); E, P = run(Y[k], R); ok = E.max(1) <= eps; k = k[ok]; X[k], D[k], M[k] = Y[k], E[ok], P[ok]; took += ok.sum()
            return X, D, M, took / (moves * n)
        def descend(X, D, M, R, gens, stage):
            last = np.inf
            for _ in range(gens):
                w = D.max(1); eps = float(np.quantile(w, KEEP))
                if eps >= last and (w < last).mean() >= .1: eps = float(w[w < last].max())        # ties: go to the next value below
                eps = max(1., eps); last = eps; X, D, M, took = sweep(X, D, M, eps, MOVES, R); miss = (D > 1).mean(0); trace.append(dict(stage=stage, generation=len(trace) + 1, threshold=round(eps, 3), moved=round(float(took), 3), distinct=len(np.unique(X, axis=0)), most_missed=nm[int(miss.argmax())])); print(trace[-1], flush=True); np.savez(f"{W}/out/fit_state.npz", X=X, D=D, M=M)
                if eps <= 1: return X, D, M, True
            return X, D, M, False
        X = LO + (HI - LO) * g.random((INIT * N_PART, dim)); old = np.load(f"{W}/data/start.npz")["X"]; X = np.concatenate([X, np.column_stack([old, g.uniform(LO[-1], HI[-1], len(old))])]); D, M = run(X, S.R_FIT)
        b = np.argsort(D.max(1), kind="stable")[:N_PART]; X, D, M = X[b], D[b], M[b]; X, D, M, reached = descend(X, D, M, S.R_FIT, MAX_GEN, "search"); D, M = run(X, S.R_LAST); took = 0.
        if reached: X, D, M, reached = descend(X, D, M, S.R_LAST, LAST_GEN, "last")
        if reached: X, D, M, took = sweep(X, D, M, 1., LAST_MOVES, S.R_LAST)
        D2, _ = run(X, S.R_LAST)
    keep = (np.maximum(D, D2).max(1) <= 1) if reached else np.zeros(len(X), bool); A = np.unique(X[keep], axis=0); wq = lambda x: np.quantile(x, [.1, .5, .9]).round(3).tolist(); obs = {**{k: S.G["obs"][k] for k in S.GATED}, **OBS, **SHOW}; at = keep if keep.any() else np.ones(len(X), bool)
    res = dict(trace=trace, reached=reached, last_moved=float(took), accepted=len(A), both_reads_hold=len(np.unique(X[np.maximum(D, D2).max(1) <= 1], axis=0)), missed=dict(zip(nm, (D2 > 1).sum(0).tolist())), observed=obs,
               simulated_median={k: wq(M[at, j]) for j, k in enumerate(nm + SHOWN)}, vectors={k: wq(X[at, j]) for j, k in enumerate(S.NAMES)}, gate=len(A) >= MIN_ACC)
    np.savez(f"{W}/out/vectors.npz", accepted=A, X=X, D=D, D2=D2, M=M); json.dump(res, open(f"{W}/out/fit.json", "w"), indent=1); print(json.dumps(res, indent=1))


# ------------------------------------------------------------------ the arms
def star(p, step):
    """2 SD points one step either side of a centre: weight of the centre's surface on them, and the factor of the rest."""
    x = np.concatenate([np.zeros((1, SD)), step * np.eye(SD), -step * np.eye(SD)]); k = np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)); return k[1, 0], np.linalg.cholesky(k[1:, 1:] - k[1, 0] ** 2 + 1e-8 * np.eye(NB))


def walk(st, p, R, key, each, plan=None, step=.5):
    """One line's research. each: today's rule, a neighbourhood around every new best that passes the development gate, built on only if
    the neighbourhood holds; else none before the end, and every new best is built on unchecked. A tuning grid of the line's own that misses
    its plateau is no base in either arm. plan: rule changes to make (save), else as many as the ledger's runs allow. Both end by checking the
    candidate to recommend, at most TRIES of them."""
    rng = np.random.default_rng(key); eps = st["episodes"]; nv = st["n_veto"]; nn = 2 + nv + S.S; T = sum(len(e["x"]) for e in eps); X = T + NB * STARS; r = np.arange(R)
    se = np.concatenate([[math.sqrt(S.YEAR / st["dev_days"]), math.sqrt(S.YEAR / 730)], np.ones(nv)]); hl, hs = math.sqrt(p["h"]), math.sqrt(1 - p["h"]); k1, C1 = star(p, step)
    read, oos, sk = np.zeros((R, X, 2 + nv)), np.zeros((R, X)), np.random.default_rng([*key, 23]).standard_normal((R, X, S.S)); nb, ep, act = np.full((R, X), -np.inf), np.full((R, X), -1), np.zeros((R, X), bool)
    lev, err, fs, zz, run = np.zeros((R, X, 2)), np.zeros((R, X, nn)), np.zeros((R, X, 3 + nn)), np.zeros((R, X, S.S)), np.zeros((R, 4))
    used, ns, on, did, mid = np.zeros(R, int), np.zeros(R, int), np.ones(R, bool), np.zeros((R, len(eps)), bool), np.zeros(R)
    L = p["m"] + p["s"] * rng.standard_normal(R); F = p["bF"] + p["sF"] * rng.standard_normal(R); bd, bo = L + F, L.copy(); be = rng.standard_normal((R, nn)); bf = rng.standard_normal((R, 3 + nn)); ln = rng.standard_normal((R, nn)); br = np.full(R, -np.inf)

    def put(s, slots, d, o, et, f, i):
        a = s[:, None]; dd, oo, ee = points(p, d, o, et, f); rd = np.concatenate([dd[..., None], np.repeat(oo[..., None], 1 + nv, 2)], 2) + se * ee[..., :2 + nv]
        read[a, slots], oos[a, slots], sk[a, slots], ep[a, slots], act[a, slots], fs[a, slots] = rd, oo, ee[..., 2 + nv:], i, True, f; lev[a, slots] = np.stack([d, o], 1)[:, None]; err[a, slots] = et[:, None]
        z = ee[..., 2 + nv:]; z = z - z.mean(2, keepdims=True); zz[a, slots] = z / np.linalg.norm(z, axis=2, keepdims=True); K = slots.shape[1]; used[s] += K; c = (zz[a, slots] @ zz[s].transpose(0, 2, 1)) ** 2
        own = np.take_along_axis(c, np.broadcast_to(slots[:, None], (len(s), K, K)), 2).sum((1, 2)); run[s] += np.stack([np.full(len(s), K), rd[..., 0].sum(1), (rd[..., 0] ** 2).sum(1), 2 * c.sum((1, 2)) - own], 1); return rd[..., 0]

    def around(s, k, i, w):
        """The neighbourhood of run k of lines s, drawn given that run's own place on its surface. Fills nb of the centre."""
        slots = T + NB * ns[s][:, None] + np.arange(NB); ns[s] += 1; f = k1 * fs[s, k][:, None] + np.einsum("kj,rjf->rkf", C1, w); x = put(s, slots, lev[s, k, 0], lev[s, k, 1], err[s, k], f, i); nb[s, k] = np.minimum(read[s, k, 0], x.min(1)); return slots, x

    def gate(): return Q.gate_of(*run.T)
    at = 0
    for i, e in enumerate(eps):
        K = len(e["x"]); d, o, ec = change(p, i, R, rng, bd, bo, be, br, nn); x = np.array(e["x"]); f = surface(p, x, e["flat"], rng, bf, i); w = rng.standard_normal((R, NB, 3 + nn))
        on = plan[:, i] if plan is not None else on & (used + K <= T - NB); did[:, i] = on; s = np.flatnonzero(on)
        if len(s):
            rd = put(s, np.broadcast_to(at + np.arange(K), (len(s), K)), d[s], o[s], (hl * ln + hs * ec)[s], f[s], i); q = np.arange(len(s)); b = rd.argmax(1); top = rd[q, b]; new = top > br[s]; ok = top >= gate()[s]
            if K > 1: nb[s[:, None], at + np.arange(K)] = np.minimum(rd, rd[:, S.near(x[None])[0]].min(2)); new &= ~ok | (nb[s, at + b] >= gate()[s])
            k = at + b
            if K == 1 and each:
                h = new & ok & (ns[s] < STARS - TRIES) & (used[s] + NB <= T); c = s[h]
                if len(c):
                    slots, y = around(c, k[h], i, w[c]); mid[c] += 1; holds = nb[c, k[h]] >= gate()[c]; new[h] = holds; j = y.argmax(1); a = np.arange(len(c)); better = y[a, j] > read[c, k[h], 0]; k[h] = np.where(better, slots[a, j], k[h])
            c, k = s[new], k[new]; br[c], bd[c], bo[c], be[c], bf[c] = read[c, k, 0], lev[c, k, 0], lev[c, k, 1], ec[c], fs[c, k]
        at += K
    tried = np.zeros((R, X), bool); go = np.ones(R, bool); spike, after = np.zeros(R, bool), np.zeros(R); n = act.sum(1)
    for t in range(TRIES):
        w = np.random.default_rng([*key, 22, t]).standard_normal((R, NB, 3 + nn)); fl = gate(); ok = act & (read[..., 0] >= fl[:, None]) & ~tried & (~np.isfinite(nb) | (nb >= fl[:, None])); k = np.where(ok, read[..., 0], -np.inf).argmax(1); go &= ok.any(1); tried[r, k] |= go
        c = np.flatnonzero(go & ~np.isfinite(nb[r, k]))
        if len(c): around(c, k[c], len(eps) - 1, w[c])
        miss = go & (nb[r, k] < gate())
        if t == 0: spike = miss.copy(); after = np.where(miss, (act & (ep > ep[r, k][:, None])).sum(1) - (used - n), 0)
        go = miss
    out = Q.finish(st, p, R, key, read, oos, sk, nb, ep, act); out.update(changes=did.sum(1), grids=mid, spike=spike, after=np.maximum(after, 0), lost=go); return out, did


def job(a):
    """One batch: today's rule against each arm. [arms, R, COLS]"""
    st, p, R, key, prior, world = a; step = .25 if world == "step25" else .5
    if world == "singles": T = sum(len(e["x"]) for e in st["episodes"]); st = dict(st, episodes=[dict(x=[[0.0]], flat=False)] * T)
    now, did = walk(st, p, R, key, True, step=step); out = []
    for arm in ARMS:
        y = walk(st, p, R, key, False, did if arm == "save" else None, step)[0]; c = Q.compared(now, now["act"], y, y["act"], np.zeros(R, bool), prior)
        out.append(np.concatenate([c, np.stack([now["changes"], y["changes"], now["grids"], now["spike"], y["spike"], y["after"], now["lost"], y["lost"]], 1).astype(np.float32)], 1))
    return np.stack(out)


def judge(pop, cs):
    """Rule A as written, on the 95% intervals and again on the intervals corrected for two arms; PASS needs both. How the improvement holds
    when the fourteen lines are resampled is reported beside the verdict and decides nothing."""
    r = S.judge(dict(population=pop, cells=cs)); w = S.judge(dict(population=dict(pop, dU=pop["dU_all"], dP=pop["dP_all"]), cells={n: dict(c, dU=c["dU_all"], dP=c["dP_all"]) for n, c in cs.items()}))
    v = "INCONCLUSIVE" if r["verdict"] == "PASS" != w["verdict"] else r["verdict"]
    return dict(verdict=v, failed_clauses=r["failed_clauses"], corrected=w["verdict"], history_dU=pop["history_dU"], history_dP=pop["history_dP"], cells_losing_P=[n for n, c in cs.items() if c["dP"][1] < -.02], cells_losing_U=[n for n, c in cs.items() if c["dU"][1] < -.02])


def compare(W, procs, stage):
    if not json.load(open(f"{W}/out/fit.json"))["gate"]: print("calibration gate not met: INCONCLUSIVE, no comparison"); return
    load = lambda n: json.load(open(f"{W}/out/{n}.json"))["rules"]
    if stage == "judge":
        a, b = load("population"), load("cells"); v = {n: judge(a[n], b[n]) for n in ARMS}; json.dump(v, open(f"{W}/out/verdicts.json", "w"), indent=1); print(json.dumps(v, indent=1)); return
    S.init(W); H = S.G["hist"]; A = np.load(f"{W}/out/vectors.npz")["accepted"]; ps = [S.params(v, H, S.G["obs"]["rho_grid"]) for v in A]; med = {k: float(np.median(A[:, i])) for i, k in enumerate(S.NAMES)}; med["n"] = float(np.median([p["n"] for p in ps])); res = dict(cell_base=med, vectors=len(ps))
    with ProcessPoolExecutor(procs) as ex:
        if stage == "population": res["rules"], x = Q.population(ex, job, ARMS, H, ps, 4); np.savez_compressed(f"{W}/out/{stage}.npz", x=x)
        elif stage == "cells": res["rules"], _ = Q.in_cells(ex, job, ARMS, Q.cells(med), 6)
        elif stage == "prior250": res["rules"], _ = Q.population(ex, job, ARMS, H, ps, 7, 250, lines=Q.REPORT_LINES)
        elif stage in ("singles", "step25"): res["rules"], _ = Q.population(ex, job, ARMS, H, ps, 8 if stage == "singles" else 9, 0, stage, Q.REPORT_LINES)
        else: raise SystemExit(f"no stage {stage}")
    json.dump(res, open(f"{W}/out/{stage}.json", "w"), indent=1); print(stage, "done", flush=True)


if __name__ == "__main__":
    cmd, W, procs, *a = sys.argv[1:]; fit(W, int(procs)) if cmd == "fit" else compare(W, int(procs), a[0])
```

## 10. 结果：两组都 FAIL，不改

### 10.1 校准通过

470 个不同向量在两次独立重读里 18 项全中（要求 50）。搜索约 24 分钟，第 20 代降到 1.0。

| 读数 | 账本 | 470 个向量的模拟中位（10% / 50% / 90%） |
|---|---|---|
| `gate_raises` | 0.319 | 0.279 / 0.296 / 0.311 |
| `late_raises` | 0.294 | 0.222 / 0.235 / 0.249 |
| `late_gain` | 0.523 | 0.610 / 0.672 / 0.742 |
| `peak_drop` | 0.631 | 0.702 / 0.721 / 0.736 |
| `late_hold` | 0.898 | 0.297 / 0.419 / 0.567 |
| 只报告：`best_position` | 0.789 | 0.772 / 0.792 / 0.811 |
| 只报告：`raises` | 0.385 | 0.315 / 0.336 / 0.358 |
| 只报告：`longest_wait` | 0.311 | 0.319 / 0.335 / 0.350 |

- 没有作关卡的三项也接近账本，第 2 节去掉它们没有放过一个明显不对的模型。
- 起作用的是第 3 节第 2、3 条（单点也在曲面上、尖峰消退）。随次序的漂移 `gam` 拟合为 0.08（10%–90%：−0.12 至 0.28），**没有证据说改规则的平均质量随次序变化**；第一次尝试的这个猜测不成立。
- 全中只表示账本值在区间内。`late_hold`、`late_raises` 偏低，`peak_drop`、`sd_dev` 偏高：模型里后来的改规则可能没有账本里那么好，这对 `reuse` 不利；最好点比账本更尖，对新做法同样不利。

### 10.2 判决

40 万条线。今天：U 0.0602，P 0.0638，每线 37.6 个运行、11.5 次改规则、2.7 圈中间邻点。

| | ΔU（95%） | ΔP（95%） | 14 条线重抽的 ΔU（只报告） | 失去 P 超过 0.02 的格子 | 判决 |
|---|---|---|---|---|---|
| `save` | −0.0262（−0.0276 至 −0.0249） | −0.0209（−0.0222 至 −0.0197） | −0.053 至 −0.007 | 28 / 32 | **FAIL** |
| `reuse` | +0.0003（−0.0011 至 +0.0017） | −0.0030（−0.0044 至 −0.0017） | −0.020 至 +0.023 | 26 / 32 | **FAIL** |

Bonferroni 修正后判决相同。两组在总体上的结果都分辨得清：`reuse` 的 ΔU 上端 0.0017，远低于 0.02，不是功效不足。各格（每行 4 格的点估计范围）：

| 优势 | 延续 | `save` ΔU | `save` ΔP | `reuse` ΔU | `reuse` ΔP |
|---|---|---|---|---|---|
| 0 | 0.3 | -0.008 至 -0.005 | -0.006 至 -0.003 | +0.001 至 +0.015 | -0.002 至 +0.008 |
| 0 | 0.9 | -0.077 至 -0.040 | -0.060 至 -0.035 | -0.051 至 +0.039 | -0.051 至 +0.031 |
| 0.8 | 0.3 | -0.070 至 -0.060 | -0.071 至 -0.060 | -0.079 至 -0.057 | -0.091 至 -0.069 |
| 0.8 | 0.9 | -0.192 至 -0.154 | -0.136 至 -0.125 | -0.211 至 -0.099 | -0.174 至 -0.114 |
| 1.3 | 0.3 | -0.132 至 -0.112 | -0.106 至 -0.087 | -0.147 至 -0.135 | -0.141 至 -0.136 |
| 1.3 | 0.9 | -0.282 至 -0.238 | -0.133 至 -0.113 | -0.324 至 -0.233 | -0.179 至 -0.160 |
| 2 | 0.3 | -0.162 至 -0.130 | -0.067 至 -0.046 | -0.178 至 -0.169 | -0.088 至 -0.085 |
| 2 | 0.9 | -0.370 至 -0.282 | -0.091 至 -0.054 | -0.426 至 -0.333 | -0.125 至 -0.098 |

优势越大，不在中间跑网格损失越多。`reuse` 只在优势为 0 的格子里有时更好。

### 10.3 其余登记的读数

| | 今天 | `save` | `reuse` |
|---|---|---|---|
| 每线运行数 | 37.6 | 22.1 | 33.7 |
| 每线改规则次数 | 11.5 | 11.5 | 20.3 |
| 关线回放段数 | 188 | 111 | 168 |
| 推荐率 | 15.9% | 13.3% | 13.5% |
| 推荐了真实样本外夏普 ≤ 0 的线 | 0.9% | 1.2% | 0.7% |
| 每 1,000 个运行的 P | 1.70 | 1.94 | 1.80 |
| 每 1,000 个运行的 U | 1.60 | 1.53 | 1.80 |
| 最后查的第一个候选是尖峰 | 5.1% | 10.6% | 4.3% |
| 3 个都不成立 | 0.2% | 0.4% | 0.1% |

- **链建在尖峰上很少见，不是损失的主要来源。** `save` 有 10.6% 的线在最后才发现候选是尖峰，其后平均几乎没有运行（全部线平均 0.07 个），且多半能换到下一个成立的候选。
- `save` 省 41% 的运行与关线段数，代价是找到真策略的机会少三分之一（0.064 → 0.043）。
- 敏感性（只在校准总体上）：另计 250 个先前试验时 `reuse` ΔU −0.0069、ΔP −0.0081；全是单点改规则时 −0.0139、−0.0198；一步改为范围的四分之一时 **+0.0108、+0.0030**。所以 `reuse` 在总体上的正负取决于步长假设；步长四分之一时没有跑各格，不能说它会通过。`save` 在三种情形下都损失。

### 10.4 为什么中间网格有用（事后，不参与判决）

`posthoc.py`：同一批向量，约 19.7 万条线。`check` 与今天同样跑中间邻点，但只用来确认，不走到更好的邻点上去，邻点也不能成为候选。

| | ΔU | ΔP | 开发期最高、平台成立的候选的真实样本外夏普 |
|---|---|---|---|
| 今天 | 0 | 0 | 0.266 |
| `check` | −0.0283 | −0.0247 | 0.080 |
| `save` | −0.0262 | −0.0208 | 0.110 |
| `reuse` | −0.0007 | −0.0040 | 0.249 |

- **中间网格的价值全在"走到更好的邻点继续改"，不在确认平台。** 只确认不走，跑了网格也与完全不跑差不多。
- `reuse` 用多出的 8.7 次改规则基本补回了这部分，但留出期门槛由 1.26 升到 1.46：多次改规则比邻点彼此更不相像，方差与试验数都推高门槛。若按今天那条线的门槛关线，`reuse` 会是 ΔU +0.017、ΔP +0.016。这只是解释，不是降低门槛的理由：试得多，门槛本就该高。

### 10.5 预测核对

`save` FAIL：对。`reuse` ΔU 接近 0、ΔP 略负、FAIL：对。关卡约五成：过了。

### 10.6 执行

登记的脚本与登记时逐字节相同，没有出错重跑。第 8 节列为"已看过"的 `late_gain` 0.457 是第一次尝试的定义（起点差一次改规则）；本文定义的账本值是 0.523，拟合前没有看过。`posthoc.py` 在判决之后写。

### 10.7 不能说什么

- 不能说今天的网格做法是最好的，只能说这两种替代不更好。
- 不能说每一圈网格都值得。模型里今天每线只触发 2.7 圈；若某条线的网格远多于此，本文没有测。
- 14 条线、v0.4–v0.8、只用 K 线回放。尖峰消退按 `rho_c` 是假设；调参曲面的样本外延续 `phi_g` 拟合为 0.94，中间网格的好处靠的就是它，对应读数 `grid_slope` 模拟 0.489、账本 0.679，没有高估的迹象。
- 盘口回放没有测。

### 10.8 建议

1. **不改技能**：过门槛的新最好者之后照旧跑邻点。结果是分辨得清的 FAIL，不是不定，**不建议再做一次同样的实验**。
2. 若要减轻关线压力，这里没有找到不丢策略的办法；#6236 记录的"先回放留出期"不改变能通过的候选名单，更值得先走，它需要所有者同意。

### posthoc.py

SHA-256 `552a13ae167acfb4c01e737306d61522036c0477c1f40a1cc25c98347daf6ad0`

```python
"""POST HOC, decides nothing: why intermediate neighbourhoods help. python posthoc.py W. Against today's rule on the same draws:
check   = neighbourhoods as today, but only to confirm: research goes on from the centre and a neighbour is never the candidate
reuse, save = the registered arms. Each closed twice: with its own bar, and with the holdout bar today's line has (nowbar)."""
import sys, inspect, json, numpy as np, grid_sim as G
from concurrent.futures import ProcessPoolExecutor
S, Q = G.S, G.Q; src = inspect.getsource(G.walk)
def sub(a, b):
    global src
    assert src.count(a) == 1, a; src = src.replace(a, b)
sub("def walk(", "def check(")
sub("better = y[a, j] > read[c, k[h], 0]", "better = np.zeros(len(c), bool)")
sub("ok = act & (read[..., 0] >= fl[:, None]) & ~tried", "ok = act & (np.arange(X) < T) & (read[..., 0] >= fl[:, None]) & ~tried"); exec(src, G.__dict__)


def bars(L):
    m = L["act"].astype(float); n = m.sum(1); mu = (L["hold"] * m).sum(1) / n; v = (((L["hold"] - mu[:, None]) ** 2) * m).sum(1) / np.maximum(n - 1, 1); return Q.floor(v, n), Q.moments(L, L["act"])[1]


def pick(L, hb, fl):
    ok = L["act"] & (L["nb"] >= fl[:, None]) & L["veto"] & (L["hold"] >= hb[:, None]); return np.where(ok.any(1), np.where(ok, L["dev"], -np.inf).argmax(1), -1)


def one(a):
    st, p, R, key = a; now, did = G.walk(st, p, R, key, True); A = dict(now=now, check=G.check(st, p, R, key, True)[0], save=G.walk(st, p, R, key, False, did)[0], reuse=G.walk(st, p, R, key, False)[0]); hb0, fl0 = bars(now); out = []
    for L in A.values():
        hb, fl = bars(L); assert np.array_equal(pick(L, hb, fl), Q.close(L, L["act"]))
        u, P, _ = Q.value(L, pick(L, hb, fl)); u2, P2, _ = Q.value(L, pick(L, hb0, fl0)); k = np.where(L["act"] & (L["nb"] >= fl[:, None]), L["dev"], -np.inf); j = k.argmax(1); has = np.isfinite(k.max(1)); t = np.where(has, L["oos"][np.arange(R), j], 0)
        out.append([u.mean(), P.mean(), u2.mean(), P2.mean(), hb.mean(), fl.mean(), has.mean(), t.sum() / max(has.sum(), 1)])
    return out


if __name__ == "__main__":
    W = sys.argv[1]; S.init(W); H = S.G["hist"]; V = np.load(f"{W}/out/vectors.npz")["accepted"]; ps = [S.params(v, H, S.G["obs"]["rho_grid"]) for v in V]
    with ProcessPoolExecutor(4) as ex: x = np.array(list(ex.map(one, [(l, p, 30, [G.SEED, 51, i, j]) for i, p in enumerate(ps) for j, l in enumerate(H)], chunksize=20))).reshape(len(ps), len(H), 4, 8)
    c = ["U", "P", "U_nowbar", "P_nowbar", "holdout_bar", "dev_bar", "has_plateau", "true_oos_of_candidate"]; v = x.mean(1); se = 1.96 * (v - v[:, :1]).std(0, ddof=1) / len(ps) ** .5; m = v.mean(0)
    for k, n in enumerate(("now", "check", "save", "reuse")): print(n, {a: f"{m[k, i]:.4f} ({m[k, i] - m[0, i]:+.4f}+-{se[k, i]:.4f})" for i, a in enumerate(c)})
```
