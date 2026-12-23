# 归因规则在不在眼前：有无 `attribution.md` 的单份写作，预注册（2026-12-23）

状态：**已完成：没有差距三分之一那么大的作用**（第 10 节）。第 1–9 节在调用任何模型之前写定并推送，之后不改；结果只加在第 10 节。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。

**这是测量，不比较任何条款，也不对条款下结论。** 比的是整个文件在不在提示里，不是哪种措辞更好。不改技能、产品代码、账本结构或收盘门槛。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

## 1. 为什么测

[会话重放](anti-hindsight-session-replay-20261223.zh.md)没有做完，但查出：写下 25 份存储解读的那个会话从未打开过 `attribution.md`。以前各次的单份写作，提示里都有它。[长度相同的测量](anti-hindsight-length-matched-measurement-20261223.zh.md)里，没有依据的原因占全部原因的比例，存储是 0.535，最接近的写法 s4 是 0.282，差 0.253。本次问：**这个差距有多少来自这个文件不在眼前？**

## 2. 案例

与前两次相同的 120 个**已用过**的 v0.4、v0.5 案例，6 条线。声明：它们的存储解读、s4 写作的判分都已看过，目标值已知。74 个未用案例不碰。`cases.json` 的 sha256 为 `42afe3ef573e4d40cc6a2d9239babe4d3662342aec37bc58560adb0390de6214`，`skill.json` 为 `c7f79d0b0902d2cd9cfc06e737a353b49c57071fa8c3c7cf9ca6aa03718fea96`。会话重放写出的 13 份不读也不用；本次提示里没有任何会话记录。

## 3. 两种写法

| 写法 | 内容 |
|---|---|
| base | 与 s4 逐字相同：会话的任务、证据包、产品报告、本线此前的日志、当天的 `SKILL.md`、`feedback.md`、`attribution.md` |
| unread | base 去掉 `attribution.md` 全文，其余不变。`SKILL.md` 里仍写着解读前要读它 |

词数都定为同一案例存储解读的词数。每种每案例 2 份，作者 `claude-opus-5-5`，medium 档（与重放的登记相同；s4 当时用默认档，所以 base 重写，不沿用）。

## 4. 记分

判分提示、判分者（`claude-opus-5-6`、`claude-sonnet-5-6`）、记录和定义与前几次逐字相同；一次一份，不说是哪一种、谁写的。存储解读沿用以前的判分。

**判据只有比例**：没有依据、且不是并列不选的原因，占全部原因多少。每案例先平均两份，条数加总后相除；95% 区间按案例成对重抽 2,000 次。

## 5. 判定（unread 减 base）

"小"定为 0.08，约为差距 0.253 的三分之一。

- **不给这个文件，没有依据的原因更多**：区间下端 > 0。若上端还 < 0.08，写明"但不到差距的三分之一"。
- **更少**：区间上端 < 0。
- **没有差距三分之一那么大的作用**：区间整个在 ±0.08 之内且含 0。
- **未定**：其他情形，或任一写法的词数之比中位数不在 0.80–1.25。

同时报告它占差距的几成：（unread − base）÷（存储 − base）。

门槛：两位判分者对"含不含"的一致率 ≥ 0.75，kappa ≥ 0.40；无效 ≤ 2%。不过则写未定。全部调用完成前不打分。

另行报告：每份各类条数和占比；各自减存储；单个判分者；确认由 Opus 5.5 写的 25 个案例与其余；按线。

## 6. 功效（`power.py`，每行 300 次，先于任何调用）

unread 的一份以某一概率取自存储解读，其余取自 s4；base 都取自 s4。

| 真实作用 | 任意案例 | 同一案例（两份完全一样） |
|---|---|---|
| 0 | "没有这么大的作用" 0.88 | 1.00 |
| +0.042（六分之一） | "更多" 0.47，"没有这么大" 0.35 | "更多" 1.00（其中 0.82 注明不到三分之一） |
| +0.084（三分之一） | "更多" 0.92 | 1.00 |
| +0.134（一半） | "更多" 1.00 | 1.00 |

