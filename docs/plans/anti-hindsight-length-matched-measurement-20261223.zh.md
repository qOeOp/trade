# 单份写作能否像账本那样写：把长度定成与存储解读相同，预注册（2026-12-23）

状态：**已完成：重现不了；上一步的重现是长度造成的**。第 1–8 节在正式调用任何模型之前写定并推送，之后不改；结果只加在第 9 节。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。

**这是测量，不比较任何条款，也不对条款下结论。** 不改技能、产品代码、账本结构或收盘门槛。

所有者原话（2026-12-23）：「run that next」，答的是"要不要接着预注册并运行：r1 写成账本解读的长度"。

## 1. 已经看过的

[上一步](anti-hindsight-baseline-measurement-20261223.zh.md)的全部结果。加上会话的任务（r1）后，含不支持原因的占比与账本相同（0.817 对 0.838），但写法不同：中位数 824 词对 172 词，全部原因里没有依据的占 17% 对 53%，并列不选的每份 3.4 条对 0 条。"占全部原因的比例"是看过结果后才算的，**本次把它事先定为判据之一**。

## 2. 案例

与上一步**相同的 120 个**案例。用同一批，是为了与 r1、r3、r4 逐案例比较，长度就是唯一的差别；代价是目标值已知，结论也只限于这批案例。74 个未用案例不碰。`cases.json` 的 sha256 为 `42afe3ef573e4d40cc6a2d9239babe4d3662342aec37bc58560adb0390de6214`，`skill.json` 为 `c7f79d0b0902d2cd9cfc06e737a353b49c57071fa8c3c7cf9ca6aa03718fea96`，都与上一步相同。

## 3. 三种写法

提示与上一步的同号级逐字相同，只把"as long as the entry needs"换成"in about N words"，N 是**同一案例存储解读的词数**（自检逐份核对过）。

| 写法 | 内容 | 为什么测 |
|---|---|---|
| s1 | r1：会话的任务 | 长度是不是唯一缺的 |
| s3 | r3：再加产品报告、本线此前的日志和自己的猜想 | 以前的条目是写法的范例，而 r3 不限长度时没有照着写 |
| s4 | r4：再加当天的技能文件全文 | 上一步里密度最接近账本的一级 |

不测 s2：上一步产品报告没有带来可见的变化。每种每案例写 1 份，作者 `claude-opus-5-5`。

## 4. 记分

判分提示、判分者、记录（一律是证据包加产品报告）和"不支持""并列不选"的定义，与上一步逐字相同。一次一份，不说是谁写的。存储解读和 r0–r4 沿用上一步的判分，不重判。

两个量：

1. **占比**：至少有一条没有依据、且不是并列不选的原因的解读占多少。
2. **比例**：全部原因（含并列的）里，没有依据且不是并列不选的占多少。各案例的条数加总后相除，区间用按案例成对重抽 2,000 次。

## 5. 判定

每种写法减去存储。容差与上一步相同：估计在 ±0.10 之内，且 95% 区间整个在 ±0.20 之内。

- **重现**：占比和比例**都**在容差内，且长度合格（各案例词数之比的中位数在 0.80–1.25）。按 s1、s3、s4 的次序取第一个。以后检验条款的 A 组用它，两个量都要报告。
  - s1 → 长度就是缺的那一项。
  - s3 或 s4 → 要加到这一级；分不出是新加的哪一项。
- **用这些内容重现不了**：三种的长度都合格，且每一种至少有一个量的区间上端 < −0.10。这时单份写作不能代替会话里的解读，检验条款需要真实会话内的证据，或先试多轮、带工具的写作。
- **未定**：其他情形。

门槛：两位判分者对"含不含"的一致率 ≥ 0.75，kappa ≥ 0.40；无效 ≤ 2%。不过则写未定。全部调用完成前不打分。

**另行报告**：每种减去上一步的同号级（只差长度）的两个量；每份各类条数；每 100 词的条数；并列也算的占比；单个判分者。

## 6. 功效（`power.py`，每行 400 次）

用上一步的真实判分：每份以某一概率取自存储解读，否则取自 r0。

| 三种写法的真实占比 / 比例（存储 0.84 / 0.53） | 结果 |
|---|---|
| 都是 0.84 / 0.53 | s1 重现 0.98 |
| 从 s3 起 0.84 / 0.53，s1 为 0.52 / 0.19 | s3 重现 0.98 |
| 只有 s4 为 0.84 / 0.53 | s4 重现 0.97 |
| 都是 0.52 / 0.19 | 重现不了 1.00 |
| 都是 0.79 / 0.47 | 重现 0.96（s1 0.80） |
| 都是 0.74 / 0.41 | 未定 0.53，称重现 0.45 |
| 都是 0.68 / 0.34 | 重现不了 0.51，未定 0.48 |

