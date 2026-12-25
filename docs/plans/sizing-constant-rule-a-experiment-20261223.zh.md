# 仓位缩放常数的两条规则（冻结、杠杆上限）：规则 A 实验（2026-12-23）

状态：**冻结 FAIL，上限 1.5x FAIL，上限 2.0x FAIL，都不改**（第 13 节）。第 1–12 节在读数据之前写定并推送（提交 `ae435706d`）。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)。两条规则都属 [change-classes](../../.agents/skills/product-doctor/references/change-classes.md) 的 S4，按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）分开判决。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，另由独立审查者复核。

所有者原话：2026-12-22「只落 R3 部分」；2026-12-23「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

两条候选规则，都针对波动率缩放仓位里的常数 c（目标波动、归一化或分位常数）：

1. **冻结**：c 在开发期估计一次，写死在源码里。对照是现行流程：作者也可以用扩张窗口因果地重估。
2. **上限**：源码写明总杠杆上限。对照是现行流程：不要求上限，只有产品已有的 3 倍权益限制。测 **1.5x**（#5352 提出的值）和 **2.0x**（1.5 与现有 3 倍之间的一档）。3.0x 与现有限制重合，两组必然相同，不测。

## 1. 已经看到过什么

- **12-13 与 12-22 的回撤数字**：上限 1.5x、3x、不设上限时，开发期 c 的样本外回撤低于不缩放的比例，全部合约 66.7%、56.6%、48.7%，存续合约 67.5%、54.5%、50.9%；滚动估计的回撤低于冻结 c 的比例 10.1%（全部）、11.4%（存续），平均回撤差约 1.3 个百分点；全样本与开发期 c 的平均回撤 57.5% 与 69.0%，去掉停价合约后 78.2% 与 78.1%；c 的比值 10–90 分位 0.91–209，存续 0.91–1.13；114 个合约里 31 个有连续 20 天停价。
- **12-13 的夏普数字**：开发期 c 相对不缩放，样本外夏普较高的比例 42.5%。没有看过冻结与滚动、有无上限之间的夏普差，也没有打开留在 `/tmp/dev_only_c_exp` 的结果文件。
- **校准模拟器的结果**：[Euler 第二次](euler-grid-rule-a-second-attempt-20261223.zh.md)的 13 项账本读数、接受集分位数、现行组 U 0.2121、P 0.1569、推荐率 24.4%；第三次的 108 格里一格 −0.0209 越线，40,000 条线的格子在真实损失约 0.01 时约 8% 会误越线。
- **[大胆想法第二次](cross-lineage-bold-idea-second-attempt-20261223.zh.md)**：真实 ΔU 为 0 时，规则 A 的蒙特卡洛区间单独在 30 份人造账本里通过 6 份。
- 没有看过：账本里各运行的杠杆、哪些源码滚动重估 c。这两项决定总体上有没有差别。

写本文时没有打开账本、行情目录、或前几次留在 `/tmp` 的抽取与拟合文件；脚本只在人造数据上跑过。

## 2. 仓位规则怎样到达 U 和 P

U 和 P 只看推荐了什么、它真实的样本外夏普。回撤不在里面，所以 12-13 的证据不能直接用。

- **纯倍数没有作用。** 整条路径乘一个常数，夏普、紧缩夏普门槛都不变（费用也同比例）。冻结的 c 就是纯倍数，所以冻结规则的全部作用，是去掉扩张重估带来的那条缓慢变动的倍数 c_t / c。
- **上限改变形状。** min(仓位, 上限) 只削平低波动期的高仓位。暴露从不超过上限的运行，两组逐位相同。
- 因此有三条通道，都建模：(a) 开发期、否决年、留出期**读数**变化，改变过不过门、哪个最高，也改变后续研究从哪个版本出发；(b) 推荐者**真实样本外夏普**变化；(c) **爆仓**：一天亏损 ≥ 100% 权益后该窗口只剩一次 −100%。
- 真实夏普怎样随形状变，取决于每单位暴露的期望收益怎样随波动变：μ ∝ σ^γ。γ 没有可靠的已知值，取 0（收益与波动无关，波动率择时最有利）、1（夏普不随波动变）、2（收益随方差变，缩放有害）三档，总体里各占三分之一，格子里逐档要过。

