# 跨谱系取样与"大胆想法"指令，第三次尝试：带上限的规则 A 校准模拟，预注册（2026-12-23）

状态：**INCONCLUSIVE，不改**。加上限后拟合好了很多，但仍没达到预注册的校准条件，两个部件没有比较，结果见第 10 节。第 1–9 节是预注册，拟合前写定并推送（提交 20fe4da798b2fab6b381218d0f13a599787d8204）。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Cross-lineage inspiration sampling; 'bold idea' directive"一行、[#5160](https://github.com/qOeOp/trade/issues/5160)。前两次：[代理校准门](cross-lineage-bold-idea-experiment-20261223.zh.md)、[没有上限的模拟](cross-lineage-bold-idea-second-attempt-20261223.zh.md)，都是 INCONCLUSIVE。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话：「启动」（2026-12-23，由协调会话转述，指这次尝试）；「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」（2026-12-23）。

## 1. 先说清楚：这次很可能仍然不定

运行前在合成账本上量过（第 6 节）：**模型一旦灵活到能拟合账本，14 条线就几乎定不住 ΔU。** 历史区间宽约 0.20–0.25，而 δ 是 0.02。真实 ΔU 为 0 时 FAIL 0/30，为 δ 时 PASS 1/30。

派发时的预期是"可能得出 FAIL，很难 PASS"，依据是第二次尝试的功效表。那张表用的是较简单的模型，已被账本否定；换成带上限的模型后，FAIL 也很难得出。

仍然运行，为了回答两件事：带上限后模拟器能不能校准；能校准时，现有账本把 ΔU 限定在多宽的范围。这决定模拟这条路要不要继续。能够确认的设计写在第 8 节，这次不做。

## 2. 已经看过什么

- **第一次**：全部读数见其文档。R +0.071 [+0.016, +0.140]，G +0.033，留出期 H −0.030；不控制次序的 R +0.210。
- **第二次，校准**：400 个向量接受 0 个。24 个校准统计量在账本上的值全部看过，主要的有：起点开发期夏普均值 −1.577、标准差 1.595；最好开发期夏普均值 1.831、标准差 0.489（那个模型给 1.970）；最好者留出期标准差 0.834；NOVEL 与 REWORK 前 8 个里的提高比例 0.610、0.571，之后 0.359、0.216；开发期差值 10/50/90% 分位 NOVEL −0.477、0.012、0.918，REWORK −0.463、−0.010、0.170；留出期差值中位 0.006、0.000；斜率 0.395；同职责跨线相关 0.054；有候选过门槛的线 3 条。
- **第二次，事后只看拟合**：加一项"提高随水平接近上限而缩小"，**100 个向量里 23 个**通过联合检验；剩下的偏差主要是 REWORK 的 90% 分位（模拟 0.401）和最好值的线间标准差（模拟 0.759）。
- **第二次，合成账本**：真实 ΔU 为 0 时，只看规则 A 的蒙特卡洛区间会让 **30 次里 6 次**误通过，因此加了历史区间。
- **没有看过**：任何在真实账本上校准出的 ΔU 或 ΔP；下文这个模型对账本的拟合。

模型的改动来自这些读数，所以"能拟合"本身不算证据。通过规则、δ、接受条件都与第二次相同，没有挪到任何已见数字旁边。

## 3. 模型的改动，与各自回答的障碍

其余部分、两个部件（D 指令、S 取样）、照做率 c ∈ {0.25, 0.5, 1} 三档都要一致，全部照第二次文档的第 4、5 节。

| 看到的障碍 | 改动 | 新参数与范围 |
|---|---|---|
| 起点相差很远，最好值却几乎一样 | 每条线有一个开发期夏普上限 N(ceil, s_c²)。每个提议另外赢得"上限 − 父版本水平"的一个随机比例，均值为 g；超过上限后为 0。多数时候赢得很少，偶尔很多 | ceil [−1, 3]，s_c [0, 1] |
| NOVEL 和 REWORK 赢得的比例可能不同，这正是要判的东西 | 两类各一个 g，范围相同 | g_n、g_r [0, 0.9] |
| 修好一个坏起点，样本外可能同样修好 | 这部分提高留到样本外的比例单列 | λ_h [0, 1] |
| 两类差值的中位都约为 0，REWORK 的 90% 分位很小 | 一部分提议几乎不改变策略：效果乘 0.1，与父版本误差相关 0.995 | q_n、q_r [0, 0.9] |
| 起点离散度超出原来的范围 | 放宽 | s [0, 3]，m [−3, 1.5] |

