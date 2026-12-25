# 规则 A 的修订草案：把校准的不确定性算进去（2026-12-25）

状态：**草案，待所有者批准**（M 类）。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)。所有者 2026-12-25 被问「规则 A 的修订提案：起草，还是先不动？」，答：「起草」。这批准的是起草，不是改动。规则正文只在 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)。

## 依据

[误判率模拟](rule-a-false-pass-simulation-20261225.zh.md)（下称"模拟"）和它的[独立审查](https://github.com/qOeOp/trade/issues/5352#issuecomment-8045295208)，审查结论是 WEAKENED：方向成立，百分比不能搬到别处。按审查的说法，能用的结论是：

- 约 14 条线上，由校准模拟得出的 PASS，如果只按原文"校准总体上区间 > 0"来判，**几乎不构成证据**。蒙特卡洛区间比 ΔU 估计在账本之间的波动窄 6 到 10 倍。
- 例外条款需要按格数修正。
- 模拟里的通过比例**不是规则 A 的误判率**。那些世界是按"ΔU = 0 且仍能复现历史"挑出来的，比例还随向量个数变，而原文没有规定个数。

## 改什么，凭什么

| 条款 | 改动 | 依据 | 没有查过的 |
|---|---|---|---|
| 1，校准总体 | 写明总体是一组各自能复现账本的参数向量；ΔU 还要求各向量均值差的 2.5%–97.5% 范围（历史范围）在 0 以上 | 这个范围在 93%–97% 的模拟账本里含真值，蒙特卡洛区间只在 8%–29% 里含。大胆想法第二、三次和 sizing 的判决代码已经这样要求 | 接受向量的重新生成与抽样器收敛（审查没有查）；只试过一个模型家族 |
| 1，向量个数 | 蒙特卡洛区间按不同的向量聚类，重复抽到的不算新的；个数在运行前定 | 审查指出原文没有规定，模拟把有放回抽到的重复向量当成独立的。历史范围是分位数，向量再多也不变窄 | 至少要多少个向量。草案不写数字，因为没有证据支持某个数 |
| 1，单个拟合向量 | 不再算校准总体 | 逻辑推论：一个向量没有范围 | 没有模拟过；审查写明结论不覆盖这种实验 |
| 1 的例外 | "至少一格提高"的区间按两臂不同的格数 m 取 1 − 0.05/m | 审查重算相同：两臂只在没有真实优势的格子里不同时，无效果的改动在 18 至 144 格下有 14.0% 至 70.3% 通过。修正后按构造不超过 2.5% | 各格相关时这个修正偏严 |
| 成对案例 | ΔU 按整条线重抽的区间也要 > 0 | 见下节 | 案例设置与原始数据的核对（审查没有查） |
| 结果 | 只差历史范围或整线区间的，记 INCONCLUSIVE；校准模拟里，历史范围整体低于 δ 才算排除了 δ 的提高 | 真实 ΔU = δ 时，用蒙特卡洛上端会在 23%–51% 的账本里误称"排除了 δ"，用历史范围是 1%–7% | 同条款 1 |

ΔP 和各格的条款没有改：没有量过给它们加历史范围会怎样。

## 成对案例一条的单独证据

四种设计里**只有一种**（先看信号外壳，C3）出问题，而且**只在改动的效果随线而变时**。C3 自己的数据里没有量到这种变化；0.06 来自另一个实验。为了看这一条管不管用，结果出来之后用新种子补跑了一次（`cluster.py`，探索性，没有预注册；每种无效果 4,000 次，有效果 1,000 次）：

| 无效果时 PASS | 现行 | 加整线区间 |
|---|---|---|
| C3，线间差异 0 | 0.045 | 0.017 |
| **C3，0.06** | **0.134** | **0.056** |
| **C3，0.12** | **0.219** | **0.058** |
| C1、C2、C4，0 至 0.12 | 0.0003–0.054 | 0–0.033 |

效果为 δ 时，PASS 最多少 1.3 个百分点（C3 0.999 → 0.986）。所以证据支持写进去：它压住了唯一出问题的那种情形，代价很小。但它依据的是一种设计，是三条里最弱的，**可以单独删去**。10 至 14 条线的整线重抽区间本身也偏窄，所以 C3 仍略高于 5%。

## 代价

**条款 1 之后，约 14 条线上的校准模拟大多会是 INCONCLUSIVE。** 在按历史挑出的 14 条线世界里，无效果的改动通过 0.027 [0.012, 0.052]，真实提高 δ = 0.02 的也只通过 0.040 [0.015, 0.085]。在 56 条线的模拟账本上是 0.050 和 0.100。这不是条件太严，而是 14 条线认不出 0.02。要能得出 PASS，得靠真实的成对回放、更多的线，或事先定更大的 δ。

## #5352 上哪些判决会读得不同

没有一个是站着的 PASS，也没有改动因此被采用或撤回。历史范围从各实验存下的逐向量结果直接算出：

| 判决 | 蒙特卡洛 ΔU | 历史范围 | 按草案 |
|---|---|---|---|
| N_eff 第三次，机械判 PASS，已降为 INCONCLUSIVE | +0.0005 | −0.0034 至 +0.0045 | 直接是 INCONCLUSIVE |
| N_eff 第四次（甲），7 个设定单独 PASS，整体 INCONCLUSIVE | +0.0001 至 +0.0003 | 7 个都含 0 | 7 个设定都不再 PASS，整体不变 |
| 网格留到最后 `reuse`，FAIL | +0.0003 | −0.020 至 +0.023（按线重抽） | 不能再说排除了 δ；FAIL 仍可由 26 个格子的 ΔP 支撑 |
| Euler 第二、三次，FAIL | −0.0004、+0.0019 | 上端 +0.0099、+0.0132 | 不变，δ 仍被排除 |
| N_eff 第四次（乙）、网格 `save`、sizing 三项，FAIL | 负 | 上端都低于 δ | 不变 |
| 反后见之明改写版，成对案例，机械判 PASS，已降级 | +0.135 | 整线重抽 +0.109 至 +0.164 | 这一条不改变它；降级另有原因 |

- **更正**：模拟文档第 9 节和 #5352 上的评论说 Euler、N_eff 的 FAIL 里"已排除 δ"说得太满。逐向量算过之后，只有网格 `reuse` 是这样。Euler 的逐向量均值还含模拟噪声，真实范围比表中更窄。
- [#5521](https://github.com/qOeOp/trade/issues/5521)（不在 #5352 上）靠例外条款通过，+0.3605 [+0.3395, +0.3815]，按任何格数修正都仍通过。

## 没有做的

- 没有用修订后的整条规则重新做一次预注册模拟。上面条款 1 的数字来自模拟里登记过的次读数，成对案例一条来自事后补跑。
- 没有重判任何实验，没有改其他技能、产品代码、账本结构或收盘门槛。

<details>
<summary>cluster.py（依赖模拟文档里的 cases_run.py）</summary>

```python
"""For the correction draft (exploratory, after the results were known): the paired-case worlds of cases_run.py again, new seeds, now also requiring the
95% interval of a bootstrap over whole lines to lie above 0 for dU. usage: cluster.py OUT.json PROCS"""
import sys, json; from cases_run import *
def lines(D, L, rng, b=2000):
    l = np.unique(L); s = np.array([D[L == x].sum() for x in l]); n = np.array([(L == x).sum() for x in l]); i = rng.integers(0, len(l), (b, len(l))); return np.quantile(s[i].sum(1) / n[i].sum(1), [.025, .975])
def job(a):
    n, tau, eff, reps, part = a; P = prep(n); s = shift_for(P, tau, P[-1] if eff else 0); rng = np.random.default_rng([202612253, int(n[1]), int(tau * 1000), eff, part]); c = np.zeros(4, int)
    for _ in range(reps):
        x = draw(P, tau, s, rng); w, r, p = verdict(*x, rng); lo = lines(x[0][x[2], 0], P[1][x[2]], rng)[0]; c += [w == "PASS", w == "PASS" and lo > 0, r["dU lower > 0"], lo > 0]
    return [n, tau, eff, reps, *c.tolist()]
if __name__ == "__main__":
    for n in X:
        P = prep(n); m = P[3]; print("real data", n, "dU %.3f" % P[0][m, 0].mean(), "whole-line 95%", lines(P[0][m, 0], P[1][m], np.random.default_rng(1), 20000).round(3).tolist())
    J = [(n, t, e, 1000 if not e else 250, k) for n in X for t in (0., .06, .12) for e in (0, 1) for k in range(4)]
    with Pool(int(sys.argv[2])) as p: R = p.map(job, J, 1)
    json.dump(R, open(sys.argv[1], "w")); G = {}
    for r in R: G[tuple(r[:3])] = [a + b for a, b in zip(G.get(tuple(r[:3]), [0] * 5), r[3:])]
    print("design tau effect | PASS as is | with whole-line | clause dU>0 alone: case, line")
    for k, v in G.items(): print(k, *("%.4f" % (x / v[0]) for x in v[1:]), [round(z, 4) for z in exact(v[2], v[0])])
```

</details>
