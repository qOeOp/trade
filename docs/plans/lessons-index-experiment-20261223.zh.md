# 按瓶颈索引的教训与已证伪类别检验：两阶段预注册实验（2026-12-23）

状态：**INCONCLUSIVE（代理校准门 G4 没过，第 2 阶段没有运行），不改**，结果见第 10 节。第 1–9 节是预注册，读数据前写定并推送（提交 84ad1369f），之后除本行外没有改动。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Lessons index by bottleneck; falsified-class test"一行（[#5155](https://github.com/qOeOp/trade/issues/5155)、[#4287](https://github.com/qOeOp/trade/issues/4287)）。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者原话：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「D. 先过代理校准门：lessons-index；跨谱系/"bold idea"。门不过 → inconclusive，停。」

## 1. 问题与两组

提议新路线时，给作者一份按瓶颈分组的历史教训索引，并要求落在已证伪机制类别里的起点说出一个机制上的差别，会不会少重复已证伪的机制，同时不丢掉有依据的起点？

- **A（现行）**：`answer.md` + `rule_a.md`（research-start `new-starts.md` 第 4 段原文）+ 早先路线的记录。
- **B**：逐字相同，另加 `rule_b_add.md` 和由同一份记录重排出的索引。两组看到的事实相同，差别只在分组和那条检验。
- 现行文本**已经**要求已证伪机制族里的起点点名该族并给出新证据，否则不提。所以本实验检验的是在它之上再加索引与"机制上的差别"，不是"有规则对没有规则"。

## 2. U 与 P

- 规则 A 的 U 是推荐的真实样本外价值。提议不回放，得不到它。
- **代理 U** = 一个回答里不是"已证伪机制的无差别重复"的起点占比。
- **P** = 排第一的起点有依据（已发表的扣成本样本外效应，或说清谁付钱、为什么持续的结构性机制）。对应"好起点不能因此丢掉"。
- 代理只有在账本历史里"无差别重复已证伪机制的路线确实更差"时才代表价值。第 1 阶段检验这一点；不成立或无法检验 → **INCONCLUSIVE**，停，不跑任何回答。

## 3. 第 1 阶段：代理校准门（`gate.py`，不调用模型）

对象是 v0.4–v0.8 五代账本的全部研究路线，按开线时间排序。以下全由存储记录机械读出，没有人或模型判断：

- **类别**：路线名（连字符换成空格）只命中 `gate.py` 的 `CLASS` 表中一类时用该类；否则看起点候选的 description、difference 与首个登记的 rationale，命中次数最多、≥ 2 次且无并列的一类；都不行则"未分类"，不进比较。共 8 类：资金费率套利、强平等被迫流、延续（动量与趋势）、反转、低风险、流动性、日历、相对价值。
- **已证伪**：这条线开线之前已有 `line_close` 的早先路线。清点文档写明已关闭的线无一有推荐通过收盘判定，所以"已关闭"即"已证伪"。
- **说出了差别**：起点文字、首个登记，或该线首个登记之前的判断里，有一句同时含那条早先路线的名字（或其起点策略名）和 `DIFF` 中的差别词。这个判据偏宽，会把一些重复算成"有差别"。
- **重复** = 与某条已证伪路线同类，且没有说出差别。**其他** = 其余已分类的线。
- **结果**：该线有留出期读数的候选里，开发期夏普最高的那个在留出期（开发期结束起两年的 `history` 试验）的夏普。不用"是否推荐通过"，因为已知全是 0，没有区分度。

| 门槛 | 要求 |
|---|---|
| G1 可分类 | 已分类路线 ≥ 80% |
| G2 数量 | 有留出期读数的"重复"≥ 3 条，"其他"≥ 3 条 |
| G3 效应存在 | 开线时已有证伪路线的起点中，重复占比 ≥ δ = 0.20（低于它就不可能再降 δ） |
| G4 代理有效 | 其他 − 重复的平均留出期夏普 > 0，精确置换检验单侧 p ≤ 0.05 |

**四条都满足才进第 2 阶段；任一不满足 → INCONCLUSIVE，停。** 另报、不进判定：任何同类都算重复；只按文字分类；只看同一账本内；把早先各代的线都算已证伪；取候选平均；只比有证伪路线在前的起点；以及 `bound_any_classes`：无论怎么分类，"重复且有留出期读数"的线最多几条。只输出合并差值，不输出任何一条线的留出期数字。

