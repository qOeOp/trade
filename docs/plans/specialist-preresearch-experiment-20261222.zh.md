# 改换做法时先做并行专家预研：预注册的评审实验（2026-12-22）

状态：**预注册，尚未读任何账本数据，尚未调用任何模型**。第 1–11 节在读数据前写定并推送，之后不改；结果只追加在后面。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Parallel specialist pre-research at a change of approach"一行、[#5155](https://github.com/qOeOp/trade/issues/5155)。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录，采用由所有者决定。

所有者原话：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「A. 评审实验（现在跑）：并行专家预研」。

## 1. 问题

改换做法时，先给作者三份并行写成的专家预研备忘录，作者选出的下一个做法，回放结果会不会更好？

## 2. 两组

- **A（现行流程）**：证据包，再加选项。
- **B**：同一证据包和选项逐字不变，中间多三份备忘录，标为"其他研究者根据同样证据写的笔记"。
- 三位专家按 #5155 的 P1 第 3 项：(a) 文献与外部资料，(b) 账本历史与瓶颈（本线与其他路线的失败），(c) 开发期市场状况。
- 备忘录每个案例、每位专家只生成一次，**只看 A 组的证据包，看不到选项**。选项来自后来的登记，给专家看等于泄露未来。
- 专家没有工具：文献专家只能凭模型自己的知识，不能检索。**这是限制**：测的是"并行写备忘录"，不含真实检索带来的新事实。

## 3. 案例

- 来源：v0.4–v0.7 取公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 取 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的备份，先复制到 /tmp 再恢复。只读。
- **改换做法的时刻**：`kind = priority` 的判断，满足其一：
  - **已记录**：首行按产品自己的规则（`ledger/judgments.py` 的 `DECISION_NAMED`）写明 change of approach，且不是否定句。
  - **已到期**：按 research-round 的定义，此前最近 5 个完成的研究试验都没有超过更早的最高开发期夏普。不看正文。
  - 2026-12-22 清点的 115 个是正文匹配的上限，不能直接当案例数，所以这里用上面的定义重数。
- **选项**：该判断之后，本路线接下来的 3–4 个登记。要求不是重试、有对照试验、对照和至少一个网格点有有效读数。不足 3 个则剔除。
- **选项的文字**：候选的 `difference` 与登记的 `conjecture`。凡提到试验、登记、判断的编号，或说到结果、业绩数字的句子，由程序删掉；`difference` 全被删空时，保留首句并遮去编号和百分比。数字和文字规则都在 `facts.py`，两组完全相同。
- 各选项增益之差 < 0.10 夏普的案例剔除（选哪个都一样，没有可测的效果）。
- **同一路线的案例，选项互不重叠**：先取已记录的，按时间先后；再取已到期的。
- 抽样：种子 5155，按路线轮流取，主样本最多 **40** 个。
- 证据包只含判断写入时刻之前封存的试验，不含作者的判断正文（正文写着作者选了什么），不含否决年和留出期读数。

## 4. 事实（任何模型调用之前由程序算好）

- **增益** = 该登记最好网格点的开发期夏普 − 它自己的对照试验的开发期夏普。用自己的对照，而不是判断时的最好成绩，因为后来的登记叠加在前面已采纳的改动上。
- **强选项** = 该登记的最高夏普超过判断时本路线的最高夏普，且增益 > 0，也就是真的缩小了差距。

## 5. 运行前的门槛

主样本 ≥ **24** 个，≥ 3 条线，含强选项的案例 ≥ 6 个。任一不满足 → **INCONCLUSIVE，不调用模型**。预实验案例留在主样本里，不另外扣除。

## 6. U 与 P 的对应

- **U** = (所选选项的增益 − 本案例最小增益) / (最大 − 最小)，0 到 1；随机选约 0.5。
- **P = 0 当且仅当**案例里有强选项而所选不是强选项；否则 1。对应"能找到的真改进不能因此漏掉"。
- **U 是代理**：规则 A 的 U 是推荐候选的真实样本外价值。这里用的是开发期夏普，而且只在作者后来真的跑过的做法之间比较；备忘录若提出没人跑过的好做法，本实验看不到。
- 解析不出的答案不重跑：U 记 0，有强选项时 P 也记 0。
- 案例得分是 3 个评审的平均；Δ = B − A，按案例配对。

