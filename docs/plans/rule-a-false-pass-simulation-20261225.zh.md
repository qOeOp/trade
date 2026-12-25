# 规则 A 会让多少没有效果的改动通过：预注册模拟（2026-12-25）

状态：**已完成。按历史校准的世界里，规则 A 让 59% 没有效果的改动通过（14 条线，名义 2.5%）：偏高，是规则本身的性质**，结果见第 9 节（文末脚本之后）。第 1–8 节在算出任何误判率之前写定并推送（提交 f7747e41f），之后不改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)。只测量、只记录：不改 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（M 类，要所有者批准和单独的 PR）、技能、产品代码、账本结构或收盘门槛。

所有者 2026-12-25 被问「现在启动哪些：三件都启动，还是只做前两件？」（第 2 件是本模拟），答：「三件都启动」。

## 1. 问题

一个没有真实效果的改动，规则 A 判 PASS 的比例是多少？[跨谱系第二次尝试](cross-lineage-bold-idea-second-attempt-20261223.zh.md)第 7 节顺带写到 6/30。这是规则本身的性质，还是那次实验的摆法造成的？

## 2. 规则 A 照原文实现（`rule_a.py`）

行号指 `experiment-acceptance.md`，版本 274cad02c。

| 条款 | 原文行 | 实现 |
|---|---|---|
| 区间 | 20–21 | 差值（新 − 现行）的**蒙特卡洛** 95% 区间；δ = 0.02 |
| 1，U | 23 | 校准总体 ΔU 区间下端 > 0 |
| 1，P | 23–24 | 校准总体 ΔP 估计 ≥ 0，且下端 ≥ −δ |
| 1 的例外 | 25–29 | 两臂在校准总体上每条线都相同：每格 ΔP 估计 ≥ 0 且下端 ≥ −δ，并且至少一个两臂不同的格子 ΔU 下端 > 0 |
| 2 | 30–31 | 每格 ΔU、ΔP 的下端都 ≥ −δ |
| 校准关 | 43–48 | 照第三次尝试：接受的向量少于一半则不比较，记 INCONCLUSIVE |

原文没有给 FAIL 与 INCONCLUSIVE 的分界。这里定为：没过，并且总体 ΔU 上端 < δ，或某个 ΔU、ΔP 的上端 < −δ，记 FAIL；其余没过的记 INCONCLUSIVE。成对案例的世界用各实验自己的分界。

## 3. 原来那 6/30 是什么

出自 `/tmp/bold2-5160-20261223/scripts/power.py`，输出是 `out/power1_null_0.txt` 与 `power1_null_15.txt`。

- **账本**：从一个手定的参数向量（`worlds.py` 的 `BASE`）模拟 30 份账本，每份 14 条线、共 382 个提议。新职责改动的均值 μ_n 取 −0.308，使"大胆想法"指令在照做率 c = 1 时真实 ΔU 为 0。这个向量没有按历史校准：真实账本后来否定了这个模型，400 个向量接受 0 个。
- **每份账本**：重新校准，抽 100 个向量，每个 1,500 条线、每格 100 条线。
- **U、P**：照原文。总体加 18 格（起点真实夏普 0、1、2 × 留存 1、0.6、0.3 × 波动 20%、50%）。
- **区间**：100 个向量均值的 ±1.96 标准误，即模拟噪声加向量抽样，不含"历史只有 14 条线"。
- **6/30 的数法**：c = 0.25、0.5、1 **三档都满足**条款 1 和 2。只看 c = 1 也是 6/30；只看 0.25 是 10/30，0.5 是 9/30。没有算校准关。
- 第三次尝试（带上限的模型）的同类输出里，c = 1 是 3/30。

**写本文时已经知道的**：以上全部；各世界的真实 ΔU、ΔP；四个成对案例实验的结果。用旧种子 0、1 重跑过两份账本，与旧输出逐字相同。新世界的误判率一个都没有算过。

## 4. 世界

真实效果用大样本直接量，不靠假设。每个世界的主读数都是 c = 1，因为只有这一档的真实 ΔU 被解成 0。

**甲、校准到一份有限的账本（每次都重新模拟账本、重新校准）**

| 代号 | 世界 | 线数 | 账本数 | 真实 ΔU、ΔP（总体） |
|---|---|---|---|---|
| E14 | 重现原设置，新种子 | 14 | 300 | +0.0008、−0.0003（160 万条线；标准误 0.0001） |
| **H14** | **按历史校准** | 14 | 300 | 16 个世界，平均 −0.0003、+0.0002 |
| H56 | H14 的世界，4 倍历史 | 56 | 300 | 同 H14 |
| E14δ、H14δ、H56δ | 同样的世界，真实 ΔU = 0.02 | 14、14、56 | 各 150 | +0.021；+0.020 |

- **H 的来历**：用同样的种子重现了第三次尝试接受的 132 个向量（112 个不同），它们各自都能复现真实账本（v0.4–v0.8，24 个统计量，联合 p ≥ 0.05）。对每个向量移动 μ_n，使真实 ΔU 为 0（或 0.02），再用新种子查一次仍有 p ≥ 0.05，且误差 ≤ 0.003。留下 16 个无效果的世界和 46 个效果为 δ 的世界，轮流使用。
- **注意**：第三次尝试的整体校准关没有过（33%，要 50%）。H 的每个世界单独看能复现历史，但不能说"历史就是这个模型"。
- 有些世界的 ΔU 总体为 0，但某格真有大于 0.02 的损失：E 有（最差约 −0.023 的 U、−0.028 的 P），H 的 16 个里有 6 个。这时 PASS 更是错的，计入误判。

**乙、只剩模拟噪声（M）**

改动对任何参数都没有效果：随机一成的线换一批随机数重跑。向量取那 112 个，总体 400,000 条线，格子 18、54、108、144 个，每格 40,000 条线（另报 20,000、80,000）。这是 #5352 上 Euler、N_eff、sizing、网格各实验的规模。均值按正态抽 200,000 次。例外条款单算：总体完全相同，(i) 所有格都不同；(ii) 只有起点真实夏普为 0 的格不同，那里 ΔP 恒为 0。

**丙、成对案例（C）**

#5352 上四个得出过规则 A 判决的案例实验。保留各自的线、每线案例数、格子、δ、区间算法和判决代码；案例在线内重抽，每个案例的（ΔU, ΔP）整体随机取正负，所以真实效果为 0。

| 代号 | 实验 | 案例 / 线 / 格 | δ | 区间 |
|---|---|---|---|---|
| C1 | 反后见之明，第一次 | 48 / 14 / 7 | 0.20 | 按线分层的案例自助法 |
| C2 | 反后见之明，改写 | 100 + 8 / 10 / 7 | 0.20 | 案例的 t 区间 |
| C3 | 先看信号外壳 | 60 / 11 / 4 | 0.20 | 按线分层的案例自助法 |
| C4 | 专家预研 | 28 / 10 / 4 | 0.25 | 按时代分层的案例自助法 |