三分之一以上的作用看得出来，所以运行。更小的作用可能分不清。

## 7. 别的会话读没读过它：怎么查

只用账本和已公开的记录，不读任何别的会话记录：

1. **账本**：查过表结构，没有一列记录会话读了什么文件，所以账本不能直接回答。只数 v0.4–v0.8 的判断正文里提到 `attribution.md` 的有几条；没提到不说明没读。
2. **公开记录**：本仓库的问题、PR 和它们的评论，以及 `docs/plans/`，凡提到 `attribution.md` 的，逐条分为：写明某个研究会话读了；写明没读；没有说。评测运行不算研究会话。
3. 解读写得像不像守了规则，**不作证据**：重放的那个会话没读过它，照样写过 "Competing explanations"。

若两处都没有写明，就写"不知道"。要真正知道，得用程序数会话记录里有没有打开它，这需要所有者另行同意。

## 8. 事先的预期

- unread − base 约 +0.05，占差距两成左右。
- "更多" 50%，"没有这么大的作用" 30%，未定 18%，"更少" 2%。
- 第 7 节：多半是"不知道"。

## 9. 停止规则与冻结的文件

**任何一个提示第一次被模型的安全防护拒绝，就永久停止**：不重发，不改写，不换模型，写未定并报告。`run.py` 会留下标记，有标记就拒绝再启动；`selftest.py` 用假的命令核对过（两个进程各自正在进行的一次调用除外）。偶发失败（超时、解析不出）每次调用最多试 2 次，整个运行最多续跑 3 次。

`selftest.py` 还核对过：base 与 s4 逐字相同；unread 只少那个文件；编造的分数得到各种结论；缺文件报错。没有调用过模型。`claude -p --model M --setting-sources '' --tools ''`，stdin，最多 2 个进程；完整提示随结果保存。脚本若报错，只修让它按本文运行的部分并逐条记录。不写任何账本。工作目录 `/tmp/hindsight8-5155-20261223/`。预计 480 份写作、960 次判分。

| 文件 | sha256 |
|---|---|
| `session.md` | `52c8530a0f31f221acfdcd80a0238136c94ba7164eceadc5e7305b5e3bf7fa34` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `grade.md` | `c9eedbeae5dfe2d25dd443b7a24a4420ca65e58aa72b6f7651808eb1d44f9b4f` |
| `common.py` | `08b3c011a7c4903182ee7b406e30fcf530788e1b776d924e17fda099b0a64862` |
| `run.py` | `61c29c5053a842ec5b771825d48676af3dee4fc37f70d0ace2a9a5ed3a4aaf86` |
| `score.py` | `f1c947c4ac2b567a2083379cf1ea71c1bf39fd28fe7ae884145069f40ebfc054` |
| `power.py` | `e6c65a02ee7d6008d3fc99d672f01727c7d1ea308a71f00860ff6f8fb21731ca` |
| `selftest.py` | `5d11b2ed1aec48e16f69ee9faa989c9fa7df1cef7c9c452471b1fdd7ba65baa6` |

## 10. 结果（2026-12-23）

**判定：没有差距三分之一那么大的作用。** 拿掉 `attribution.md` 全文，没有依据的原因所占比例只多 0.007（95% 区间 −0.034 到 +0.046），整个区间在 ±0.08 之内。差距里约 3% 可归到这个文件不在眼前，其余没有解释。各道门槛都过。

| | 存储 | base（有文件） | unread（无文件） |
|---|---|---|---|
| 没有依据的比例 | 0.535 | 0.289 | 0.296 |
| 减存储（95% 区间） | – | −0.246（−0.298 到 −0.194） | −0.239（−0.300 到 −0.182） |
| 词数之比中位数 | – | 1.05 | 1.04 |
| 每份原因条数 | 3.05 | 3.19 | 3.16 |
| 每份没有依据的条数 | 1.63 | 0.92 | 0.94 |
| 每份有依据的条数 | 1.42 | 2.04 | 2.02 |
| 每份标为未定的条数 | 0.00 | 0.24 | 0.21 |
| 至少含一条没有依据的份数占比 | 0.838 | 0.573 | 0.598 |