上限下限按量纲取，新的两类参数范围相同，先验不偏向任何一类。共 23 个自由参数、24 个统计量，所以拟合得好不奇怪；参数定不住的部分会如实变成更宽的历史区间。

## 4. 校准（不放宽）

- 目标、似然、仿真器加精确重新加权、联合检验都与第二次相同。5 个种子 51601–51605，各 1,000 次精确计算，共取 400 个向量。
- 有效样本 ≥ 200；不足时计算次数加到 4 倍一次。
- 每个向量联合检验 p ≥ 0.05 才接受，**至少接受 200 个（50%）**。
- 不满足 → **INCONCLUSIVE**，不比较，也不算 ΔU，不再换模型。
- 核对：`fitonly.py` 不用仿真器再拟合一遍，只看拟合，不进判定。

## 5. 判定（与第二次相同，δ = 0.02）

- **条件 1**：总体 ΔU 的 95% 蒙特卡洛区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。
- **条件 2**：18 格（起点真实夏普 {0, 1, 2} × 留到样本外的比例 {1, 0.6, 0.3} × 年化波动 {20%, 50%}）里 ΔU、ΔP 下端都 ≥ −δ。
- **历史区间**：各接受向量间的 2.5%–97.5% 分位。

| 判定 | 条件 |
|---|---|
| **PASS** | 条件 1、2 都满足，且 ΔU 历史区间下端 > 0 |
| **FAIL** | 条件 1 或 2 不满足，并且：ΔU 历史区间上端 < δ，或总体、某格的 ΔU 或 ΔP 历史区间上端 < −δ |
| **INCONCLUSIVE** | 其他 |

三档照做率结论相同才算部件的结论，否则 INCONCLUSIVE。

## 6. 功效（运行前，合成账本）

结构取第二次量到的数字；世界由手工设定的参数加解出的 μ_n 得到，没有拟合账本。每次走完整套流程，判定每次用 100 个向量。

| D 的真实 ΔU（c = 1） | 次数 | 通过校准条件 | D：PASS / FAIL / 不定 | S：PASS / FAIL / 不定 | 只看蒙特卡洛区间时 D 会过 | D（c = 1）历史区间宽度中位 |
|---|---|---|---|---|---|---|
| −0.02 | 15 | 14 | 0 / 1 / 14 | 0 / 1 / 14 | 0 | 0.189 |
| 0 | 30 | 30 | 0 / 0 / 30 | 0 / 0 / 30 | 3 | 0.200 |
| 0.02（= δ） | 30 | 30 | 1 / 0 / 29 | 1 / 0 / 29 | 13 | 0.252 |
| 0.06 | 15 | 14 | 0 / 0 / 15 | 0 / 0 / 15 | 10 | 0.309 |

- **校准条件不挡真模型**：90 次里 88 次通过。所以真实账本若不通过，说明模型仍然不对。
- **PASS 与 FAIL 的功效都远低于 80%。** 误判也很少：90 次里只有 1 个 FAIL，在真有损失的世界里。
- 靠这个模型在历史上得出结论需要多少条线：历史区间宽约 0.25，要缩到约 0.04 才能分清 0 与 δ，按宽度随 1/√n 缩小粗算约 **550 条线**。现有 14 条。这个数是外推，没有模拟。

## 7. 预测（运行前写下）

- 校准能否通过，五五开：上限一项方向对，但最好值的线间标准差 0.489 比抽样误差还小，仍可能拟合不到。
- 若能校准：D、S 都 INCONCLUSIVE，历史区间含 0 且宽于 0.1；S 的估计高于 D。

## 8. 能够确认的设计（不在本次运行，供所有者决定）

**把两组提议真的回放。** 同一时刻的证据包，模型在有与没有这条规则时各提一个改动，分别写成代码，在 `ledger temp` 上回放开发期与留出期，比较留出期夏普。没有代理，没有次序混淆，照做率也直接量到。