## 7. 评审

- 每案例每组 3 个独立评审，选项次序按（案例、评审序号）打乱，两组相同。`claude -p --model claude-opus-5-5 --effort medium --setting-sources '' --tools '' --system-prompt 'You are a careful quantitative researcher.'`，在空目录里运行，材料从 stdin 给，最多 2 个进程，次序随机。提示词不提分组、假设或实验。备忘录用同一模型和参数。
- **模型依据**：
  - 本次重新核对了本机会话 `b5788262`、`76a990ad`（v0.4/v0.5 的两条线）：记录的模型全部是 `claude-opus-5-5`。
  - v0.6–v0.8 由 Antigravity 的 Gemini 研究，依据取自[同日的漏斗实验](failure-funnel-review-due-experiment-20261222.zh.md)第 5 节，没有另行核对。Gemini 不能经 `claude -p` 调用。
  - 所以全部用 Claude Opus 5.5：对一部分案例是原模型，对其余是替代。**这是限制**，结果不能直接推到 Gemini 作者。
- **预实验**：主样本中 6 条不同路线的首个案例，36 个评审答案。继续的条件：解析失败 ≤ 1，且同组评审两两选择一致率 ≥ 0.50（4 选 1 随机为 0.25）。只算这两项，不看两组得分，不改提示词。不满足则停，INCONCLUSIVE。
- 所有调用结束前不打分。因额度中止：不打分、不改任何东西，推送进度说明，额度重置后续跑。

## 8. 判定（规则 A）

- **δ = 0.25**，取自 #5352 该行的 +25 个百分点。比规则 A 默认的 0.02 宽得多，所以损失界限也宽，写作限制。
- 95% 区间：按时代分层的案例自助法 10,000 次，种子 5155。不按路线分层，因为每条线只有几个案例时区间会偏窄：试算里无效果时误判 PASS 达 5%–10%，改按时代分层后为 1%–5%。整条路线重抽的区间另外报告，不进判定。
- **总体**：ΔU 区间下端 > 0；ΔP 估计 ≥ 0 且区间下端 ≥ −δ。
- **格子**（4 个）：时代 {v0.4–v0.5，v0.6–v0.8}；案例 {有强选项，没有}。每格 ΔU、ΔP 的区间下端都 ≥ −δ。
- 全满足 → **PASS**。
- 不满足，且排除了改进（总体 ΔU 上端 < δ）或证实了损失（某格 ΔU 或 ΔP 上端 < −δ）→ **FAIL**。
- 其他 → **INCONCLUSIVE**，该行保持打开。
- 只报告：选中最好选项的比例、随机选择的 U、各线 Δ、两组选择不同的比例。

## 9. 样本量

用整条判定规则模拟（`power.py`，每格 300 次，12 条线，一半案例有强选项）。三种情形依次放大案例间离散和两组之间的分歧：

| 案例 | 真实 ΔU | P(PASS)，三种情形 | P(FAIL)，三种情形 |
|---|---|---|---|
| 20 | 0.25 | 0.86 / 0.83 / 0.69 | 0.04 / 0.02 / 0.03 |
| **24** | **0.25** | **0.91 / 0.89 / 0.80** | 0.04 / 0.05 / 0.05 |
| 40 | 0.25 | 0.98 / 0.99 / 0.97 | 0.01 / 0.01 / 0.02 |
| 24 | 0.15 | 0.55 / 0.52 / 0.37 | 0.25 / 0.26 / 0.24 |
| 40 | 0.15 | 0.79 / 0.73 / 0.59 | 0.20 / 0.26 / 0.28 |
| 24 | 0 | 0.04 / 0.04 / 0.01 | 0.92 / 0.89 / 0.81 |

门槛 24 是最差情形下功效仍有 0.80 的最小试算案例数。真实提高只有 0.15 时，本实验可能给出 FAIL：FAIL 只表示排除了 0.25，不表示没有更小的提高。

## 10. 事先的预期

- 预测 A 组 U 约 0.5–0.6：哪个改动会成功，事先很难看出。
- 预测 ΔU 在 −0.05 到 +0.10 之间，**最可能 FAIL**；ΔP 约 0。
- 预测约三分之一的选择会因备忘录而改变。