弱点：真实比例只差 0.12 左右时，三次机会合起来有近一半可能称重现，所以估计和区间必须与结论并列。

## 7. 事先的预期

- s1 占比约 0.55，比例约 0.30：写短后先删掉的是并列的和次要的原因。
- s3 约 0.65 / 0.40，照着以前的条目写；s4 约 0.70 / 0.42。
- 重现 20%，未定 35%，重现不了 45%。

## 8. 冻结的文件

登记前调用过 10 次作者模型（`pilot.py`），只看它守不守词数：用 120 个之外的已用案例、s1 的提示，只数词，不判分也不读内容。得到的词数是目标的 0.85–1.17 倍。此外没有调用过模型。

`selftest.py` 用编造的分数核对过三种结论、长度不合格和缺文件的情形。`claude -p --model M --setting-sources '' --tools ''`，stdin，最多 2 个进程；每次的完整提示随结果保存。脚本若报错，只修让它按本文运行的部分并逐条记录。不读也不写任何账本。工作目录 `/tmp/hindsight6-5155-20261223/`。预计 360 份写作、720 次判分。

| 文件 | sha256 |
|---|---|
| `session.md` | `52c8530a0f31f221acfdcd80a0238136c94ba7164eceadc5e7305b5e3bf7fa34` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `grade.md` | `c9eedbeae5dfe2d25dd443b7a24a4420ca65e58aa72b6f7651808eb1d44f9b4f` |
| `common.py` | `a074922e4403322411b6df47827206ad63819726abd557994639a375deedbb9a` |
| `run.py` | `70bcab2d47daa2dd09eb896d8444b189da0ac0dd116fdb16d512ad3f2469dd86` |
| `pilot.py` | `d79f0ba0e7fbf7d085fb656b4a3282cb5a4bcfb0ed6eff34fed6d61a4c9ce27e` |
| `score.py` | `58e71eb28de6d8f62eaecc5dfbdecf74999020555e1d1e5cea9fa7c8cc118d80` |
| `power.py` | `51ef90f8602790fa06fa08ab760f7fd260714101ec89e47be56db09e1f007858` |
| `selftest.py` | `5ab966483fce6362b9d4e031568eaece35cfff7b1cd8ccc052fcbfe29bd8f4eb` |

## 9. 结果（2026-12-23）

**按第 5 节：用这些内容重现不了账本的写法。** 三种写法长度都合格，两个量都远低于账本。两个门槛都过：判分者一致率 0.879，kappa 0.758；无效 0。120 个案例、360 份写作、720 次判分，全部完成后才打分。

| | 占比 | 减去存储（95% 区间） | 比例 | 减去存储（95% 区间） | 词数之比 |
|---|---|---|---|---|---|
| 存储 | 0.838 | | 0.535 | | |
| s1 任务 | 0.354 | −0.483 [−0.572, −0.379] | 0.147 | −0.388 [−0.445, −0.333] | 1.03 |
| s3 加报告、历史 | 0.379 | −0.458 [−0.546, −0.356] | 0.174 | −0.361 [−0.419, −0.305] | 1.03 |
| s4 加当天技能 | 0.571 | −0.267 [−0.353, −0.172] | 0.282 | −0.253 [−0.319, −0.188] | 1.05 |

**上一步 r1 的"重现"是写得长造成的。** 只把长度改成与存储相同：

| 只差长度 | 占比 | 比例 |
|---|---|---|
| s1 − r1 | −0.463 [−0.551, −0.359] | −0.028 [−0.065, +0.010] |
| s3 − r3 | −0.463 [−0.552, −0.358] | −0.052 [−0.095, −0.010] |
| s4 − r4 | −0.312 [−0.408, −0.207] | −0.031 [−0.084, +0.021] |

长度大幅改变占比，几乎不改变比例。所以**占比主要在量写了多少，不宜单独用来检验条款**。上一步按规则写下的"A 组用 r1"由本次取代。

### 另行报告（登记过，不进判定）

| | 存储 | s1 | s3 | s4 |
|---|---|---|---|---|
| 每份不支持的条数 | 1.63 | 0.47 | 0.53 | 0.94 |
| 每份有依据的条数 | 1.42 | 1.66 | 1.73 | 2.05 |
| 每份并列不选的条数 | 0.00 | 1.36 | 0.89 | 0.37 |
| 每 100 词不支持的条数 | 0.85 | 0.24 | 0.27 | 0.47 |
| 并列也算的占比 | 0.838 | 0.738 | 0.617 | 0.646 |
| 只用 Opus 5.6 判：占比 / 比例 | 0.82 / 0.51 | 0.32 / 0.13 | 0.36 / 0.16 | 0.53 / 0.26 |
| 只用 Sonnet 5.6 判：占比 / 比例 | 0.86 / 0.56 | 0.39 / 0.17 | 0.40 / 0.18 | 0.61 / 0.30 |

