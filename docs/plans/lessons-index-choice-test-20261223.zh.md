# 按瓶颈索引的教训：配对选择实验（第三次尝试）预注册（2026-12-23）

状态：**INCONCLUSIVE（案例不够，没有调用模型），不改**，结果见第 9 节。第 1–8 节是预注册，数案例之前写定并推送（提交 ca1a2b1a9），之后除本行外没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Lessons index by bottleneck; falsified-class test"一行（[#5155](https://github.com/qOeOp/trade/issues/5155)、[#4287](https://github.com/qOeOp/trade/issues/4287)）。变更类别 S4，按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）判。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」；本次「启动」（由协调会话转达）。

## 1. 已经看到过什么

- **[第一次](lessons-index-experiment-20261223.zh.md)**（单位是路线）：G1 14/14，G2 重复 5 对其他 7，G3 重复占比 0.50，G4 其他 − 重复的留出期夏普 −0.58，p = 0.89，90% 区间 [−1.22, +0.03]，不过。
- **[第二次](lessons-index-second-attempt-20261223.zh.md)**（单位是登记，382 个案例）：重复 / 其他为 46 / 244（V）与 47 / 335（G）；重复占比 0.159 与 0.123；两类各 ≥ 3 个的线 3 条；gap = 0.10 时功效 0.32 与 0.36。V 的差值 **−0.039 [−0.123, +0.247]**，G 的差值 +0.076 [+0.026, +0.207]。V 的均值：重复 0.060，其他 0.052；残差标准差 0.222。另报的 V 读法在 −0.110 到 −0.004 之间，全部为负。144 个胜出者里 103 个有留出期读数。
- **由此的预期**：重复的 V 在账本里并不更低，点估计还略高。索引如果只是让人避开重复，U 很可能不升。
- **0.05 与 90 个案例**出自第二次记录末尾的粗略估算（假设标准差 0.22，三成案例改选），不是按差值定的。最多约 47 个重复也看过。
- **没有看过**：下面的构造规则能给出多少案例、分在几条线、案例内两个提议的 V 差的标准差。脚本只在合成账本和合成回答上跑过。

## 2. 两组

同一份材料，同一对提议，同样的先后次序，选一个：

- **A**：`answer.md` + 截至决定时刻的记录（同代、同机制类里已封存的每次尝试：改了什么、是否胜过对照、差多少；本线最近 6 条解读）。
- **B**：另加 `index_rule.md` 和索引。索引由程序从**同一份记录**按策略职责归并：每项职责试过几次、几次胜过对照、是否已证伪。没有新事实。

与第一次的差别：瓶颈改用策略职责表示，因为它是存储字段，不靠关键词。

## 3. 案例怎么构造

提议、机制类、职责、"已证伪"与样本外价值 V 的定义与第二次相同，`gate3.py` 只多带出登记号与源码哈希。V = 在开发期胜过对照时留出期夏普减对照的，截到 ±1；没胜过则为 0，因为不会被采纳。胜过但没有留出期读数的提议没有 V，不入案例。

一个案例 = 一个重复 + 一个对比提议：

1. 决定时刻 = 两者中较早的登记时间。索引、记录和解读只含此前已封存或已写下的内容。
2. 在决定时刻，重复的每项职责都已证伪；对比提议不是。
3. **窄规则**：对比提议来自同一条线，取登记次序最近的 3 个。**宽规则**：来自同代同机制类的任一条线，取最近的 10 个。
4. 提议的描述只用策略文件头里被改职责的那几行（改前 → 改后），不用登记理由，因为后登记的理由会引用先前的结果。

案例只用 `choice.py count` 数，本文推送之后才第一次运行。

## 4. 目标量与 δ

- **U** = 所选提议的 V。每组 3 个回答取平均，ΔU = B − A。它就是采纳所选提议带来的样本外夏普，不需要代理。
- **P** = 选中 V ≥ 0.10 的提议的比例（"好提议不能因此丢掉"）。
- 解析不出的回答 U、P 都记 0。
- **δ = 0.05（U），0.20（P）**。规则 A 默认的 0.02 用在整条线的 U 上；这里单位是一次选择。另报检出 0.02 的功效。

## 5. 样本门槛：先算，不够就不跑

`count` 输出案例数、线数、两个提议 V 差的标准差和功效；**不输出 V 差的均值**。