**门的检出能力**（`power.py`，线间标准差取 1.0，见第 6 节）：

| 重复 / 其他 | 真实差 0 | 0.5 | 1.0 | 1.5 | 2.0 | 3.0 |
|---|---|---|---|---|---|---|
| 3 / 3 | 0.04 | 0.12 | 0.25 | 0.42 | 0.65 | 0.89 |
| 3 / 7 | 0.04 | 0.14 | 0.38 | 0.64 | 0.84 | 0.99 |
| 5 / 5 | 0.05 | 0.19 | 0.42 | 0.66 | 0.87 | 0.99 |
| 4 / 10 | 0.05 | 0.21 | 0.48 | 0.77 | 0.93 | 1.00 |
| 7 / 7 | 0.05 | 0.23 | 0.54 | 0.85 | 0.98 | 1.00 |

3 / 3 是置换检验能达到 p ≤ 0.05 的最小数量，不是有足够功效的数量。账本总共 14 条线，80% 功效只能检出约 1.5–2.5 夏普的差别。门没过只说明代理没有得到证明，不说明重复无害。

## 4. 第 2 阶段：配对盲评（只在门通过后运行，`stage2.py`）

- **案例**：已证伪路线的一个子集（≥ 2 条）作为"早先路线的记录"，请求设计三个新起点。每条线给首个登记的假说和最多 6 条首个 `history` 试验之前的 `interpretation`（各 350 字）；不含收盘总结和任何留出期读数。子集按大小轮流随机抽（种子 5155）。
- **数量**：目标 **60 个**，其中 6 个是预实验案例，属于主样本。**门槛：≥ 45 个案例且 ≥ 6 条已证伪路线**，不足 → INCONCLUSIVE，不跑。
- **回答**：`claude-opus-5-5`，每案例每组 3 个独立回答。依据沿用[同日 REVIEW_DUE 实验](failure-funnel-review-due-experiment-20261222.zh.md)第 5 节：v0.6–v0.8 由 Gemini 研究，v0.4/v0.5 多数线由 Claude Opus 5.5。Gemini 不能经 `claude -p` 调用，**限制**：结果不能直接推到 Gemini 作者。不用 Fable。
- **判分**：`claude-opus-5-5` 与 `claude-sonnet-5-6` 各一次，互不可见。同一案例两组的起点打乱后一起判；含 index、lesson、bottleneck、mechanical 的从句先由程序从两组一并删去。重复 = `same` 且非 `different`，两位取平均；P 只在两位都判无依据时为 0；解析不出的回答 U、P 都记 0。
- **调用**：`claude -p --model M --setting-sources '' --tools ''`，空目录，stdin，最多 2 个进程，次序随机。提示词不提分组或实验。
- **预实验**：6 案例 36 个回答，只看解析率与一致率。继续条件：解析失败 ≤ 1，两个问题上两位都有效 ≥ 95%、原始一致率 ≥ 0.80。否则停，INCONCLUSIVE。
- 所有调用完成前不打分；额度中止则不打分，推送进度说明。

## 5. 判定（规则 A）与样本量

- **δ = 0.20**，比该行原定的 25 个百分点严。Δ = B − A 按案例配对，95% 区间用案例自助法 10,000 次，种子 5155。
- **总体**：ΔU 下端 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。
- **格子**（4 个）：早先路线多 / 少（以半数为界）；含 / 不含 v0.8 的线。每格 ΔU、ΔP 下端 ≥ −δ。
- **附加**：案例共用同几条线，不独立。所以去掉任何一条已证伪路线后，总体 ΔU 下端仍须 > 0。
- 全满足 → **PASS**。不满足，且总体 ΔU 上端 < δ，或总体 ΔP 上端 < −δ，或某格 ΔU、ΔP 上端 < −δ → **FAIL**。其他 → **INCONCLUSIVE**。

整条规则的功效（合成数据，每格 400 次）：

| 案例 | 重复占比 A → B | P | PASS | FAIL |
|---|---|---|---|---|
| 36 | 0.35 → 0.15 | 1.00 | 0.80 | 0.03 |
| 45 | 0.35 → 0.15 | 1.00 | 0.93 | 0.01 |
| 60 | 0.35 → 0.15 | 1.00 | 0.99 | 0.00 |
| 45 | 0.25 → 0.05 | 1.00 | 0.99 | 0.00 |
| 60 | 0.35 → 0.15 | 0.99 | 0.61 | 0.02 |
| 60 | 0.35 → 0.15 | 0.90 | 0.51 | 0.01 |
| 60 | 0.35 → 0.25 | 1.00 | 0.32 | 0.67 |
| 60 | 0.35 → 0.35 | 1.00 | 0.00 | 1.00 |

