# 粗到细（Euler）网格：规则 A 校准模拟预注册（2026-12-22）

状态：**INCONCLUSIVE，不改**（校准关卡没过，没有做两组比较，见第 13 节）。第 1–12 节在读任何账本数据之前写定并推送（提交 829025467）。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Coarse-to-fine (Euler) grid refinement, each refinement counted in K"一行。2026-12-13 的实验 8（[记录](https://github.com/qOeOp/trade/issues/5352#issuecomment-7668891276)）判为通过，但它的通过规则写在规则 A 之前。按 [change-classes.md](../../.agents/skills/product-doctor/references/change-classes.md)，这一条属于 S4，要按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 重做。只做实验：不改技能、产品代码、账本结构或收盘门槛；即使通过也只记录，是否采用由所有者决定。

所有者原话（2026-12-22）：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」；当天的派发：「B. 规则 A 重跑（class S）：N_eff（tau_int 有效独立观测数）；粗到细（Euler）网格」。

## 1. 两组

- **现行**：`research-round` 今天的规则。一批登记的网格点先全部跑完再读，批内不加点；过开发期门槛要求候选和它的网格邻点都过。没有任何一句规定预算怎样分到粗、细两步。所以现行组把一个调参段的 K 个点放在一个固定的粗网格上。
- **新**：同样的 K 个点分两步。先跑 K1 个点的粗网格，再把其余 K2 = K − K1 个点放在第一步开发期夏普最高者周围一个粗步长之内（不出原范围）。每个点都计入 K，也计入有效试验数。
  - K1 = max(D + 2, round(0.36 K))，D 是调的常数个数。这在 K = 25、D = 2 时就是实验 8 的 9 + 16。
  - K2 ≥ 1 才能分两步：D = 1 要 K ≥ 4，D = 2 要 K ≥ 5，D = 3 要 K ≥ 6。更小的网格两组相同。
- 两组的收盘规则、平台规则、推荐方式完全相同，用同一串随机数。

**规则作用在哪里**：只改变调参段里试哪些点。它经三条路影响一条线推荐什么：（1）段内胜者离真实最优点更近，或者更贴合噪声；（2）胜者是下一次改规则的起点，好坏都往后传；（3）细步的邻点彼此更像，所以平台检查、有效试验数和夏普方差都会变，门槛随之变松或变紧。模型三条都含。

## 2. 目标与通过规则

U、P、规则 A、两组完全相同时的例外、"功效不足即不定"：全部按 experiment-acceptance.md 原文。

- U = E[1{推荐}·(真实样本外夏普 − 0.5)]，P = P(推荐了真实样本外夏普 ≥ 1 的候选)。单位是一条线。δ = 0.02。
- 条款 1（校准总体）：ΔU 的 95% 区间整体高于 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。校准总体上没有一条线不同时，改用例外条款。
- 条款 2（每一格）：ΔU 与 ΔP 的区间下端都 ≥ −δ。
- 判决：
  - 全部满足 → **PASS**。
  - 有不满足的条款，且其中至少一条是分辨得清的 → **FAIL**。"分辨得清"：条款 1 的 U，区间上端 < δ（δ 的改进被排除）；其余条款，区间半宽 ≤ δ。
  - 不满足的条款全都分辨不清 → **INCONCLUSIVE**。

## 3. 模型

一条线按账本里实际的调参段顺序走。一"段"是同一个核心（只差数字，`report.iteration.rules_of` 相同）的全部研究运行；只有一个点的段就是一次改规则。

- **线**：真实样本外夏普起点 L ~ N(m, s²)；开发期另加只在开发期出现的整线拟合 F ~ N(b_F, s_F²)。
- **改规则**：从本线至今开发期夏普最高的运行出发。开发期与样本外真实夏普各加 μ + τ·z，其中 φ_c 的份额是两边共有的，其余各自独立。1 − φ_c 就是衰减。
- **参数曲面**：段内坐标 x ∈ [0, 1]^D。真实夏普加上 a·f(x)，f 是平方指数核的高斯场，长度尺度 λ（占调参范围的比例；大是平台，小是尖峰）。φ_g 的份额是开发期与样本外共有的，其余各自独立。
- **读数**：真实夏普 + 抽样误差。误差的标准差是 √(365/天数)：开发期用该线实测天数，留出期 730 天，每个整年否决年 365 天。同一段内的误差也是同一长度尺度的场，占比 n，所以相近参数的误差相近；改规则后误差以 ρ_c 延续。留出期、否决年各有独立的误差，真实夏普相同。
- **两两相关**：每个运行带 24 个独立坐标的日收益代表，按产品公式算两两相关平方的均值和有效试验数。
- **收盘规则**：`report/closing_rule.py` 现行门槛。紧缩夏普 ≥ 0.5 恰好等于夏普 ≥ SR0，所以直接比较夏普。
  - 开发期：夏普 ≥ SR0(有效试验数，本线夏普方差)，候选与它的网格邻点（一维为左右相邻点，多维为最近的 2D 个点）都要过。
  - 否决年：每个整年年化 ≥ 0，即该年夏普 ≥ σ/2。
  - 留出期：夏普 ≥ SR0(参与者数，留出期夏普方差)。