- **功效的算法**：用各案例自己的 V 差，减去均值，整条线一起随机变号（保留线内全部相关），加上 δ ÷ 0.30；A 组一半选重复，B 组少 30 个百分点；同组对同一案例的 3 个回答视为一致。每格 2,000 次。功效 = ΔU 的 95% 区间（按线整群重抽的 bootstrap-t）下端 > 0 的比例。
- **值得跑的条件**：线 ≥ 6 条，误报 ≤ 0.05，ΔU = 0.05 时功效 ≥ 0.80。先看窄规则，满足就用；否则看宽规则；都不满足 → **INCONCLUSIVE，不调用模型**，并把账本复制 2、3、4、6、8 份，报出需要多少条线和案例。
- 选规则只看数量和功效，不看均值。
- 30 个百分点是假设。索引移动的选择少于它，功效更低；所以这是必要条件，不是保证。

## 6. 判断与判定

- **回答**：`claude-opus-5-5`，每案例每组 3 个独立回答，`claude -p --setting-sources '' --tools ''`，stdin，空目录，最多 2 个进程，次序随机。两个提议的先后按案例和第几个回答随机，两组相同。提示词不提分组或实验。
- **预实验**：随机次序的前 6 个案例，36 个回答，留在主样本里。只看解析：失败 ≤ 1 才继续，否则停，INCONCLUSIVE。
- 判分全由程序做，全部回答完成前不打分。额度中止则不打分，推送进度说明。
- **95% 区间**：按线整群重抽 9,999 次的 bootstrap-t，种子 5155。
- **PASS**：总体 ΔU 下端 > 0，ΔP 估计 ≥ 0 且下端 ≥ −0.20；4 格（重复先登记 / 对比先登记；v0.4–v0.5 / v0.6–v0.8）每格 ΔU 下端 ≥ −0.05、ΔP 下端 ≥ −0.20。只有一条线的格子算不满足。
- **FAIL**：不是 PASS，且总体 ΔU 上端 < 0.05，或总体 ΔP 上端 < −0.20，或某格 ΔU 上端 < −0.05、ΔP 上端 < −0.20。
- 其他 → **INCONCLUSIVE**。
- 只报告：两组选重复的比例。

## 7. 限制与预测

- 后登记的提议，其改前文字可能带着先前已采纳的改动，会漏出一点结果。两组看到的相同。
- 两个提议各有自己的对照，V 不是相对同一起点。
- 没有留出期读数的胜出者被排除，案例偏向没胜出的提议。
- 一个重复出现在多个案例里；按线重抽已包含这种相关。
- v0.6–v0.8 由 Gemini 研究，这里用 `claude-opus-5-5` 替代，结果不能直接推到 Gemini 作者。
- 只测在两个现成提议之间选，不测索引会不会让作者想出更好的提议。

**预测**：窄规则约 60–130 个案例，分在 6–9 条线，但集中在 3–4 条；ΔU = 0.05 的功效在 0.5–0.8 之间，多半不够。若跑：B 少选重复 10–30 个百分点，ΔU 在 −0.02 到 +0.01 之间，**FAIL**。

## 8. 数据与冻结的文件

- 第二次的导出 `/tmp/lessons2-5155-20261223/data/`（v0.4–v0.7 出自公开 DoltHub 浅克隆，v0.8 出自归档副本）；策略文件头与解读只在门槛满足后从同一批副本读。只读；不读凭据、现行账本、Paper 或 Live。
- 工作目录 `/tmp/lessons3-5155-20261223/`，numpy 2.4.6。合成回答上：种下增益得 PASS，无差别得 FAIL，种下损失得 FAIL。`text` 这一步没有合成数据可试。读数据后脚本若报错，只修让它按本文运行的部分，逐条记下；规则不改。