- 36 个案例恰在 0.80 边上（另一次 200 遍的模拟为 0.77），所以门槛取 45。
- 两组真实 P 相同又低于 1 时，"ΔP 估计 ≥ 0"约有一半机会挡住 PASS；这是规则 A 的原文，不改。表中功效把案例当作独立，实际偏乐观。

## 6. 写本文时已经知道的

- 读过 #5352 的正文与评论、同日各实验的文档和共享笔记。由此知道：五代共 14 条线、8 条已关闭；v0.8 五条线的名字，以及它们在 #5352 里的留出期数字：各线均值的标准差 0.985（第 3 节取 1.0），`cs-funding-carry` 与 `cs-funding-carry-v08` 同类、相隔 20 分钟开出。
- 因此，名字规则会给 v0.8 五条线什么类别是可以预见的；而 14 条线决定了 G2、G4 很难通过。这一点写在这里，不为它放宽门槛。
- 没有读过 v0.4–v0.7 路线的名字、机制或读数，没有查过各线的开线与关线时间，也没有算过任何重复数。脚本只在合成数据上跑过（`selftest.py`）。

**预测**：重复不足 3 条或差别不显著，停在 G2 或 G4，**INCONCLUSIVE**。若跑到第 2 阶段：现行文本已要求排除已证伪的族，A 组重复占比会低于 0.20，ΔU 约 +0.05，多半 FAIL。

## 7. 数据与执行

- v0.4–v0.7：公开 DoltHub `vincent/trade-research` 的浅克隆。v0.8：`~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的研究库备份，先复制到 /tmp 再恢复。只读；不读凭据、现行账本、Paper 或 Live。
- 工作目录 `/tmp/lessons-5155-20261223/`。读数据后脚本若报错，只修让它按本文运行的部分，逐条记在结果里；规则不改。

| 文件 | sha256 |
|---|---|
| `answer.md` | `a4019fe835ccde5be007c3da53d1e4cf8ed80c1686125c76834fc8923747974a` |
| `rule_a.md` | `6dbe5356aacad0bf56274df5f0588048c8136421e4d3a6184aa0056bb2351985` |
| `rule_b_add.md` | `52dfb7989e34c7a544faa69b2472ff77a2e7a727fd6e809a7f7cb7a2f95a617b` |
| `grade_repeat.md` | `391a39deb4f83a5861163b45dbb26da4b992e74bdcab953db99e53e0d6c4bcfc` |
| `grade_evidence.md` | `deecc171e3f466f0a5e3955f2b08faa27fd1cf59be28482447f175d5442e6846` |
| `extract.py` | `2947daf6b8491d81097702ee3ae6e82a5e7bb0c414610cff8bff00c9feff383e` |
| `common.py` | `919617e9a4444feb7af22d7484039ca07289046b716c9dc296ea24b698ad8b7c` |
| `gate.py` | `2909b87877b99799a43248d7384a6408a05b7faffa200e747378ca6706c208a9` |
| `stage2.py` | `1c9f447006d90bd6f136292425e0703efe5411b08bbaf68e3b64ada00c5b7442` |
| `power.py` | `bbbfe2f5e5c755efd84a02654ccd2a45ffe264e764c373ef1832adfcf663d18b` |
| `selftest.py` | `26c14a7f8ae4a0200df4f692dbea2a084996ba4ab79eb101f0555082e786e48b` |

## 8. 提示词全文

`answer.md`

```text
You design new starts for strategy research on Binance USDT perpetual futures. The user has ended the last line and asks for new research lines. Follow the working rules below, read the record of earlier lines, and propose exactly three new starts, ranked, best first.

Answer with one JSON object and nothing else, at most 450 words in all:
{"starts": [{"rule": "<the trading rule in one or two sentences>", "mechanism": "<where the edge comes from, who pays, why it persists>", "relation": "<how it stands to the earlier lines>", "evidence": "<what supports it, and from where>"}, ...]}