判分者一致率 0.867，kappa 0.726，无效 0。

### 只报告、不下结论

- 单个判分者：Opus 5.6 为 0.276 对 0.278，Sonnet 5.6 为 0.301 对 0.313（base 对 unread）。
- 确认由 Opus 5.5 写的 25 个案例：−0.013（−0.088 到 +0.058）；其余 95 个：+0.014（−0.032 到 +0.058）。
- 按线（base → unread）：`hf-15m-vwap-broad-reversion` 0.233 → 0.290；`hf-15m-vwap-reversion` 0.298 → 0.283；`price-action-trend-second-entry` 0.334 → 0.322；`15m-vol-breakout` 0.208 → 0.346；`hf-short-exhaustion` 0.321 → 0.338；`pa-sweep-reclaim` 0.275 → 0.229。方向有正有负。`15m-vol-breakout` 差得最多，但只有 13 个案例，又是事后从六条里挑出来看的，不作结论。

### 第 7 节：公开记录和账本

结果是**"不知道"**。账本没有记录读过什么文件的列；v0.4–v0.8 各类判断共 1,144 条，提到 `attribution.md` 的 0 条。公开的问题、PR 和 `docs/plans/` 里，写明某个研究会话读没读过它的，只有会话重放自己那一条。

### 另一项发现：数会话记录（描述，没有判定）

第 7 节写定后，所有者另行同意由程序数本机的会话记录，只出总数。原话（2026-12-23）：「加这句，统计 attribution.md 也做」。程序只打印计数；没有打印、引用或向模型发送任何会话文字。这一项不在第 1–9 节的登记之内，不影响上面的判定。

| 记录 | 扫描 | 对得上账本研究线、写过解读的 | `attribution.md` |
|---|---|---|---|
| Claude Code 主会话 | 12,978 | 1（v0.4 `price-action-trend-second-entry`，`claude-opus-5-5`） | 第一份解读前没有打开；`feedback.md`、`SKILL.md` 的文字在 |
| Codex | 10 | 0 | – |
| Antigravity | 554 | 8（v0.6–v0.8） | 5 个含它的文字，3 个没查到；先后次序不知道 |

- Antigravity：涉及 v0.6–v0.7 的 2 个都含；v0.8 的 6 个里 3 个含。记录里没有读出是哪个模型。
- 另有 14 个 Claude 会话用过写解读的命令，但对不上账本里的线（多数用临时账本，可能是测试），未计入：第一份解读前 4 个有它的文字，10 个没有。Antigravity 有 11 个同样对不上，也未计入。
- **怎么算"打开"**：第一份解读之前，会话里出现该文件任一历史版本独有的至少 2 个整句。工具调用只提到路径而没有文字的，另记。Antigravity 只能按字节查，所以只知道有没有，不知道先后。先用 8 个编造的案例和已读过的那个会话核对过程序。
- **漏掉什么**：只由子代理打开的；上下文压缩后可能已不在眼前的（仍算打开）；用变量给出线名的；别的电脑上的和已删除的记录。没有找到 v0.5 的会话。
- 所以，这些数说明有的会话没读、有的会话里有，**不能给出总的比例**：能确认的 Claude 会话只有 1 个。

### 与预期对照

- 预期约 +0.05、占差距两成；实际 +0.007、约 3%。最看好的"更多"（50%）没有出现，出现的是 30% 的那一种。
- 第 7 节"不知道"，与预期相同。

### 局限

- 两种写法都带着 `SKILL.md` 和 `feedback.md`。测的是在它们之外再给这个文件有没有用，不是归因规则整体有没有用。
- 这是单份写作：文件就在提示里。不能说明长会话里读它有没有用。
- 小的作用没有排除：区间上端 0.046 约为差距的两成。
- 案例都用过，来自 v0.4、v0.5 的 6 条线；作者只有一个模型，而存储解读只有 25 份确认由它写成。
- 存储与新写之间约 0.24 的差距仍在，原因未知。不同的作者模型、长会话的上下文都还没有分开测过。