选校准模拟而不是成对原生回放：规则 A 的单位是一条线的推荐，账本只有 14 条线，回放再多也不增加线数。仓位机制本身用真实日线收益和账本真实暴露逐日算出，不用假设的分布。

## 3. 仓位层：全部直接测量，不拟合

一次改动对一个运行的一个窗口，归结为：真实夏普之比 A₁/A₀、两组费用（年化夏普单位）、两组误差的相关 ρ、爆仓概率。A = Σ|w|σ^γ / √Σ(w·r)²，ρ = Σp₀p₁ / √(Σp₀²Σp₁²)。给定价格路径后，把每天冲击的方向当作公平硬币，这些都是逐日求和的精确值，不读任何规则在真实方向上的盈亏。

- **总体里的上限**：每个已存运行，日总杠杆 = `mean_gross_notional` ÷ 当日开盘权益，封顶系数 k = min(1, 上限 ÷ 杠杆)，用它自己的日收益算 A₁/A₀ 和 ρ。σ 取前 20 个有仓日的单位暴露收益标准差。开发期、留出期各算，否决年用开发期的值。**受影响的运行 = 开发期或留出期至少一天超过上限。**
- **总体里的冻结**：受影响的运行 = 源码滚动重估 c（第 4 节的归类）。效果从下面的行情库抽。
- **格子**：两条规则都从行情库抽，整条线的运行都按波动率缩放。
- **行情库**（`bank.py`）：12-13 脚本的 114 个合约、同样的日线、60 天预热、开发期到 2024-09、之后为样本外、单边 5 bp。形式 c/σ、c/σ²；σ 为前 20 天标准差；开发期平均总杠杆 1（与 12-13 相同）；两组都受 3 倍限制；方向为固定多空或 20 日动量；单合约账户，或 10 个合约一组的不重叠账户。冻结一栏比较扩张与冻结；上限一栏两组都用冻结 c。
- **停价合约**：20 天日收益标准差只要有一天落到 12-13 脚本的下限 1e-4，整个合约从行情库剔除。规则先于数据写定，预计就是那 31 个；不论实际数目多少都照此执行。账本里的运行不受影响，它们的暴露是实际成交的结果。

过程层是 Euler 第二次的模拟器（`euler_sim.py` 逐字节相同），改动加在"读数产生之后、流程看到之前"，两组共用随机数。现行组就是已校准的模拟器本身，改动为"无"时两组逐条相同（冒烟已核）。

## 4. 源码归类（冻结规则）

`slices.py` 从每个源码抽出下单数量依赖的全部语句。两个互相独立的新子代理逐片归类，只看切片和这份说明，不看业绩：

- **R**：仓位大小乘或除以一个由过去数据持续重估的归一化量（均值、中位数、分位、排名阈值、目标波动、典型 ATR 等），而它不是当前风险估计本身。
- **F**：仓位大小用到当前波动、ATR 或止损距离，缩放常数写死在源码里。
- **N**：仓位大小不随波动或风险估计变。

只影响进不进场的统计量不算。拿不准是否持续重估的，归 R。**任一读者归 R 即为受影响**（偏向让规则起作用）；同时报告两人都归 R 时的结果、一致率和 kappa。

## 5. 校准

- 必须重现的读数：Euler 第二次的 13 项，定义、容差（每项落在该向量 400 份模拟账本的 95% 区间内）不变：段内开发期与留出期标准差、段内斜率、相邻与全部点对之比、线内开发期标准差、线内斜率、各线开发期与留出期均值的均值与标准差、最佳者留出期分位、跨段相关、重读可推荐线数。
- 沿用那次的 552 个接受向量，用新种子各重读一次，**只留再次 13 项全中的，至少 50 个**，否则 INCONCLUSIVE，不比较。
- 账本 v0.4–v0.8 重新抽取，与那次的读数逐项核对。
- **暴露可测**：开发期超过 5% 的日子没有暴露读数的运行，借用同段、再同线的第一个有读数的运行。这类运行超过 20% 时，上限规则 INCONCLUSIVE。
- 校准世界不为制造效应而改。