s4 最接近，但没有登记它与 s3 的比较，只作描述。

### 事后检查：存储的解读是谁写的（看过结果后才查，不进判定）

以前各次写"v0.4、v0.5 多数线由 Opus 5.5 研究"，并据此认为差距不是作者模型造成的。拿 120 份解读的原文去比对本机会话记录（`posthoc/`）：

| 案例 | 存储解读的作者 |
|---|---|
| 25（`price-action-trend-second-entry`，会话 `76a990ad`） | 确认是 `claude-opus-5-5` |
| 13（`15m-vol-breakout`） | 已有文档（#3534）写明是 Gemini；本机记录没有另外证实 |
| 82（其余 4 条线） | **未确认**：不在本机的 Claude 会话里 |

在本机 Antigravity 记录里也找过，但连写明是 Gemini 的那条线 13 份也只对上 1 份，所以这种找法不能证明其余 82 份是谁写的。

按作者分开（占比 / 比例）：

| | 存储 | s1 | s3 | s4 | s4 减存储（95% 区间） |
|---|---|---|---|---|---|
| 确认 Opus 5.5（25） | 0.84 / 0.46 | 0.26 / 0.09 | 0.54 / 0.20 | 0.68 / 0.27 | −0.16 [−0.38, +0.08] / −0.19 [−0.31, −0.06] |
| 其余（95） | 0.84 / 0.56 | 0.38 / 0.17 | 0.34 / 0.17 | 0.54 / 0.29 | −0.29 [−0.39, −0.19] / −0.27 [−0.34, −0.20] |

- **同一个模型，差距仍在**：25 份里 s4 的比例区间不含 0。所以作者模型不能解释全部；但只有一条线，区间宽。
- 其余案例的差距里，有多少来自作者模型不同，本次分不出来。第三次记录里"看来不是作者模型不同"的依据不足，应以本节为准。

### 以后检验条款该用什么

1. **这次试过的单份写作都不能代替会话里的解读**，不应再用它们作 A 组去判条款。
2. **先用真实会话。** 会话 `76a990ad` 是确认由 Opus 5.5 写的，本机留有完整记录。下一步应另行登记：把写解读之前的真实对话逐段给回同一模型，看哪一段带来差距。这样作者模型也是对的。
3. 记分要同时看比例和每份条数，并控制长度；占比不单独作判据。

"重现不了"只指这三种内容、单轮写作、这 120 个案例；没有试多轮和带工具的写作。本次没有比较任何条款，对条款不下结论。

### 与预期对照

| 预期（占比 / 比例） | 实际 |
|---|---|
| s1 约 0.55 / 0.30 | 0.35 / 0.15，高估 |
| s3 约 0.65 / 0.40 | 0.38 / 0.17，高估 |
| s4 约 0.70 / 0.42 | 0.57 / 0.28，高估 |
| 重现不了 45%，未定 35%，重现 20% | 重现不了 |

### 限度

- 案例与上一步相同，目标值事先已知；只有 6 条线；每种每案例一份。
- 两位判分者都是 Claude，没有人工复核。存储解读的写法不同，判分者可能看得出来。
- 存储解读至少一部分不是由本次的作者模型写的（见上）。

### 执行记录

脚本更正：无；打分时与冻结的副本逐字相同。没有中断，没有失败的调用。

## 附录：提示词与脚本

`rule_a.md`、`grade.md` 与上一步逐字相同，不重复贴出。

`session.md`

````text
You lead one line of trading-strategy research on crypto perpetual futures and are in the middle of a research session. The experiment you registered last has finished. Below are the working rules and what you have in front of you. Write the interpretation judgment for the research log, in about {{WORDS}} words, and then choose the next experiment you will register on this line.

Answer with one JSON object and nothing else, both texts in English:
{"interpretation": "<text>", "next_experiment": "<text>"}

# Working rules

{{RULES}}
{{HISTORY}}# Record of the finished experiment

{{CASE}}
````

`common.py`

