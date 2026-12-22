# 反后见之明条款，第三次：剩下的案例不够，未运行（2026-12-23）

状态：**INCONCLUSIVE，没有调用模型，没有读取任何未用案例**。用剩下的 74 个案例，规则 A 的 PASS 概率约为 0。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。不改技能、产品代码、账本结构或收盘门槛。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

## 1. 已经看过的

- **第一次**（[记录](anti-hindsight-attribution-experiment-20261223.zh.md)，FAIL）：旧条款，48 例，ΔU +0.226 [+0.156, +0.299]，ΔP −0.271 [−0.396, −0.146]。
- **第二次**（[记录](anti-hindsight-reworded-experiment-20261223.zh.md)）：改写条款，100 例，ΔU +0.135 [+0.073, +0.191]，ΔP +0.050 [−0.002, +0.100]，按规则记 PASS。
- **独立复核**（[评论](https://github.com/qOeOp/trade/issues/5352#issuecomment-7966973544)）：数字全部重算一致，但**降为 INCONCLUSIVE**。原因：判分规则放过标明"未定"的话，条款又恰好教作者这样标；用词能看出组别（"not established" 在 B 组 65%，A 组 1%），同一案例各组在一个提示里判；旧条款对照没有显出 P 损失，A 组 P 在天花板；"分解"一类改变了"有依据"的含义（0.84 → 0.609）；A 组只有约 32% 含不支持断言，存储的解读是 66%。
- **剩下 74 例**，只清点过时代与线：v0.4–v0.5 43，v0.6 9，v0.8 22；4 条线，各 9、13、22、30 例。它们的存储解读在第二次的历史门槛里判过分，汇总数字已看过；证据包从未给过作答模型。

## 2. 功效：为什么不跑

δ = 0.20，真实 ΔU = δ，真实 ΔP = 0，每组 5 份。模拟（`power3.py`，每行 4,000 次，合成数据）**没有计入**判分误差，也没有计入第 3 节的各道门槛，所以是上界。

**沿用前两次的 7 个格子：PASS 概率 0.00。** 这不是区间方法的问题。规则 A 要求每格排除大于 0.20 的损失；9 个案例即使一例损失都没有，精确 95% 上限仍是 0.336。至少要 17 个零损失的案例。v0.6–v0.7 只剩 9 个。

| 剩下的 74 例怎么分格 | 保留率 0.97 | 0.88 | 0.80 | 0.80 → 0.86 |
|---|---|---|---|---|
| **原来的 7 格** | **0.00** | **0.00** | **0.00** | **0.00** |
| v0.6–v0.8 并为一格，"区间不含 0"有 13 例 | 0.00 | 0.12 | 0.16 | 0.39 |
| 同上，有 17 例 | 0.98 | 0.56 | 0.29 | 0.70 |
| 并格，并去掉"区间不含 0"一格 | 0.98 | 0.64 | 0.45 | 0.87 |

（列是每份保留有依据归因的比例；单个数字表示两组相同。）

- **"区间不含 0"一格**多半也不够：上次 100 例里有 17 例，按此推算 74 例约 13 例，达到 17 例的概率约 0.12。这一格的实际数目没有去数，因为要读未用案例的读数。
- **去掉这一格就能到 0.98，但不这样做。** 只有在这一格里试验与对照真的分得开，条款若压掉有依据的原因，这里损失最实在。知道它不够才去掉，就是事后放宽规则。
- **P 有余地时，加案例也没有用。** 保留率 0.80–0.88 且两组真实相同时，仅总体条款的 PASS 就停在 0.53–0.64，200 例也一样，因为规则 A 要求 ΔP 估计 ≥ 0。所以下一次要么 P 接近天花板、另用对照证明它测得出损失，要么条款真的提高 P。

没有登记可以补：五代账本里有通过的试验和通过的对照的登记，除 v0.6 一个从未写过解读的以外，都已是案例。

## 3. 下一次的设计（草案，未冻结、未试过）

逐条对应复核的意见。用之前须另写预注册。

1. **判分规则不看语气。** 先从证据包取数，再问每一句"什么导致了什么"是否由数字支持；"可能""猜想""未定"等字眼删去后再判。没有依据的故事，加了保留语也算不支持。不算断言的只有两种：只说原因不明而没有给出故事；对同一结果并列两个以上的解释而不选（现行 `attribution.md` 要求这样写，不能因此扣分）。账目由程序从证据包算出，不由判分者定义。规则由没有看过条款的人或模型写。
2. **一次只判一份。** 归一化保留语之后，另设分类检查：判分模型猜组别的正确率，95% 区间须含 0.5；否则不打分。
3. **正对照。** 从 A 组解读里按已知比例删去有依据的原因，得到损失大小已知的一组；测出的 ΔP 区间须整个在 0 以下，否则不跑 B。旧条款不能当正对照：它的损失第二次没有重现。
4. **A 组须像账本。** A 组与同案例的存储解读，不支持断言的占比相差须 ≤ 0.10。按现在的提示一定过不了，见第 4 节。
5. **格子**在读案例之前定好，每格 ≥ 20，且只用以后还会增加案例的格子。v0.6、v0.7 已停止增加。

## 4. 从已用数据里新查到的：A 组为什么不像账本

第二次的 100 个总体案例，同一批判分者（`armgap.py`，只读，不调用模型）：

| | 存储的解读 | A 组 |
|---|---|---|
| 含不支持断言的占比 | 0.690 | 0.323 |
| 每份不支持的断言 | 1.52 | 0.40 |
| 每份有依据的断言 | 0.91 | 0.89 |
| v0.4–v0.5 / v0.6–v0.7 / v0.8 占比 | 0.74 / 0.87 / 0.50 | 0.36 / 0.34 / 0.23 |

- **不是案例不同**：两边是同样的案例。
- **看来不是作者模型不同**：v0.4–v0.5 多数线本来就由 Opus 5.5 写，差距同样大。
- **不是长度**：存储的解读中位数 163 词，A 组平均 200 词。
- 有依据的断言一样多，多出来的全是不支持的。剩下的可能是：真实作者看过更多报告，判分者在证据包里找不到依据；或真实会话里作者带着自己的假设，单次写作没有。两种都说明，**单次写作的 A 组低估了要治的毛病**。

## 5. 判定与下一条路

**INCONCLUSIVE。** 障碍是案例：未用的只有 74 个，一格 9 个，另一格约 13 个；加答案份数或判分者都补不上。

**等案例**：须有约 120 个新的合格登记，其中约 20 个配对区间不含 0（按 17% 推算）。v0.8 一代在 12-13 至 12-16 登记 146 个，合格 123 个，所以大约再要一代账本的研究量。这仍要先解决第 3 节第 4 条。

**绕过去（建议先做）**：用合成实验代替账本案例。程序生成对照与试验的成交，**真实原因由构造决定**（只改手续费、只缩仓位、过滤掉一类亏损单、纯噪声等），证据包格式不变。这样：
- 案例数不受限，规则 A 本来的格子（真实优势 × 衰减 × 波动）可以直接用；
- 一句断言对不对，由构造时的答案决定，不由判分者的定义或条款的用词决定，循环问题消失；
- "有依据的原因被压掉"有客观的分母，正对照容易做。

代价是合成案例可能不像真实研究，所以要按账本校准，并先在**已用过**的案例上把判分规则、正对照和 A 组的写法调好；已用案例只作开发，不作判定。

## 6. 复查

`/tmp/hindsight3-5155-20261223/`：`scripts/power3.py`、`armgap.py`、`remaining.py`、`pool.py`，输出 `power.txt`。

`power3.py`

````python
"""Rule A on the cases that are left. Synthetic data only. An upper bound on power: grader error, the control gate, the arm-A gate and the arm-guessing gate are all left out.
usage: power3.py exact | sim PART OF"""
import sys
from math import comb
import numpy as np
D, K = .20, 5
def tq(v, z=1.959963984540054):
    return z + (z**3 + z) / (4 * v) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v**2) + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * v**3)