- **推荐**：全部过关者中开发期夏普最高的一个；没有就不推荐。

## 4. 账本测量（预注册推送之后才读）

数据只读：v0.4–v0.7 取自公开 DoltHub `vincent/trade-research` 浅克隆，v0.8 取自 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的备份在 `/tmp` 恢复的副本。各代列名若与 v0.8 不同，只改 `extract.sh` 的列名并在结果中写明。取每条至少有 5 个 `passed` 研究运行的线。

**直接测得、固定不拟合**：每条线的段数、每段的 K 与坐标、开发期天数、年化波动、整年否决年数，以及：

- **多常用网格调参**：K ≥ 2 的段数、D、能分两步的段数。
- **已经在局部细化的段**：较早的登记已有至少两个点，而之后的点全落在当时最好点的一个步长之内。这些段两组相同，因为 Agent 已经那样做了。其余能分两步的段是"规则起作用的段"。
- **只缩放的段**：段内两两日收益相关均值 ≥ 0.999，曲面是平的，两组相同。
- **段内误差占比 n**：由段内日收益相关均值与 λ 解出，n > 1 的向量不接受。

坐标是源码里变动的数字，缩放到 [0, 1]（全为正且最大/最小 ≥ 4 时取对数），共线的只算一个。

## 5. 校准

**自由参数（均匀先验）**：m [−1, 1]，s [0.1, 1.5]，b_F [0, 3]，s_F [0, 1.5]，τ [0.05, 1.2]，μ [−0.8, 0.1]，φ_c [0, 1]，a [0, 1]，λ [0.05, 1.5]，φ_g [0, 1]，ρ_c [0.3, 1]。

**目标与容差**：下面 13 项历史读数，每一项都要落在该向量模拟 400 份同结构账本所得的 2.5%–97.5% 区间内。这样容差就是账本自身的抽样误差，拟合中不放宽。

| 读数 | 主要约束 |
|---|---|
| 段内开发期夏普标准差、段内留出期夏普标准差 | a、n |
| 段内留出期对开发期夏普的斜率 | φ_g：曲面有多少是真的 |
| 相邻点与全部点对的开发期夏普均方差之比 | λ：曲面有多像平台 |
| 线内开发期夏普标准差、线内斜率 | τ、μ、φ_c |
| 各线开发期夏普均值的均值与标准差 | b_F、s_F |
| 各线留出期夏普均值的均值与标准差 | m、s |
| 开发期最佳者在本线留出期的分位（中位） | φ_c、φ_g |
| 跨段日收益相关均值 | ρ_c |
| 按现行收盘规则重读，有候选可推荐的线数 | 推荐率 |

留出期读数只用至少有 5 个留出期运行的线。最后一项只为校准，不对旧线翻案。

**算法**：近似贝叶斯的序贯蒙特卡洛加 Metropolis 移动（Drovandi 与 Pettitt 2011）。600 个向量，阈值逐代降到 1（即 13 项全部落入区间），搜索时每向量 100 份账本，最多 30 代；到 1 之后改用每向量 400 份账本再移动 8 轮。结果是均匀先验限制在接受区域上的样本。

**关卡，任何一条不过就判 INCONCLUSIVE，不做比较**：

1. 阈值降到 1，并且最后有至少 50 个不同的接受向量。
2. 校准世界含有要找的效应：至少 10% 的接受向量，其真实可延续的曲面幅度 a·√φ_g ≥ 0.1。
3. 若账本里没有一个"规则起作用的段"，两组在校准总体上必然相同，按例外条款由格子判；不为制造效应而改校准。

拟合好坏全部报告：每项历史值与模拟中位、各参数 10%/50%/90% 分位。

## 6. 总体与格子