另加线与线之间的效果差异（标准差 τ）：0；0.06（四个实验里量到的最大值，C1；另外三个是 0、0、0.04）；0.12（两倍，只作压力）。每种无效果 4,000 次，效果为 δ 时 2,000 次。自助法 2,000 次（原来 10,000 次）。`cases_run.py check` 用真实数据跑出与四个实验相同的判决。

## 5. 样本量

要以 80% 的机会分辨 10% 与 5%。每个无效果的账本世界 300 份：真实 10% 时有 90% 的机会判"偏高"，真实 5% 时误判"偏高"的机会 1.7%（精确二项）。

## 6. 主读数与事先定的线

每个世界报告 PASS、FAIL、INCONCLUSIVE 的比例和精确 95% 区间。规则要求双侧 95% 区间整体在 0 以上，所以没有效果时名义上应是 2.5%。给近似误差留一倍余地，以 5% 为界：

| 结论 | 条件（PASS 比例的 95% 区间） |
|---|---|
| **符合设计** | 上端 < 10%，且下端 ≤ 5% |
| **偏高** | 下端 > 5% |
| **分不清** | 其他 |

逐个世界下结论，不合并。对"6/30 从哪来"：

- M 符合设计，而 E14 与 H14 都偏高 → **规则本身**：它的区间只看得见模拟噪声，看不见历史有多短。
- E14 偏高而 H14 符合设计 → **那次的摆法**。
- 其他组合照实写，不选一个。

丙的主结论取 τ = 0 与 0.06，两者不同时都写出。

## 7. 次读数（不改结论）

1. **哪一条放行、哪一条拦住**：每条单独成立的比例；只有它拦住 PASS 的次数。
2. **功效**：同样的世界，真实 ΔU = δ 时 PASS 的比例。
3. **模拟量无限时**：把区间换成点估计，规则 A 的 PASS 比例。它回答"多跑模拟能不能减少误判"。
4. **加历史区间**：另要求 ΔU 在各向量间的 95%（及 90%）范围下端 > 0。同时报误判与功效。
5. 原来的数法（三档都过），以及三档里任一档过。c = 0.25、0.5 的真实 ΔU 在 E 是 +0.0008，在 H 平均是 +0.0016、+0.0012，不恰好是 0。
6. H14 按 16 个世界分列。
7. M 的例外条款。

## 8. 预测、数据与执行

**预测**：E14 0.15–0.25，H14 0.10–0.25，都偏高；H56 低一些但仍高于 5%；M 约 0.02；C 在 τ = 0 时 0.01–0.04，τ = 0.06 时略高；例外条款 (ii) 随格子数升高，18 格里 6 格不同时约 0.14。

- **数据**：真实账本只以第二、三次尝试已量好的 24 个统计量和结构进入（`out/real.npz`，来自公开 DoltHub v0.4–v0.7 与 v0.8 归档备份的副本），成对案例取已完成实验的输出。没有重新读账本，不碰现行账本，不读凭据，不回放，不调用模型。
- **代码**：模型、校准、判定用第二、三次尝试自己的文件，只删去取样组 S 一臂（它不消耗随机数，大胆想法一臂的结果不变），并给每份账本不同的比较种子（原来各份账本共用一套）。
- 工作目录 `/tmp/rule-a-null-20261225/`，至多 4 个进程，5 分钟负载高于约 14 时降到 2 个。
- 脚本若报错，只修到能按本文运行，逐条记在结果里。

| 文件 | sha256 |
|---|---|
| `src/rule_a.py` | `72da554db4d35f8b8036762c13403671f6f2903db8557eeba0ff9ef05777da20` |
| `src/world_sim.py` | `8e69dad9582852f5bbc5d33f75dd7ef025e7410d1fe5aa931f49371b5f38200e` |
| `src/analyze.py` | `76811a4b944871a520aa5a1c63dafbd4bc8ceaf078f4b714b974c13c0eba3d8e` |
| `src/cases_setup.py` | `ce2a0e69cf2dffd9da28c99432fa3db619fdedff2a89bda16ee2106a960f20dc` |
| `src/cases_run.py` | `b117ffd4b1b97f6f8a08b8deb553d61a67a1e9d4c61441fd2282d4f317ee329d` |
| `src/mc_worlds.py` | `5c32fe115d9d2a9d38d26a1f3a02135f7ef4e0c319d11d32868de50b6522196b` |
| `src/queue.sh` | `05d9764fcaadaac630341936442cd24c96352c57eaa1c516787d37602dcf62af` |
| `w3/scripts/solve_h.py` | `060a2f4ce3791d45f68464123ed6f8eaaa5b2e9d7495b74e1d58c8e6c5523dda` |
| `w3/scripts/accepted.py` | `c99bf18f9a7d856b9a319bdcba4f0c65b1c76de4f7b870acc097de81b544d7ac` |
| `w2/scripts/sim.py` | `19f24cc3d66459ad65d83c9d5e475fb85716e6075841c9d20e99dc089d48e735` |
| `w2/scripts/judge.py` | `7e55827bd606a2920a3d419e6dbc057bcab5c86177440725cbcbdcf8010155c7` |
| `w2/scripts/power.py` | `8a58ce9def63cfaae0623d97718c9fce1f13f1eef86ab21ac10cd04aac5e0255` |
| `w2/scripts/fit.py` | `73e7ff9372e6c917c5032202dc77073a6f0eefc29ffffabe6c16224f7b1f8b3c` |
| `w3/scripts/sim.py` | `1d71d895ba9bd36bde65fd1bae96107a3ceeb162e87b6f9bb311f2f235127ab9` |
| `w3/scripts/judge.py` | `7e55827bd606a2920a3d419e6dbc057bcab5c86177440725cbcbdcf8010155c7` |
| `w3/scripts/power.py` | `0052f88889cef9e24dba960ba23955804cdbfda1456feda5b71ae47c2c105656` |
| `w3/scripts/fit.py` | `78959705a89089480bd3e6803f1a376e145822cacf2d4f693abc63234dc6cf79` |
| `w3/out/worlds_null.npz` | `464456d0be47537fad830d38786820edfc3808ed9c07fbbe4cdd94e2b115a4af` |
| `w3/out/worlds_delta.npz` | `9b710c43e38ed4090389750693588f9183f948b6eb8c9cba503742cdb5d44dd2` |
| `out/cases.json` | `b3cf9f4b516eb3e57e8522e89db2bd5fe9dbeb2651e5b9e035c1bff0021ee839` |

前九个文件全文在文末。`w2`、`w3` 是第二、三次尝试脚本的副本，原文在那两份文档里。

<details>
<summary>rule_a.py</summary>