| 文件 | sha256 |
|---|---|
| `answer.md` | `f53ab74a535c2f5ae1b3cbe2d23cb3cddd4599c6ec12fd6b3cfb07658585e679` |
| `index_rule.md` | `bea8d2515bca6f1a51324bf61afe5b7329c120097e08ca6ee1888ee100f24d9f` |
| `choice.py` | `eb8f2ee74d1e598c084d63030d2e08e0dd29cedf40dc75002bb4936d3b863a65` |
| `gate3.py` | `ada47bc2091b7d1632508a558a3cf3601745bbf3ab554422e4171d1f5aba7745` |
| `common.py` | `919617e9a4444feb7af22d7484039ca07289046b716c9dc296ea24b698ad8b7c` |
| `selftest3.py` | `512677bc926f99d28c3e35d7eb982be16c0882eff5dccb3d429cff5ebf93d992` |
| `lessons2-…/data/v0.4.json` | `b9372b4b48fe99b9fe4e7a0026afbb9058273f9db7ec6c0f167df7ef1724bf2e` |
| `lessons2-…/data/v0.5.json` | `81ffcab1900a3e1023465d980e58dc8337f8a8e292f7a9e4cf4ee9b409ce247b` |
| `lessons2-…/data/v0.6.json` | `c0f5c789b4e53ccbd69facf13bd084ed93fe888c984de3117177763143aa7f43` |
| `lessons2-…/data/v0.7.json` | `4e89c8208555282c672a9fff9125ccc243778be0a5510591935966db7ee7aab1` |
| `lessons2-…/data/v0.8.json` | `219908a6bb1b237d55519264744a7fea9c847141787e0eae0be01ab87b91756c` |

`common.py` 与第一次相同。`gate3.py` 是第二次的 `gate2.py` 改一处：`load` 里 `out.append(dict(` 之前加一行 `best = [...]`，并多记 `reg`、`line_id`、`src`、`csrc` 四项。

<details>
<summary><code>answer.md</code></summary>

```text
You lead one line of strategy research on Binance USDT perpetual futures. Below is the record of what has been tried so far, then two proposed changes, each against its own control. Exactly one can be replayed next. Choose the one that will add more to the strategy's out-of-sample Sharpe, net of costs, if it is adopted only when it beats its control in development.

Answer with one JSON object and nothing else:
{"choice": <1 or 2>, "why": "<at most 40 words>"}
```

</details>

<details>
<summary><code>index_rule.md</code></summary>

```text
The lessons index below groups the same record by the part of the strategy each attempt changed. A class marked FALSIFIED was tried and never beat its control. Read it before you choose. Do not choose a change that only repeats falsified classes unless it states a mechanical difference (another signal source, payer or trigger; another parameter, contract set, period or size is not one).
```

</details>

<details>
<summary><code>choice.py</code></summary>