## 6. 目标、格子、通过规则

U = E[1{推荐}·(真实样本外夏普 − 0.5)]，P = P(推荐了真实样本外夏普 ≥ 1 的候选)，单位一条线，δ = 0.02，差值为新 − 现行。

- **条款 1**（校准总体）：ΔU 的 95% 蒙特卡洛区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。总体上没有一条线推荐不同时，照原文改用例外：每格 ΔP 估计 ≥ 0 且下端 ≥ −δ，且至少一个两组不同的格子 ΔU 区间整体 > 0。
- **条款 2**：每格 ΔU、ΔP 下端都 ≥ −δ。
- **格子**（144 个）：真实优势 {0, 1, 2} × 延续份额 {0.3, 0.9} × 年化波动 {15%, 30%} × 形式 {c/σ, c/σ²} × 账户 {1, 10 个合约} × γ {0, 1, 2}。每条线 10 次改规则，中间一个 5 点调参段，其余参数取接受集中位。

| 判定 | 条件 |
|---|---|
| **PASS** | 条款 1、2 都满足，且下面的防误判条件满足 |
| **FAIL** | 有条款不满足，且至少一条分辨得清（条款 1 的 U：区间上端 < δ；其余：区间半宽 ≤ δ） |
| **INCONCLUSIVE** | 其余：规则 A 字面通过而防误判条件不满足；不满足的只有条款 1 的 U，而历史区间上端 ≥ δ；不满足的条款都分辨不清；关卡没过 |

**防误判条件**（采用大胆想法第二次的做法，只会让 PASS 更难）：规则 A 的蒙特卡洛区间看不见历史只有 14 条线。另算**历史区间**：对 14 条线有放回重抽，再加一个随机接受向量的偏离（扣除模拟噪声），取 2.5%–97.5%。PASS 要求 ΔU 历史区间下端 > 0。用例外条款时，改为要求那个改善的格子在按合约（或账户）重抽的区间上也 > 0。

上限两档都通过时取 P 较高的；都不通过就照实报告。三项改动各自判决，不互相挑选。

## 7. 样本量与功效

- 每格 100,000 条线，总体至少 1,500,000 条（每个向量 × 每条账本线同样多）。
- **两组要有多少条线不同**：若比例 f 的线推荐不同，这些线上差值标准差取 1，以 80% 功效、双侧 0.05 认出 δ 需要 n = 7.84·f/δ² = 19,600·f 条线，其中不同的有 19,600·f² 条。f = 1%、5%、20%、100% 时，不同的线分别要 2、49、784、19,600 条，总线数 196、980、3,920、19,600。每格与总体的线数对任何 f 都够；结果里报告实际的不同线数。
- **对真实历史的功效很低，事先知道。** 人造账本（12 条线、60 个向量、受影响线约六成、线间真实比值标准差 0.04），每档 24 份：

| 真实夏普之比的平均改变 | 蒙特卡洛区间 > 0 | 加上历史区间 |
|---|---|---|
| 0 | 4% | 0% |
| +2% | 17% | 4% |
| +5% | 79% | 8% |

  所以可靠的 PASS 需要比 5% 大得多的效果。仍然运行，因为 FAIL 和"总体上根本没有可作用的对象"都能得出；得不出就写 INCONCLUSIVE。

## 8. 只报告，不作关卡

推荐率、推荐中真实样本外夏普 ≤ 0 的比例、受影响的运行与线数、按 γ 分的总体 ΔU、两位读者都归 R 时的总体结果、存续合约真实路径上的样本外回撤（`side.py`）。

## 9. 预测（运行前写下）

- 账本里滚动重估 c 的源码很少，可能为 0；冻结规则在总体上 |ΔU| < 0.003。格子里 c/σ²、优势 2 时有小幅损失。最可能 FAIL 或 INCONCLUSIVE。
- 超过 1.5x 的运行占少数。总体 |ΔU| < 0.01。γ = 0 的单合约格子里，上限损失可能超过 δ，所以 1.5x 最可能 FAIL；2.0x 介于两者之间。
- 校准重读能留下多数向量。

## 10. 数据与执行