- **校准总体**：至少 400,000 条线。每个接受向量 × 每条账本线的结构，同样多份。区间用按向量重抽加线内正态误差的两级自助法，2,000 次。
- **格子**：108 格，每格 40,000 条线，正态 95% 区间。
  - 真实优势 m ∈ {0, 1, 2}（s = 0）；
  - 衰减：延续份额 φ_c = φ_g ∈ {0.3, 0.9}；
  - 年化波动 ∈ {15%, 30%}；
  - 曲面 ∈ {平：a = 0；平台：a = 0.5、λ = 0.5；尖峰：a = 0.5、λ = 0.1}；
  - 预算 (K, D) ∈ {(5, 1), (9, 2), (25, 2)}，最后一个是实验 8 的配置。
  - 每条线 10 次改规则，中间插 2 个调参段；开发期 1,096 天，1 个整年否决年；其余参数取接受集中位。

## 7. 样本量与功效

- 检出 δ = 0.02、双侧 0.05、功效 80%：n = (2.80·σ_D/δ)²。σ_D 是一条线差值的标准差。|ΔU| 只在两组推荐不同的线上非零，一般不超过 2，保守取 σ_D = 1，n = 19,600；ΔP 每条线在 {−1, 0, 1}，σ_D ≤ 1，同样是 19,600。
- 每格 40,000 条，半宽 ≤ 0.0098。总体 400,000 条，线内部分半宽约 0.003；向量之间的差别由自助法计入。都够得到，所以不会因样本小而不定；会不定的只有校准关卡。
- 实际半宽在结果中报告。半宽 > δ 时按第 2 节判，不事后加样本。

## 8. 种子与只报告的读数

- 种子 202612228。每个用途用 `SeedSequence([种子, 用途, 编号…])`。
- 只报告、不作关卡：推荐率、推荐中真实样本外夏普 ≤ 0 的比例、两组不同的线数，以及留出期门槛另计 250 个先前试验时的总体结果。

## 9. 预测（运行前写下）

- 公开的数字是 428 个登记、566 个研究试验，平均每个登记约 1.3 个点。所以能分两步的网格很少，校准总体上两组只在少数线上不同，ΔU 大约在 ±0.005 之内，很可能分辨得出"不到 δ"。
- 平台格里 ΔU 应为正；尖峰格里粗步容易错过峰，细步又全押在一处，ΔU 可能为负并超过 δ，K 越大越明显。
- 最可能的结论是 FAIL，其次是校准不过而 INCONCLUSIVE。

## 10. 预注册之前做过什么

- 只读了规则、文档、公开评论、产品代码和账本表结构；上面引用的历史数字都来自已合并的文档。没有打开任何一代账本。
- 脚本只在人造账本（`synth.py`、`smokemeasure.py`）上冒烟：SR0 与产品函数一致；两种随机场写法的协方差一致；没有网格时两组逐条相同；人造账本能被拟合到阈值 1。
- 冒烟时也用很小的样本跑通了比较步骤，看到了人造参数下的结果：总体 ΔU 与 0 分不开，若干尖峰格为负。第 9 节的预测受此影响。看到之后没有改模型、格子、容差或判定。

## 11. 局限（事先知道的）

- 曲面是平稳高斯场，没有"最优点多在默认值附近"这类先验。
- 否决年与留出期的真实夏普取相同。
- 有效试验数只算本线的试验；产品会跨线合并。
- 平台检查只看网格里已有的邻点；边界上的候选少一个邻点也算过。两组相同。

## 12. 脚本

目录 `/tmp/euler-rule-a-20261222/scripts`。SHA-256：

- `extract.sh`：`46175a813d5804aa07f1c997de0fca0898bccca707f915173331f38baba66598`
- `measure.py`：`c84c84fcd9471970c0ecce8ccfb16eec1e423d77699253cb955f3103815dbfa3`
- `euler_sim.py`：`14c6b6453b43f2a92e6bee232979d013d98563c34cfa0fec3e38017d94d7098b`
- `synth.py`：`1aae5daec63fc06717025eb5803807defdd0793a2a51da4988e7262b3fe65758`
- `smoke.py`：`d64a75808cb9f909dc4e5db806226691108597eeb22be77634e3974d8e472541`
- `smokefit.py`：`76515a4ba92184b509885525339092415b49d09d0aac596bf175edf84c9b2b3d`
- `smokemeasure.py`：`a38447601db825afa01701ed16380bde3179c23b0f7abd002a58b9515ea048d7`

运行：`extract.sh 账本目录 代 W/data`；在仓库根目录 `measure.py W v04 v05 v06 v07 v08`；`euler_sim.py describe W`、`fit W`、`compare W`。

