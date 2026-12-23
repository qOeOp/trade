# 研究线"到位"标准：规则 A 预注册实验（2026-12-24）

状态：**INCONCLUSIVE（不定），不改**。校准关卡没过，两部分都没有运行比较，结果见第 11 节。第 1–10 节在任何真实校准下的读数之前写定并推送（提交 `9042bf15d`），之后不改。关联 [#6235](https://github.com/qOeOp/trade/issues/6235)、[#5352](https://github.com/qOeOp/trade/issues/5352)、[#5177](https://github.com/qOeOp/trade/issues/5177)。变更类别 S4（停线建议、网格何时跑）与 S3（停止规则），通过规则只用 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）。只做实验：不改技能、产品代码、账本结构或关线门槛。

所有者原话（2026-12-24）：「你说说什么算到位 给个标准 不至于错过好的策略 也不至于局部大量调参浪费算力 造成close line的压力」；看过提议后：「开会话做实验，两个分开测」。另一个实验（关线检验是否只测少数推荐版本）由另一个会话独立做，两者不互相取数。

## 1. 问题

今天的规则：研究从不自己停；推荐候选在平台上过了开发期门槛、每个整年收益 ≥ 0 时，Agent 提示一次可以关线，然后继续，直到用户结束。

提议的标准，四条都满足时 Agent 停下并**建议**关线，由用户决定：

1. 推荐候选过开发期门槛，每个开发整年收益 ≥ 0；
2. 从它成为最好者起，至少 N 次改规则的研究运行（调参与邻点网格不算），其中至少一次改换做法，把最好的开发期夏普抬高不超过 D；
3. 有报价数据时，它在报价成交回放下仍然过关；
4. 参数邻点成立，只在最后查一次，不在每个中间的最好者上都查。

没有过关候选的线永远不算到位，也不因次数被停。

拆成两部分，各自判决，互不影响：

- **S（停）**：第 1、2 条。对照是今天的规则。
- **G（网格只在最后）**：第 4 条单独。对照是今天"每个过门槛的新最好者都跑一圈邻点"。
- **第 3 条无法模拟**：账本 v0.4–v0.8 的研究运行全部用 bars，没有一次报价回放可供校准。本实验对它不下结论，也不假设它有用或无害。

## 2. 与 #5177 的停线规则有什么不同，怎样看出差别要不要紧

那次 STALL 15 让平均 P 从 0.155 降到 0.129。不同之处：这次先要有过关候选；数的是改规则的次数，不是全部运行；门槛是今天的紧缩夏普，不是 20/15；关线检验的门槛按参与者数上调，早停因此会让留出期门槛略低，那次的模型里没有这一项。

所以每个设置都另带一个**对照臂 STALL**：同样的 N、D 和改换做法，只去掉"要有过关候选"。READY 与 STALL 在同一条模拟的线上配对，差值直接回答"先要有过关候选"有没有用。它只报告，不参加判决。

## 3. 模拟器：沿用已校准的那个

- 用[粗到细网格第二次尝试](euler-grid-rule-a-second-attempt-20261223.zh.md)的 `euler_sim.py`（逐字节相同），它按 v0.4–v0.8 的 14 条线、531 个运行校准，552 个向量在 13 项读数上全中。它已有本实验需要的东西：改规则与调参分开、U 与 P 按今天的紧缩夏普门槛、推荐按开发期最高且过留出期。
- `pa-intraday-session-momentum` 不在这 14 条线里，没有用来定 N、D 或任何设置，也没有读它的留出期。
- **不读别的线**：不读现行账本，不读凭据，只用那次留下的 `history.json`、`cross.json`、`fit.npz`。

### 3.1 加一道校准关卡：最好者在线里什么时候出现

停线规则靠的正是这一点，而以前的校准没有查过。在 13 项之外加 5 项，都是 14 条线的平均（最后一项是条数），账本值写本文时没有算过：

| 读数 | 定义 |
|---|---|
| `best_position` | 开发期最高的运行在第几次改规则，除以总次数 |
| `raises` | 把最好开发期夏普抬高的改规则所占比例 |
| `late_gain` | 后一半改规则把最好开发期夏普抬高了多少 |
| `longest_wait` | 最长一段没有抬高的改规则次数，除以总次数 |
| `ready_lines` | N = 10、D = 0.1 会停下的线数（不含整年条件） |

- 552 个向量各用 400 份新的模拟账本重读，**18 项全部**落在各自的 95% 区间内才留下。**至少留下 50 个**，否则用同一个搜索程序（`euler_sim.fit`，不改）把 18 项都作为目标重新拟合**一次**；仍不足 50 个 → 两部分都是 **INCONCLUSIVE**，不报告任何比较，转到第 9 节的替代设计。
- 容差、读数、模型都不因结果放宽。

## 4. 两部分在模拟里怎样定义

**一次改规则** = 模拟器里的一段（一个 core）的第一个运行；同一段里其余的点都是调参，不计数。**改换做法**按今天的规则发生：上次抬高或上次改换之后满 5 个研究运行（`REVIEW_EVERY`）没有抬高，就记一次。**推荐候选** = 当时过开发期门槛且邻点也过的运行里，开发期夏普最高者；门槛按当时的试验数算。**开发整年**的收益由该运行的开发期读数加上各年相对均值的误差得到，误差里线内共有的份额用校准出的 h。

**S**：线照账本的长度走完是今天（用户当时在那里结束），READY 是同一条线截到第一次四个条件（1、2）成立处，随后按今天的关线规则在已有运行里推荐。假设用户每次都接受建议；用户只接受一部分时，各差值按比例缩小，符号不变。

- 设置 4 个：(N, D) ∈ {(10, 0.1), (20, 0.1), (10, 0), (20, 0)}。

**G**：两组同一串改规则、同样的随机数，都重新按今天的平台规则走，不用账本里网格的位置来代表邻点检查。邻点 = 3 个常数各上下一步，共 6 个运行，一步是该常数试过范围的一半，曲面用校准出的核。

- 今天：每个单点的新最好者过开发期门槛就立刻跑 6 个邻点；邻点里更高的成为之后研究的出发点。
- 新：中间不跑。两组在结束时都对要推荐的候选查一次邻点，不成立就查下一个，最多 3 个。
- 设置 2 个：`save`（停在同样多次改规则处，省下的运行不用）与 `reuse`（两组的总运行数上限都是账本的长度，省下的运行用于更多次改规则）。

## 5. 目标、判决、多重比较

U = E[1{推荐}·(真实样本外夏普 − 0.5)]，P = P(推荐了真实样本外夏普 ≥ 1 的候选)，单位一条线，δ = 0.02，差值为新 − 今天。

- **条款 1**（校准总体）：ΔU 的 95% 区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。总体上没有一条线不同时用原文的例外条款。
- **条款 2**（每一格）：ΔU、ΔP 下端 ≥ −δ。

| 判决 | 条件 |
|---|---|
| **PASS** | 规则 A 的全部条款在 95% 区间上成立；**并且**在按 6 个设置做 Bonferroni 修正的区间（99.17%）上也全部成立；**并且** ΔU 的历史区间（14 条线有放回重抽，加一个向量的偏离）下端 > 0 |
| **FAIL** | 有条款不成立，且至少一条分辨得清（条款 1 的 U：区间上端 < δ；其余：区间半宽 ≤ δ） |
| **INCONCLUSIVE** | 其余 |

后两个附加条件只会让 PASS 更难。一部分里有多个设置 PASS 时取 P 最高者；都不 PASS 就如实报告，不挑一个凑数。

**P 的容许损失**：事先定为 δ = 0.02，与规则 A 相同。理由：现行 P 约 0.157，0.02 约是它的八分之一，也就是每 50 条线少找到一个真策略；#5177 被判为不可接受的 STALL 15 损失 0.026，比它大。另单独报告每个设置"总体与每格的 ΔP 下端都 ≥ −0.02"是否成立。**它不能代替 PASS**：规则 A 还要求 ΔP 估计 ≥ 0。若某设置只满足它，那是"省算力、P 的损失在界内"，要不要为省算力改通过规则属于 M 类，由所有者决定。

## 6. 总体、格子、样本量

- **总体**：每个留下的向量 × 14 条账本线同样多份，每部分至少 400,000 条线；按向量重抽加线内误差的两级自助法。
- **格子 32 个**：真实优势 {0, 0.8, 1.3, 2.0} × 延续份额 {0.3, 0.9} × 年化波动 {15%, 30%} × 改规则次数 {20, 40}；每十次改规则里有一次带 4 点调参网格。其余参数取留下向量的中位。不用优势恰好为 1 的格子：仓位常数实验发现它压在 P 的门槛上。每格 40,000 条线。
- **功效**：80% 功效检出 δ 需要 (2.80·σ_D/δ)² 条线，保守取 σ_D = 1 得 19,600；按 6 个设置修正后约 29,000。总体与每格都够。历史只有 14 条线，历史区间会宽得多，所以小的真实改进会落入 INCONCLUSIVE，不会误报 PASS。
- **种子** 202612246，各用途分开；一次跑定，不加样本、不换种子。

## 7. 只报告，不作关卡

- 推荐率、推荐了真实样本外夏普 ≤ 0（与 ≤ 0.3）的线的比例；每线研究运行数；关线回放段数（每个参与者 5 段）。
- **问得太早**：建议停之后，若继续到原来的长度，会推荐一个真实样本外夏普高出至少 0.25 的候选（原来没有推荐时按 0 算）。占全部线与占被建议的线的比例。同样算今天那次提示，若用户当时就关线。
- **同样多的总运行数**：每 1,000 个运行的 P 与 U。停下省出的算力可以开新线，规则 A 的单位是一条线，看不见这一项。
- READY − STALL（第 2 节）。
- 敏感性：留出期另计 250 个先前试验；S 放在"今天的邻点规则"那种线里。
- 14 条账本线自己按规则会停在哪里、之后最好开发期夏普又升了多少、留出期读数如何（`replay`）。只有 14 条，不作检验。

## 8. 已经看到过什么

- 前几次的校准读数、现行组 U 0.2121、P 0.1569、推荐率 24.4%；#5177 全文；14 条线各自的运行数与段数（写格子时看过，改规则 8 到 54 次）。
- 冒烟只用人造账本：脚本与逐字直译的规则在 240 条线上全部一致，与 `euler_sim` 的关线规则在 3,600 条线上全部一致，邻点增量的方差与理论值一致。冒烟里一个格子（优势 1.3、延续 0.9、波动 15%、40 次）用手设参数时，"今天"的推荐率 0.48，`save` 0.33，`reuse` 0.31；看到后没有改定义、设置或格子。
- **没有看过**：第 3.1 节 5 项在账本上的值；任何真实校准下 S 或 G 的差值；账本线会不会被停下。

**预测**：S 省下相当多运行，但总体 ΔP 为负，N = 10 比 N = 20 更负，最可能 FAIL；READY 比 STALL 少损失 P。G 的两个设置也会因为少了中间网格带来的调参收益而损失 P，最可能 FAIL。校准能留下 50 个以上向量的把握约六成。

## 9. 若校准不过

不报告比较。替代设计是把过去各线记录下来的运行序列按两种规则重放（第 7 节的 `replay` 就是它的雏形）：能说明 14 条线各会在哪里停、之后账本里又发生了什么；不能给出 U、P 或任何总体结论，因为只有 14 条线，且真实样本外夏普未知。那会是新的预注册。

## 10. 执行、成本、局限

- **成本**：不回放策略，不调用模型。校准重读约 552 × 400 份账本；比较约 210 万条线、每条最多几条路径。200 条线一批实测约 0.03 秒（S）与 0.1–0.3 秒（G），合计约 1 小时处理器时间；机器正忙，`nice 15`、至多 4 个进程，墙钟时间预计 1 小时以内；若要重新拟合，再加约 4 小时处理器时间。
- 不碰现行账本、归档、凭据，不停别人的进程。工作目录 `/tmp/ready-6235-20261224/`。脚本若报错，只修到能按本文运行，逐条写进结果，规则不改。
- 账本线的长度是当时用户停下的地方，今天"用户什么时候会停"没有别的数据。
- 模型里换做法没有特别的作用，与普通改规则同分布；真正的大转向若在长停滞之后更容易成功，READY 的损失被低估。
- 邻点的真实值以中心为均值；若新最好者往往恰在调参的尖峰上，邻点检查比模型里更有用，G 的损失被低估。
- 有效试验数只算本线的试验；校准参数 15 个，读数 18 项。

SHA-256：

    44910056498a2ab9ddbecd1c820f83e8792741408d0062e7dfdb3aa973cfc71a  scripts/ready_sim.py
    80ac5b18596ad35e3b8b079a4930962df709cf5367a4cbe94b71e00434944b60  scripts/euler_sim.py
    5297bd0603fcfff235c96cfe6e41c4a1f11e2b5ba28aff12fb6891623f13bb9a  scripts/smoke.py
    5b152f47ae28ead5f4db66d439ff579bc0d9596bb8aa1ac922e579f7c377833d  scripts/smokerun.py
    956f49c6e8c2c59f8f5c56ae9aa64a1fa59169f6d32208313282f49df75d8672  scripts/synth.py
    9c49b3d869362a4d132cc9c1da8a1562de0abae939584095c3dd11c5712d55b5  data/history.json
    6b02611d8ff4a43fc06790ebe7976d3b8a738228a6a11d0efcc2810314490c13  data/cross.json
    e127afed0364e266d9dede628dd965eab48bb94a2d0d3489ed8cc31886240c59  data/fit.npz

`euler_sim.py` 全文见[第二次尝试](euler-grid-rule-a-second-attempt-20261223.zh.md)第 12 节。

### ready_sim.py

```python
"""Rule A experiment: when is a research line ready to close (#6235). Specification: docs/plans/ready-to-close-experiment-20261224.zh.md
python ready_sim.py CMD W [PROCS]
  recheck W   the calibrated vectors re-read with fresh draws, plus the trajectory readings -> W/out/recheck.json, vectors.npz
  refit W     only if recheck kept fewer than MIN_ACC: the same search with the trajectory readings as targets
  compare W PROCS STAGE   stop_population, grid_population, stop_cells, grid_cells, then judge -> W/out/verdicts.json (refuses unless the
              gate held); stop_prior250, stop_today_grids, grid_prior250 are reported only
  replay W    the ledger's own lines under the stop rule, reported only -> W/out/replay.json
"""
import json, math, os, sys
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1"); os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
from concurrent.futures import ProcessPoolExecutor
import numpy as np, euler_sim as S

SEED, DELTA, MIN_ACC, BOOT = 202612246, 0.02, 50, 2000
POP_LINES, CELL_LINES, REPORT_LINES, CHUNK = 400000, 40000, 100000, 200
STOPS = [(10, 0.1), (20, 0.1), (10, 0.0), (20, 0.0)]         # (N, D)
GRIDS = ["save", "reuse"]
Z_ALL = S.ND.inv_cdf(1 - 0.05 / (len(STOPS) + len(GRIDS)) / 2)     # Bonferroni over the six settings
REVIEW, STARS, SD = 5, 10, 3           # registration.register.REVIEW_EVERY; most neighbourhoods per line; constants moved one step
TRIES, LATER = 3, 0.25                 # candidates whose neighbourhood is checked at the end; "asked too early" when a later one is this much better
SEG = 5                                # closing segments per participant
_n = np.exp(np.linspace(0, math.log(5000), 40001)); _f = np.array([(1 - S.EG) * S.ND.inv_cdf(1 - 1 / v) + S.EG * S.ND.inv_cdf(1 - 1 / (v * math.e)) if v > 1 else -8.0 for v in _n])


def floor(V, N):
    """euler_sim.floor by table: the Sharpe at which the deflated Sharpe is 0.5."""
    N = np.maximum(N, 1.0); return np.maximum(0, np.sqrt(np.maximum(V, 0)) * np.interp(np.log(N), np.log(_n), _f)) * (N > 1)


# ------------------------------------------------------------------ what a line's runs give, whatever arm made them
def years(st, p, R, key):
    """Each run's whole development years against its own mean: unit errors a year, a share h common to the line."""
    Y = st["dev_days"] // 365; g = np.random.default_rng([*key, 21]); E = len(st["episodes"])
    if Y < 2: return None
    e = math.sqrt(p["h"]) * g.standard_normal((R, 1, Y)) + math.sqrt(1 - p["h"]) * g.standard_normal((R, E, Y))
    return e - e.mean(2, keepdims=True)


def ledger_path(st, p, R, key):
    """The calibrated process itself: euler_sim's 'hist' arm, every run at the ledger's place."""
    read, oos, sk, xs = S.sim(st, p, R, np.random.default_rng(key), "hist"); dev = read[..., 0]; nb = dev.copy(); at = 0
    for x in xs:
        K = x.shape[1]
        if K > 1: nb[:, at:at + K] = np.minimum(nb[:, at:at + K], dev[:, at:at + K][np.arange(R)[:, None, None], S.near(x)].min(2))
        at += K
    ep = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(st["episodes"])])
    return finish(st, p, R, key, read, oos, sk, nb, np.broadcast_to(ep, dev.shape), np.ones(dev.shape, bool))


def finish(st, p, R, key, read, oos, sk, nb, ep, act):
    dev, v = read[..., 0], st["vol"] / 2; e = years(st, p, R, key)
    yr = dev >= v if e is None else (dev[..., None] + e[np.arange(R)[:, None], np.maximum(ep, 0)] >= v).all(2)
    z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); c = (z @ z.transpose(0, 2, 1)) ** 2
    return dict(dev=dev, hold=read[..., 1], veto=(read[..., 2:] >= v).all(2), oos=oos, nb=nb, yr=yr, ep=ep, act=act, c2=c, E=len(st["episodes"]))


def moments(L, m):
    """Trials, development variance, and mean squared correlation of the runs in mask m."""
    f = m.astype(float); n = f.sum(1); mu = (L["dev"] * f).sum(1) / np.maximum(n, 1); var = (((L["dev"] - mu[:, None]) ** 2) * f).sum(1) / np.maximum(n - 1, 1)
    pairs = np.maximum(n * (n - 1), 1); r2 = (np.einsum("rij,ri,rj->r", L["c2"], f, f, optimize=True) - n) / pairs
    ms = np.clip(r2 - (1 - r2) / (S.S - 2), 0, 1); return n, floor(var, n / (1 + (n - 1) * ms)) * (n > 1)


def prefix(L):
    """moments' development floor after each episode, [R, E], in one pass: a pair of runs counts from its later run's episode on."""
    R, T = L["dev"].shape; E = L["E"]; a = L["act"]; ep = np.where(a, L["ep"], 0); r = np.arange(R)[:, None]
    add = lambda w: np.bincount((r * E + ep).ravel(), (w * a).ravel(), R * E).reshape(R, E).cumsum(1)
    n, s1, s2 = add(np.ones((R, T))), add(L["dev"]), add(L["dev"] ** 2); late = np.maximum(ep[:, :, None], ep[:, None]) + r[:, None] * E
    c = np.bincount(late.ravel(), (L["c2"] * (a[:, :, None] & a[:, None])).ravel(), R * E).reshape(R, E).cumsum(1); return gate_of(n, s1, s2, c)


def gate_of(n, s1, s2, c):
    """The development floor from the running sums: runs, their Sharpes and squares, and squared correlations over all ordered pairs."""
    var = np.maximum(s2 - s1 ** 2 / np.maximum(n, 1), 0) / np.maximum(n - 1, 1); r2 = (c - n) / np.maximum(n * (n - 1), 1); ms = np.clip(r2 - (1 - r2) / (S.S - 2), 0, 1)
    return floor(var, n / (1 + (n - 1) * ms)) * (n > 1)


def close(L, m, prior=0):
    """The closing rule on the runs in mask m: highest development Sharpe passing the development gate with its neighbourhood, the
    veto years and the holdout gate counted on these participants. Returns the run's index (-1 none)."""
    n, fl = moments(L, m); f = m.astype(float); mu = (L["hold"] * f).sum(1) / np.maximum(n, 1); hv = (((L["hold"] - mu[:, None]) ** 2) * f).sum(1) / np.maximum(n - 1, 1)
    ok = m & (L["nb"] >= fl[:, None]) & L["veto"] & (L["hold"] >= floor(hv, n + prior)[:, None])
    return np.where(ok.any(1), np.where(ok, L["dev"], -np.inf).argmax(1), -1)


def value(L, k):
    th = np.where(k >= 0, L["oos"][np.arange(len(k)), k], 0.0); return (k >= 0) * (th - 0.5), (k >= 0) & (th >= 1), th


def stops(L, settings):
    """First episode after which each rule stops, E - 1 when it never does. ready: conditions 1 and 2; stall: condition 2 alone;
    hint: today's one-time hint (condition 1)."""
    R, E = len(L["dev"]), L["E"]; r = np.arange(R); never = np.full(R, -1); at = {("hint",): never.copy()}
    for s in settings: at[("ready", *s)] = never.copy(); at[("stall", *s)] = never.copy()
    best = np.full(R, -np.inf); w = np.zeros(R); ref = {s: [np.full(R, -np.inf), np.zeros(R), np.zeros(R, bool)] for s in settings}
    floors = prefix(L)
    for i in range(E):
        here = L["act"] & (L["ep"] == i); m = L["act"] & (L["ep"] <= i); on = here.any(1)
        d = np.where(here, L["dev"], -np.inf); k = d.argmax(1); top = d[r, k]; rose = on & (top > best); size = here.sum(1)
        w = np.where(rose, (here & (np.arange(here.shape[1]) > k[:, None])).sum(1), w + size); turn = w >= REVIEW; w = np.where(turn, 0, w); best = np.maximum(best, top)
        fl = floors[:, i]; q = m & (L["nb"] >= fl[:, None]); c = np.where(q, L["dev"], -np.inf).argmax(1); good = q.any(1) & L["yr"][r, c]; since = i - L["ep"][r, c]
        at[("hint",)] = np.where((at[("hint",)] < 0) & good & on, i, at[("hint",)])
        for s in settings:
            N, D = s; a, n, t = ref[s]; new = on & (best > a + D); a[:] = np.where(new, best, a); n[:] = np.where(new, 0, n + on); t[:] = np.where(new, False, t | (turn & on))
            stall = on & (n >= N) & t; at[("stall", *s)] = np.where((at[("stall", *s)] < 0) & stall, i, at[("stall", *s)])
            at[("ready", *s)] = np.where((at[("ready", *s)] < 0) & stall & good & (since >= N), i, at[("ready", *s)])
    return at


COLS = ["dU", "dP", "differ", "U0", "U1", "P0", "P1", "rec0", "rec1", "bad0", "bad1", "runs0", "runs1", "fired", "early", "noise_like"]


def compared(L0, m0, L1, m1, fired, prior=0):
    k0, k1 = close(L0, m0, prior), close(L1, m1, prior); (u0, p0, t0), (u1, p1, t1) = value(L0, k0), value(L1, k1)
    early = fired & (k0 >= 0) & (np.where(k1 >= 0, t1, 0.0) + LATER <= t0)
    return np.stack([u1 - u0, p1.astype(float) - p0, ((k0 >= 0) != (k1 >= 0)) | (t0 != t1), u0, u1, p0, p1, k0 >= 0, k1 >= 0, (k0 >= 0) & (t0 <= 0), (k1 >= 0) & (t1 <= 0),
                     m0.sum(1), m1.sum(1), fired, early, (k1 >= 0) & (t1 <= 0.3)], 1).astype(np.float32)


def stop_job(job):
    """Part S on one batch: the ledger's path cut at each rule's stop, against the whole path. [rules, R, COLS]"""
    st, p, R, key, prior, world = job; L = ledger_path(st, p, R, key) if world == "ledger" else grid_path(st, p, R, key)["now"]; at = stops(L, STOPS); out = []
    for name in rules():
        a = at[name]; m = L["act"] & (L["ep"] <= np.where(a < 0, L["E"], a)[:, None]); out.append(compared(L, L["act"], L, m, a >= 0, prior))
    return np.stack(out)


def rules(): return [("hint",)] + [(k, *s) for s in STOPS for k in ("ready", "stall")]


# ------------------------------------------------------------------ part G: neighbourhoods at every new best, or once at the end
def star(p):
    """2 SD points one step (half the tried range) either side of a centre: Cholesky factors of the surface's increments and of the
    errors given the centre's, both from the calibrated kernel."""
    x = np.concatenate([np.zeros((1, SD)), 0.5 * np.eye(SD), -0.5 * np.eye(SD)]); k = np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)); J = 1e-8 * np.eye(2 * SD)
    inc = k[1:, 1:] - k[1:, :1] - k[:1, 1:] + 1; c = 1 - p["n"] + p["n"] * k; rho = c[1, 0]; return np.linalg.cholesky(inc + J), rho, np.linalg.cholesky(c[1:, 1:] - rho ** 2 + J)


def grid_path(st, p, R, key):
    """One line under three policies on the same draws. now: a neighbourhood around each new best that passes the development gate;
    save: none until the end, stopping at the rule change 'now' reached; reuse: none until the end, the same number of runs as the ledger's."""
    out = {}
    out["now"], did = walk(st, p, R, key, True, None); out["save"], _ = walk(st, p, R, key, False, did); out["reuse"], _ = walk(st, p, R, key, False, None); return out


def walk(st, p, R, key, each, plan):
    rng = np.random.default_rng(key); eps = st["episodes"]; nv = st["n_veto"]; nn = 2 + nv + S.S; T = sum(len(e["x"]) for e in eps); Q = 2 * SD; X = T + Q * STARS; r = np.arange(R)
    se = np.concatenate([[math.sqrt(S.YEAR / st["dev_days"]), math.sqrt(S.YEAR / 730)], np.ones(nv)]); hl, hs = math.sqrt(p["h"]), math.sqrt(1 - p["h"]); g, v = math.sqrt(p["phi_g"]), math.sqrt(1 - p["phi_g"])
    Ci, rho, Ce = star(p); q, u = math.sqrt(p["phi_c"]), math.sqrt(1 - p["phi_c"])
    A = dict(read=np.zeros((R, X, 2 + nv)), oos=np.zeros((R, X)), sk=np.zeros((R, X, S.S)), nb=np.full((R, X), -np.inf), ep=np.full((R, X), -1), act=np.zeros((R, X), bool))
    dt, ot, er = np.zeros((R, X)), np.zeros((R, X)), np.zeros((R, X, nn)); c2 = np.zeros((R, X, X)); zz = np.zeros((R, X, S.S)); run = np.zeros((R, 4))
    A["sk"][:] = np.random.default_rng([*key, 23]).standard_normal(A["sk"].shape)       # an unused slot is masked everywhere; the noise only avoids 0 / 0
    single = np.zeros(X, bool); used = np.zeros(R, int); nstar = np.zeros(R, int); on = np.ones(R, bool); did = np.zeros((R, len(eps)), bool)
    L0 = p["m"] + p["s"] * rng.standard_normal(R); F = p["bF"] + p["sF"] * rng.standard_normal(R); bd, bo = L0 + F, L0.copy(); be = rng.standard_normal((R, nn)); ln = rng.standard_normal((R, nn)); br = np.full(R, -np.inf)

    def put(sel, slots, d, o, e, i):
        """Runs of the lines in `sel` at slots [len(sel), K]."""
        a = sel[:, None]; rd = np.concatenate([d[..., None], np.repeat(o[..., None], 1 + nv, 2)], 2) + se * e[..., :2 + nv]
        A["read"][a, slots], A["oos"][a, slots], A["sk"][a, slots], A["ep"][a, slots], A["act"][a, slots] = rd, o, e[..., 2 + nv:], i, True
        dt[a, slots], ot[a, slots], er[a, slots] = d, o, e; z = e[..., 2 + nv:]; z = z - z.mean(2, keepdims=True); zz[a, slots] = z / np.linalg.norm(z, axis=2, keepdims=True); used[sel] += slots.shape[1]
        c = (zz[a, slots] @ zz[sel].transpose(0, 2, 1)) ** 2; c2[a, slots] = c; c2[sel[:, None, None], np.arange(X)[None, :, None], slots[:, None]] = c.transpose(0, 2, 1)
        run[sel] += np.stack([np.full(len(sel), slots.shape[1]), rd[..., 0].sum(1), (rd[..., 0] ** 2).sum(1), 2 * c.sum((1, 2)) - np.take_along_axis(c, np.broadcast_to(slots[:, None], (len(sel), slots.shape[1], slots.shape[1])), 2).sum((1, 2))], 1); return rd[..., 0]

    def neighbours(sel, k, i, w):
        """The neighbourhood of run k[sel]: fills its slots and says in nb whether the centre's plateau holds."""
        s = T + Q * nstar[sel][:, None] + np.arange(Q); nstar[sel] += 1; f = np.einsum("kj,rjf->rkf", Ci, w[..., :3]); e0 = er[sel, k]
        d = dt[sel, k][:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); o = ot[sel, k][:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2]); e = rho * e0[:, None] + np.einsum("kj,rjf->rkf", Ce, w[..., 3:])
        x = put(sel, s, d, o, e, i); A["nb"][sel, k] = np.minimum(A["read"][sel, k, 0], x.min(1)); return s, x

    def gate(): return gate_of(*run.T)
    at = 0
    for i, e in enumerate(eps):
        K = len(e["x"]); z = rng.standard_normal((R, 3)); xi = rng.standard_normal((R, nn)); bad = (rng.random(R) < p["pb"]) * rng.exponential(size=R) * p["B"]; w = rng.standard_normal((R, Q, 3 + nn))
        tuned = K > 1 and not e["flat"]; fz = rng.standard_normal((R, K, 3 + nn)) if tuned else None
        on = plan[:, i] if plan is not None else on & (used + K <= T - Q); did[:, i] = on
        if i == 0: d, o, ec = bd, bo, be
        else: pull = p["kap"] * (p["T"] - np.where(np.isfinite(br), br, 0)); d = bd + pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 1]); o = bo + p["phi_c"] * pull - bad + p["tau"] * (q * z[:, 0] + u * z[:, 2]); ec = p["rho_c"] * be + math.sqrt(1 - p["rho_c"] ** 2) * xi
        et = hl * ln + hs * ec; x = np.array(e["x"])
        if tuned:
            C = np.linalg.cholesky(np.exp(-((x[:, None] - x[None]) ** 2).sum(-1) / (2 * p["lam"] ** 2)) + 1e-8 * np.eye(K)); f = np.einsum("kj,rjf->rkf", C, fz)
            dd = d[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 1]); oo = o[:, None] + p["a"] * (g * f[..., 0] + v * f[..., 2]); ee = math.sqrt(1 - p["n"]) * et[:, None] + math.sqrt(p["n"]) * f[..., 3:]
        else: dd, oo = np.repeat(d[:, None], K, 1), np.repeat(o[:, None], K, 1); ee = np.repeat(et[:, None], K, 1)
        sel = np.flatnonzero(on); slots = np.broadcast_to(at + np.arange(K), (len(sel), K))
        if len(sel):
            rd = put(sel, slots, dd[sel], oo[sel], ee[sel], i)
            if K > 1: A["nb"][sel[:, None], slots] = np.minimum(rd, rd[np.arange(len(sel))[:, None, None], np.broadcast_to(S.near(x[None]), (len(sel), K, S.near(x[None]).shape[2]))].min(2))
            else: single[at] = True
            b = rd.argmax(1); new = rd[np.arange(len(sel)), b] > br[sel]; s2, b2 = sel[new], at + b[new]; br[s2] = A["read"][s2, b2, 0]; bd[s2], bo[s2], be[s2] = dt[s2, b2], ot[s2, b2], ec[s2]
            if each and K == 1 and len(s2):
                hit = s2[(br[s2] >= gate()[s2]) & (nstar[s2] < STARS - TRIES) & (used[s2] + Q <= T)]
                if len(hit):
                    sl, xs = neighbours(hit, np.full(len(hit), at), i, w[hit]); b = xs.argmax(1); up = xs[np.arange(len(hit)), b] > br[hit]; h, k = hit[up], sl[np.arange(len(hit)), b][up]
                    br[h], bd[h], bo[h] = A["read"][h, k, 0], dt[h, k], ot[h, k]         # the error's rule part stays the core's: be is unchanged
        at += K
    tried = np.zeros((R, X), bool); go = np.ones(R, bool)
    for t in range(TRIES):         # the candidate to recommend must hold its neighbourhood: the best one passing the gate, then the next
        w = np.random.default_rng([*key, 22, t]).standard_normal((R, Q, 3 + nn)); fl = gate(); dev = A["read"][..., 0]
        ok = A["act"] & (dev >= fl[:, None]) & ~tried & (single[None] | (A["nb"] >= fl[:, None])); k = np.where(ok, dev, -np.inf).argmax(1); go = go & ok.any(1); tried[r, k] |= go
        need = np.flatnonzero(go & ~np.isfinite(A["nb"][r, k]))
        if len(need): neighbours(need, k[need], len(eps) - 1, w[need])
        go = go & (A["nb"][r, k] < gate())
    return finish(st, p, R, key, A["read"], A["oos"], A["sk"], A["nb"], A["ep"], A["act"]), did


def grid_job(job):
    st, p, R, key, prior, _ = job; G = grid_path(st, p, R, key); n = G["now"]; return np.stack([compared(n, n["act"], G[k], G[k]["act"], np.zeros(R, bool), prior) for k in GRIDS])


# ------------------------------------------------------------------ calibration: when in a line its bests come
_init, _distance = S.init, S.distance
PATH = ["best_position", "raises", "late_gain", "longest_wait", "ready_lines"]


def trajectory(dev, eps, gate):
    """dev [R, T] in run order, eps [T]; gate [R]: whether the rule (10, 0.1) without the year condition would have stopped."""
    E = eps.max() + 1; top = np.stack([dev[:, eps == i].max(1) for i in range(E)], 1); run = np.maximum.accumulate(top, 1); up = np.concatenate([np.ones((len(dev), 1), bool), top[:, 1:] > run[:, :-1]], 1)
    last = np.where(up, np.arange(E), 0); gap = np.arange(E) - np.maximum.accumulate(last, 1)
    return np.stack([top.argmax(1) / (E - 1), (up[:, 1:]).mean(1), run[:, -1] - run[:, (E - 1) // 2], gap.max(1) / (E - 1), gate], 1).astype(float)


def bare(dev, c2, nb, eps):
    L = dict(dev=dev, c2=c2, nb=nb, yr=np.ones(dev.shape, bool), ep=np.broadcast_to(eps, dev.shape), act=np.ones(dev.shape, bool), E=int(eps.max()) + 1); return stops(L, [(10, 0.1)])[("ready", 10, 0.1)] >= 0


def path_obs(hist):
    out = []
    for l in hist:
        dev = np.array([[v for e in l["episodes"] for v in e["dev"]]], float); T = dev.shape[1]; eps = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])]); nb = dev.copy(); at = 0
        for e in l["episodes"]:
            K = len(e["x"])
            if K > 1: nb[:, at:at + K] = np.minimum(nb[:, at:at + K], dev[:, at:at + K][:, S.near(np.array(e["x"])[None])[0]].min(2))
            at += K
        ms = min(max(l["msc"], 0), 1); raw = (ms * (S.S - 2) + 1) / (S.S - 1); c2 = np.full((1, T, T), raw); c2[0, np.arange(T), np.arange(T)] = 1       # the ledger's own mean squared correlation
        out.append(trajectory(dev, eps, bare(dev, c2, nb, eps))[0])
    o = np.array(out).mean(0); o[-1] *= len(hist); return dict(zip(PATH, map(float, o))), np.array(out)


def path_sim(hist, p, R, key):
    tot = np.zeros((R, len(PATH))); com = np.random.default_rng([*key, 31])
    com = np.stack([com.standard_normal((R, len(hist))) @ S.between(C, p["h"]).T for C in S.G["cross"]], 2)
    for j, l in enumerate(hist):
        read, oos, sk, xs = S.sim(l, p, R, np.random.default_rng([*key, j]), "hist", com[:, j]); dev = read[..., 0]; nb = dev.copy(); at = 0
        for x in xs:
            K = x.shape[1]
            if K > 1: nb[:, at:at + K] = np.minimum(nb[:, at:at + K], dev[:, at:at + K][np.arange(R)[:, None, None], S.near(x)].min(2))
            at += K
        z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); eps = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])])
        tot += trajectory(dev, eps, bare(dev, (z @ z.transpose(0, 2, 1)) ** 2, nb, eps))
    tot /= len(hist); tot[:, -1] *= len(hist); return tot


OBS = {}
def misfit(job):
    key, v, R = job; p = S.params(v, S.G["hist"], S.G["obs"]["rho_grid"]); d, med = _distance(job)
    if not np.isfinite(d).all(): return np.concatenate([d, np.full(len(PATH), np.inf)]), None
    x = path_sim(S.G["hist"], p, R, [SEED, 41, *key]); lo, m, hi = np.quantile(x, [.025, .5, .975], 0); o = np.array([OBS[k] for k in PATH])
    e = np.where(o >= m, (o - m) / np.maximum(hi - m, 1e-9), (m - o) / np.maximum(m - lo, 1e-9)); return np.concatenate([d, e]), np.concatenate([med, m])


def start(W): S.SEED = SEED; _init(W); OBS.update(path_obs(S.G["hist"])[0])


def recheck(W, procs):
    start(W); A = np.unique(np.load(f"{W}/data/fit.npz")["accepted"], axis=0); names = S.GATED + PATH
    with ProcessPoolExecutor(procs, initializer=start, initargs=(W,)) as ex: z = list(ex.map(misfit, [((900, i), v, S.R_LAST) for i, v in enumerate(A)], chunksize=2))
    D = np.array([a for a, _ in z]); M = np.array([b if b is not None else np.full(len(names), np.nan) for _, b in z]); ok = D.max(1) <= 1; np.savez(f"{W}/out/vectors.npz", accepted=A[ok], D=D, M=M)
    res = dict(vectors=len(A), accepted=int(ok.sum()), accepted_first_13=int((D[:, :13].max(1) <= 1).sum()), missed=dict(zip(names, (D > 1).sum(0).tolist())), observed={**{k: S.G["obs"][k] for k in S.GATED}, **OBS},
               simulated_median={k: np.nanquantile(M[:, i], [.1, .5, .9]).round(3).tolist() for i, k in enumerate(names)}, gate=bool(ok.sum() >= MIN_ACC)); json.dump(res, open(f"{W}/out/recheck.json", "w"), indent=1); print(json.dumps(res, indent=1))


def refit(W, procs):
    """euler_sim.fit, unchanged, with the trajectory readings added to its targets; its accepted vectors replace the re-read ones."""
    if json.load(open(f"{W}/out/recheck.json"))["gate"]: raise SystemExit("recheck kept enough vectors")
    S.distance, S.init, S.GATED = misfit, start, S.GATED + PATH; S.fit(W, procs); A = np.unique(np.load(f"{W}/out/fit.npz")["accepted"], axis=0)
    np.savez(f"{W}/out/vectors.npz", accepted=A); r = json.load(open(f"{W}/out/recheck.json")); r.update(refit=True, accepted=len(A), gate=len(A) >= MIN_ACC); json.dump(r, open(f"{W}/out/recheck.json", "w"), indent=1)


# ------------------------------------------------------------------ comparison
def cells(med):
    one = dict(x=[[0.0]], flat=False, eligible=False, D=1); g = dict(x=np.linspace(0, 1, 4)[:, None].tolist(), flat=False, eligible=False, D=1); out = {}
    for edge in (0.0, 0.8, 1.3, 2.0):
        for keep in (0.3, 0.9):
            for vol in (0.15, 0.30):
                for n in (20, 40):       # rule changes, one in ten followed by a 4-point tuning grid
                    st = dict(episodes=[g if i % 10 == 4 else one for i in range(n)], n_veto=1, dev_days=1096, vol=vol); out[f"edge={edge:g} keep={keep} vol={vol} changes={n}"] = (st, dict(med, m=edge, s=0.0, phi_c=keep, phi_g=keep))
    return out


def ci(x, z=1.959964): h = z * x.std(ddof=1) / math.sqrt(len(x)); return [float(x.mean()), float(x.mean() - h), float(x.mean() + h)]


def history_interval(x, g):
    """x [vectors, lines, draws]: what fourteen lines and one parameter vector leave open (sizing_sim.history_interval)."""
    V, L, n = x.shape; line = x.mean((0, 2)); vec = x.mean((1, 2)) - x.mean(); noise = (x.var(2, ddof=1).mean(1) / (n * L)).mean()
    vec = vec * math.sqrt(max(0.0, 1 - noise / max(vec.var(ddof=1), 1e-300))); b = line[g.integers(0, L, (BOOT, L))].mean(1) + vec[g.integers(0, V, BOOT)]; return [float(v) for v in np.quantile(b, [.025, .975])]


def summary(y):
    m = y.mean(0); s = dict(zip(COLS, map(float, m))); f = max(m[COLS.index("fired")], 1e-12); s["early_given_fired"] = float(m[COLS.index("early")] / f)
    for a in "01": s["P_per_1000_runs" + a] = 1000 * s["P" + a] / s["runs" + a]; s["U_per_1000_runs" + a] = 1000 * s["U" + a] / s["runs" + a]; s["segments" + a] = SEG * s["runs" + a]
    return s


def population(ex, job, names, hist, ps, tag, prior=0, world="ledger", lines=None):
    per = max(2, math.ceil((lines or POP_LINES) / len(ps) / len(hist))); jobs = [(l, p, per, [SEED, tag, i, j], prior, world) for i, p in enumerate(ps) for j, l in enumerate(hist)]
    x = np.stack(list(ex.map(job, jobs, chunksize=8))).reshape(len(ps), len(hist), len(names), per, -1); out = {}
    for k, n in enumerate(names):
        y = x[:, :, k].astype(float); g = np.random.default_rng([SEED, tag, 9]); f = y.reshape(len(ps), len(hist) * per, -1); vm, vs = f.mean(1), f.std(1, ddof=1) / math.sqrt(f.shape[1]); ii = g.integers(0, len(ps), (BOOT * 5, len(ps)))
        bs = (vm[ii][..., :2] + vs[ii][..., :2] * g.standard_normal((*ii.shape, 2))).mean(1); q = S.ND.cdf(-Z_ALL)
        out[n] = dict(lines=f.shape[0] * f.shape[1], differing_lines=int(f[..., 2].sum()), dU=[float(vm[:, 0].mean()), *map(float, np.quantile(bs[:, 0], [.025, .975]))], dP=[float(vm[:, 1].mean()), *map(float, np.quantile(bs[:, 1], [.025, .975]))],
                      dU_all=[float(vm[:, 0].mean()), *map(float, np.quantile(bs[:, 0], [q, 1 - q]))], dP_all=[float(vm[:, 1].mean()), *map(float, np.quantile(bs[:, 1], [q, 1 - q]))], history_dU=history_interval(y[..., 0], g), history_dP=history_interval(y[..., 1], g), mean=summary(f.reshape(-1, len(COLS))),
                      by_line={f"{l['gen']} {l['name']}": dict(zip(("dU", "dP", "runs0", "runs1", "fired"), y[:, j][..., [0, 1, 11, 12, 13]].mean((0, 1)).round(4).tolist())) for j, l in enumerate(hist)})
    return out, x


def in_cells(ex, job, names, cs, tag):
    B = CELL_LINES // CHUNK; jobs = [(st, p, CHUNK, [SEED, tag, c, b], 0, "ledger") for c, (st, p) in enumerate(cs.values()) for b in range(B)]; it = ex.map(job, jobs, chunksize=2); out = {n: {} for n in names}; pair = {}
    for c in cs:
        x = np.concatenate([next(it) for _ in range(B)], 1).astype(float)
        for k, n in enumerate(names): out[n][c] = dict(dU=ci(x[k, :, 0]), dP=ci(x[k, :, 1]), dU_all=ci(x[k, :, 0], Z_ALL), dP_all=ci(x[k, :, 1], Z_ALL), differ=float(x[k, :, 2].mean()), mean=summary(x[k]))
        for s in STOPS if job is stop_job else []:
            a, b = names.index(f"ready {s[0]} {s[1]}"), names.index(f"stall {s[0]} {s[1]}"); pair.setdefault(f"{s[0]} {s[1]}", {})[c] = dict(dU=ci(x[a, :, 0] - x[b, :, 0]), dP=ci(x[a, :, 1] - x[b, :, 1]))
    return out, pair


def judge(pop, cs):
    """Rule A as written on the 95% intervals (euler_sim.judge). PASS also needs every clause on the intervals corrected for six settings and
    the improvement of U to hold over history's fourteen lines."""
    r = S.judge(dict(population=pop, cells=cs)); w = S.judge(dict(population=dict(pop, dU=pop["dU_all"], dP=pop["dP_all"]), cells={n: dict(c, dU=c["dU_all"], dP=c["dP_all"]) for n, c in cs.items()}))
    v = r["verdict"]; v = "INCONCLUSIVE" if v == "PASS" and not (w["verdict"] == "PASS" and pop["history_dU"][0] > 0) else v
    lose = [n for n, c in cs.items() if c["dP"][1] < -DELTA]; margin = pop["dP"][1] >= -DELTA and not lose
    return dict(verdict=v, rule_a=r["verdict"], failed_clauses=r["failed_clauses"], corrected=w["verdict"], within_margin=bool(margin), cells_losing_P=lose)


def compare(W, procs, stage="judge"):
    """One stage per call, each on its own seeds, so stages may run in any order or together; `judge` reads the four deciding ones."""
    if not json.load(open(f"{W}/out/recheck.json"))["gate"]: print("calibration gate not met: INCONCLUSIVE, no comparison"); return
    sn = [" ".join(map(str, n)) for n in rules()]; load = lambda n: json.load(open(f"{W}/out/{n}.json"))
    if stage == "judge":
        sp, sc, gp, gc = load("stop_population")["rules"], load("stop_cells")["rules"], load("grid_population")["rules"], load("grid_cells")["rules"]
        v = {n: judge(sp[n], sc[n]) for n in sn if n.startswith("ready")} | {n: judge(gp[n], gc[n]) for n in GRIDS}; json.dump(v, open(f"{W}/out/verdicts.json", "w"), indent=1); print(json.dumps(v, indent=1)); return
    S.init(W); hist = S.G["hist"]; A = np.load(f"{W}/out/vectors.npz")["accepted"]; ps = [S.params(v, hist, S.G["obs"]["rho_grid"]) for v in A]; med = {k: float(np.median(A[:, i])) for i, k in enumerate(S.NAMES)}; med["n"] = float(np.median([p["n"] for p in ps])); res = dict(cell_base=med, vectors=len(ps))
    with ProcessPoolExecutor(procs) as ex:
        if stage == "stop_population":
            res["rules"], x = population(ex, stop_job, sn, hist, ps, 3); np.savez_compressed(f"{W}/out/{stage}.npz", x=x); c = {}
            for s in STOPS:
                a, b = sn.index(f"ready {s[0]} {s[1]}"), sn.index(f"stall {s[0]} {s[1]}"); d = (x[:, :, a, :, :2] - x[:, :, b, :, :2]).astype(float).mean((1, 2)); c[f"{s[0]} {s[1]}"] = dict(dU=ci(d[:, 0]), dP=ci(d[:, 1]))
            res["ready_minus_stall"] = c
        elif stage == "grid_population": res["rules"], x = population(ex, grid_job, GRIDS, hist, ps, 4); np.savez_compressed(f"{W}/out/{stage}.npz", x=x)
        elif stage == "stop_cells": res["rules"], res["ready_minus_stall"] = in_cells(ex, stop_job, sn, cells(med), 5)
        elif stage == "grid_cells": res["rules"], _ = in_cells(ex, grid_job, GRIDS, cells(med), 6)
        elif stage == "stop_prior250": res["rules"] = population(ex, stop_job, sn, hist, ps, 7, 250, lines=REPORT_LINES)[0]
        elif stage == "stop_today_grids": res["rules"] = population(ex, stop_job, sn, hist, ps, 8, 0, "now", REPORT_LINES)[0]
        elif stage == "grid_prior250": res["rules"] = population(ex, grid_job, GRIDS, hist, ps, 9, 250, lines=REPORT_LINES)[0]
    json.dump(res, open(f"{W}/out/{stage}.json", "w"), indent=1); print(stage, "done", flush=True)


def replay(W, _):
    """The ledger's fourteen lines cut where the rules would have stopped them (development readings; the year condition is not read)."""
    S.init(W); out = []
    for l in S.G["hist"]:
        dev = np.array([[v for e in l["episodes"] for v in e["dev"]]], float); T = dev.shape[1]; eps = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])]); nb = dev.copy(); at = 0
        for e in l["episodes"]:
            K = len(e["x"])
            if K > 1: nb[:, at:at + K] = np.minimum(nb[:, at:at + K], dev[:, at:at + K][:, S.near(np.array(e["x"])[None])[0]].min(2))
            at += K
        raw = (min(max(l["msc"], 0), 1) * (S.S - 2) + 1) / (S.S - 1); c2 = np.full((1, T, T), raw); c2[0, np.arange(T), np.arange(T)] = 1; hold = np.array([[np.nan if v is None else v for e in l["episodes"] for v in e["hold"]]], float); veto = np.array([[v for e in l["episodes"] for v in e["veto"]]])
        L = dict(dev=dev, c2=c2, nb=nb, yr=np.ones(dev.shape, bool), ep=np.broadcast_to(eps, dev.shape), act=np.ones(dev.shape, bool), E=int(eps.max()) + 1, hold=np.nan_to_num(hold, nan=-9.0), veto=veto, oos=hold); full = int(close(L, L["act"])[0]); row = dict(line=f"{l['gen']} {l['name']}", runs=T, rule_changes=L["E"], holdouts=int(np.isfinite(hold).sum()), full_hold=float(hold[0, full]) if full >= 0 else None)
        for n, a in stops(L, STOPS).items():
            if a[0] < 0: row[" ".join(map(str, n))] = None; continue
            m = L["act"] & (L["ep"] <= a[0]); k = int(close(L, m)[0]); row[" ".join(map(str, n))] = dict(at_change=int(a[0]) + 1, runs=int(m.sum()), best_dev=round(float(dev[m].max()), 3), later_best_dev=round(float(dev.max()), 3), hold=float(hold[0, k]) if k >= 0 else None)
        out.append(row)
    json.dump(out, open(f"{W}/out/replay.json", "w"), indent=1); print(json.dumps(out, indent=1))


if __name__ == "__main__":
    cmd, W = sys.argv[1:3]; dict(recheck=recheck, refit=refit, compare=compare, replay=replay)[cmd](W, int(sys.argv[3]) if len(sys.argv) > 3 else 4, *sys.argv[4:])
```

## 11. 结果：INCONCLUSIVE，没有比较

**停线（S）与网格只在最后跑（G）都是不定。** 校准关卡要求至少 50 个向量，重读留下 0 个，登记的一次重新拟合也留下 0 个。按第 3.1 节停下：没有算过任何 ΔU、ΔP，也没有提问太早、噪声推荐或关线段数的模拟读数。

### 11.1 关卡

**重读 552 个向量**：447 个再次通过原来的 13 项，18 项全中的 0 个。旧模拟器里最好者出现得太早、停滞太长、会被停下的线太多：

| 读数 | 账本 | 552 个向量的模拟中位（10% / 50% / 90%） | 未中 | 拟合末尾 800 个粒子（10% / 50% / 90%） |
|---|---|---|---|---|
| `best_position` | 0.789 | 0.355 / 0.528 / 0.626 | 536 | 0.753 / 0.768 / 0.787 |
| `raises` | 0.385 | 0.081 / 0.167 / 0.244 | 551 | 0.313 / 0.334 / 0.364 |
| `late_gain` | 0.457 | 0.162 / 0.292 / 0.442 | 167 | 0.628 / 0.696 / 0.770 |
| `longest_wait` | 0.311 | 0.491 / 0.586 / 0.737 | 552 | 0.334 / 0.352 / 0.367 |
| `ready_lines` | 2 | 7 / 8 / 10 | 552 | 4 / 5 / 5 |

**重新拟合一次**：每向量 100 份账本的搜索在第 45 代（最后一代）降到 1.0；换成 400 份后，最后阶段的 15 代从 1.5 降到 1.247，没到 1，按算法接受 0 个。停下时仍在下降，所以**不能说这个模型一定拟合不了**，只能说在登记的预算里没有拟合出来。

**停在哪里**：
- 最后的粒子已能复现最好者的位置，代价是线与线的开发期差别过大：`sd_dev` 模拟 0.673，账本 0.396，800 个里 621 个未中；后半程抬高也过多。
- `ready_lines` 几乎都压在容差边上（800 个里 790 个的偏离恰为 1.0）：模型仍会停下 4–5 条线，账本是 2 条。
- 若不管"没降到 1"，两次独立重读都全中的是 9 个不同向量，也远少于 50。这不改变判决。

**事后核对，不作关卡**（`sibling_check.py`）：[#6236](https://github.com/qOeOp/trade/issues/6236) 的 549 个 15 项向量在这 18 项上也是 0 个全中。549 个都会停下太多线（中位 6 条，账本 2 条），523 个的停滞太长。它们不能拿来测停线规则。

### 11.2 14 条账本线自己会停在哪里（描述，不是检验）

不含整年收益条件（账本没有存），所以真实标准只会停得更少或更晚。

| 规则 | 停下的线 | 省下的运行（共 531） |
|---|---|---|
| READY 10 / 0.1 与 10 / 0 | `pa-sweep-reclaim`（83 个里的第 80 个）、`liq-funding-dislocation`（72 个里的第 45 个） | 30（5.6%） |
| READY 20 / 0.1 与 20 / 0 | `liq-funding-dislocation`（第 55 个） | 17（3.2%） |
| STALL 10 / 0.1 | 5 条，其中 2 条恰在线尾 | 70（13.2%） |

- READY 停下的两条线没有可见的损失：`pa-sweep-reclaim` 之后最好开发期夏普从 2.257 到 2.338，推荐候选的留出期夏普同为 1.10；`liq-funding-dislocation` 之后再没有抬高，停或不停都没有推荐。两条线不足以说明安全。
- 今天的一次性提示在 14 条线上都来得很早（第 1–12 次改规则），之后最好开发期夏普每条都又升了（如 0.138 → 2.338）。这只是开发期读数，不说明后来的候选样本外更好。
- 531 个运行里 350 个是改规则的第一个运行，其余 **181 个（34%）**是同一规则下的调参或网格。这是 G 能省的上限，不是估计：其中有些不是邻点网格，最后仍要查一次邻点。

### 11.3 执行与登记不同之处

- 重新拟合用 `refit_run.py`（登记之后写）：5 项新读数取自算 13 项时的同一批模拟账本，不再另模拟一批。3 个向量上核对：原 13 项逐位相同，5 项新读数只差抽样误差。目标、容差、代数、种子未改。
- `ready_sim.py`、`euler_sim.py` 与登记时逐字节相同。没有运行 `compare` 的任何真实阶段。

### 11.4 预测核对

校准能留下 50 个以上向量：估六成，**没中**。其余预测（S 与 G 最可能 FAIL、READY 比 STALL 少损失 P）没有测到。

### 11.5 不能说什么

- 不能说这个标准好或坏，也不能说"先要有合格候选"（READY 与 STALL 之差）是否要紧。
- 不能说 N、D 该取多少；账本重放看过之后，这 14 条线也不能再用来挑 N、D。
- 条件 3（盘口回放）没有测，也没法用这些线测：v0.4–v0.8 的试验全部用 K 线回放。
- 同一个 `euler_sim.py` 的早先结论，凡依赖线内先后次序的，都受本节关卡结果影响；不依赖次序的不因此失效。

### 11.6 建议与下一次尝试

**现在不改技能，也不采用任何 N、D。**

1. **先请所有者定一件事**：规则 A 要求 U 严格提高。停线只会截短一条线，主要好处是省算力，即使 P 完全不损失也很难通过。"P 的损失在 0.02 以内且省下算力"能不能作为通过理由？这属于 M 类，#6236 停在同一个问题上。若不能，S 不值得再测。
2. **优先测 G**：可省的上限（34%）比 S 在账本上省下的（5.6%）大得多。G 单独登记、单独设关卡，不必等 `ready_lines` 这类只与停线有关的读数；但它同样依赖最好者何时出现，`best_position` 与 `raises` 必须保留。
3. **模型改一处结构**：让改规则的平均质量随线内次序缓慢提高，斜率由拟合定，允许为 0。现在的模型只能靠加大线间差别得到"后来更好"，这正是 `sd_dev` 卡住的地方；#6236 也看到账本里后来的规则留出期更好（斜率 0.898，模拟中位 0.616）。这个改动能否解决尚未试过。
4. **搜索改一处**：`ready_lines` 是条数，偏离只能取几个值，按分位数降阈值时会卡住。改为每条线停或不停的比例，或给最后阶段更多代数，登记时写定。
5. 仍不足 50 个向量时，才用第 9 节的账本重放；它只能描述，不能支持改规则。

### 11.7 登记之后写的脚本

#### refit_run.py

SHA-256 `35112bf6ca5e36be8a61dd1324c36c513b82bfb9a576af94a0a3781c57f53fc5`

```python
"""The registered refit, one simulation per ledger: the five trajectory readings come from the same simulated ledgers as the thirteen.
python refit_run.py W PROCS | python refit_run.py W check"""
import json, sys, time, numpy as np, euler_sim as S, ready_sim as Q
_sim = S.sim


def misfit(job):
    """ready_sim.misfit with the ledgers euler_sim.distance has just drawn (S.sim's returns are kept) instead of a second set."""
    key, v, R = job; kept = []
    def keep(*a, **k): x = _sim(*a, **k); kept.append((a[0], x)); return x
    S.sim = keep
    try: d, med = Q._distance(job)
    finally: S.sim = _sim
    if not np.isfinite(d).all(): return np.concatenate([d, np.full(len(Q.PATH), np.inf)]), None
    tot = np.zeros((R, len(Q.PATH)))
    for l, (read, oos, sk, xs) in kept:
        dev = read[..., 0]; nb = dev.copy(); at = 0
        for x in xs:
            K = x.shape[1]
            if K > 1: nb[:, at:at + K] = np.minimum(nb[:, at:at + K], dev[:, at:at + K][:, S.near(x[:1])[0]].min(2))
            at += K
        z = sk - sk.mean(2, keepdims=True); z = z / np.linalg.norm(z, axis=2, keepdims=True); eps = np.concatenate([[i] * len(e["x"]) for i, e in enumerate(l["episodes"])])
        tot += Q.trajectory(dev, eps, Q.bare(dev, (z @ z.transpose(0, 2, 1)) ** 2, nb, eps))
    tot /= len(kept); tot[:, -1] *= len(kept); lo, m, hi = np.quantile(tot, [.025, .5, .975], 0); o = np.array([Q.OBS[k] for k in Q.PATH])
    e = np.where(o >= m, (o - m) / np.maximum(hi - m, 1e-9), (m - o) / np.maximum(m - lo, 1e-9)); return np.concatenate([d, e]), np.concatenate([med, m])


if __name__ == "__main__":
    W = sys.argv[1]
    if sys.argv[2] == "check":
        Q.start(W); A = np.load(f"{W}/data/fit.npz")["accepted"][:3]
        for i, v in enumerate(A):
            for f in (Q.misfit, misfit): t = time.process_time(); d, m = f(((i,), v, 400)); print(f.__module__, round(time.process_time() - t, 2), "s", np.round(m, 3).tolist())
        t = time.process_time(); misfit(((9,), A[0], 100)); print("search vector", round(time.process_time() - t, 3), "s")
    else: Q.misfit = misfit; Q.refit(W, int(sys.argv[2]))
```

#### sibling_check.py

SHA-256 `e7c1abbec3e438826a41d1f32956a579664fa68e1ae3ae4dd907c8a1a7bae88c`

```python
"""Post hoc, no gate: do the 15-reading vectors of #6236 hold my 18 readings, and what stopped my refit?"""
import sys, json, numpy as np, ready_sim as Q, refit_run as F, euler_sim as S
from concurrent.futures import ProcessPoolExecutor
if __name__ == "__main__":
    W, src = sys.argv[1:3]; Q.start(W); names = S.GATED + Q.PATH; A = np.unique(np.load(src)["accepted"], axis=0)
    with ProcessPoolExecutor(4, initializer=Q.start, initargs=(W,)) as ex: z = list(ex.map(F.misfit, [((901, i), v, S.R_LAST) for i, v in enumerate(A)], chunksize=5))
    D = np.array([a for a, _ in z]); M = np.array([b if b is not None else np.full(18, np.nan) for _, b in z])
    print("vectors", len(A), "all 18", int((D.max(1) <= 1).sum()), "best max misfit", D.max(1).min(), "readings missed per vector", np.bincount((D > 1).sum(1)))
    for i, n in enumerate(names): print(f"{n:14s} obs {({**S.G['obs'], **Q.OBS})[n]:.3f} sim {np.nanquantile(M[:, i], [.1, .5, .9]).round(3)} missed {(D[:, i] > 1).sum()}")
    f = np.load(f"{W}/out/fit.npz"); m = np.maximum(f["D"], f["D2"])
    print("refit: max misfit q0/10/50/90", np.quantile(m.max(1), [0, .1, .5, .9]).round(3), "D<=1", (f["D"].max(1) <= 1).sum(), "D2<=1", (f["D2"].max(1) <= 1).sum(), "both", (m.max(1) <= 1).sum(), "distinct", len(np.unique(f["X"], axis=0)))
    for i, n in enumerate(S.NAMES): print(n, np.quantile(f["X"][:, i], [.1, .5, .9]).round(3), "box", S.LO[i], S.HI[i])
    for i, n in enumerate(names): print(n, "sim", np.quantile(f["Q"][:, i], [.1, .5, .9]).round(3))
    json.dump(dict(D=D.tolist(), names=names), open(f"{W}/out/sibling_check.json", "w"))
```