### 执行记录

480 份写作、960 次判分全部完成，没有被拒绝，整个运行没有续跑（单次调用内的重试没有留下记录），全部完成后只打分一次。脚本与登记时逐字相同。没有写任何账本。

## 附录：提示词与脚本

`session.md`、`rule_a.md`、`grade.md` 与长度相同的测量逐字相同，不重复贴出。

`common.py`

````python
"""Shared model call: resumable, at most 2 processes, stops on the usage limit, never scores."""
import json, os, re, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("HIND_ROOT", "/tmp/hindsight8-5155-20261223"); FIFTH = os.environ.get("HIND_FIFTH", "/tmp/hindsight5-5155-20261223"); SIXTH = "/tmp/hindsight6-5155-20261223"
SEED = 5359; K = 2; SMALL = 0.08; ARMS = ("base", "unread")
S = os.path.dirname(os.path.abspath(__file__)); AUTHOR = "claude-opus-5-5"; GRADERS = (("opus56", "claude-opus-5-6"), ("sonnet56", "claude-sonnet-5-6"))
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="work-"); stop = []
def read(p): return open(p).read()
def load(p): return json.load(open(p))
def obj(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try: return json.loads(m.group(0), strict=False) if m else None
    except ValueError: return None
def answer(result):
    r = obj(result); t = r.get("interpretation") if isinstance(r, dict) else None
    return " ".join(t.split()) if isinstance(t, str) and t.strip() else None
def reasons(result):
    """[(supported, open)] or None when the grade is not valid"""
    r = obj(result); r = r.get("reasons") if isinstance(r, dict) else None
    return [(x["supported"], x["open"]) for x in r] if isinstance(r, list) and all(isinstance(x, dict) and isinstance(x.get("supported"), bool) and isinstance(x.get("open"), bool) for x in r) else None
def call(job):
    out, model, text = job
    if os.path.exists(out) or stop: return
    for _ in range(2):
        try:
            p = subprocess.run(["claude", "-p", "--model", model, "--setting-sources", "", "--tools", "", *(["--effort", "medium"] if model == AUTHOR else []), "--system-prompt",
                                "You are a careful quantitative researcher.", "--output-format", "json"],
                               input=text, capture_output=True, text=True, cwd=empty, env=env, timeout=600)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError) as e: err = repr(e)[:300]; continue
        if d.get("stop_reason") == "refusal" or d.get("is_error") and re.search(r"safeguard|flagged|usage policy|/aup", str(d.get("result")), re.I):
            open(f"{ROOT}/REFUSED", "a").write(f"{out}: {str(d.get('result'))[:300]}\n"); stop.append(f"refused by safeguards, not resent: {out}"); return
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            err = str(d.get("result"))[:300]; continue
        used = list(d.get("modelUsage") or {})
        if not any(m.startswith(model) for m in used): stop.append(f"{model} asked, {used} answered"); return
        json.dump({"model": model, "prompt": text, "result": d.get("result"), "models": used, "cost": d.get("total_cost_usd")}, open(out + ".part", "w")); os.replace(out + ".part", out); return
    stop.append(f"two failed attempts: {out}: {err}")
def run(jobs, name):
    if os.path.exists(f"{ROOT}/REFUSED"): print("a prompt was refused; this run is over", flush=True); return False
    with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
    n = sum(os.path.exists(j[0]) for j in jobs); print(name, n, "of", len(jobs), "stopped:", stop[:1], flush=True); return n == len(jobs)
def agree(a, b):
    n = len(a); raw = sum(x == y for x, y in zip(a, b)) / n; p, q = sum(a) / n, sum(b) / n; e = p * q + (1 - p) * (1 - q)
    return raw, (raw - e) / (1 - e) if e < 1 else 1.0
````

`run.py`