| 项 | 估计 |
|---|---|
| 样本 | 认出每个提议 **0.20** 的留出期夏普差，80% 功效：约 **154 对**；认出 0.10 约 614 对。用第二次量到的离散度（0.818、0.335），假设两组误差独立、各对独立 |
| 聚类 | 只有 14 条线，每线约 11 对。线内相关 0.05 时要乘约 1.5，即约 230 对 |
| 回放 | 154 对 × 2 组 × 2 段 = 616 次 |
| 机器时间 | 账本里"建试验到存运行"的中位数（含排队）：v0.4 0.8 分钟，v0.5 1.5，v0.6 54，v0.7 59，v0.8 82。按现有案例的比例约一半落在慢的几代：串行约 **380 小时**。只用 v0.4、v0.5 约 13 小时，但只剩 6 条线，且都是单合约类 |
| Agent 工作 | 308 份策略源码要写、要过检查。没有量过；这是主要成本，比前几次只答文字的实验（360–444 次调用，约 13–26 美元）高得多 |
| 仍要先定 | 规则 A 的 δ 是每条线推荐的 U，不是每个提议的夏普。换算办法要在那次预注册里写定 |

建议的次序：先在 v0.4、v0.5 上做一个 20 对的预备，只量写码失败率、每对成本和离散度，再决定要不要全做。

## 9. 数据、执行与冻结的文件

- 真实账本的输入是第二次尝试算出的 24 个统计量与结构常数 `out/real.npz`（来自公开 DoltHub 与归档副本的只读导出，见其文档第 9 节）。不再读账本，不碰现行账本，不读凭据，不调用模型。
- 工作目录 `/tmp/bold3-5160-20261223/`，在 `scripts/` 下：`main.py ../out/real.npz ../out/result.npz`；`fitonly.py ../out/real.npz`。
- 预注册前 `main.py` 只在合成账本上跑过一遍（真实 ΔU 0.02：接受 395/400，两个部件都 INCONCLUSIVE）。
- 脚本若报错，只修到能按本文运行，逐条记在结果里；规则不改。

| 文件 | sha256 |
|---|---|
| `sim.py` | `a3732bfabde002d7227b965fceb7ad54d8c6a033d1eddf25e5b02fe20d859766` |
| `fit.py` | `78959705a89089480bd3e6803f1a376e145822cacf2d4f693abc63234dc6cf79` |
| `judge.py` | `83e0e50aac6f47ce1464680d76d4110d25f5eff390d7b14dafc9949f688a7fd7` |
| `main.py` | `ca294d0fd9b13ff71ac20849bfdef0d3a622f36ada36983cb76e33c615511911` |
| `power.py` | `0052f88889cef9e24dba960ba23955804cdbfda1456feda5b71ae47c2c105656` |
| `fitonly.py` | `87a746e22d3fbd45e9abfc8459b344c5d0b727707165381f9c5098d85f33137e` |
| `bank.py` | `ad1e4dbd4dc269b3062263e6948e8feee15c68c077d1b2d38a3732fff9030978` |
| `scan.py` | `7351b21e870dd0ec46461f2086a844394b174dc5e1bdf7ac485c8f1bd63d6c34` |
| `worlds.py` | `104b6a3afe29bb7dd9960043a37d8fc2d85022b20e836d957953d108dbb87c60` |
| `worlds.json` | `34ef288ea3183e27b6c17d66ce2a2e0df3128a85e2358b30e4bddab27ee51d2f` |
| `solve_worlds.py` | `1443d6a05c1e387ce4af136f61e0a8c452d3a88df1776f75d09c91695caa3fb3` |
| `synth.py` | `9703dfe97d9dc82a38f43820381f97280a7618a16398d1313e81a60bc0f2f9d7` |
| `tab.py` | `1f7725bd69710456cac2920fa50ae0f4624b2dd7e921bc746b9119e46ba9af63` |
| `run.sh` | `361aff773dcdf122245aa98edbc9c49701f6fd434055ac52c23b86c8844a8436` |
| `jobs.sh` | `0438811f16ce8a2580a12d42ea7ecf9c2ea1b9d47f757d8ef13b927e5006bb3f` |
| `out/real.npz` | `8fc31e1b50a2a94dc7256894c9e7054df7712853b0dbba331a161e3471da5097` |