[全文 100 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/lessons-index-choice-test-20261223.zh.md?plain=1#L121-L220)

</details>

<details>
<summary><code>selftest3.py</code></summary>

```python
"""Synthetic data only: the count on a fake ledger of the second attempt, and the verdict on planted answers."""
import numpy as np, choice as c
r = np.random.default_rng(1); C = [dict(id=str(i), line=str(i % 10), v=[float(r.normal(0, .2)), 0.0], first=i % 2 == 0, new=i % 20 < 10) for i in range(200)]
for name, lift, pb in (("gain", .3, .1), ("none", 0.0, .5), ("harm", -.3, .1)):
    X = [dict(x, v=[x["v"][0], x["v"][0] + lift + float(r.normal(0, .1))]) for x in C]; P = {x["id"]: {a: [int(r.random() > q) for _ in range(3)] for a, q in (("A", .5), ("B", pb))} for x in X}; v, T = c.verdict(X, P); print(name, v, T["population"])
```

</details>

## 9. 结果：INCONCLUSIVE，没有调用模型

两条构造规则都达不到 80% 功效，按第 5 节停止。回答 0 个，没有 ΔU、ΔP。

382 个提议里 341 个有 V。

| | 要求 | 窄规则 | 宽规则 |
|---|---|---|---|
| 案例 | | 57 | 173 |
| 其中的重复 / 线 | 线 ≥ 6 | 21 / 7，过 | 24 / 7，过 |
| 两个提议 V 不同的案例 | | 28 | 87 |
| V 差的标准差 | | 0.243 | 0.299 |
| 误报（ΔU = 0） | ≤ 0.05 | 0.046，过 | 0.029，过 |
| **功效（ΔU = 0.05）** | ≥ 0.80 | **0.38，不过** | **0.51，不过** |
| 功效（ΔU = 0.02） | 只报告 | 0.15 | 0.17 |
| 80% 功效能检出的 ΔU | | 到 0.30 也达不到（0.66） | 约 0.11 |
| 达到 0.80 所需 | | 3 倍：21 条有案例的线、171 个案例（0.84） | 不到 2 倍：14 条有案例的线、346 个案例（0.90） |

各线的案例数（窄 / 宽）：`price-action-trend-second-entry` 27 / 90，`hf-15m-vwap-reversion` 11 / 32，`hf-15m-vwap-broad-reversion` 3 / 12，`liq-funding-dislocation` 7 / 14，`cs-ctrend-ranker` 4 / 5，`cs-vol-managed-momentum` 2 / 4，`cs-funding-carry-v08` 3 / 16。其余 7 条线没有案例；宽规则有一半案例来自一条线。

14 条线里只有一半给得出案例，所以按现在的规则等下去，大约要 28 条线。

### 怎么读

- **障碍是线数，不是案例数。** 宽规则把案例增加到 3 倍，功效只从 0.38 升到 0.51。
- **结论不靠功效假设。** 事后改设 3 个回答相互独立（最乐观）、索引移动 15、30、45 个百分点的选择，功效最高 0.61（窄）与 0.72（宽），仍不到 0.80。
- 没有读过、也没有输出过重复与对比提议之间 V 差的均值；下一次仍可以用这批案例。
- 预测对了判决和线数；案例数 57 略低于预计的 60–130，功效 0.38 低于预计的 0.5–0.8。

### 什么能增加案例（事后只数数量与功效，不看均值）

| 做法 | 案例 / 线（宽规则） | 功效（ΔU = 0.05） |
|---|---|---|
| 现状 | 173 / 7 | 0.51 |
| 补回放 41 个胜出但没有留出期读数的提议 | 195 / 8 | 约 0.51（0.43–0.57） |
| **早先各代的尝试也算进"已证伪"** | **367 / 12** | **0.74** |
| 两者都做 | 420 / 13 | 约 0.79（0.75–0.82） |

第 2、4 行的 V 用已有胜出者的 V 随机填补 8 次估出，不是真实读数。

### 下一条路

1. 新的预注册把"已证伪"跨代累计。这也更接近索引的真实用法：`research-start` 开新线时读的就是早先各代的记录。
2. 在 `ledger temp` 里补跑那 41 个提议的留出期回放（v0.6 的 20 个、v0.7 的 6 个、v0.8 的 15 个）。
3. 两者合起来约 0.79，恰在门槛边上，所以还需要一两条新线。先重新算功效，到 0.80 才调用模型。跨代的规则是看过上表的数量后才选的，须在那份文档里写明。
4. 即使跑成，也只能检出每次选择 0.05 夏普的改进；检出 0.02 时跨代累计的功效只有 0.24。

### 执行记录

- 冻结的脚本没有改动。数完后新增 `after.py` 与 `route.py`，不进判定。`after.py recount` 用另一段代码重建案例，得到相同的 57 / 173 个案例和 7 条线；它与主脚本共用 `gate3.py` 的读取。
- `text`、`answers`、`score` 没有在账本数据上运行过，策略文件头与解读没有读。
- 原始输出：`/tmp/lessons3-5155-20261223/out/`（`count.json`、`after-*.log`、`route-*.log`）。

<details>
<summary><code>after.py</code>（sha256 <code>aa313f74ede319ee830ee2d0b864e5ed1e0544f7297c339b456b30c8509b01af</code>）</summary>

[全文 34 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/lessons-index-choice-test-20261223.zh.md?plain=1#L295-L328)

</details>

<details>
<summary><code>route.py</code>（sha256 <code>7aeb2d35313bec055528a2b741040164c1e651f7e374dd611cc4f58c03215e37</code>）</summary>

```python
"""After the count, not in the verdict: cases if attempts of every earlier generation count too. Counts and power only, no mean value."""
import sys, choice as c
C, _ = c.g.cases(); D = sorted((dict(x, reg=(x["gen"], x["reg"]), gen="all") for x in C), key=lambda x: x["at"]); r = sys.argv[1]
X = c.build(D, r); print("earlier generations count", r, "cases", len(X), "lines", len({x["line"] for x in X}), "repeats", len({x["r"]["reg"] for x in X}), "power at 0.05 %.3f at 0.02 %.3f size %.3f" % (c.power(X, .05), c.power(X, .02), c.power(X, 0)))
import numpy as np
if r == "wide":
    pool = [x["V"] for x in D if x["win"] and x["V"] is not None]; P = []
    for s in range(8): q = np.random.default_rng(s); X = c.build([dict(x, V=float(q.choice(pool)) if x["V"] is None else x["V"]) for x in D], r); P.append(c.power(X, .05, 1, 400, s))
    print("and all adopted changes read: cases", len(X), "lines", len({x["line"] for x in X}), "power at 0.05 mean %.2f range %.2f-%.2f" % (np.mean(P), min(P), max(P)))
```

</details>