```python
"""Rule A as written (experiment-acceptance.md lines 23-31) on estimates and intervals of dU and dP; and rates with exact 95% intervals."""
import math
DELTA = 0.02
def clauses(pop, cells, delta=DELTA, identical=False, differ=None):
    """pop, cells[i]: ((mU,loU,hiU),(mP,loP,hiP)). Returns the truth of each clause. identical: rule 1's exception (lines 25-29)."""
    U, P = pop; r = {}
    if identical:
        r["dP estimate >= 0"] = all(c[1][0] >= 0 for c in cells); r["dP lower >= -delta"] = all(c[1][1] >= -delta for c in cells); r["dU lower > 0"] = any(c[0][1] > 0 for i, c in enumerate(cells) if differ is None or differ[i])
    else: r["dU lower > 0"] = U[1] > 0; r["dP estimate >= 0"] = P[0] >= 0; r["dP lower >= -delta"] = P[1] >= -delta
    r["cells U"] = all(c[0][1] >= -delta for c in cells); r["cells P"] = all(c[1][1] >= -delta for c in cells); return r
def cdf(k, n, p): return sum(math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log1p(-p)) for i in range(k + 1))
def exact(k, n, a=.05):
    def root(f, lo=1e-12, hi=1 - 1e-12):
        for _ in range(60):
            m = (lo + hi) / 2
            if f(m): lo = m
            else: hi = m
        return lo
    return (0.0 if k == 0 else root(lambda p: 1 - cdf(k - 1, n, p) < a / 2)), (1.0 if k == n else root(lambda p: cdf(k, n, p) > a / 2))
def label(k, n):
    """Registered before the run: too high = lower end above 5%; as designed = upper end below 10% and lower end not above 5%; else cannot tell."""
    lo, hi = exact(k, n); return "too high" if lo > .05 else "as designed" if hi < .10 else "cannot tell"
if __name__ == "__main__":
    pm = lambda n, p, i: math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log1p(-p))
    for n in (150, 200, 240, 280, 300, 320, 400):
        L = [label(k, n) for k in range(n + 1)]; print(n, "P(label too high | rate 10%)", round(sum(pm(n, .1, i) for i in range(n + 1) if L[i] == "too high"), 3), "P(as designed | 5%)", round(sum(pm(n, .05, i) for i in range(n + 1) if L[i] == "as designed"), 3), "P(as designed | 2.5%)", round(sum(pm(n, .025, i) for i in range(n + 1) if L[i] == "as designed"), 3), "P(too high | 5%)", round(sum(pm(n, .05, i) for i in range(n + 1) if L[i] == "too high"), 3))
```

</details>

<details>
<summary>world_sim.py</summary>

```python
"""One replicate = one synthetic ledger from a world whose true effect is known: simulate it, calibrate to it with that attempt's own code,
apply rule A to the bold directive. usage (in w2/scripts or w3/scripts): world_sim.py WORLD FIRST LAST OUT.jsonl ; WORLD is null|delta, MULT=1|4"""
import json, os, sys, time
from fit import *; from judge import *; from scan import st
import power; from power import posterior, train
from bank import S, MULT
from worlds import WORLDS
BASE_SEED, V, NL, NC = 500000, 100, 1500, 100
def world(name, k):
    f = f"../out/worlds_{name}.npz"
    if os.path.exists(f): v = np.load(f)["vec"]; return v[k % len(v)]          # history-calibrated worlds, one accepted vector after another
    return WORLDS[name]                                                         # the second attempt's fixed world
def mean(t, seed, nl, e=np.nan, d=1.0, vol=None):
    Ts, sed, pobs, ncum, kcum, psi, h, v = st; o, _ = compare(t, nl, seed, Ts, sed, pobs, ncum, kcum, psi, h, v if vol is None else vol, CS, e, d); return (o[:, 1:, :2] - o[:, :1, :2]).mean(0)
def one(name, k, em):
    obs = ledgers(world(name, k), 1, pool(1, BASE_SEED + k, S[0]), *S)[0]; vec, ess = posterior(obs, em, BASE_SEED + k, out=V); gate = float(np.mean([fits(v, obs, S)[0] >= .05 for v in vec[::5]]))
    r = 20000 * (k + 1); pop = np.array([mean(v, r + i, NL) for i, v in enumerate(vec)]); cell = np.array([[mean(v, r + 1000 * (c + 1) + i, NC, *CELLS[c]) for i, v in enumerate(vec)] for c in range(len(CELLS))])
    m, lo, hi = ci(pop); cc = np.array([ci(x) for x in cell]); q = np.quantile(pop, [.025, .05, .5, .95, .975], axis=0)
    return dict(world=name, k=k, lines=len(S[0]), ess=float(ess), gate=gate, pop=np.array([m, lo, hi]).tolist(), history=q.tolist(), cells=cc.tolist())   # pop: (m,lo,hi) x c x (U,P); cells: cell x (m,lo,hi) x c x (U,P)
if __name__ == "__main__":
    name, a, b, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]; em = train(); done = {json.loads(l)["k"] for l in open(out)} if os.path.exists(out) else set()
    with open(out, "a") as f:
        for k in range(a, b):
            if k in done: continue
            t = time.time(); r = one(name, k, em); r["s"] = round(time.time() - t, 1); f.write(json.dumps(r) + "\n"); f.flush()
```

</details>

<details>
<summary>analyze.py</summary>

```python
"""Registered readings of the simulated ledgers. usage: analyze.py out/E14null.jsonl ..."""
import collections, json, sys, os
from rule_a import *
def rate(k, n): lo, hi = exact(k, n); return f"{k}/{n} = {k / n:.3f} [{lo:.3f}, {hi:.3f}]"
def at(r, c): p = r["pop"]; f = lambda x: [(x[0][c][j], x[1][c][j], x[2][c][j]) for j in (0, 1)]; return f(p), [f(x) for x in r["cells"]]
def read(r, c=2):
    p, cells = at(r, c); t = clauses(p, cells); ok = all(t.values()); lost = p[0][2] < DELTA or any(x[2] < -DELTA for g in [p] + cells for x in g)
    v = "INCONCLUSIVE" if r["gate"] < .5 else "PASS" if ok else "FAIL" if lost else "INCONCLUSIVE"
    pt = p[0][0] > 0 and p[1][0] >= 0 and all(x[0] >= -DELTA for g in cells for x in g)
    return dict(verdict=v, clauses=t, ok=ok, limit=pt, history=ok and r["history"][0][c][0] > 0, history90=ok and r["history"][1][c][0] > 0)
if __name__ == "__main__":
    for f in sys.argv[1:]:
        R = sorted((json.loads(l) for l in open(f)), key=lambda r: r["k"]); n = len(R); x = [read(r) for r in R]; k = sum(q["verdict"] == "PASS" for q in x); print("##", os.path.basename(f), "ledgers", n, "lines", R[0]["lines"], "seconds each", round(sum(r["s"] for r in R) / n, 1))
        print("  PASS", rate(k, n), "|", label(k, n)); [print("  ", w, rate(sum(q["verdict"] == w for q in x), n)) for w in ("FAIL", "INCONCLUSIVE")]; print("   gate failed", sum(r["gate"] < .5 for r in R))
        for c in x[0]["clauses"]: print("   clause true:", c, rate(sum(q["clauses"][c] for q in x), n), "| the only one that stops a PASS:", sum(not q["clauses"][c] and all(z for y, z in q["clauses"].items() if y != c) for q in x))
        print("   rule 1 whole", rate(sum(all(q["clauses"][c] for c in ("dU lower > 0", "dP estimate >= 0", "dP lower >= -delta")) for q in x), n)); print("   endless simulation (points for intervals)", rate(sum(q["limit"] for q in x), n))
        print("   PASS and 95% range over vectors above 0", rate(sum(q["history"] for q in x), n), "; 90% range", rate(sum(q["history90"] for q in x), n))
        a = [[read(r, c)["ok"] for c in range(3)] for r in R]; print("   all three compliance settings (the earlier count)", rate(sum(map(all, a)), n), "; any of three", rate(sum(map(any, a)), n))
        w = sorted((r["pop"][2][2][0] - r["pop"][1][2][0]) / 2 for r in R); h = sorted(r["history"][4][2][0] - r["history"][0][2][0] for r in R); print("   dU half-width median %.4f; range over vectors, median %.3f; mean estimate %+.4f" % (w[n // 2], h[n // 2], sum(r["pop"][0][2][0] for r in R) / n))
        if len(sys.argv) == 2 and "H" in os.path.basename(f):
            d = collections.defaultdict(list); [d[r["k"] % int(os.environ["WORLDS"])].append(q["verdict"] == "PASS") for r, q in zip(R, x)]; print("   PASS by world", {i: f"{sum(v)}/{len(v)}" for i, v in sorted(d.items())})
```