`judge.py` 与第二次文档附的全文相同；`sim.py`、`fit.py`、`main.py`、`power.py` 只有本文写明的改动。`sim.py` 全文附后。

## 10. 结果：INCONCLUSIVE，不改

第 1–9 节是预注册，拟合前提交并推送（`20fe4da798b2fab6b381218d0f13a599787d8204`），之后除开头状态行外没有改动。冻结的脚本也没有改动。

**接受的向量不到一半，按第 4 节停下，没有比较两个部件，没有算出任何 ΔU 或 ΔP。**

| 校准条件 | 要求 | 实际 |
|---|---|---|
| 有效样本 | ≥ 200 | 1,454（共 5,000 次精确计算） |
| 接受的向量 | ≥ 200 / 400 | **132 / 400（33%）**；联合检验 p 的中位 0.032 |

样本仍是 382 个提议、14 条线（NOVEL 116，REWORK 266）。

### 上限有用，但还不够

第二次的模型接受 0%，事后那版 23%，这次 33%。起点、提高比例、留出期与斜率大多对上了。剩下的主要偏差：

| 统计量 | 账本 | 模拟均值 | 单个账本的标准差 |
|---|---|---|---|
| 最好开发期夏普，线间标准差 | **0.489** | 1.106 | 0.285 |
| NOVEL 开发期差值中位 | 0.012 | 0.087 | 0.030 |
| NOVEL 留出期差值中位 | 0.006 | 0.068 | 0.031 |
| NOVEL 开发期差值 90% 分位 | 0.918 | 1.490 | 0.416 |
| REWORK 前 8 个里的提高比例 | 0.571 | 0.454 | 0.093 |

一个没有检验过的解释：这些线当时有收益目标，做到差不多就停。停线取决于已达到的水平，最好值就会挤在一起。模型把每条线的提议数当作固定的，看不到这一点。

### 核对的结果不一致，如实写明

`fitonly.py` 不用仿真器，100 个向量里 **58 个** p ≥ 0.05，高于 50%；各链为 45%–80%。

- 判定仍按正式运行。预注册写明这项核对不进判定，看到结果后换用它，就是事后改规则。
- 两者都不够稳：核对的 5 条链没有收敛（R-hat 最大 1.33）；正式运行靠仿真器，权重又有截断，也可能偏离精确后验。所以准确的说法是**拟合处在边缘**，不是明确失败。
- **换用它也多半不改变结论。** 第 6 节里真正来自这个模型的账本，真实 ΔU 为 0 和为 δ 时，60 次里 59 次不定。

### 与预测对照

- 校准五五开：没通过，但接近。
- 两个部件 INCONCLUSIVE：相符，原因是校准，不是历史区间。

### 限制

- 不说明这两条规则有用或没用。
- 功效与"约 550 条线"以这个模型成立为前提，只是粗略参考。

### 剩下的障碍与下一条路线

- **障碍不是模型还差一项，而是历史账本的信息量。** 模型太简单就拟合不了，灵活到接近能拟合时，14 条线又定不住 ΔU。继续加项（例如停线规则）可能让校准通过，但按第 6 节仍然几乎得不出 PASS 或 FAIL。所以不建议再做第四次模拟。
- **下一条路线是第 8 节的成对回放**，先做 20 对预备，量写码失败率、每对成本和离散度。是否做由所有者决定。

### 执行

没有再读账本，没有碰现行账本，没有读凭据，没有调用模型。全部脚本与输出在 `/tmp/bold3-5160-20261223/`：`out/main.txt`（正式运行）、`out/fitonly.txt`（核对）、`out/power_*.txt`。

<details>
<summary>sim.py</summary>