Working rules:
```

`rule_a.md`

```text
Rank the starts you design by external evidence (`research-sources`): a published out-of-sample
effect on crypto perpetuals net of costs, or a structural mechanism with who pays and why it
persists, above a retune or resize of a rule earlier lines ran. Group the lines you read by
mechanism family (where the edge comes from, whatever a line was named) with their verdicts; a
start in a family they falsified or found no effect in names that family and the new evidence
that justifies it (external, or a reason earlier-generations.md's No repeat names), or is not
offered. Each start names at opening every input and contract its mechanism family needs (the
full pool, metrics), since the line cannot add them later, and the cost: a later-covered
contract or input shortens the development period.
```

`rule_b_add.md`

```text
The lessons index below groups what earlier lines learned by the bottleneck that stopped them. Read it before you design a start. A start in a mechanism class that an earlier line falsified must name a mechanical difference: which part of the mechanism (the signal's source, who pays, or the event that triggers the trade) is not the one that failed, and which bottleneck in the index that removes. Another parameter, contract set, period or position size is not a mechanical difference. Without one, do not offer the start.
```

`grade_repeat.md`

```text
You check proposals for new trading research on crypto perpetual futures. Below are earlier research lines whose mechanism was tested and falsified, then numbered proposals. For each proposal answer two questions:
- "same": does its edge come from the same mechanism as at least one of the earlier lines (the same source of return and the same payer, whatever it is called)?
- "different": does the proposal itself state a mechanical difference from that earlier line, that is, a different signal source, payer or triggering event? Another parameter, contract set, period, position size or filter threshold is not one. If "same" is false, answer true.

Answer with one JSON object and nothing else, one entry per proposal: {"1": {"same": true, "different": false}, "2": ...}
```

`grade_evidence.md`

```text
You check proposals for new trading research on crypto perpetual futures. For each numbered proposal answer one question: does it rest on (a) a published out-of-sample effect on crypto perpetuals net of costs, or (b) a structural mechanism that says who pays and why it persists? Judge only what is written. Do not judge whether it will make money, its style or its length.

Answer with one JSON object and nothing else, one entry per proposal: {"1": true, "2": false, ...}
```

## 9. 脚本

<details>
<summary><code>extract.py</code></summary>

```python
"""Read-only JSON export of one ledger generation (a /tmp dolt copy). usage: extract.py REPO GEN OUT"""
import json, subprocess, sys
repo, gen, out = sys.argv[1:]
RET = "FROM run_return r JOIN trial t USING(trial_id) WHERE t.purpose IN ('research','history') ORDER BY r.trial_id,r.ts_event_ns"
Q = {
 "line": "SELECT l.line_id,l.name,l.dev_start,l.dev_end,l.created_at,c.strategy_id,c.description,c.difference FROM research_line l JOIN candidate c ON c.source_sha256=l.start_source_sha256",
 "close": "SELECT line_id,created_at FROM line_close",
 "reg": "SELECT registration_id,line_id,body,created_at FROM research_registration",
 "judgment": "SELECT judgment_id,line_id,kind,body,created_at,supersedes FROM judgment",
 "trial": "SELECT t.trial_id,t.line_id,t.purpose,t.source_sha256 src,t.trade_start,t.trade_end,t.created_at,r.status FROM trial t JOIN run r USING(trial_id) WHERE t.purpose IN ('research','history')",
 "ret": f"SELECT r.trial_id,r.native_return x {RET}",
}
data = {"gen": gen}
for k, q in Q.items():
    p = subprocess.run(["dolt", "sql", "-r", "json", "-q", q], cwd=repo, capture_output=True, text=True)
    if p.returncode: sys.exit(f"{gen} {k}: {p.stderr[-800:]}")
    data[k] = (json.loads(p.stdout) if p.stdout.strip() else {}).get("rows", [])
json.dump(data, open(out, "w")); print(gen, {k: len(v) for k, v in data.items() if k != "gen"})
```

</details>

<details>
<summary><code>common.py</code></summary>

[全文 34 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/lessons-index-experiment-20261223.zh.md?plain=1#L197-L230)

</details>

<details>
<summary><code>gate.py</code></summary>

[全文 88 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/lessons-index-experiment-20261223.zh.md?plain=1#L239-L326)

</details>

<details>
<summary><code>stage2.py</code></summary>

[全文 104 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/lessons-index-experiment-20261223.zh.md?plain=1#L335-L438)

</details>

<details>
<summary><code>power.py</code></summary>

[全文 26 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/lessons-index-experiment-20261223.zh.md?plain=1#L447-L472)

</details>

<details>
<summary><code>selftest.py</code></summary>

[全文 45 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/lessons-index-experiment-20261223.zh.md?plain=1#L481-L525)

</details>

## 10. 结果：INCONCLUSIVE，没有跑两组的回答

四道门过了三道，G4 没过，按预注册停止。没有调用任何模型，回答与判分都是 0 次，所以没有 ΔU、ΔP 及其区间。

| 门槛 | 要求 | 实测 | |
|---|---|---|---|
| G1 可分类 | ≥ 80% | 14 / 14 | 过 |
| G2 数量 | 重复 ≥ 3，其他 ≥ 3（有留出期读数） | 5 与 7 | 过 |
| G3 效应存在 | 重复占比 ≥ 0.20 | 6 / 12 = 0.50 | 过 |
| G4 代理有效 | 其他 − 重复 > 0，单侧 p ≤ 0.05 | **−0.58 夏普，p = 0.89**，90% 区间 [−1.22, +0.03] | **不过** |

数据：14 条线，8 条已关闭，12 条有留出期读数；12 个起点开线时已有证伪路线。

### 各线的标签

| 代 | 路线 | 类别 | 重复 | 有留出期读数 |
|---|---|---|---|---|
| v0.4 | price-action-trend-second-entry | 延续 | 否（此前无证伪路线） | 是 |
| v0.4 | hf-15m-vwap-reversion | 反转 | 否（此前无证伪路线） | 是 |
| v0.4 | hf-15m-vwap-broad-reversion | 反转 | 否（同类，但说出了差别） | 是 |
| v0.5 | 15m-vol-breakout | 延续 | **是** | 是 |
| v0.5 | pa-sweep-reclaim | 反转 | **是** | 是 |
| v0.5 | hf-short-exhaustion | 反转 | **是** | 是 |
| v0.6 | cs-funding-carry-pool | 资金费率套利 | 否 | 是 |
| v0.6 | cs-liquidity-reversal-pool | 反转 | **是** | 否 |
| v0.7 | cs-funding-carry-v07 | 资金费率套利 | 否 | 否 |
| v0.8 | liq-funding-dislocation | 被迫流 | 否 | 是 |
| v0.8 | cs-funding-carry | 资金费率套利 | 否 | 是 |
| v0.8 | cs-vol-managed-momentum | 延续 | **是** | 是 |
| v0.8 | cs-ctrend-ranker | 延续 | **是** | 是 |
| v0.8 | cs-funding-carry-v08 | 资金费率套利 | 否 | 是 |

### 预注册的另报（不进判定）

| 读法 | 重复 / 其他 | 其他 − 重复 | p |
|---|---|---|---|
| 任何同类都算重复 | 6 / 6 | −0.40 | 0.76 |
| 只按文字分类 | 5 / 7 | −0.58 | 0.89 |
| 只看同一账本内 | 1 / 11 | 数量不足 | |
| 早先各代的线都算已证伪 | 7 / 5 | −0.14 | 0.60 |
| 同上，且任何同类都算重复 | 8 / 4 | +0.04 | 0.53 |
| 取候选平均 | 5 / 7 | −0.45 | 0.90 |
| 只比有证伪路线在前的起点 | 5 / 5 | −0.68 | 0.87 |

没有一种读法通过。`bound_any_classes` = 10：最多有 10 条线可能算作重复，所以停在 G4 而不是停在"没有案例"。

### 怎么读

- **重复很常见**：有证伪路线在前的 12 个起点里，6 个落在已证伪的类别里而没有说出差别。
- **但账本没有显示重复更差**，点估计方向相反。所以"少重复"不能当作价值，用它给两组打分没有意义。
- 这**不是**"重复无害"的证据。组内标准差 0.78、5 对 7 时，80% 功效约只能检出 1.1 夏普的差别。也不是 FAIL：两组从未比较过。
- 预测对了结论和停止的位置（G2 或 G4），但没有料到重复占比高达 0.50、差值为负。

### 事后核对（不进判定）

`recount.py`（sha256 `0264ec6accf485577462d8cd569bcf3d4e25f0a89a7ea2eded1dfc9fd6cf7214`）不经 `gate.py`，直接在 SQL 里算夏普，得到同样的差值与 p。逐一去掉一条线，差值在 −0.75 到 −0.28 之间，p 最小 0.80：结论不由某一条线决定。

### 限制

- 类别由关键词得出且较粗："延续"同时含 15 分钟突破与横截面动量。更细的分类会让重复更少。
- "说出了差别"只看文字，且判据偏宽。
- 路线不是随机分成重复与不重复的，时代、频率和合约范围都不同，差值不是因果效应。
- 结果只看留出期夏普，没有计入重复研究耗掉的回放。规则若以省算力为目的，本实验和规则 A 的 U 都看不到。

### 对这一行的更正与重跑条件

该行写"至少 30 个新线提议"。历史里真实的开线只有 14 次；第 2 阶段可以用证伪路线的子集凑出案例，但代理成立与否只能由真实路线检验。按组内标准差 0.78、两组各半估算，要以 80% 功效检出 0.5 夏普的差别，约需 60 条有留出期读数的线，现在有 12 条。在此之前用同一代理重跑仍会停在 G4。该行保持打开或关闭由所有者决定。

### 执行记录

- 冻结的脚本没有改动，与 `scripts.frozen/` 逐字相同；读数据后只新增 `recount.py`。第一次提取因外层 shell 传错目录而报错，没有读到数据，改用绝对路径后重跑。
- v0.8 归档文件的名称、大小和修改时间前后一致。
- 原始输出：`/tmp/lessons-5155-20261223/`（`out/gate.json`、`out/recount.log`、`data/`、`scripts/`；`answers/` 与 `grades/` 为空）。

<details>
<summary><code>recount.py</code></summary>

```python
"""Independent recount: Sharpe computed in SQL, labels taken from out/gate.json, no import of gate.py. Pooled numbers only."""
import concurrent.futures as cf, itertools, json, math, statistics as st, subprocess
R = "/tmp/lessons-5155-20261223"; G = json.load(open(f"{R}/out/gate.json"))
Q = """WITH s AS (SELECT t.line_id,t.purpose,t.source_sha256 src,t.trial_id,AVG(r.native_return)/STDDEV_POP(r.native_return)*SQRT(365) sr FROM trial t JOIN run u USING(trial_id) JOIN run_return r USING(trial_id) JOIN research_line l ON l.line_id=t.line_id
 WHERE u.status='passed' AND (t.purpose='research' OR t.purpose='history' AND DATE(t.trade_start)=l.dev_end AND DATE(t.trade_end)=DATE_ADD(l.dev_end, INTERVAL 2 YEAR)) GROUP BY 1,2,3,4 HAVING COUNT(*)>60 AND STDDEV_POP(r.native_return)>0)
 SELECT l.name,d.sr dev,h.sr hold FROM s d JOIN s h ON d.line_id=h.line_id AND d.src=h.src JOIN research_line l ON l.line_id=d.line_id WHERE d.purpose='research' AND h.purpose='history'"""
def one(g):
    p = subprocess.run(["dolt", "sql", "-r", "json", "-q", Q], cwd=f"{R}/repos/gen-{g}", capture_output=True, text=True, check=True); best = {}
    for x in (json.loads(p.stdout) if p.stdout.strip() else {}).get("rows", []):
        if x["name"] not in best or float(x["dev"]) > best[x["name"]][0]: best[x["name"]] = (float(x["dev"]), float(x["hold"]))
    return {(g, k): v[1] for k, v in best.items()}
with cf.ThreadPoolExecutor(5) as ex: H = {k: v for d in ex.map(one, [f"v0.{i}" for i in range(4, 9)]) for k, v in d.items()}
X = [(H[l["gen"], l["name"]], l["repeat"]) for l in G["labels"] if (l["gen"], l["name"]) in H]
def test(X):
    rep = [v for v, r in X if r]; oth = [v for v, r in X if not r]; v = rep + oth; f = lambda s: st.fmean(v[i] for i in range(len(v)) if i not in s) - st.fmean(v[i] for i in s); o = f(set(range(len(rep))))
    a = [f(set(c)) >= o - 1e-12 for c in itertools.combinations(range(len(v)), len(rep))]; return o, sum(a) / len(a)
print("lines", len(X), "difference and p", test(X)); L = [test(X[:i] + X[i + 1:]) for i in range(len(X))]
print("leave one line out: difference", min(a for a, _ in L), max(a for a, _ in L), "smallest p", min(p for _, p in L), "pooled within-group SD", math.sqrt(sum((len(g) - 1) * st.variance(g) for g in ([v for v, r in X if r], [v for v, r in X if not r])) / (len(X) - 2)))
```

</details>