### extract.sh

```sh
#!/bin/zsh
# Read-only SELECTs from one ledger copy. Usage: extract.sh LEDGER_DIR GEN OUT_DIR
set -e
cd $1; G=$2; O=$3
q() { dolt sql -r csv -q "$2" > $O/$G.$1.csv }
q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end, l.created_at, (SELECT MIN(c.created_at) FROM line_close c WHERE c.line_id = l.line_id) AS closed_at FROM research_line l ORDER BY l.line_id"
q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256 AS c, t.research_registration_id AS reg, t.trade_start AS s, t.trade_end AS e FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY t.trial_id"
q ret "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY rt.trial_id, rt.ts_event_ns"
q cands "SELECT source_sha256 AS c, parent_source_sha256 AS parent, TO_BASE64(source) AS b64 FROM candidate"
```

### measure.py

[全文 122 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/euler-grid-rule-a-experiment-20261222.zh.md?plain=1#L159-L280)

### euler_sim.py

[全文 423 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/euler-grid-rule-a-experiment-20261222.zh.md?plain=1#L286-L708)

### synth.py

```python
"""A synthetic history.json for smoke tests (no ledger data): python synth.py W"""
import json, sys, numpy as np, euler_sim as S
g = np.random.default_rng(int(sys.argv[2]) if len(sys.argv) > 2 else 1); H = []
p = dict(m=0.0, s=0.7, bF=1.2, sF=0.5, tau=0.4, mu=-0.2, phi_c=0.4, a=0.4, lam=0.4, phi_g=0.5, rho_c=0.9, n=0.1)
for li in range(12):
    eps = []
    for _ in range(int(g.integers(8, 25))):
        K = int(g.choice([1, 1, 1, 2, 3, 4, 5])); D = 1 if K < 5 else int(g.integers(1, 3))
        x = S.design(K, D) if K > 1 else np.zeros((1, 1)); eps.append(dict(x=x.tolist(), reg=[1] * K, aligned=True, flat=False, eligible=False, D=D))
    l = dict(gen="syn", name=f"l{li}", closed=True, dev_days=1096, episodes=eps, vol=0.15, n_veto=1); read, oos, sk, xs = S.sim(l, p, 1, g, "hist"); at = 0
    for e in eps:
        K = len(e["x"]); e["dev"] = read[0, at:at + K, 0].tolist(); e["hold"] = read[0, at:at + K, 1].tolist() if li < 9 else [None] * K; e["veto"] = (read[0, at:at + K, 2] > .075).tolist()
        c = np.corrcoef(sk[0, at:at + K]) if K > 1 else None; xx = np.array(e["x"]); e["rho"] = float(1 - p["n"] * (1 - np.exp(-((xx[:, None] - xx[None]) ** 2).sum(-1)[np.triu_indices(K, 1)] / (2 * p["lam"] ** 2)).mean())) if K > 1 else None; at += K
    l["rho_cross"] = float(S.cross_rho(sk, np.concatenate([[i] * len(e["x"]) for i, e in enumerate(eps)]))[0]); l["msc"] = float(S.msc(sk)[0]); H.append(l)
json.dump(H, open(sys.argv[1] + "/data/history.json", "w"))
```

### smoke.py

[全文 24 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/euler-grid-rule-a-experiment-20261222.zh.md?plain=1#L734-L757)

### smokefit.py

```python
"""Smoke fit and comparison on synthetic data, reduced sizes: python smokefit.py W"""
import sys, euler_sim as S
if __name__ == "__main__":
    S.N_PART, S.LAST_MOVES, S.R_FIT, S.R_LAST = 120, 3, 60, 150; S.fit(sys.argv[1], 6)
    S.POP_LINES, S.CELL_LINES, S.BOOT = 6000, 400, 200; S.compare(sys.argv[1], 6)
```

### smokemeasure.py

```python
"""measure.py on made-up sources and returns: python smokemeasure.py W"""
import base64, csv, sys, numpy as np, datetime as dt
W = sys.argv[1]; g = np.random.default_rng(3); d0 = dt.datetime(2021, 10, 1, tzinfo=dt.timezone.utc); src = lambda a, b, r: f'"""doc 9"""\nfrom decimal import Decimal\nN = {a}\nQ = Decimal("{b}")\ndef f(x):\n    return x {r} N\n'
C = [("a", "", src(5, .1, ">")), ("b", "a", src(10, .1, ">")), ("c", "a", src(20, .1, ">")), ("d", "b", src(12, .2, ">")), ("e", "c", src(12, .2, "<")), ("f", "e", src(14, .2, "<"))]
w = lambda n, h, rows: csv.writer(open(f"{W}/data/syn.{n}.csv", "w")).writerows([h, *rows])
w("cands", ["c", "parent", "b64"], [(c, p, base64.b64encode(s.encode()).decode()) for c, p, s in C])
w("lines", ["line_id", "name", "dev_start", "dev_end", "created_at", "closed_at"], [(1, "l", "2021-10-01", "2024-10-01", "2026-01-01", "")])
T, Rr, base, tid = [], [], g.normal(0, .01, 2600), 0
for purpose, s, e in (("research", "2021-10-01", "2024-10-01"), ("history", "2020-10-01", "2021-10-01"), ("history", "2024-10-01", "2026-10-01")):
    for i, (c, _, _) in enumerate(C):
        tid += 1; a, b = (dt.datetime.fromisoformat(x + "T00:00:00+00:00") for x in (s, e)); T.append((tid, 1, purpose, c, (1 if i == 0 else 2 if i < 3 else i) if purpose == "research" else "", s + " 00:00:00", e + " 00:00:00"))
        Rr += [(tid, int((a + dt.timedelta(k)).timestamp() * 1e9), base[(a - d0).days + k + 400] + g.normal(.0005, .003)) for k in range((b - a).days)]
w("trials", ["trial_id", "line_id", "purpose", "c", "reg", "s", "e"], T); w("ret", ["trial_id", "ts_event_ns", "native_return"], Rr)
```

## 13. 结果：INCONCLUSIVE（校准关卡没过，没有做比较）

预注册提交 `829025467b35658e7b863f3e18c662fb60304f8b`，2026-12-22 14:16 UTC 推送，之后才打开账本。除文首状态行外，第 1–12 节自那时起没有改动，脚本 SHA-256 与第 12 节一致。

**判决**：校准的阈值停在 1.088，没有降到 1，接受向量 0 个（要求至少 50 个不同的）。按第 5 节关卡 1，结论不定，不做比较。所以**没有 ΔU、ΔP，没有最差格**；计划的 400,000 条总体线和 108 × 40,000 条格子线都没有跑。规则不加，#5352 这一行保持开放。2026-12-13 的"PASS"不是规则 A 下的通过。

### 13.1 账本测量

各代 HEAD：v0.4 `rah0i0u9ehq2besq95isujpun0lkqerm`、v0.5 `fdui41v1djgecbfhd02k46me8knl99qr`、v0.6 `jme298r9mot6kaqjhst7uhrger9lpnop`、v0.7 `3ip2ldi6cra2997f39evqhs3lpaodjkv`、v0.8 `331e8m0145c3g60kuqdqfeva4tjuj29c`。`extract.sh` 没有改列名。14 条线、531 个研究运行；v0.4、v0.5 各线运行数 44/37/28 与 34/83/62，与已发表的一致。

- **多常用网格调参**：350 段中 298 段只有一个点，52 段有两个点以上，15 段大到能分两步。
- **规则起作用的段**：15 段里 11 段按第 4 节归为已经局部细化，剩 4 段，分布在 3 条线上。
- **这个归类偏宽**：某个常数在后来的登记里第一次变动时，它没有"较早的步长"，脚本按整个范围算，于是逐个常数轮流调的段也被归入。15 段里真正能受规则影响的介于 4 与 15 之间。这是预注册脚本自身的缺点，事后发现，没有改。它不影响校准，因为校准不读这个归类。
- **曲面**：段内日收益相关均值 0.88；段内留出期对开发期夏普的斜率 0.68。相邻点与全部点对的均方差之比为 1.01，看不出平台；但多数段点少而维数高，"相邻"几乎就是"全部"，这个读数对 λ 的约束很弱。

### 13.2 拟合

搜索 30 代，从第 25 代起只剩 6 个不同的向量，不再移动。改用每向量 400 份账本重读时，留下的 600 个粒子全部不满足"各线开发期均值的标准差"，577 个另外不满足段内开发期标准差和留出期均值标准差。

事后诊断（只报告，不影响判决，没有比较过两组）：

- 换算法（差分进化）、换两个种子各重搜一次。各自最好的 40 个向量，用 400 份新账本重读，最大偏差最小为 1.27 和 1.14，没有一个 ≤ 1。80 个向量全部卡在同一项：各线开发期均值的标准差。所以不是第一次搜索的算法失灵。
- 最大偏差 1.27 的那次搜索，其最近向量（1,000 份账本）：

  | 读数 | 账本 | 模拟 2.5% / 50% / 97.5% |
  |---|---|---|
  | 段内开发期夏普标准差 | 0.355 | 0.340 / 0.404 / 0.486 |
  | 段内留出期夏普标准差 | 0.411 | 0.330 / 0.401 / 0.491 |
  | 段内斜率 | 0.679 | 0.330 / 0.597 / 0.817 |
  | 相邻与全部点对之比 | 1.010 | 0.968 / 1.001 / 1.015 |
  | 线内开发期夏普标准差 | **0.967** | 0.605 / 0.719 / 0.918 |
  | 线内斜率 | 0.512 | −0.032 / 0.303 / 0.609 |
  | 各线开发期均值的均值 | 0.979 | 0.723 / 1.094 / 1.498 |
  | 各线开发期均值的标准差 | **0.396** | 0.456 / 0.726 / 1.060 |
  | 各线留出期均值的均值 | −0.121 | −0.743 / −0.235 / 0.283 |
  | 各线留出期均值的标准差 | 0.636 | 0.464 / 0.795 / 1.229 |
  | 最佳者留出期分位 | 0.616 | 0.475 / 0.707 / 0.869 |
  | 跨段日收益相关 | 0.582 | 0.536 / 0.583 / 0.633 |
  | 重读可推荐的线数 | 2 | 0 / 3 / 5 |

- **原因**：14 条线的开发期平均夏普彼此太接近。假如各线真实水平完全相同，只有各自独立的抽样误差，标准差的 2.5%–97.5% 也是 0.402–0.959（中位 0.646），账本的 0.396 比这还小。模型让各线的误差相互独立，所以参数怎么取都难以达到。各线共用同一段市场、Agent 都把开发期读数调到相近水平，都可能造成这种接近；这两种解释没有检验。

### 13.3 对预测的核对

第 9 节把"校准不过而不定"列为第二可能的结果。最可能的 FAIL 没有得到检验。能分两步的网格很少，这一条成立。

### 13.4 局限与重做条件

- 不定不等于无效：本次没有任何证据说两步网格更好或更差。
- 重做要先写新的预注册，改模型结构，例如让各线共有一部分市场误差，或给开发期水平加上选择效应；并先修正"已经局部细化"的归类。
- 现有历史里规则能起作用的段至多 15 个，所以即使校准成功，总体上的差别也只会出现在少数线上。

原始输出：`/tmp/euler-rule-a-20261222/`（`data/` 账本抽取，`out/` 测量、拟合与诊断，`scripts/` 脚本）。

### 13.5 事后诊断脚本（不在预注册内）

#### diagnose.py

SHA-256 `ea5b5b89f1c77cbad93df4f8b3192f3b458b661624785a52b537220d121b71a7`。

[全文 20 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/euler-grid-rule-a-experiment-20261222.zh.md?plain=1#L849-L868)

#### fitread.py

SHA-256 `5187f3179e6492bf0a799def9f6fe4b42c73f912dcb9c5fbb119b994bad7d8fd`。

```python
"""POST HOC, reported only: the closest vector's readings against the ledger's, and the between-line spread that sampling error alone gives. python fitread.py W"""
import json, math, sys, numpy as np, euler_sim as S
W = sys.argv[1]; S.init(W); H, ix, obs = S.G["hist"], S.G["ix"], S.G["obs"]; z = np.load(f"{W}/out/diagnose_12.npz"); v = z["X"][z["D"].max(1).argmin()]
o = S.ledgers(H, ix, S.params(v, H, obs["rho_grid"]), 1000, np.random.default_rng(77)); r = {k: [round(obs[k], 3), *np.quantile(o[k], [.025, .5, .975]).round(3).tolist()] for k in S.GATED}
se = np.array([math.sqrt(365 / l["dev_days"]) for l in H]); g = np.random.default_rng(5); sd = (g.standard_normal((200000, len(H))) * se).std(1, ddof=1)
out = dict(closest_vector=dict(zip(S.NAMES, v.round(3).tolist())), readings=r, independent_error_alone_sd=np.quantile(sd, [.025, .5, .975]).round(3).tolist(), line_mean_dev={f"{l['gen']}/{l['name']}": round(float(np.mean([d for e in l["episodes"] for d in e["dev"]])), 2) for l in H})
json.dump(out, open(f"{W}/out/fitread.json", "w"), indent=1); print(json.dumps(out))
```
