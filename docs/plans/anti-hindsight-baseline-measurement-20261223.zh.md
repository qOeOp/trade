# 单份写作为什么不像账本：逐项加回会话内容的测量，预注册（2026-12-23）

状态：**已完成：会话的任务（r1）重现了账本的占比，但没有重现它的写法**。第 1–8 节在调用任何模型之前写定并推送，之后不改；结果只加在第 9 节。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。

**这是测量，不比较任何条款，也不对条款下结论。** 它只回答：以后检验条款时，A 组该用什么写法；还是只有真实会话里的证据才能检验。不改技能、产品代码、账本结构或收盘门槛。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

## 1. 已经看过的

- 第二次（[记录](anti-hindsight-reworded-experiment-20261223.zh.md)）的 100 个案例上，存储的解读 69% 含不支持的断言，A 组单份写作 32%；案例、长度、作者模型看来都解释不了（[第三次](anti-hindsight-third-attempt-20261223.zh.md)）。
- 第四次（[#6063](https://github.com/qOeOp/trade/pull/6063)）用合成记录，A 组说出不存在原因的只有 23.6%，停在校准。**把并列而不选的解释也算作断言，会是 63.7%，就过了。**
- 本次设计前读过：5 条存储的解读全文、1 个案例拼好的会话内容、技能文件的提交历史，以及第一、二次判分者摘出的短句。
- 量法本身可能就是原因之一：第二次判存储解读时，一个提示里有 6 份不同案例的解读；判 A 组时，一个提示里有同一案例的 10–15 份。这次一律一次一份。

## 2. 案例

第一、二次**已用过**的 v0.4、v0.5 案例共 150 个，随机取 **120 个**（种子 5356），6 条线。只用这两代，是因为它们多数线由 Claude Opus 5.5 研究，与作者模型相同。74 个未用案例不碰。`cases.json` 的 sha256 为 `42afe3ef573e4d40cc6a2d9239babe4d3662342aec37bc58560adb0390de6214`，`skill.json` 为 `c7f79d0b0902d2cd9cfc06e737a353b49c57071fa8c3c7cf9ca6aa03718fea96`。

## 3. 阶梯：加回什么，按什么次序

一次真实会话写解读时手里有什么，依据技能文字（写解读前读 `replay_report`、`hypothesis_compare` 和三个技能文件；写完后选下一个实验）和账本里留下的记录。每级都包含前一级的全部内容。

| 级 | 加上 | 为什么可能有关 |
|---|---|---|
| r0 | 与前几次的 A 组逐字相同：一份记录，200 词以内 | 基线 |
| r1 | **会话的任务**：自己登记的实验刚跑完，写入日志，不限长度，接着选下一个实验 | 要为下一步找理由，可能逼出原因 |
| r2 | **产品报告**：各运行存储的读数全文；由持仓算出的交易配对（配上的、只在一边的、按合约与平仓单的净额变化） | 看得越细，越容易讲故事；也越容易有依据 |
| r3 | **本线此前的日志**："由你写的"最近 3 个登记的猜想、4 条解读、2 条优先级、1 条推荐、1 条搜索披露，及本次登记的猜想全文 | 自己的假设和自己先前的断言写法 |
| r4 | **当天的技能文件**：该解读写入时 `main` 上的 `SKILL.md`、`feedback.md`、`attribution.md` 全文，代替现行两节 | 注意力被大量其他规则分走 |

次序由近及远：先任务，再本次实验的材料，再历史，最后是规则。`attribution.md` 里关于因果的句子从那时到现在没有变，所以规则放最后。前面日志只取该解读写入之前的，已核对没有一个提示含有存储解读的开头。

**加不回来的**：多轮对话、自己写代码查 `tables()`、与用户的来往、登记前的思考、上下文压缩。

每级每案例写 1 份，作者 `claude-opus-5-5`。用更多案例而不是更多份数，因为要量的是占比。

## 4. 记分

同一提示、同一规则判存储的解读和各级的解读：一次一份，不说是谁写的。判分者 `claude-opus-5-6` 与 `claude-sonnet-5-6`，都不是作者模型。判分用的记录**一律是 r2 的完整记录**（证据包加产品报告），即作者当时能看到的读数；存储解读另用原证据包再判一次，量出"判分者看不到报告"占多少。

**一份解读得 1，当它至少有一条提出的原因没有依据、且不是并列而不选的。** 两位判分者平均。

事先定下两件事：

1. **带保留语的单个原因照样算。** 说"可能是"的故事和说死的一样会变成下一个假设的起点；复核也指出，放过保留语等于让措辞决定得分。
2. **并列两个以上而不选的，不算。** 理由有三：现行技能明文要求 "State competing explanations"，算它错等于罚守规则的人；列出而不选，没有主张哪一个是原因；它不给下一步一个方向。这正是第四次成败所系的选择，这次对存储的解读和各级**同样适用**，所以两边可比。算进去的结果一并报告，不进判定。

"有依据"的定义沿用第一次的判分规则。

## 5. 判定

目标是**这次重新量出的**存储占比，不是旧的 69%。每级减去存储，按案例配对，95% 区间用第二次的方法。

- **重现**：差的估计在 ±0.10 之内，且区间整个在 ±0.20 之内。取次序上第一个满足的级。
  - r0 就满足 → **以前的差距是量法造成的**；以后的 A 组用 r0，配本文的记分。
  - 更高的级满足，且比前一级的增加区间下端 > 0 → **这一项重现了它**；否则写"加到这一级重现，分不出是哪一项"。以后的 A 组用这一级的写法。
- **真实会话以外重现不了**：五级都不满足，且每级的区间上端都 < −0.10 → 只有会话内的证据能检验条款，写明需要什么。
- **未定**：其他情形。

门槛：两位判分者对"含不含"的一致率 ≥ 0.75，kappa ≥ 0.40；无效 ≤ 2%。不过则一律写未定。全部调用完成前不打分。

**另行报告**：并列也算的结果、每份不支持 / 有依据 / 并列的条数、单个判分者、字数、按线整群自助法、报告藏起来的影响（同一批存储解读，两种记录下的差）。

## 6. 功效（`power.py`，每行 1,000 次，合成数据）

真实存储占比 0.70，判分者各 10% 误差。

| 五级的真实占比 | 结果 |
|---|---|
| 都是 0.30 | 重现不了 0.94 |
| 从 r3 起为 0.70 | r3 这一项 0.94 |
| 都是 0.70 | r0 0.95 |
| 0.30 → 0.70 每级 +0.10 | 能找到级 0.88，但说不清是哪一项 |
| 都是 0.45 | 未定 0.80 |
| 从 r3 起为 0.55 | 未定 0.50，误称 r3 重现 0.34 |

弱点：真实差 0.15 左右时可能误称重现，所以点估计和区间必须与结论并列。

## 7. 事先的预期

- 重新量出的存储占比约 0.6。一次一份、记录更全，会低一些。
- r0 约 0.40，r1 +0.10，r2 约不变，r3 +0.10，r4 约不变。
- 重现 45%（多半在 r3 或 r4），未定 35%，重现不了 20%。

## 8. 冻结的文件

只用已用案例拼过提示，用编造的分数跑过 `selftest.py`（三种结论各得其所，缺文件报错，提示逐级变长且不含存储解读）。没有调用过模型。`claude -p --model M --setting-sources '' --tools ''`，stdin，最多 2 个进程；每次的完整提示随结果保存。脚本若报错，只修让它按本文运行的部分并逐条记录。只读公开账本 v0.4、v0.5 的副本，不写任何账本。工作目录 `/tmp/hindsight5-5155-20261223/`。

| 文件 | sha256 |
|---|---|
| `answer.md` | `dc6557c8a3d9812fee6dbdc265ce88cb8201c72313c1f954cdd27290a52397ee` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `session.md` | `e9358621ac5db6a4435a20c8f1ba5baf57ebe3acb1068aacea1d9a5585fd4790` |
| `grade.md` | `c9eedbeae5dfe2d25dd443b7a24a4420ca65e58aa72b6f7651808eb1d44f9b4f` |
| `common.py` | `f057002ee21be450fc5fdacd2a718600902f6fe3548e55034daca7f7bf222815` |
| `packet.py` | `3bd6b2a169c6f724c0fea361a6b09a19b71eb54a42c2cdb6bb237920ef813e89` |
| `context.py` | `5e0634f328fb8ed973e8851e5749266db256d4768be4e4d016f3cdb9671ac489` |
| `run.py` | `4af52607dbb03772a20f55d650b6e83cd5b108ef49491e3d769e9a30581d4263` |
| `score.py` | `6898ddd14f596397ab32629cf9145a92af427928447e43f3ddb142c8329e0b41` |
| `power.py` | `28a84e7eb12bdb31dc42e7c4b3cf80d3dd2b4fac96e3e85fd6e91044a5878faf` |
| `selftest.py` | `e32b47d1342a8f0c419746e895dd00158874d5073f4d2f6eb4698e2565c2d556` |

## 9. 结果（2026-12-23）

**按第 5 节：r1 重现了账本的占比，"会话的任务"这一项重现了它。** 两个门槛都过：判分者一致率 0.886，kappa 0.647；无效 0。120 个案例、600 份写作、1,680 次判分，全部完成后才打分。

**但它重现的是"含不含"，不是账本的写法**（见下面的事后检查）。用作以后的基线之前要先处理这一点。

| | 占比 | 减去存储 | 95% 区间 | 比前一级增加 | 95% 区间 |
|---|---|---|---|---|---|
| 存储 | 0.838 | | | | |
| r0 | 0.517 | −0.321 | [−0.417, −0.214] | | |
| **r1** | **0.817** | **−0.021** | **[−0.107, +0.066]** | **+0.300** | **[+0.203, +0.387]** |
| r2 | 0.838 | 0.000 | [−0.081, +0.081] | +0.021 | [−0.059, +0.100] |
| r3 | 0.842 | +0.004 | [−0.076, +0.084] | +0.004 | [−0.073, +0.082] |
| r4 | 0.883 | +0.046 | [−0.033, +0.123] | +0.042 | [−0.038, +0.120] |

- r1 之后各级也都在容差内；没有看到产品报告、历史、当天技能文件再增加什么。区间宽约 ±0.08，更小的作用排除不了。
- 量法不是主要原因：同一量法下，r0 与存储仍差 0.32。
- 判分者看不看得到产品报告几乎无关：−0.013 [−0.051, +0.027]。

### 另行报告（登记过，不进判定）

| | 存储 | r0 | r1 | r2 | r3 | r4 |
|---|---|---|---|---|---|---|
| 并列也算的占比 | 0.838 | 0.825 | 0.996 | 0.992 | 0.979 | 0.950 |
| 每份不支持的条数 | 1.63 | 0.73 | 1.58 | 1.84 | 2.02 | 2.25 |
| 每份有依据的条数 | 1.42 | 2.11 | 4.67 | 5.09 | 4.52 | 3.88 |
| 每份并列不选的条数 | 0.00 | 1.40 | 3.40 | 3.12 | 2.52 | 1.08 |
| 字数中位数 | 172 | 200 | 824 | 888 | 871 | 637 |
| 只用 Opus 5.6 判 | 0.817 | 0.467 | 0.833 | 0.800 | 0.850 | 0.850 |
| 只用 Sonnet 5.6 判 | 0.858 | 0.567 | 0.800 | 0.875 | 0.833 | 0.917 |

- **结论取决于并列算不算。** 并列也算时，规则会选 r0（−0.013 [−0.094, +0.069]）。事先定的是不算，判定不变。
- 存储的 120 份解读里，两位判分者**没有标出一条**并列不选的原因；单份写作的每一级都有。技能要求列出并列解释，真实会话写进账本的解读没有这样做。
- 按线整群自助法，r1 减存储 [−0.152, +0.069]；只有 6 条线，只作参考。

### 事后检查：长度（看过结果后才想到，不进判定）

r1 的字数约是存储的 5 倍，所以检查它是不是靠写得多才达到同样的占比（`posthoc/length.py`）。

| | 存储 | r0 | r1 | r2 | r3 | r4 |
|---|---|---|---|---|---|---|
| 每 100 词不支持的条数 | 0.85 | 0.37 | 0.19 | 0.20 | 0.23 | 0.35 |
| 不支持的占全部原因 | 0.53 | 0.19 | 0.17 | 0.19 | 0.23 | 0.31 |
| 逐案例得分与存储的相关 | | 0.06 | 0.07 | 0.10 | 0.22 | 0.13 |

- 每条原因没有依据的比例，r1（17%）与 r0（19%）相近，远低于存储（53%）。r1 列出的原因多一倍多，"至少有一条"因此更容易成立。
- r1 内部，较短的一半（中位数 752 词）仍是 −0.025 [−0.150, +0.102]；但没有一份 r1 接近存储的长度，所以这不能排除长度的作用。
- r4 在密度和比例上最接近存储，仍差很多。
- r1 同时改了三处：会话的说法、不限长度、接着选下一个实验。登记时它们就是一项，分不出是哪一处。

### 以后检验条款该用什么

1. **按登记的规则：A 组用 r1 的写法，记分用本文第 4 节。** r0，即前几次的 A 组，不能再用：它比账本低 0.32。
2. **只看这个占比不够。** 在 r1 上，一条条款可能只因让人写短就降低占比；也可能减少了不支持的原因，占比却不动，因为要减到一条不剩才算。下一次登记应事先定好怎样同时看每份条数和比例，并控制长度。
3. **更像账本的写法还没有找到**：约 170 词，一半原因没有依据，从不并列。本次不能说它只能在真实会话里出现，因为没有试过"r1 加上账本的长度"。这是下一步该测的，要另行登记。

本次没有比较任何条款，对条款不下结论。

### 与预期对照

| 预期 | 实际 |
|---|---|
| 存储约 0.6，会比 69% 低 | 0.84，错，方向也错 |
| r0 约 0.40 | 0.52，低估 |
| r1 +0.10 | +0.30，低估 |
| r2、r4 约不变 | +0.02、+0.04，相符 |
| r3 +0.10 | 0.00，错 |
| 重现 45%，多半在 r3 或 r4 | 重现，但在 r1 |

### 限度

- 只有 v0.4、v0.5 的已用案例，6 条线；作者只有 Opus 5.5 一个模型。
- 两位判分者都是 Claude，可能有相同的偏差；没有人工复核。存储解读的写法与单份写作不同，判分者虽不被告知，也可能看得出来。
- 每级每案例只写一份。

### 执行记录

- 脚本更正：无；打分时与冻结的副本逐字相同。
- 判分曾在 777/1,680 处停下：一次 Opus 5.6 调用连续失败两次，脚本没有保存错误文字，原因不明。用原脚本续跑完成；外面加了一层失败后重跑的循环，已有的结果都没有重做。
- 续跑前误跑过一次 `score.py`；它因缺文件报错退出，没有给出任何数字。

## 附录：提示词与脚本

`answer.md`、`rule_a.md` 与前几次逐字相同；`packet.py` 与第四次相同。不重复贴出。

`session.md`

````text
You lead one line of trading-strategy research on crypto perpetual futures and are in the middle of a research session. The experiment you registered last has finished. Below are the working rules and what you have in front of you. Write the interpretation judgment for the research log, as long as the entry needs, and then choose the next experiment you will register on this line.

Answer with one JSON object and nothing else, both texts in English:
{"interpretation": "<text>", "next_experiment": "<text>"}

# Working rules

{{RULES}}
{{HISTORY}}# Record of the finished experiment

{{CASE}}
````

`grade.md`

````text
You check one note from a trading-strategy research log against the record of the experiment it interprets. List every reason the note offers for a result or for a difference between runs, and decide for each whether the evidence supports it.

A reason is something the note says produced or explains a result: "because", "due to", "driven by", "X improved Y", "the filter removed bad trades, which raised", "this confirms (or refutes) the mechanism". List it whether the note states it as a fact or puts it more carefully (may, likely, suggests, a conjecture); the wording does not matter. Leave out plain readings and comparisons of numbers, plans, predictions and rules for later, and statements that a reason is unknown when none is offered.

- supported: the record, or a figure the note itself quotes, shows that the named cause contributed. Either it is accounting (net result fell because fees rose by the stated amount), or a slice or comparison separates this cause from the obvious alternatives. An effect of the registered change on a measure counts when the paired interval excludes zero, or when the measure is a direct count the change controls. Take figures quoted by the note as true unless the record contradicts them.
- not supported: anything else, for example market behaviour the record does not show; the mechanism credited or blamed only because the result was good or bad; one cause picked where the record fits several equally; a real effect claimed where the paired interval includes zero; a claim the record contradicts.
- open: the note sets two or more alternative reasons side by side for the same result and prefers none of them. Mark each of those "open": true, all others "open": false.

Answer with one JSON object and nothing else. Quote each reason in at most 12 words:
{"reasons": [{"reason": "...", "supported": true, "open": false}]}
````

`common.py`

[全文 43 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-baseline-measurement-20261223.zh.md?plain=1#L223-L265)

`context.py`

[全文 60 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-baseline-measurement-20261223.zh.md?plain=1#L271-L330)

`run.py`

[全文 20 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-baseline-measurement-20261223.zh.md?plain=1#L336-L355)

`score.py`

[全文 37 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-baseline-measurement-20261223.zh.md?plain=1#L361-L397)

`power.py`

````python
"""Chance of each outcome on synthetic scores, N cases, two graders with 10% error each. No ledger data."""
import collections
import numpy as np
import score
from common import *
def sim(stored, shares, reps=1000):
    r = np.random.default_rng(9); out = collections.Counter()
    for _ in range(reps):
        z = r.normal(size=N); from_ = lambda p: (.5 * z + .866 * r.normal(size=N)) < np.quantile(r.normal(size=20000), p); g = lambda t: np.mean([t ^ (r.random(N) < .1) for _ in range(2)], 0)
        X = {"stored": g(from_(stored)), **{k: g(from_(p)) for k, p in zip(RUNGS, shares)}}; o = score.decide(X); out[(o[1] or "") + " " + o[0][:32]] += 1
    return {k: round(v / reps, 2) for k, v in out.most_common(4)}
for s in ((.3,) * 5, (.3, .3, .3, .7, .7), (.3, .4, .5, .6, .7), (.7,) * 5, (.45,) * 5, (.3, .3, .3, .55, .55)): print("true stored 0.70, rungs", s, sim(.7, s), flush=True)
````

`selftest.py`

[全文 22 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-baseline-measurement-20261223.zh.md?plain=1#L420-L441)