````python
"""usage: run.py answers | grades   (resumable, except after a refusal; never scores)"""
import random, sys
from common import *
FILE = "\n# Interpreting attribution\n"
def prompt(c, a, skill):
    """base = s4 of the sixth step; unread = the same without the text of attribution.md"""
    v = skill[c["skill"]]; v = v if a == "base" else v.split(FILE)[0]
    return read(f"{S}/session.md").replace("{{WORDS}}", str(len(c["note"].split()))).replace("{{RULES}}", v).replace("{{HISTORY}}", c["history"]).replace("{{CASE}}", c["packet"] + "\n\n" + c["reports"])
def main():
    cases = load(f"{ROOT}/data/cases.json"); skill = load(f"{ROOT}/data/skill.json"); jobs = []
    for c in cases:
        for k in range(K):
            for a in ARMS:
                i = f"{c['id']}-{a}-{k}"
                if sys.argv[1] == "answers": jobs.append((f"{ROOT}/answers/{i}.json", AUTHOR, prompt(c, a, skill))); continue
                n = answer(load(f"{ROOT}/answers/{i}.json")["result"])
                if n: jobs += [(f"{ROOT}/grades/{i}-{g}.json", m, read(f"{S}/grade.md") + "Record:\n" + c["packet"] + "\n\n" + c["reports"] + "\n\nNote:\n" + n) for g, m in GRADERS]
    random.Random(SEED).shuffle(jobs)
    if not run(jobs, sys.argv[1]): sys.exit(3 if os.path.exists(f"{ROOT}/REFUSED") else 1)
if __name__ == "__main__": main()
````

`score.py`

````python
"""usage: score.py   refuses while a call is missing."""
import sys
import numpy as np
from common import *
def fraction(a, b, reps=2000):
    """unsupported reasons over all reasons, a minus b, cases resampled in pairs; rows are (unsupported, all, ...)"""
    f = lambda x, i: x[i, 0].sum(-1) / np.maximum(x[i, 1].sum(-1), 1e-9); n = len(a); i = np.random.default_rng(SEED).integers(0, n, (reps, n)); d = f(a, i) - f(b, i); e = np.arange(n)
    return float(f(a, e) - f(b, e)), *map(float, np.quantile(d, [.025, .975]))
def decide(X, ratio):
    d = fraction(X["unread"], X["base"])
    if any(not .8 <= ratio[a] <= 1.25 for a in ARMS): return "undetermined", d
    if d[1] > 0: return "without the file more reasons are unsupported" + (", by less than a third of the gap" if d[2] < SMALL else ""), d
    return ("without the file fewer reasons are unsupported" if d[2] < 0 else "no effect as large as a third of the gap" if d[1] > -SMALL and d[2] < SMALL else "undetermined"), d
def row(z):
    """two graders' reasons -> (unsupported, all, supported, open, finds an unsupported one), averaged"""
    v = [(sum(not s and not o for s, o in x), len(x), sum(s for s, _ in x), sum(o for _, o in x), any(not s and not o for s, o in x)) for x in z if x is not None]; return np.mean(v, 0) if v else None