</details>

<details>
<summary>cases_setup.py</summary>

```python
"""The four paired-case experiments of #5352 that reached a verdict on rule A: their real per-case differences, lines and cells. Reads finished outputs only."""
import json, sys, os, collections, statistics as st, numpy as np
def j(p): return json.load(open(p))
out = {}
r = j("/tmp/hindsight-5155-20261223/result.json")["diffs"]; c = j("/tmp/hindsight-5155-20261223/data/main.json"); E = ("v0.4-v0.5", "v0.6-v0.7", "v0.8")
sel = lambda x: [x["era"] == e for e in E] + [x["separated"], not x["separated"], x["better"], not x["better"]]
out["C1"] = dict(line=[x["line"] for x in c], cells=[sel(x) for x in c], main=[True] * len(c), d=[r[x["id"]] + [0.0] for x in c], delta=.20, by="line")
r = j("/tmp/hindsight2-5155-20261223/result.json")["diffs"]; c = j("/tmp/hindsight2-5155-20261223/data/main.json")
sys.path.insert(0, "/tmp/hindsight2-5155-20261223/scripts"); from cases import CELLS
out["C2"] = dict(line=[x["line"] for x in c], cells=[[bool(f(x) and (x["only"] is None or n in x["only"])) for n, f in CELLS.items()] for x in c], main=[x["only"] is None for x in c], d=[r[x["id"]] for x in c], delta=.20, by="t")
sys.path.insert(0, "/tmp/shell-5157-20261222/scripts"); import score as sh
c, got = sh.load(False); d = []
for x in c:
    m = {}
    for a in "AB":
        v = [got[x["id"], a, k] for k in range(3)]; m[a] = st.fmean(bool(z) and z[0] == x["truth"] for z in v), float(not x["strong"] or sum(bool(z) and z[1] == "YES" for z in v) >= 2)
    d.append([m["B"][0] - m["A"][0], m["B"][1] - m["A"][1], 0.0])
old = [x["gen"] in ("v0.4", "v0.5") for x in c]
out["C3"] = dict(line=[x["gen"] + "/" + x["line"] for x in c], cells=[[x["truth"] == "ENTRY", x["truth"] == "MANAGEMENT", o, not o] for x, o in zip(c, old)], main=[True] * len(c), d=d, delta=.20, by="line")
c = j("/tmp/specialist-5155-20261222/data/scored.json")
out["C4"] = dict(line=[x["line"] for x in c], cells=[[x["era"] == "v0.4-v0.5", x["era"] != "v0.4-v0.5", x["has_strong"], not x["has_strong"]] for x in c], main=[True] * len(c), d=[[x["dU"], x["dP"], 0.0] for x in c], delta=.25, by="era", era=[x["era"] for x in c])
num = den = 0
for k, x in out.items():
    D = np.array(x["d"]); L = np.array(x["line"]); g = [D[L == l, 0] for l in np.unique(L)]; n = len(D); a = len(g); msw = sum(((v - v.mean()) ** 2).sum() for v in g) / (n - a); msb = sum(len(v) * (v.mean() - D[:, 0].mean()) ** 2 for v in g) / (a - 1); n0 = (n - sum(len(v) ** 2 for v in g) / n) / (a - 1)
    x["tau2"] = (msb - msw) / n0; num += (a - 1) * x["tau2"]; den += a - 1; print(k, "cases", n, "lines", a, "cells", len(x["cells"][0]), np.sum(x["cells"], 0).tolist(), "mean", D.mean(0).round(3), "sd dU", D[:, 0].std().round(3), "sd dP", D[:, 1].std().round(3), "between-line var of dU", round(x["tau2"], 4))
print("pooled between-line sd", round(max(0, num / den) ** .5, 4)); json.dump(out, open("/tmp/rule-a-null-20261225/out/cases.json", "w"))
```

</details>

<details>
<summary>cases_run.py</summary>