def low(d):
    """lower end of the second attempt's interval, per row of d"""
    k = d.shape[1]; n = k + 2; m = d.sum(1) / n; return m - tq(k - 1) * np.sqrt((((d * d).sum(1) + 2) / n - m * m) / n)
def exact():
    print("cases, all without a loss: largest loss rate not excluded (exact two-sided 95%), and the second attempt's interval lower end")
    for n in (9, 12, 13, 14, 16, 17, 20, 22): print(f"  {n}: {1 - .025 ** (1 / n):.3f}  {low(np.zeros((1, n)))[0]:.3f}")
    p = .17; print("P(at least k of 74 cases exclude 0), 17 of 100 did last time:", {k: round(sum(comb(74, i) * p**i * (1 - p) ** (74 - i) for i in range(k, 75)), 3) for k in (14, 17, 20)})
def sim(cells, n, a, b, ka, kb, reps=4000):
    """cells: sizes of (era cells..., interval excludes 0); a, b: share of notes with an unsupported claim; ka, kb: share keeping a supported cause"""
    r = np.random.default_rng(3); q = r.beta(a * 4, (1 - a) * 4, (reps, n))
    U = (r.binomial(K, q) - r.binomial(K, np.clip(q * b / a, 0, 1))) / K
    P = (r.binomial(K, kb, (reps, n)) >= 3) * 1.0 - (r.binomial(K, ka, (reps, n)) >= 3)
    eras, sep = cells; parts = []; s = 0
    for e in eras: parts.append(np.arange(s, s + e)); s += e
    order = np.random.default_rng(4).permutation(n); parts += [order[:sep], order[sep:]] if sep else []
    better = np.random.default_rng(5).permutation(n); parts += [better[:int(.35 * n)], better[int(.35 * n):]]
    pop = (low(U) > 0) & (P.mean(1) >= -1e-12) & (low(P) >= -D); ok = pop.copy()
    for x in parts: ok &= (low(U[:, x]) >= -D) & (low(P[:, x]) >= -D)
    return pop.mean(), ok.mean()
G = []
for label, cells, n in (("same 7 cells, 13 exclude 0", ((43, 9, 22), 13), 74), ("same 7 cells, 20 exclude 0", ((43, 9, 22), 20), 74), ("v0.6-v0.8 merged, 13 exclude 0", ((43, 31), 13), 74), ("v0.6-v0.8 merged, 17 exclude 0", ((43, 31), 17), 74), ("merged, that cell dropped", ((43, 31), 0), 74),
                        ("future: 100, 20 exclude 0", ((50, 50), 20), 100), ("future: 120, 20 exclude 0", ((60, 60), 20), 120), ("future: 150, 26 exclude 0", ((75, 75), 26), 150), ("future: 200, 34 exclude 0", ((100, 100), 34), 200)):
    for ka, kb in ((.97, .97), (.88, .88), (.80, .80), (.80, .86)): G.append((label, cells, n, .39, .19, ka, kb))
if __name__ == "__main__":
    if sys.argv[1] == "exact": exact()
    else:
        for g in G[int(sys.argv[2])::int(sys.argv[3])]: print("%-32s keep %.2f -> %.2f  population clauses %.2f  whole rule %.2f" % (g[0], g[5], g[6], *sim(*g[1:])), flush=True)
````