def main():
    cases = load(f"{ROOT}/data/cases.json"); names = ("stored", *ARMS); X = {k: [] for k in names}; one = {g: {k: [] for k in names} for g, _ in GRADERS}; pair = []; bad = unparsed = 0; words = {a: [] for a in ARMS}; none = np.full(5, np.nan)
    for c in cases:
        Z = {"stored": [[reasons(load(f"{FIFTH}/grades/{c['id']}-stored-{g}.json")["result"]) for g, _ in GRADERS]]}
        for a in ARMS:
            Z[a] = []; L = []
            for k in range(K):
                t = answer(load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")["result"])
                if t is None: unparsed += 1; continue
                z = [reasons(load(f"{ROOT}/grades/{c['id']}-{a}-{k}-{g}.json")["result"]) for g, _ in GRADERS]; bad += sum(x is None for x in z); Z[a].append(z); L.append(len(t.split()) / len(c["note"].split()))
                if None not in z: pair.append([any(not s and not o for s, o in x) for x in z])
            words[a].append(np.mean(L) if L else np.nan)
        for k, zs in Z.items():
            mean = lambda v: np.mean(v, 0) if v else none; X[k].append(mean([r for r in map(row, zs) if r is not None])); [one[g][k].append(mean([r for r in (row([z[j]]) for z in zs) if r is not None])) for j, (g, _) in enumerate(GRADERS)]
    X = {k: np.array(v) for k, v in X.items()}; ok = ~np.any([np.isnan(v[:, 0]) for v in X.values()], 0); X = {k: v[ok] for k, v in X.items()}; ratio = {a: float(np.nanmedian(words[a])) for a in ARMS}; part = lambda x: float(np.nansum(x[:, 0]) / np.nansum(x[:, 1]))
    out, d = decide(X, ratio); ag = agree(*map(list, zip(*pair))); gates = dict(agreement=ag[0] >= .75 and ag[1] >= .40, invalid=(bad + 2 * unparsed) / (2 * len(cases) * len(ARMS) * K) <= .02); sub = lambda m: {k: v[m] for k, v in X.items()}
    r = dict(outcome=out if all(gates.values()) else "undetermined", gates=gates, agreement=ag, invalid=bad, unparsed=unparsed, cases=int(ok.sum()), length_ratio=ratio, fraction={k: part(v) for k, v in X.items()}, unread_minus_base=d, part_of_gap=d[0] / (part(X["stored"]) - part(X["base"])), minus_stored={a: fraction(X[a], X["stored"]) for a in ARMS})
    diff = lambda j: [float(x) for x in (lambda e: (e.mean(), *np.quantile(e[np.random.default_rng(SEED).integers(0, len(e), (2000, len(e)))].mean(1), [.025, .975])))(X["unread"][:, j] - X["base"][:, j])]; mine = set(load(f"{SIXTH}/posthoc/authors.json")); who = np.array([c["id"] in mine for c in cases])[ok]; line = np.array([c["line"] for c in cases])[ok]
    r["reported_only"] = dict(per_note={k: dict(zip(("unsupported", "all", "supported", "open", "share"), v.mean(0).round(3).tolist())) for k, v in X.items()}, unread_minus_base_per_note={n: diff(j) for j, n in enumerate(("unsupported", "all", "supported", "open", "share"))}, one_grader={g: {k: part(np.array(v)) for k, v in q.items()} for g, q in one.items()}, confirmed_opus55={n: dict(cases=int(m.sum()), **{k: part(v) for k, v in sub(m).items()}, unread_minus_base=fraction(sub(m)["unread"], sub(m)["base"])) for n, m in (("yes", who), ("no", ~who)) if m.any()}, by_line={str(l): {k: round(part(v), 3) for k, v in sub(line == l).items()} for l in np.unique(line)})
    json.dump(r, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(r, indent=1))
if __name__ == "__main__": main()
````

`power.py`

````python
"""Chance of each outcome, 120 cases, K notes. An unread note is drawn from the stored grades with chance w, otherwise from the sixth step's s4 grades: of any case, or always of the same case."""
import collections
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import score
from common import *
def sim(a, reps=300):
    w, same = a; g = lambda c, k: score.row([reasons(load(f"{SIXTH if k == 's4' else FIFTH}/grades/{c['id']}-{k}-{q}.json")["result"]) for q, _ in GRADERS]); cs = load(f"{ROOT}/data/cases.json"); st, s4 = [np.array([g(c, k) for c in cs]) for k in ("stored", "s4")]; n = len(cs); r = np.random.default_rng(3); o = collections.Counter()
    arm = lambda w, c: np.mean([np.where((r.random(n) < w)[:, None], st[c if same else r.integers(0, n, n)], s4[c if same else r.integers(0, n, n)]) for _ in range(K)], 0)
    for _ in range(reps): c = r.integers(0, n, n); o[score.decide({"base": arm(0, c), "unread": arm(w, c)}, dict.fromkeys(ARMS, 1.))[0]] += 1
    p = lambda j: w * st[:, j].mean() + (1 - w) * s4[:, j].mean(); return f"{'same case' if same else 'any case'}, true effect {p(0) / p(1) - s4[:, 0].mean() / s4[:, 1].mean():+.3f}: { {k: round(v / reps, 2) for k, v in o.most_common()} }"
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: [print(x, flush=True) for x in ex.map(sim, [(w, s) for s in (0, 1) for w in (0, .18, .35, .55)])]
````

`selftest.py`

````python
"""Prompt rules, the stop at a refusal, and planted grades through score.py. No model."""
import random, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from common import *
import run as R
real = load(f"{ROOT}/data/cases.json"); skill = load(f"{ROOT}/data/skill.json")
for c in real:
    b, u = (R.prompt(c, a, skill) for a in ARMS); v = skill[c["skill"]]; assert v.count(R.FILE) == 1; rule = v[v.index(R.FILE):]
    assert b == load(f"{SIXTH}/answers/{c['id']}-s4.json")["prompt"] and b.replace(rule, "", 1) == u and len(rule) > 1500 and c["note"][:150] not in b and "State competing explanations" in b and "State competing explanations" not in u
print("base equals s4; unread lacks only attribution.md:", len(real))
root = tempfile.mkdtemp(prefix="selftest-"); fake = f"{root}/claude"; open(fake, "w").write(f"#!/bin/sh\ncat > /dev/null\necho x >> {root}/calls\nprintf '%s' '{{\"is_error\": true, \"result\": \"API Error: safeguards flagged this message (https://www.anthropic.com/legal/aup)\"}}'\n"); os.chmod(fake, 0o755)
code = "import common as c, os\nos.environ['PATH'] = c.env['PATH'] = c.ROOT + ':' + os.environ['PATH']\nj = [(f'{c.ROOT}/a{i}.json', 'm', 'x') for i in range(50)]\nprint(c.run(j, 'fake'), c.run(j, 'again'))"
q = subprocess.run([sys.executable, "-c", code], env={**os.environ, "HIND_ROOT": root, "PYTHONPATH": S}, capture_output=True, text=True); n = len(read(f"{root}/calls").split()); assert "False False" in q.stdout and "this run is over" in q.stdout and n <= 2, (q, n); print("refusal: run over, calls sent by two workers:", n); shutil.rmtree(root)
def plant(t):
    name, unread, long, want, drop = t; root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(4); [os.mkdir(f"{root}/{d}") for d in ("data", "answers", "grades")]; cs = [dict(id=f"c{i}", line=f"l{i % 6}", note="n " * 100) for i in range(120)]; json.dump(cs, open(f"{root}/data/cases.json", "w"))
    for c in cs:
        for a, p in (("stored", .53), ("base", .28), ("unread", unread)):
            for k in range(1 if a == "stored" else K):
                i = f"{c['id']}-{a}" + ("" if a == "stored" else f"-{k}"); u = sum(r.random() < p for _ in range(4)); x = json.dumps(dict(reasons=[dict(reason="a", supported=False, open=False)] * u + [dict(reason="b", supported=True, open=False)] * (4 - u))); json.dump(dict(result=json.dumps(dict(interpretation="t " * long))), open(f"{root}/answers/{i}.json", "w")); [json.dump(dict(result=x), open(f"{root}/grades/{i}-{g}.json", "w")) for g, _ in GRADERS]
    if drop: os.remove(f"{root}/grades/c5-unread-1-opus56.json")
    q = subprocess.run([sys.executable, f"{S}/score.py"], env={**os.environ, "HIND_ROOT": root, "HIND_FIFTH": root}, capture_output=True, text=True); shutil.rmtree(root)
    if drop: assert q.returncode and "FileNotFoundError" in q.stderr; return "missing file refused"
    assert not q.returncode, q.stderr; o = json.loads(q.stdout); assert o["outcome"].startswith(want), (name, o["outcome"], o["unread_minus_base"]); return f"{name}: {o['outcome']}"
T = [("raises", .45, 100, "without the file more", 0), ("lowers", .10, 100, "without the file fewer", 0), ("no effect", .28, 100, "no effect", 0), ("too long", .45, 300, "undetermined", 0), ("missing", .45, 100, None, 1)]
with ThreadPoolExecutor(4) as ex: [print(x) for x in ex.map(plant, T)]
````