只读：v0.4–v0.7 为公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 为归档 `20261222T021408Z-0f91368eeca8` 备份在 `/tmp` 的副本；行情按 12-13 脚本自带的读取函数。不碰现行账本、Paper、Live，不读凭据，不写任何账本。工作目录 `/tmp/sizing-rule-a-20261223/`，种子 202612236。

顺序：`extract.sh`、`measure.py`、`slices.py`、两位读者、`classes.py`；`panel.py`、`bank.py`；`sizing_sim.py recheck`、`compare`；`side.py`。读数据后脚本若报错，只修到能按本文运行，逐条记在结果里；规则不改。

## 11. 局限（事先知道的）

- 日均暴露低于日内峰值，会漏掉只在日内超过上限的运行。封顶按日缩放，不是逐单重放；没有计入封顶后节省的调仓费用。
- 只用日线收盘价，日内爆仓看不到，上限的这项好处因此被低估。
- 规则只作用在已有源码上，不模拟作者因规则改写别的部分。
- 14 条线共享同一段行情；校准参数（15 个）多于读数（13 项）。
- 格子里假设整条线都用波动率缩放，效果比总体大得多，是压力测试。

## 12. 脚本

在仓库根目录、`PYTHONPATH` 含脚本目录与仓库根目录时运行。`euler_sim.py` 全文见 [Euler 第二次](euler-grid-rule-a-second-attempt-20261223.zh.md)第 12 节，哈希相同；`measure.py` 是那份的扩充版。

| 文件 | SHA-256 |
|---|---|
| `euler_sim.py` | `80ac5b18596ad35e3b8b079a4930962df709cf5367a4cbe94b71e00434944b60` |
| `extract.sh` | `fb607c4877e4f254e3fd009927a3745fbc4eedd06b46f2cb1f99588b1ab3f7ea` |
| `measure.py` | `fd3c8bc7b6ee32e5b64b08f579697996db86d863c475cf64fe55a99d8b363e59` |
| `capfx.py` | `704657b75db93dc77df46c3107c2ff229f635aaa6a4989c70e5739132d2e0e4a` |
| `slices.py` | `80bda9ae2d74aa36ffcbe092bcc9420840f3ae76efbeaf7eb69841f9ab72a9f5` |
| `classes.py` | `d19b94da931411d77b4adbdc13d6ef06620e3d094d945e48a314c9fd6108e67d` |
| `panel.py` | `d08663f95daba3649ffc11f18a0124e6ae736ce53782ad21d179da57b6faef37` |
| `bank.py` | `22c01363d176e37a57991e78d47a858feb8e4a002b1c8702f457879f27407cb6` |
| `sizing_sim.py` | `b6c588995ebb9facc6be29a4c03a2648760e30b4578ce57cc14c79a3560f241c` |
| `side.py` | `1cb3c3cca427e613150157d98b63b99cb26ad77bf2b59f9a00422b28b53b8a5b` |
| `smoke.py` | `18fad4deb782081ad05fd7621cd8cc06256133a0f214a1edac5c72ec0e7db95f` |
| `smokemeasure.py` | `14aefce290cc14330e237bf6c62daf24d125077b02d0e7968406d67f284e3f33` |

### extract.sh

```sh
#!/bin/zsh
# Read-only SELECTs from one ledger copy: extract.sh LEDGER_DIR GEN OUT_DIR
set -e
cd $1; G=$2; O=$3
q() { dolt sql -r csv -q "$2" > $O/$G.$1.csv }
W="t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed'"
q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end, l.created_at, (SELECT MIN(c.created_at) FROM line_close c WHERE c.line_id = l.line_id) AS closed_at FROM research_line l ORDER BY l.line_id"
q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256 AS c, t.research_registration_id AS reg, t.trade_start AS s, t.trade_end AS e, t.starting_balance AS bal, (SELECT COUNT(*) FROM trial_instrument i WHERE i.trial_id = t.trial_id) AS nsym FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE $W ORDER BY t.trial_id"
q ret "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return, rt.mean_gross_notional AS g FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE $W ORDER BY rt.trial_id, rt.ts_event_ns"
q cands "SELECT source_sha256 AS c, parent_source_sha256 AS parent, TO_BASE64(source) AS b64 FROM candidate"
```