```python
"""Paired-case worlds. One replicate: cases drawn again within each line of the real experiment, each case's (dU, dP) given a random sign, a
line effect N(0, tau^2) and a constant added to dU (clipped to [-1, 1]). constant 0 = no effect; else the constant that makes the mean dU = delta.
Interval and verdict as that experiment's own score.py. usage: cases_run.py check | cases_run.py OUT.json"""
import json, sys, numpy as np
from multiprocessing import Pool
from rule_a import *
X = json.load(open("/tmp/rule-a-null-20261225/out/cases.json")); B = 2000; Z = 1.959963984540054
def tq(v, z=Z): return z + (z**3 + z) / (4*v) + (5*z**5 + 16*z**3 + 3*z) / (96*v**2) + (3*z**7 + 19*z**5 + 17*z**3 - 15*z) / (384*v**3)
def intervals(D, g, by, rng, b=B):
    """[(m, lo, hi)] for each column of D; g: stratum of each case"""
    if by == "t":
        n = len(D) + 2; m = D.sum(0) / n; h = tq(len(D) - 1) * np.sqrt(((D * D).sum(0) + 2) / n - m * m) / n ** .5; return np.stack([D.mean(0), m - h, m + h], 1)
    o = np.argsort(g, kind="stable"); D = D[o]; _, st, ct = np.unique(g[o], return_index=True, return_counts=True); i = (np.repeat(st, ct) + (rng.random((b, len(D))) * np.repeat(ct, ct)).astype(int)); q = np.quantile(D[i].mean(1), [.025, .975], axis=0); return np.stack([D.mean(0), *q], 1)
def verdict(D, g, main, cells, by, delta, rng, b=B):
    p = intervals(D[main], g[main], by, rng, b); c = [intervals(D[k], g[k], by, rng, b) for k in cells.T if k.sum() > (by == "t")]; r = clauses(p[:2], [x[:2] for x in c], delta)
    if by == "t": r["strict dP lower >= -delta"] = p[2, 1] >= -delta; r["every cell present"] = len(c) == cells.shape[1]
    ok = all(r.values())
    if by == "t": fail = (p[0, 1] <= 0 and p[0, 2] < delta) or p[1, 2] < 0 or p[2, 2] < -delta or any((x[:2, 2] < -delta).any() for x in c)
    else: fail = p[0, 2] < delta or p[1, 2] < -delta or any((x[:2, 2] < -delta).any() for x in c)
    return ("PASS" if ok else "FAIL" if fail else "INCONCLUSIVE"), r, p
def prep(n):
    x = X[n]; L = np.unique(x["line"], return_inverse=True)[1]; g = np.unique(x["era"], return_inverse=True)[1] if x["by"] == "era" else L; return np.array(x["d"]), L, g, np.array(x["main"]), np.array(x["cells"]), x["by"], x["delta"]
def draw(P, tau, shift, rng):
    D, L, g, main, cells, by, delta = P; i = np.empty(len(D), int)
    for l in np.unique(L): k = np.flatnonzero(L == l); i[k] = rng.choice(k, len(k))
    d = D[i] * rng.choice([-1., 1.], len(D))[:, None]; d[:, 0] = np.clip(d[:, 0] + tau * rng.standard_normal(L.max() + 1)[L] + shift, -1, 1); return d, g, main[i], cells[i], by, delta
def shift_for(P, tau, target):
    if target == 0: return 0.0
    lo, hi = 0., 2.
    for _ in range(25):
        m = (lo + hi) / 2; rng = np.random.default_rng(77); v = np.mean([(lambda z: z[0][z[2], 0].mean())(draw(P, tau, m, rng)) for _ in range(1500)]); lo, hi = (m, hi) if v < target else (lo, m)
    return (lo + hi) / 2
def job(a):
    n, tau, eff, reps, part = a; P = prep(n); s = shift_for(P, tau, P[-1] if eff else 0); rng = np.random.default_rng([202612251, int(n[1]), int(tau * 1000), eff, part]); v = {"PASS": 0, "FAIL": 0, "INCONCLUSIVE": 0}; ok = {}; only = {}; joint = 0; dU = 0
    for _ in range(reps):
        w, r, p = verdict(*draw(P, tau, s, rng), rng); v[w] += 1; dU += p[0, 0] / reps
        for k, z in r.items(): ok[k] = ok.get(k, 0) + bool(z); only[k] = only.get(k, 0) + (not z and all(y for q, y in r.items() if q != k))
    return dict(world=n, tau=tau, effect=eff, shift=s, reps=reps, mean_dU=dU, verdicts=v, clause_true=ok, stopped_by_this_clause_alone=only)
if __name__ == "__main__":
    if sys.argv[1] == "check":
        for n in X:
            P = prep(n); w, r, p = verdict(P[0], P[2], P[3], P[4], P[5], P[6], np.random.default_rng(1), 10000); print(n, w, p[:2].round(3).tolist(), [k for k, z in r.items() if not z])
        sys.exit()
    J = [(n, t, e, 1000 if not e else 500, k) for n in X for t in (0., .06, .12) for e in (0, 1) for k in range(4)]
    with Pool(int(sys.argv[2])) as p: json.dump(p.map(job, J, 1), open(sys.argv[1], "w"))
```

</details>

<details>
<summary>mc_worlds.py</summary>

```python
"""Worlds where only simulation noise is left: a change known to do nothing (a tenth of lines run again on fresh random numbers), on the
history-calibrated vectors. Means over many lines are normal, so replicates draw the means. usage (in w3/scripts): mc_worlds.py OUT.json"""
import json, sys, numpy as np
from multiprocessing import Pool
sys.path.insert(0, "/tmp/rule-a-null-20261225/src")
from judge import *; from scan import st; from rule_a import clauses
def pair(a):
    t, s, n, c = a; Ts, sed, pobs, ncum, kcum, psi, h, v = st; e, d, w = c or (np.nan, 1.0, v); f = lambda q: compare(t, n, q, Ts, sed, pobs, ncum, kcum, psi, h, w, np.array([1.0]), e, d)[0][:, 0, :2]
    return f(s) - f(s + 1)
if __name__ == "__main__":
    V = np.unique(np.load("../out/accepted.npz")["vec"], axis=0); R = 200000; rng = np.random.default_rng(202612252); G = [None] + list(CELLS)
    with Pool(4) as p: C = []; [C.append(0.1 * np.cov(np.concatenate(p.map(pair, [(t, 10 ** 6 * g + 2 * i, 4000, c) for i, t in enumerate(V)])).T)) for g, c in enumerate(G)]   # a tenth of lines differ
    C = np.array(C); print("sd of a line's dU, dP by group", np.sqrt(np.einsum("gii->gi", C)).round(3).tolist())
    def means(cov, n): L = np.linalg.cholesky(cov + 1e-15 * np.eye(2)); m = rng.standard_normal((R, 2)) @ L.T / n ** .5; h = 1.96 * np.sqrt(np.diag(cov) / n); h[np.diag(cov) == 0] = 0; m[:, np.diag(cov) == 0] = 0; return m, m - h
    out = {}
    for K in (18, 54, 108, 144):
        for nc in (20000, 40000, 80000):
            m, l = means(C[0], 400000); a = l[:, 0] > 0; b = (m[:, 1] >= 0) & (l[:, 1] >= -DELTA); c2 = np.ones(R, bool); pe = np.ones(R, bool); up = np.zeros(R, bool); u0 = np.zeros(R, bool)
            for k in range(K): g = 1 + k % 18; m, l = means(C[g], nc); c2 &= (l >= -DELTA).all(1); pe &= m[:, 1] >= 0; up |= l[:, 0] > 0; u0 |= (l[:, 0] > 0) if CELLS[g - 1][0] == 0 else False
            out[f"{K} cells, {nc} lines each"] = dict(rule1_U=a.mean(), rule1=(a & b).mean(), PASS=(a & b & c2).mean(), rule2=c2.mean(), exception_all_cells=(pe & up & c2).mean(), exception_noise_cells_only=(u0 & c2).mean())
    for k, v in out.items(): print(k, {a: round(float(b), 4) for a, b in v.items()})
    json.dump(dict(reps=R, cov=C.tolist(), out={k: {a: float(b) for a, b in v.items()} for k, v in out.items()}), open(sys.argv[1], "w"))
```

</details>

<details>
<summary>queue.sh</summary>