```python
"""Rule A simulation of two proposal rules: D (bold directive) and S (cross-lineage sampling). The model only; reads nothing."""
import math
import numpy as np
from numba import njit
ND, KM, TM = 27, 5, 80
SE_H, SE_V = math.sqrt(365 / 730), 1.0
NAMES = ["m", "s", "mu_n", "tau_n", "mu_r", "tau_r", "beta", "rho_x", "r_n", "r_r", "lam_n", "lam_r", "D", "s_w", "rho_m", "eps",
         "g_n", "g_r", "ceil", "s_c", "lam_h", "q_n", "q_r"]
LO = np.array([-3.0, 0.0, -1.0, 0.0, -1.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, -0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
HI = np.array([1.5, 3.0, 0.5, 1.2, 0.5, 1.2, 0.5, 1.0, 1.0, 1.0, 1.0, 1.0, 1.5, 1.0, 1.0, 0.10, 0.9, 0.9, 3.0, 1.0, 1.0, 0.9, 0.9])
STATS = ["raise N early", "raise N late", "raise R early", "raise R late", "dN q10", "dN q50", "dN q90", "dR q10", "dR q50", "dR q90",
         "hN median", "hN q90-q10", "hR median", "hR q90-q10", "slope h on d", "start mean", "start sd", "best mean", "best sd",
         "hold of best mean", "hold of best sd", "same-duty correlation", "dN median late-early", "lines with a pass"]
NS = len(STATS)


@njit(cache=True)
def ppf(p):                                   # Acklam's normal quantile
    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00)
    if p > 0.97575: return -ppf(1 - p)
    if p < 0.02425:
        q = math.sqrt(-2 * math.log(p)); return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5; r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


@njit(cache=True)
def sr0(n, var):                              # report.measures.deflated_sharpe_of's floor; DSR >= 0.5 iff Sharpe >= floor
    if n <= 1: return 0.0
    g = 0.5772156649015329
    return max(0.0, math.sqrt(var) * ((1 - g) * ppf(1 - 1 / n) + g * ppf(1 - 1 / (n * math.e))))


@njit(cache=True)
def line(th, T, sed, pi, ncum, kcum, psi, arm, c, z0, eps0, dut, u, zs, sc, ze, zo, v, w, o, lab, par, dty, decay_w):
    """One line. Fills v, w (true), o (readings dev/holdout/veto), lab (true type), par, dty (first untouched duty changed, else -1)."""
    mu_n, tau_n, mu_r, tau_r, beta, rho_x, r_n, r_r, lam_n, lam_r = th[2], th[3], th[4], th[5], th[6], th[7], th[8], th[9], th[10], th[11]
    se = (sed, SE_H, SE_V); e = np.empty((T + 1, 3)); touched = np.zeros(ND, np.bool_); left = ND
    v[0] = th[0] + th[1] * z0[0]; w[0] = decay_w * v[0] - th[12] + th[13] * z0[1]
    for j in range(3): e[0, j] = eps0[j]; o[0, j] = (v[0] if j == 0 else w[0]) + se[j] * e[0, j]
    top_v = th[18] + th[19] * z0[2]           # this line's ceiling: gains shrink as the parent nears it
    best = 0; a, b = math.sqrt(rho_x), math.sqrt(1 - rho_x); h = math.sqrt(0.5)
    for t in range(1, T + 1):
        base = u[t, 0] < pi[t] and left > 0; push = arm > 0 and left > 0 and u[t, 1] < c
        novel = base or push; n = 0; eff = 0.0; rk = 0.0; dty[t] = -1
        if novel and arm == 2 and push:       # S: the better-looking of two untouched duties seen in other lines
            i1 = int(u[t, 3] * left); i2 = int(u[t, 4] * (left - 1)) if left > 1 else 0
            if left > 1 and i2 >= i1: i2 += 1
            got = -1; top = -1e9; q = 0
            for i in range(ND):
                if touched[i]: continue
                if q == i1 or q == i2:
                    seen = tau_n * (a * dut[i, 0] + b * dut[i, 2]) + sed * math.sqrt(2 * (1 - r_n)) * dut[i, 3]
                    if seen > top: top = seen; got = i
                q += 1
            touched[got] = True; left -= 1; n = 1; dty[t] = got
            eff = a * dut[got, 0] + b * dut[got, 1]; rk = beta * (got / (ND - 1) - 0.5)
        elif novel:                           # the author's own order of untouched duties
            want = 1
            while want < 4 and u[t, 2] > ncum[want - 1]: want += 1
            for i in range(ND):
                if touched[i]: continue
                touched[i] = True; left -= 1; n += 1; eff += a * dut[i, 0] + b * dut[i, 1]; rk += beta * (i / (ND - 1) - 0.5)
                if n == 1: dty[t] = i
                if n == want or left == 0: break
            eff /= math.sqrt(n); rk /= n
        p = best if u[t, 5] < psi else int(u[t, 6] * t)
        k = 1
        while k < KM and u[t, 7] > kcum[k - 1]: k += 1
        r = r_n if novel else r_r; small = u[t, 9] < (th[21] if novel else th[22]); g = th[16] if novel else th[17]
        if small: r = 0.995                   # a change that hardly touches the strategy
        head = max(0.0, top_v - v[p]); up = head * u[t, 8] ** ((1 - g) / g) if g > 0.001 else 0.0     # share of the headroom won: Beta with mean g
        if small: up *= 0.1
        rr = math.sqrt(1 - r * r); o[t, 0] = -1e9
        for i in range(k):
            if novel: d = mu_n + rk + tau_n * sc[t] * (h * eff + h * zs[t, i + 1]); lam = lam_n
            else: d = mu_r + tau_r * sc[t] * (h * zs[t, 0] + h * zs[t, i + 1]); lam = lam_r
            if small: d *= 0.1
            e0 = r * e[p, 0] + rr * ze[t, i]; x = v[p] + d + up + sed * e0
            if x > o[t, 0]:
                o[t, 0] = x; v[t] = v[p] + d + up; w[t] = w[p] + lam * d + th[20] * up; e[t, 0] = e0
        for j in range(1, 3): e[t, j] = r * e[p, j] + rr * zo[t, j]; o[t, j] = w[t] + se[j] * e[t, j]
        lab[t] = novel; par[t] = p
        if o[t, 0] > o[best, 0]: best = t


@njit(cache=True)
def draw(T):
    z0 = np.random.standard_normal(3); dut = np.random.standard_normal((ND, 4)); u = np.random.random((T + 1, 10))
    zs = np.random.standard_normal((T + 1, KM + 1)); ze = np.random.standard_normal((T + 1, KM)); zo = np.random.standard_normal((T + 1, 3))
    sc = np.empty(T + 1)
    for t in range(T + 1): sc[t] = math.sqrt(0.5) / math.sqrt(np.random.gamma(2.0, 2.0) / 4)      # Student t4, unit variance
    return z0, dut, u, zs, ze, zo, sc


@njit(cache=True)
def recommend(T, o, w, h_dev, veto):
    m = 0.0
    for t in range(T + 1): m += o[t, 1]
    m /= T + 1; s = 0.0
    for t in range(T + 1): s += (o[t, 1] - m) ** 2
    h = sr0(T + 1, s / T); got = -1
    for t in range(T + 1):
        if o[t, 0] >= h_dev and o[t, 1] >= h and o[t, 2] >= veto and (got < 0 or o[t, 0] > o[got, 0]): got = t
    return got


@njit(cache=True)
def q(x, n, p):
    if n < 3: return np.nan
    y = np.sort(x[:n]); k = p * (n - 1); i = int(k); return y[i] if i + 1 >= n else y[i] + (k - i) * (y[i + 1] - y[i])


@njit(cache=True)
def summary(nl, ln, rk, lab, d, up, hd, duty, start, best, hbest, npass):
    """The calibration statistics of one ledger; the same function reads the real and the simulated ledger. nan = absent."""
    N = len(ln); s = np.full(NS, np.nan); buf = np.empty(N)
    for lb in range(2):
        for late in range(2):
            a = 0; b = 0.0
            for i in range(N):
                if lab[i] == 1 - lb and (rk[i] > 8) == (late == 1): a += 1; b += up[i]
            if a: s[2 * lb + late] = b / a
        a = 0
        for i in range(N):
            if lab[i] == 1 - lb and not np.isnan(d[i]): buf[a] = d[i]; a += 1
        for j, p in enumerate((0.1, 0.5, 0.9)): s[4 + 3 * lb + j] = q(buf, a, p)
        a = 0
        for i in range(N):
            if lab[i] == 1 - lb and not np.isnan(hd[i]): buf[a] = hd[i]; a += 1
        s[10 + 2 * lb] = q(buf, a, 0.5); s[11 + 2 * lb] = q(buf, a, 0.9) - q(buf, a, 0.1)
    n = 0; sx = sy = sxx = sxy = 0.0
    for i in range(N):
        if np.isnan(d[i]) or np.isnan(hd[i]): continue
        x = min(1.5, max(-1.5, d[i])); y = min(1.5, max(-1.5, hd[i])); n += 1; sx += x; sy += y; sxx += x * x; sxy += x * y
    if n > 2 and sxx - sx * sx / n > 0: s[14] = (sxy - sx * sy / n) / (sxx - sx * sx / n)
    for j, v in ((15, start), (17, best), (19, hbest)):
        g = v[~np.isnan(v)]
        if len(g) > 1: s[j] = g.mean(); s[j + 1] = math.sqrt(((g - g.mean()) ** 2).sum() / (len(g) - 1))
    n = 0; m = 0.0; vv = 0.0
    for i in range(N):
        if duty[i] >= 0 and not np.isnan(d[i]): n += 1; x = min(1.5, max(-1.5, d[i])); m += x; vv += x * x
    if n > 2:
        m /= n; vv = vv / n - m * m; S = np.zeros(ND); S2 = np.zeros(ND); C = np.zeros(ND)
        for i in range(N):
            if duty[i] >= 0 and not np.isnan(d[i]): x = min(1.5, max(-1.5, d[i])) - m; S[duty[i]] += x; S2[duty[i]] += x * x; C[duty[i]] += 1
        den = (C * C - C).sum()
        if den > 0 and vv > 0: s[21] = (S * S - S2).sum() / den / vv
    a = 0
    for i in range(N):
        if lab[i] == 1 and rk[i] <= 8 and not np.isnan(d[i]): buf[a] = d[i]; a += 1
    e = q(buf, a, 0.5); a = 0
    for i in range(N):
        if lab[i] == 1 and rk[i] > 8 and not np.isnan(d[i]): buf[a] = d[i]; a += 1
    s[22] = q(buf, a, 0.5) - e; s[23] = npass
    return s


@njit(cache=True)
def truepi(pobs, eps):
    out = np.empty(TM + 1)
    for t in range(TM + 1):
        j = 0 if t <= 4 else 1 if t <= 8 else 2 if t <= 16 else 3
        out[t] = min(1.0, max(0.0, (pobs[j] - eps) / (1 - 2 * eps)))
    return out


@njit(cache=True)
def pool(R, seed, Ts):
    """The random numbers of R simulated ledgers, drawn once and shared by every parameter vector."""
    np.random.seed(seed); L = len(Ts); n = R * L; m = Ts.max() + 1
    z0 = np.empty((n, 3)); dut = np.empty((n, ND, 4)); u = np.empty((n, m, 10)); zs = np.empty((n, m, KM + 1)); ze = np.empty((n, m, KM)); zo = np.empty((n, m, 3)); sc = np.empty((n, m))
    perm = np.empty((n, ND), np.int64); M = np.empty((n, 3)); el = np.empty((n, 3)); uh = np.empty((n, m, 2))
    for r in range(R):
        shared = np.random.standard_normal(ND); mk = np.random.standard_normal(3)
        for l in range(L):
            i = r * L + l; z0[i], dut[i], u[i], zs[i], ze[i], zo[i], sc[i] = draw(m - 1)
            perm[i] = np.random.permutation(ND); M[i] = mk; el[i] = np.random.standard_normal(3); uh[i] = np.random.random((m, 2))
            for k in range(ND): dut[i, k, 0] = shared[perm[i, k]]
    return z0, dut, u, zs, ze, zo, sc, perm, M, el, uh


@njit(cache=True)
def ledgers(th, R, Z, Ts, seds, hcov, pobs, ncum, kcum, psi, h_dev):
    """R simulated ledgers under the current process: their calibration statistics. Z = pool(R, seed, Ts)."""
    z0, dut, u, zs, ze, zo, sc, perm, M, el, uh = Z
    L = len(Ts); N = Ts.sum(); out = np.empty((R, NS)); pi = truepi(pobs, th[15]); rm = th[14]
    v = np.empty(TM + 1); w = np.empty(TM + 1); o = np.empty((TM + 1, 3)); lab = np.empty(TM + 1, np.int64); par = np.empty(TM + 1, np.int64); dty = np.empty(TM + 1, np.int64)
    ln = np.empty(N, np.int64); rk = np.empty(N, np.int64); lb = np.empty(N, np.int64); d = np.empty(N); up = np.empty(N); hd = np.empty(N); du = np.empty(N, np.int64)
    st = np.empty(L); be = np.empty(L); hb = np.empty(L)
    for r in range(R):
        hd[:] = np.nan; du[:] = -1; hb[:] = np.nan; npass = 0; i = 0
        for l in range(L):
            T = Ts[l]; g = r * L + l; e0 = math.sqrt(rm) * M[g] + math.sqrt(1 - rm) * el[g]
            line(th, T, seds[l], pi, ncum, kcum, psi, 0, 0.0, z0[g], e0, dut[g], u[g], zs[g], sc[g], ze[g], zo[g], v, w, o, lab, par, dty, 1.0)
            has = uh[g, :, 0] < hcov[l]; has[0] = hcov[l] > 0; mx = o[0, 0]; bh = -1; n = 0; m = 0.0; m2 = 0.0
            for t in range(T + 1):
                if has[t]:
                    n += 1; m += o[t, 1]; m2 += o[t, 1] ** 2
                    if bh < 0 or o[t, 0] > o[bh, 0]: bh = t
            if n > 1:
                h = sr0(n, max(0.0, (m2 - m * m / n) / (n - 1))); ok = False
                for t in range(T + 1): ok = ok or (has[t] and o[t, 0] >= h_dev and o[t, 1] >= h)
                npass += ok; hb[l] = o[bh, 1]
            for t in range(1, T + 1):
                ln[i] = l; rk[i] = t; lb[i] = 1 - lab[t] if uh[g, t, 1] < th[15] else lab[t]; d[i] = o[t, 0] - o[par[t], 0]; up[i] = o[t, 0] > mx; mx = max(mx, o[t, 0])
                if has[t] and has[par[t]]: hd[i] = o[t, 1] - o[par[t], 1]
                if dty[t] >= 0 and lb[i] == 1: du[i] = perm[g, dty[t]]
                i += 1
            st[l] = o[0, 0]; be[l] = mx
        out[r] = summary(L, ln, rk, lb, d, up, hd, du, st, be, hb, float(npass))
    return out


@njit(cache=True)
def compare(th, nl, seed, Ts, sed, pobs, ncum, kcum, psi, h_dev, vol, cs, edge, decay):
    """nl lines, every arm on the same random numbers: (current; D and S at each c) x (U, P, recommended, noise recommended,
    out-of-sample Sharpe <= 0 recommended). edge = nan: the calibrated population; else a cell with that starting Sharpe."""
    np.random.seed(seed); A = 1 + 2 * len(cs); out = np.zeros((nl, A, 5)); th = th.copy(); kd = 1.0
    if not np.isnan(edge):
        th[0] = edge; th[1] = 0.0; th[12] = 0.0; th[13] = 0.0; th[10] = th[11] = th[20] = kd = decay
        if edge == 0: th[2] = th[3] = th[4] = th[5] = th[6] = th[16] = th[17] = 0.0
    pi = truepi(pobs, th[15]); v = np.empty(TM + 1); w = np.empty(TM + 1); o = np.empty((TM + 1, 3)); lab = np.empty(TM + 1, np.int64); par = np.empty(TM + 1, np.int64); dty = np.empty(TM + 1, np.int64)
    nov = np.zeros(A); tot = 0
    for i in range(nl):
        T = Ts[i % len(Ts)]; z0, dut, u, zs, ze, zo, sc = draw(T); e0 = np.random.standard_normal(3); tot += T
        for a in range(A):
            arm = 0 if a == 0 else 1 if a <= len(cs) else 2; c = 0.0 if a == 0 else cs[(a - 1) % len(cs)]
            line(th, T, sed, pi, ncum, kcum, psi, arm, c, z0, e0, dut, u, zs, sc, ze, zo, v, w, o, lab, par, dty, kd)
            for t in range(1, T + 1): nov[a] += lab[t]
            g = recommend(T, o, w, h_dev, vol / 2)       # compound annual return >= 0 iff Sharpe >= vol/2
            if g >= 0:
                out[i, a, 0] = w[g] - 0.5; out[i, a, 1] = w[g] >= 1; out[i, a, 2] = 1; out[i, a, 3] = w[g] == 0; out[i, a, 4] = w[g] <= 0
    return out, nov / tot
```

</details>