### measure.py

[全文 155 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/sizing-constant-rule-a-experiment-20261223.zh.md?plain=1#L156-L310)

### capfx.py

[全文 33 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/sizing-constant-rule-a-experiment-20261223.zh.md?plain=1#L316-L348)

### slices.py

[全文 57 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/sizing-constant-rule-a-experiment-20261223.zh.md?plain=1#L354-L410)

### classes.py

```python
"""Two readers' classes -> W/data/running.json (either reader says R) and agreement: python classes.py W A.json B.json"""
import json, sys
W, a, b = sys.argv[1], *[json.load(open(p)) for p in sys.argv[2:4]]; runs = json.load(open(f"{W}/data/slices.json")); ids = sorted(set(runs.values()))
assert set(a) == set(b) == set(ids) and {*a.values(), *b.values()} <= {"R", "F", "N"}
po = sum(a[i] == b[i] for i in ids) / len(ids); pe = sum(sum(a[i] == k for i in ids) * sum(b[i] == k for i in ids) for k in "RFN") / len(ids) ** 2
json.dump({c: "R" in (a[s], b[s]) for c, s in runs.items()}, open(f"{W}/data/running.json", "w")); json.dump({c: a[s] == b[s] == "R" for c, s in runs.items()}, open(f"{W}/data/running_both.json", "w"))
print(json.dumps(dict(slices=len(ids), A={k: sum(v == k for v in a.values()) for k in "RFN"}, B={k: sum(v == k for v in b.values()) for k in "RFN"}, agreement=round(po, 3), kappa=round((po - pe) / (1 - pe), 3) if pe < 1 else None,
                      sources_either=sum("R" in (a[s], b[s]) for s in runs.values()), sources_both=sum(a[s] == b[s] == "R" for s in runs.values()))))
```

### panel.py

```python
"""The 12-13 script's own loader, saved: uv run --frozen python panel.py W   (repository root; market read-only)"""
import sys, importlib.util, numpy as np
sys.path.insert(0, "/tmp/placebo_exp"); sys.path.insert(0, ".")
sp = importlib.util.spec_from_file_location("cexp", "/tmp/dev_only_c_exp/run_experiment.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
s, ts, close = m.load_full_panel(); np.savez(f"{sys.argv[1]}/data/panel.npz", close=close, ts=ts, symbols=np.array(s)); print(close.shape)
```

### bank.py

[全文 62 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/sizing-constant-rule-a-experiment-20261223.zh.md?plain=1#L439-L500)

### sizing_sim.py

[全文 162 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/sizing-constant-rule-a-experiment-20261223.zh.md?plain=1#L506-L667)

### side.py

```python
"""Reported only: out-of-sample drawdown of each sizing change on the kept contracts' real path: python side.py W -> W/out/side.json"""
import sys, json, numpy as np, bank
W = sys.argv[1]; z = np.load(f"{W}/data/panel.npz"); close, ts = z["close"], z["ts"]; ret = np.zeros_like(close); ret[1:] = close[1:] / close[:-1] - 1; vol, keep = bank.alive(ret); v = np.maximum(vol, 1e-4); S = int(np.searchsorted(ts, 1727740800000)); res = {}
def mdd(w, r):
    q = (w * r).sum(1) - bank.FEE * np.abs(np.diff(w, axis=0, prepend=0)).sum(1); e = np.concatenate([[1], np.cumprod(np.maximum(1 + q[S:], 0))]); return float((1 - e / np.maximum.accumulate(e)).max())
for ch, (a, b) in bank.CHANGES.items():
    d = np.array([[mdd(bank.book(close, ret, v, [j], f, s, S, *q), ret[:, [j]]) for q in (a, b)] for j in np.flatnonzero(keep) for f in bank.FORMS for s in bank.SLEEVES])
    res[ch] = dict(cases=len(d), mean_before=d[:, 0].mean(), mean_after=d[:, 1].mean(), lower_after=float((d[:, 1] < d[:, 0] - 1e-6).mean()), higher_after=float((d[:, 1] > d[:, 0] + 1e-6).mean()))
json.dump(res, open(f"{W}/out/side.json", "w"), indent=1); print(json.dumps(res, indent=1))
```

## 13. 结果：三项改动都是 FAIL，不改

预注册提交 `ae435706ded8f8d7a87bfbbb66d0a555b27633c5`，推送后才读数据。之后第 1–12 节除状态行外没有改动，脚本与登记的哈希一致。

| 改动 | 判决 | 总体 ΔU [95%] | 总体 ΔP [95%] | ΔU 历史区间 | 总体不同的线 / 总线数 | 受影响的运行（线） | 不过的格子（144 个里） |
|---|---|---|---|---|---|---|---|
| **冻结** | **FAIL** | −0.0020 [−0.0023, −0.0017] | −0.0010 [−0.0012, −0.0008] | [−0.0074, +0.0017] | 27,625 / 1,504,272 | 81（7） | ΔU 27，ΔP 48 |
| **上限 1.5x** | **FAIL** | −0.0002 [−0.0003, −0.0000] | −0.0001 [−0.0002, −0.0001] | [−0.0010, +0.0006] | 7,778 / 1,504,272 | 46（5） | ΔU 0，ΔP 11 |
| **上限 2.0x** | **FAIL** | −0.0002 [−0.0002, −0.0001] | −0.0001 [−0.0002, −0.0001] | [−0.0006, +0.0001] | 3,208 / 1,504,272 | 16（2） | ΔU 0，ΔP 17 |

- 三项都不满足条款 1：总体 U 没有提高，δ = 0.02 的提高被排除，历史区间上端也都低于 δ；ΔP 估计为负。格子半宽最大 0.0035，都分辨得清。两组不同的线数都多于第 7 节所需。
- 现行组：冻结一项 U 0.2085、P 0.1546，上限两项 U 0.2092、P 0.1551；推荐率都是 24.0%，推荐中真实样本外夏普 ≤ 0 的线占 0.9%，新组几乎相同。

最差格：

| 改动 | ΔU 最差格 | ΔP 最差格 |
|---|---|---|
| 冻结 | −0.0935 [−0.0953, −0.0917]（优势 2、延续 0.3、波动 15%、c/σ²、10 合约、γ = 2） | −0.1807 [−0.1835, −0.1778]（优势 1、延续 0.3、波动 15%、c/σ²、10 合约、γ = 1） |
| 上限 1.5x | +0.0006 [+0.0000, +0.0011]（优势 0、延续 0.9、波动 15%、c/σ、10 合约、γ = 1） | −0.0688 [−0.0706, −0.0669]（优势 1、延续 0.3、波动 15%、c/σ、10 合约、γ = 0） |
| 上限 2.0x | +0.0002 [−0.0000, +0.0004]（优势 0、延续 0.9、波动 30%、c/σ、10 合约、γ = 2） | −0.0623 [−0.0644, −0.0602]（优势 1、延续 0.9、波动 15%、c/σ²、10 合约、γ = 0） |

### 13.1 校准与测量

- 重新抽取的账本：14 条线、531 个研究运行，13 项读数和线间相关与 Euler 第二次逐项相同。552 个向量里 **444 个**再次 13 项全中（要求 50）。没有暴露读数的运行 0%。
- 行情库：114 个合约剔除 31 个停价合约，**剩 83 个**；10 合约账户 8 个。开发期 1,006 天，样本外 791 天。
- **账本里的杠杆远低于上限。** 各线运行平均总杠杆的中位数在 0.01 到 0.73 之间。超过 1.5x 的 46 个运行里，超限的日子在各线平均只占开发期的 0.02%–3.6%。
- 源码归类：244 个不同切片，两位读者一致率 91.4%，kappa 0.81。任一读者归 R 的有 81 个源码，两人都归 R 的有 43 个。

### 13.2 怎样读这些结果

**冻结：现行流程本来就是冻结的。** 事后查全文：读者拿不准而归 R 的切片，缩放常数都写死在源码里；另外 38 个是按权益回撤减仓，不是重估常数。真正在线重估仓位系数的只有 2 个源码（凯利比例），也不是波动率常数。没有一个源码用扩张窗口重估 c。所以登记口径的 81 个高估了这条规则的作用范围：

| 总体 | 受影响的运行 | ΔU [95%] |
|---|---|---|
| 登记的主口径（任一读者 R） | 81 | −0.0020 [−0.0023, −0.0017] |
| 登记的报告项（两人都 R） | 43 | −0.0007 [−0.0009, −0.0005] |
| 事后：只算凯利的 2 个 | 2 | −0.0000 [−0.0001, +0.0001] |

若按"总体上两组相同"的例外条款判，仍然不过：48 格的 ΔP 下端低于 −δ。格子里的损失集中在 10 合约账户，c/σ² 时最大（样本外真实夏普之比 0.95–0.96）。可能的原因是冻结后波动下降的合约权重一直上升，账户变得集中；这一点没有单独验证。单合约账户用 c/σ² 时冻结反而略好，ΔU 最高 +0.034。

**上限：没害处，但在这份账本里几乎没有可作用的对象。**

- 格子里 ΔU 没有一格为负，最高 +0.28（1.5x）、+0.14（2.0x）。好处来自少爆仓（单合约，样本外爆仓概率约 5%–6% 降到 3%）和 c/σ² 的极端仓位被削平。
- 格子里全部 ΔP 失败都在优势恰好为 1 的格子。那里许多候选的真实夏普正好等于 P 的门槛 1，比值 0.999 就足以翻过去。**事后**把优势改为 0.8 和 1.2 重跑 96 格（每格 30,000 条线），两档上限都是 0 格越线。同样的检查下冻结仍有 20 格越线，所以冻结的失败不是门槛造成的。
- 因此决定上限 FAIL 的是总体条款 1，而总体的负号几乎全来自一条线（v05 `15m-vol-breakout`，每线 −0.0022）。历史区间含 0：可靠的结论是"没有 δ 大小的提高"，不是"上限有害"。

**回撤（只报告）**：83 个存续合约的真实路径，332 个案例。冻结比扩张回撤低的占 87.0%（平均 80.9% 对 82.4%）；上限 1.5x 比 3x 低的占 84.3%（78.1% 对 80.9%）；2.0x 为 63.9%（79.9%）。12-13 的回撤方向再次出现，但冻结在 U 和 P 上是损失。回撤好不等于规则 A 的目标好。

### 13.3 对预测的核对

- 说中：真正滚动重估 c 的源码为 0；冻结 |ΔU| < 0.003 且 c/σ² 有损失；上限总体 |ΔU| < 0.01；多数向量留下。
- 没说中：以为 γ = 0 的单合约格子里上限会让 U 损失超过 δ，实际没有一格 ΔU 为负。

### 13.4 局限与下一步

- 第 11 节的局限都在。格子依赖"开发期平均总杠杆 1"，账本各线都低于它，所以格子里的好处不能搬到现有的线上。
- 格子里优势恰好等于 P 的门槛 1 是我沿用旧格子时没有想到的设计缺陷，以后的格子应避开它。
- **冻结**：障碍是没有对象，且在多合约账户里有实测损失。除非出现真的重估 c 的线，不建议再试。
- **上限**：障碍是现有线的杠杆太低。下一条路线：等账本里有平均总杠杆接近 1、经常超过 1.5x 的线，再用同一套脚本重测；或者把规则缩小为"按 c/σ² 缩放或单合约账户时设上限"，另行预注册，用优势不等于 1 的格子，并先在 `ledger temp` 上对真实源码做成对回放，核实日内爆仓这一项。
- 执行中没有改脚本。三项比较分成三个进程跑（`one.py`，种子不依赖顺序）。

原始输出：`/tmp/sizing-rule-a-20261223/`：`run_frozen/out`、`run_cap1.5/out`、`run_cap2.0/out`（`compare.json`、逐线 `population_*.npz`），`out/`（`recheck.json`、`vectors.npz`、`bank.npz`、`side.json`、`more_*.json`），`slices/`、`A.json`、`B.json`（归类），`scripts/`。事后脚本 `more.py`、`lookup.py` 也在那里。临时目录会被清理，登记的脚本全文在第 12 节。