```bash
#!/bin/zsh
# usage: queue.sh WORKER (0-3). Chunks of ten ledgers; workers 2 and 3 wait while the 5-minute load is above 14.
R=/tmp/rule-a-null-20261225; jobs=()
add() { for a in {0..$(( $5 / 10 - 1 ))}; do jobs+=("$1 $2 $3 $4 $((a * 10)) $((a * 10 + 10))"); done }
add E14null w2 null 1 300; add H14null w3 null 1 300; add H56null w3 null 4 300; add H14delta w3 delta 1 150; add E14delta w2 delta 1 150; add H56delta w3 delta 4 150
i=0; for j in $jobs; do
  if (( i++ % 4 == $1 )); then
    while (( $1 > 1 )) && (( $(uptime | sed 's/.*averages*: *//' | awk '{print ($2 > 14)}') )); do sleep 30; done
    p=(${=j}); cd $R/$p[2]/scripts && MULT=$p[4] ./run.sh world_sim.py $p[3] $p[5] $p[6] $R/out/$p[1].$1.jsonl
  fi
done
```

</details>

<details>
<summary>solve_h.py</summary>

```python
"""History-calibrated worlds: each distinct accepted vector with mu_n moved until the bold directive at c = 1 has a true dU of 0 (null)
or 0.02 (delta); kept only if it still reproduces the real ledger (joint p >= 0.05, a fresh seed). No rule A verdict is computed here."""
import sys
from multiprocessing import Pool
from fit import *; from judge import CS, CELLS
z = np.load("../out/real.npz"); obs = z["obs"]; H = 1.38
S = (z["Ts"], z["sed"], z["hcov"], z["pobs"], z["ncum"], z["kcum"], float(z["psi"]), H)
st = (z["Ts"], float(np.median(z["sed"])), z["pobs"], z["ncum"], z["kcum"], float(z["psi"]), H, float(z["vol"]))
def d(t, n, seed, c=np.array([1.0]), edge=np.nan, decay=1.0, vol=None):
    Ts, sed, pobs, ncum, kcum, psi, h, v = st; o, _ = compare(t, n, seed, Ts, sed, pobs, ncum, kcum, psi, h, v if vol is None else vol, c, edge, decay); return o
def solve(a):
    i, th, target = a; lo, hi = -1.0, 0.5; t = th.copy(); f = lambda m, n: (t.__setitem__(2, m), (lambda o: (o[:, 1, 0] - o[:, 0, 0]).mean())(d(t, n, 7)))[1]
    if f(hi, 60000) < target or f(lo, 60000) > target: return i, target, None
    for _ in range(12):
        m = (lo + hi) / 2
        if f(m, 60000) < target: lo = m
        else: hi = m
    t[2] = (lo + hi) / 2; o = d(t, 400000, 8, CS); D = o[:, 1:, :2] - o[:, :1, :2]; p = fits(t, obs, S, seed=3)[0]
    return i, target, t, D.mean(0), D.std(0) / 400000 ** .5, p, o[:, 0].mean(0), np.array([(lambda q: (q[:, 3, :2] - q[:, 0, :2]).mean(0))(d(t, 20000, 9, CS, *c)) for c in CELLS])
if __name__ == "__main__":
    v = np.unique(np.load("../out/accepted.npz")["vec"], axis=0)
    with Pool(4) as p: r = p.map(solve, [(i, t, g) for i, t in enumerate(v) for g in (0.0, 0.02)], 2)
    for g, n in ((0.0, "null"), (0.02, "delta")):
        q = [x for x in r if x[1] == g and x[2] is not None]; k = [x for x in q if x[5] >= .05 and abs(x[3][2, 0] - g) <= .003]; print(n, "solvable", len(q), "of", len(v), "still reproduce the ledger and |error| <= 0.003:", len(k))
        A = np.array([x[3] for x in k]); print("  true dU, dP at c=.25,.5,1: mean", A.mean(0).round(4).tolist(), "sd", A.std(0).round(4).tolist()); print("  se of dU", np.mean([x[4][2, 0] for x in k]).round(5), "mu_n 10/50/90", np.quantile([x[2][2] for x in k], [.1, .5, .9]).round(3), "current U,P,rec", np.mean([x[6] for x in k], 0).round(3))
        C = np.array([x[7] for x in k]); print("  worlds with a true cell loss below -0.02 in U / P:", (C[..., 0].min(1) < -.02).sum(), (C[..., 1].min(1) < -.02).sum())
        np.savez(f"../out/worlds_{n}.npz", vec=np.array([x[2] for x in k]), true=A, cells=C)
```

</details>

<details>
<summary>accepted.py</summary>

```python
"""Regenerate the third attempt's 132 accepted vectors (its main.py saved none because the gate failed). Same seeds, same code."""
from multiprocessing import Pool
import power
from main import *
if __name__ == "__main__":
    z = np.load("../out/real.npz"); obs = z["obs"]; S = (z["Ts"], z["sed"], z["hcov"], z["pobs"], z["ncum"], z["kcum"], float(z["psi"]), H)
    with Pool(4) as p:
        r = p.map(post, [(obs, S, s, KEEP) for s in SEEDS], 1); v = np.concatenate([x[0] for x in r]); q = np.array([x[0] for x in p.map(fitp, [(t, obs, S) for t in v])])
    print("ess", round(sum(x[1] for x in r)), "accepted", (q >= .05).sum(), "of", len(v), "distinct", len(np.unique(v[q >= .05], axis=0))); np.savez("../out/accepted.npz", vec=v[q >= .05], p=q[q >= .05], obs=obs)
```

</details>

## 9. 结果：校准模拟里**偏高**，是规则本身的性质

第 1–8 节在提交 `f7747e41fc47133b73e19ebf13ce06852ac7181e` 推送后没有改动，只改了开头的状态行。

### 主读数

| 世界（无真实效果） | 次数 | PASS（95% 区间） | FAIL（95% 区间） | INCONCLUSIVE（95% 区间） | 结论 |
|---|---|---|---|---|---|
| E14，重现原设置，14 条线 | 300 | **0.317** [0.264, 0.373] | 0.580 [0.522, 0.636] | 0.103 [0.071, 0.143] | **偏高** |
| **H14，按历史校准，14 条线** | 300 | **0.590** [0.532, 0.646] | 0.243 [0.196, 0.296] | 0.167 [0.126, 0.214] | **偏高** |
| H56，同上，56 条线 | 300 | **0.367** [0.312, 0.424] | 0.480 [0.422, 0.538] | 0.153 [0.114, 0.199] | **偏高** |
| M，只剩模拟噪声，18 至 144 格 | 200,000 | 0.024–0.025 | 0.975 | 0 | 符合设计 |
| 成对案例 C1–C4，各线效果相同 | 各 4,000 | 0.0005–0.046 | 0.954–0.986 | 0.000–0.014 | 符合设计 |
| 成对案例，线间效果差异 0.06 | 各 4,000 | C3 **0.122**；其余 0.0015–0.038 | 0.878–0.980 | 0.000–0.023 | C3 **偏高**，其余符合设计 |

- **6/30 从哪来**：M 符合设计，E14 与 H14 都偏高。按第 6 节，这是**规则本身**的性质，不是那次摆法的偶然。原来的 6/30 = 0.20 样本小（95% 区间 0.08–0.39），与新种子下的 0.32 不矛盾。
- M 的 PASS 比例误差约 ±0.0007。它的 FAIL 与 INCONCLUSIVE 不是脚本数出来的，是推出来的：ΔU 的标准误只有 0.0003，上端总低于 δ，所以没过的都是 FAIL。
- H14 的 16 个世界各自是 3/19 到 19/19。把世界当作抽样单位（事后算），区间约 [0.48, 0.70]，结论不变。