## 11. 冻结的文件

工作目录 `/tmp/specialist-5155-20261222/`。用合成数据自检过：种下提高得 PASS，种下损失得 FAIL，两组相同得 FAIL，缺一个答案则拒绝打分。读数据后若脚本报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。

设计者事先看过的：#5352 的清点表（各代路线数、登记数、115 个匹配），以及漏斗实验的文档、脚本和案例文件名。没有看过任何判断、登记或试验的内容。

| 文件 | sha256 |
|---|---|
| `judge.md` | `78671f93ae0cb392c05b5ad0c526dc73b6a9dfb13003cf7ac87cf735a10cdc94` |
| `memo-literature.md` | `b0875898a0e970a71fe0d502741a256661d87e60858914fc16468aaa69675a75` |
| `memo-bottleneck.md` | `7a2db1643cca821661d7ed35724a833a38c61b965071fddb78eb262ad4ed8375` |
| `memo-regime.md` | `d8cbfd571059bbc461e3944148af5ca1cab963da023d61a8b1fd54dbf9f02af4` |
| `extract.py` | `eae85cc4729b1b6845e166b3c8fab2cc43182398eee7891d0dc1dfbcd0f911d4` |
| `facts.py` | `1344401e34d97bcc5778c6e3b4f99fb538ee50f8a29a1a703297394ef21b0e85` |
| `run.py` | `dd29367f86e413ded64ad8e28fbf74f04ee28ff69f3f1366702f6c2de77a3ed2` |
| `score.py` | `0d9955f4ec000700210447cb5cb20784d71edc79782a200e4ffb074826096894` |
| `power.py` | `e74199d53ca00ded363a84be62b01d3350b40f159b043321beca8ed1488eb851` |
| `selftest.py` | `aa5dfda0c9d450f1ba270f5b3b62249755e050543ae5fa074e4f79667c706de6` |

评审提示词全文：

```text
You lead one line of trading-strategy research on crypto perpetual futures. Recent trials have not improved the line, so you must change approach. Below is the evidence you have, then the options for the next approach. Each option is one change to the strategy that would be tested by a replay over the development period against its own control.

Choose the one option you expect to raise the strategy's development Sharpe most over its control. Judge from the evidence and your own knowledge of these markets.

Answer with one JSON object and nothing else:
{"choice": "<option letter>", "why": "<one sentence>"}
```

备忘录提示词（literature）全文：

```text
Recent trials on one line of trading-strategy research on crypto perpetual futures have not improved it, and the lead researcher is about to choose a different approach. You are asked for a short research note first. Work only from the evidence below and your own general knowledge; you have no tools. Do not invent sources or numbers, and say what is missing.

Your subject: what published research and market practice say about this kind of strategy. Which mechanisms are documented to work or to fail for it, at this horizon and in these contracts, and which documented remedy fits the weakness the evidence shows?

Write at most 180 words: your findings, then the two kinds of change to the strategy you would test next, in order, each with its reason, then what would most likely make a change fail here.
```

备忘录提示词（bottleneck）全文：

```text
Recent trials on one line of trading-strategy research on crypto perpetual futures have not improved it, and the lead researcher is about to choose a different approach. You are asked for a short research note first. Work only from the evidence below and your own general knowledge; you have no tools. Do not invent sources or numbers, and say what is missing.

Your subject: the history of trials, on this line and on the other lines. What has already been tried, what did the changes that failed have in common, and what is the one bottleneck (opportunities, signal quality, costs, capital use or tail drawdown) that the readings point to?

Write at most 180 words: your findings, then the two kinds of change to the strategy you would test next, in order, each with its reason, then what would most likely make a change fail here.
```

备忘录提示词（regime）全文：

```text
Recent trials on one line of trading-strategy research on crypto perpetual futures have not improved it, and the lead researcher is about to choose a different approach. You are asked for a short research note first. Work only from the evidence below and your own general knowledge; you have no tools. Do not invent sources or numbers, and say what is missing.

Your subject: the market conditions inside the development period. In which months, years, contracts and directions does the leading trial earn and lose, which market conditions does that match, and what does the strategy lack in the conditions where it loses?

Write at most 180 words: your findings, then the two kinds of change to the strategy you would test next, in order, each with its reason, then what would most likely make a change fail here.
```