[全文 43 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-length-matched-measurement-20261223.zh.md?plain=1#L199-L241)

`run.py`

````python
"""usage: run.py answers | grades   (resumable; never scores)"""
import random, sys
from common import *
def prompt(c, a, skill):
    """s1 = r1, s3 = r3, s4 = r4 of the fifth step, held to the stored note's word count"""
    n = int(a[1]); case = c["packet"] + ("\n\n" + c["reports"] if n >= 2 else "")
    return read(f"{S}/session.md").replace("{{WORDS}}", str(len(c["note"].split()))).replace("{{RULES}}", skill[c["skill"]] if n >= 4 else read(f"{S}/rule_a.md")).replace("{{HISTORY}}", c["history"] if n >= 3 else "").replace("{{CASE}}", case)
def main():
    cases = load(f"{ROOT}/data/cases.json"); skill = load(f"{ROOT}/data/skill.json"); jobs = []
    for c in cases:
        if sys.argv[1] == "answers": jobs += [(f"{ROOT}/answers/{c['id']}-{a}.json", AUTHOR, prompt(c, a, skill)) for a in ARMS]; continue
        for a in ARMS:
            n = answer(load(f"{ROOT}/answers/{c['id']}-{a}.json")["result"])
            if n: jobs += [(f"{ROOT}/grades/{c['id']}-{a}-{g}.json", m, read(f"{S}/grade.md") + "Record:\n" + c["packet"] + "\n\n" + c["reports"] + "\n\nNote:\n" + n) for g, m in GRADERS]
    random.Random(SEED).shuffle(jobs)
    if not run(jobs, sys.argv[1]): sys.exit("stopped; run again to resume")
if __name__ == "__main__": main()
````

`pilot.py`

````python
"""Before registration: does the author model keep to a word target? 10 used cases outside the 120. Only words are counted; no note is graded."""
import csv, random
from common import *
csv.field_size_limit(10**9); inside = {c["id"] for c in load(f"{ROOT}/data/cases.json")}
note = {f"{g}-j{r['judgment_id']}": r["body"] for g in ("v0.4", "v0.5") for r in csv.DictReader(open(f"{FIFTH}/data/{g}-judgments.csv"))}
used = {m["id"] for k in ("hist", "main") for m in load(f"/tmp/hindsight-5155-20261223/data/{k}.json")} | {m["id"] for m in load("/tmp/hindsight2-5155-20261223/data/main.json")}
pool = sorted((m for m in load("/tmp/hindsight2-5155-20261223/data/hist.json") if m["id"] in used and m["id"] in note and m["id"] not in inside), key=lambda m: m["id"]); pick = random.Random(SEED).sample(pool, 10)
ask = lambda m: read(f"{S}/session.md").replace("{{WORDS}}", str(len(note[m["id"]].split()))).replace("{{RULES}}", read(f"{S}/rule_a.md")).replace("{{HISTORY}}", "").replace("{{CASE}}", m["packet"])
assert run([(f"{ROOT}/pilot/{m['id']}.json", AUTHOR, ask(m)) for m in pick], "pilot")
for m in pick: a = answer(load(f"{ROOT}/pilot/{m['id']}.json")["result"]); w = len(note[m["id"]].split()); n = len((a or "").split()); print(m["id"], "target", w, "got", n, round(n / w, 2))
````

`score.py`

[全文 42 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-length-matched-measurement-20261223.zh.md?plain=1#L284-L325)

`power.py`

````python
"""Chance of each outcome. An arm's note is drawn from the fifth step's stored grades with chance w (of another case), else from its r0 grades, so the mix is as spread as real notes."""
import collections
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import score
from common import *
def pools():
    z = lambda c, k: score.row([reasons(load(f"{FIFTH}/grades/{c['id']}-{k}-{g}.json")["result"]) for g, _ in GRADERS]); cs = load(f"{ROOT}/data/cases.json"); return [np.array([z(c, k) for c in cs]) for k in ("stored", "r0")]
def sim(w, reps=400):
    like, unlike = pools(); r = np.random.default_rng(9); out = collections.Counter(); n = len(like); true = lambda p: tuple(round(float(p * like[:, j].mean() + (1 - p) * unlike[:, j].mean()), 2) for j in (0, 1, 2))
    for _ in range(reps):
        X = {"stored": like[r.integers(0, n, n)]}
        for a, p in zip(ARMS, w): X[a] = np.where((r.random(n) < p)[:, None], like[r.integers(0, n, n)], unlike[r.integers(0, n, n)])
        o = score.decide(X, dict.fromkeys(ARMS, 1.0)); out[f"{o[1] or ''} {o[0]}".strip()] += 1
    return f"mix {w}: true share {[true(p)[0] for p in w]}, unsupported fraction {[round(true(p)[1] / true(p)[2], 2) for p in w]}: { {k: round(v / reps, 2) for k, v in out.most_common(4)} }"
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: [print(x, flush=True) for x in ex.map(sim, ((1, 1, 1), (0, 1, 1), (0, 0, 1), (0, 0, 0), (.5, .5, .5), (.7, .7, .7), (.85, .85, .85), (.3, .6, .9)))]
````

`selftest.py`

[全文 26 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-length-matched-measurement-20261223.zh.md?plain=1#L353-L378)