### 为什么

规则写的是"蒙特卡洛 95% 区间"（20–21 行）。它回答"再多模拟几次，这个数会不会变"，不回答"历史只有 14 条线，校准出来的参数可能差多少"。

| 世界 | 蒙特卡洛 95% 区间含真值 | 各向量 95% 范围含真值 | ΔU 区间半宽，中位 | 各向量范围的宽度，中位 |
|---|---|---|---|---|
| E14 | **0.18** | 0.96 | 0.0056 | 0.112 |
| H14 | **0.08** | 0.97 | 0.0095 | 0.174 |
| H56 | **0.20** | 0.94 | 0.0054 | 0.104 |

（"含真值"两列是事后加的读数。）标着 95% 的区间只在 8% 到 20% 的账本里盖住真值。校准本身没有坏：接受向量的范围盖得住。

**对照（事后加的，查模拟器有没有错）**：跳过校准，直接拿真实参数去判。PASS 在 E 是 0/160，在 H 是 1/160。所以多出来的误判全部来自校准这一步。E 的 ΔU 下端在对照里仍有 68/160 大于 0，因为它的真值是 +0.0008 而不恰好是 0；拦住它的是格子。

**多跑模拟没有用**：把区间换成点估计（模拟量无限），PASS 反而升到 0.40、0.71、0.49。

### 哪一条放行，哪一条拦住

| 条款单独成立的比例 | E14 | H14 | H56 |
|---|---|---|---|
| 总体 ΔU 下端 > 0 | 0.593 | 0.887 | 0.603 |
| 总体 ΔP 估计 ≥ 0 | 0.637 | 0.940 | 0.727 |
| 总体 ΔP 下端 ≥ −δ | 0.947 | 1.000 | 0.990 |
| 每格 ΔU 下端 ≥ −δ | 0.493 | 0.750 | 0.503 |
| 每格 ΔP 下端 ≥ −δ | 0.323 | 0.647 | 0.477 |
| 校准关过 | 296/300 | 296/300 | 266/300 |

- **放行的是 ΔU 的区间。** 名义上它在无效果时只该成立 2.5%，实际 59% 到 89%。
- **真正在拦的是格子**，尤其是格子的 ΔP：E14 有 47 次、H14 有 38 次只有它拦住。底线 P 的总体条款没有一次单独拦住。
- **校准关拦不住**：它查模型像不像历史，不查历史够不够长。

### 两种错误一起看

| | 无效果时 PASS | 真实 ΔU = δ 时 PASS | 真实 ΔU = δ 时 FAIL |
|---|---|---|---|
| E14 | 0.317 | 0.733 [0.655, 0.802] | 0.187 [0.128, 0.258] |
| **H14** | **0.590** | **0.607** [0.524, 0.685] | 0.253 [0.186, 0.331] |
| H56 | 0.367 | 0.493 [0.411, 0.576] | 0.387 [0.308, 0.470] |
| E14，加历史区间 | 0.030 [0.014, 0.056] | 0.153 [0.100, 0.221] | |
| **H14，加历史区间** | **0.027** [0.012, 0.052] | **0.040** [0.015, 0.085] | |
| H56，加历史区间 | 0.050 [0.028, 0.081] | 0.100 [0.057, 0.160] | |

- 在按历史校准的 14 条线世界里，规则 A **分不出**没有效果的改动和效果为 δ 的改动。
- 要求 ΔU 在各向量间的 95% 范围下端 > 0，误判回到约 3%，但几乎什么都通不过。这不是那个条件太严，而是 14 条线里没有认出 0.02 所需的信息。用 90% 范围也一样：H14 的误判 0.063，功效 0.087。
- FAIL 也说得太满：真有 δ 的提高时，仍有 19% 到 39% 被判 FAIL。

### 成对案例

| 实验 | τ = 0 | τ = 0.06 | τ = 0.12（压力） | 效果为 δ 时 PASS（τ = 0） |
|---|---|---|---|---|
| C1 反后见之明，第一次 | 0.0005，符合 | 0.0015，符合 | 0.0010 | 0.054 |
| C2 反后见之明，改写 | 0.006，符合 | 0.014，符合 | 0.030 | 0.421 |
| C3 先看信号外壳 | 0.046 [0.039, 0.053]，符合 | **0.122 [0.112, 0.133]，偏高** | 0.222 | 1.000 |
| C4 专家预研 | 0.033，符合 | 0.038，符合 | 0.053 | 0.445 |

- 只要改动的效果在各线之间没有差别，成对案例的误判符合设计。这里的案例区间量的是真实案例的抽样误差，不是模拟噪声。
- 按案例重抽看不见线与线之间的差别。C3 每个案例的读数很整齐，所以最敏感。C3 自己的数据里没有量到这种差别；0.06 来自 C1。
- C1、C2、C4 误判低，多半靠 ΔP 的条款：没有效果时 ΔP 估计 ≥ 0 只有一半多一点的机会。同一条也压低功效，C1 只有 5%。C3 的 ΔP 全是 0，这道拦阻不起作用。

### 例外条款（25–29 行）

- 两臂在所有格都不同：误判 0.0002，格子越多越低，因为每格都要 ΔP 估计 ≥ 0。
- 两臂只在没有真实优势的格子里不同（那里 ΔP 恒为 0）：18、54、108、144 格时误判 **0.14、0.37、0.60、0.70**。"至少一格 ΔU 严格提高"没有按格数修正。

### 对 #5352 各判决的影响

- **没有一个站着的 PASS。** 按规则 A 出过两次：N_eff 第三次和反后见之明改写版，都由独立审查降为 INCONCLUSIVE，都没有采用。N_eff 第四次里有 7 个设定单独 PASS，整体是 INCONCLUSIVE。所以规则偏松没有让任何改动进入产品。2026-12-13 的四个 PASS 早于规则 A，不在此列。
- **靠校准模拟得出的 FAIL 不改变"不采用"，但"已排除 δ 的提高"说得太满。** 涉及 Euler 第二、三次、N_eff 第四次（乙）、网格留到最后（[#6235](https://github.com/qOeOp/trade/issues/6235)）。网格 `reuse` 自己报告的 14 条线重抽上端是 +0.023，高于 δ。sizing 三项另算过历史区间，上端都低于 δ，这个问题不涉及它们。没有重判任何一项。（更正：逐向量算过后，只有网格 `reuse` 说得太满，见[规则 A 的修订](rule-a-history-range-draft-20261225.zh.md)。）
- **成对案例的 FAIL**：前三项（C1、C3、C4）不是 PASS，偏松不影响它们。
- **#5352 之外**：[#5521](https://github.com/qOeOp/trade/issues/5521) 靠例外条款通过，代码已合并。提高出现在有真实优势的格子，+0.3605 [+0.3395, +0.3815]，离 0 很远，不是上面那种噪声误判。
- 规则 A 2026-12-19 采用前的检验（17,487 个有害改动只接受 10 个）没有看到这个问题，因为那里的参数是已知的，只有模拟噪声。

### 更正要改什么（只是提议，要所有者批准和单独的 PR）

1. **校准模拟**：条款 1 的 ΔU 区间要包含校准的不确定性，例如要求它在各个能复现历史的向量之间的 95% 范围也 > 0。FAIL 里"排除了 δ"用同一个范围。
2. **同时接受后果**：改完后，14 条线上 δ = 0.02 的改动几乎不可能 PASS，多数结果会是 INCONCLUSIVE。要能得出 PASS，得靠真实的成对回放、更多的线，或更大的 δ。只改区间不提供新信息。
3. **例外条款**：按两臂不同的格数修正区间。
4. **成对案例**：同时要求按整条线重抽的区间 > 0。
5. 这些都没有实验验证过，只有第 1 条有上面的误判与功效数字。

### 与预测对照

- E14 预测 0.15–0.25，H14 0.10–0.25：都偏高说对，但**低估了**，实际 0.32 和 0.59。
- H56 低一些但仍高于 5%：对。M 约 0.02：对。例外条款 18 格约 0.14：对。
- C 在 τ = 0 时 0.01–0.04：大致对，C1、C2 更低，C3 略高；τ = 0.06 时"略高"：C3 高得多。

### 执行与限制

- **进程数改过两次，不影响结果。** 笔记本插电仍掉电，03:39 从 `queue.sh` 改为一次一个进程（`queue_one.sh`），03:44 恢复为至多 4 个（`queue_many.sh`，负载高于 14 时 2 个，电量低于 15% 时暂停）。已完成的账本跳过，中断的重算；种子由账本编号决定，与次序无关。1,350 份账本无缺无重。冻结的脚本没有改。
- **H 只有 16 个无效果的世界，而且是挑出来的**：112 个向量里只有 46 个能把 ΔU 调到 0，其中 16 个仍能复现历史。多数能复现历史的参数让 ΔU 偏正，所以校准会把这些世界往正里拉（ΔU 平均估计 +0.043）。0.59 是"改动其实没有效果"这种情形下的比例，不是"一个 PASS 有 59% 是假的"。
- 只有一个模型家族（大胆想法）、一种改动。Euler、N_eff、sizing 的模拟器没有重做；它们的参数对 ΔU 的影响不同，误判率也会不同。机理（区间不含历史长度）是共同的。
- 第三次尝试的整体校准关没有过，所以"按历史校准"只指每个世界单独能复现历史。
- 每份账本用 100 个向量、每个 1,500 条线，比正式实验少。正式实验的区间更窄，按"多跑模拟没有用"一节，误判只会更高。
- 案例世界保留真实案例的差值大小，含原实验的平均效果，所以 C1、C2 的案例离散度略偏大。

原始输出在 `/tmp/rule-a-null-20261225/out/`（`ledger_worlds.txt`、`cases.txt`、`mc.txt`、各 `.jsonl`）。

<details>
<summary>control.py（登记之后写的）</summary>

```python
"""Post hoc control: rule A on the TRUE vector (100 copies), same seeds and code as world_sim.py, no calibration. If the world is truly null and the
simulator right, PASS falls to the nominal rate. usage (w2|w3/scripts): control.py N OUT"""
import sys
sys.path.insert(0, "/tmp/rule-a-null-20261225/src")
from multiprocessing import Pool
from world_sim import *
from rule_a import *
def f(k):
    t = world("null", k); r = 20000 * (k + 1); pop = np.array([mean(t, r + i, NL) for i in range(V)]); c = np.array([[mean(t, r + 1000 * (g + 1) + i, NC, *CELLS[g]) for i in range(V)] for g in range(len(CELLS))]); a = np.array(ci(pop))[:, 2]; b = [np.array(ci(x))[:, 2] for x in c]
    q = clauses(a.T, [x.T for x in b]); return all(q.values()), q["dU lower > 0"], a[0, 0]
if __name__ == "__main__":
    n = int(sys.argv[1])
    with Pool(2) as p: R = p.map(f, range(n))
    print(os.getcwd().split("/")[-2], "PASS on the true vector", sum(x[0] for x in R), "dU lower > 0", sum(x[1] for x in R), "of", n, exact(sum(x[0] for x in R), n), "mean dU %.4f" % np.mean([x[2] for x in R]))
```

</details>

<details>
<summary>tab_cases.py（登记之后写的）</summary>

```python
import json, collections
from rule_a import *
R = json.load(open("../out/cases_result.json")); G = collections.OrderedDict()
for r in R: G.setdefault((r["world"], r["tau"], r["effect"]), []).append(r)
for k, v in G.items():
    n = sum(x["reps"] for x in v); s = lambda w: sum(x["verdicts"][w] for x in v); p = s("PASS"); a = exact(p, n); c = {q: round(sum(x["clause_true"][q] for x in v) / n, 3) for q in v[0]["clause_true"]}; o = {q: round(sum(x["stopped_by_this_clause_alone"][q] for x in v) / n, 3) for q in c}
    print(k, "mean dU %.3f" % (sum(x["mean_dU"] for x in v) / len(v)), "PASS %.4f [%.4f, %.4f]" % (p / n, *a), "" if k[2] else label(p, n), "FAIL %.3f INC %.3f" % (s("FAIL") / n, s("INCONCLUSIVE") / n), c, "alone", o)
```

</details>

<details>
<summary>queue_many.sh（登记之后写的）</summary>

```bash
#!/bin/zsh
# usage: queue_many.sh WORKER (0-3). The frozen queue.sh with resume and the battery guard: workers 2 and 3 wait while the 5-minute load is above 14.
R=/tmp/rule-a-null-20261225; jobs=()
add() { for a in {0..$(( $5 / 10 - 1 ))}; do jobs+=("$1 $2 $3 $4 $((a * 10)) $((a * 10 + 10))"); done }
add E14null w2 null 1 300; add H14null w3 null 1 300; add H56null w3 null 4 300; add H14delta w3 delta 1 150; add E14delta w2 delta 1 150; add H56delta w3 delta 4 150
i=0; for j in $jobs; do
  w=$(( i++ % 4 )); p=(${=j}); f=$R/out/$p[1].$w.jsonl
  (( w == $1 )) || continue
  python3 -c "import json,os,sys; f,a,b=sys.argv[1:]; d={json.loads(l)['k'] for l in open(f)} if os.path.exists(f) else set(); sys.exit(set(range(int(a),int(b)))<=d)" $f $p[5] $p[6] || continue
  while (( $1 > 1 )) && (( $(uptime | sed "s/.*averages*: *//" | awk "{print (\$2 > 14)}") )); do sleep 30; done
  while (( $(pmset -g batt | grep -oE '[0-9]+%' | tr -d %) < 15 )); do sleep 60; done
  ( cd $R/$p[2]/scripts && MULT=$p[4] ./run.sh world_sim.py $p[3] $p[5] $p[6] $f )
done
```

</details>
