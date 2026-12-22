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

```python
"""Shared model call: resumable, stops on the usage limit, never scores."""
import json, os, re, statistics as st, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("LESSONS_ROOT", "/tmp/lessons-5155-20261223"); SEED = 5155
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-6"
SYSTEM = "You are a careful quantitative researcher."
S = os.path.dirname(os.path.abspath(__file__))
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="work-"); stop = []
def read(p): return open(p).read()
def obj(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try: return json.loads(m.group(0)) if m else None
    except ValueError: return None
def call(job):
    out, model, text, meta = job
    if os.path.exists(out) or stop: return
    for _ in range(2):
        try:
            p = subprocess.run(["claude", "-p", "--model", model, "--setting-sources", "", "--tools", "", "--system-prompt", SYSTEM,
                                "--output-format", "json"], input=text, capture_output=True, text=True, cwd=empty, env=env, timeout=300)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError): continue
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            continue
        json.dump({**meta, "model": model, "result": d.get("result"), "models": list(d.get("modelUsage") or {}), "cost": d.get("total_cost_usd")}, open(out, "w")); return
    stop.append(f"two failed attempts: {out}")
def run(jobs, name):
    with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
    have = sum(os.path.exists(j[0]) for j in jobs)
    print(name, have, "of", len(jobs), "stopped:", stop[:1]); return have == len(jobs)
def agree(a, b):
    both = sum(x and y for x, y in zip(a, b)); pos = sum(a) + sum(b)
    return st.fmean(x == y for x, y in zip(a, b)), 2 * both / pos if pos else 1.0
```

</details>

<details>
<summary><code>gate.py</code></summary>

```python
"""Stage 1: is 'does not repeat a falsified mechanism' a stand-in for value? No model. Prints pooled numbers only. usage: gate.py"""
import collections, datetime as dt, glob, itertools, math, random
from common import *
MIN_GROUP, SHARE, ALPHA = 3, 0.20, 0.05
CLASS = {
 "carry": r"carry|\bbasis\b|funding (?:rate )?(?:harvest\w*|spread|premium)|delta.neutral",
 "forced flow": r"\bliq\b|liquidat\w*|cascad\w*|forced (?:flow|sell|buy|unwind|deleverag)\w*|dislocat\w*|open interest|crowd\w*",
 "continuation": r"momentum|trend\w*|break.?out|continuation",
 "reversal": r"revers(?:al|ion)\w*|mean.revert\w*|overreact\w*|\bfad(?:e|ing)\b",
 "low risk": r"low.vol\w*|against.beta|lotter\w*|skew\w*|idiosyncratic",
 "liquidity": r"illiquid\w*|amihud|market.mak\w*|size (?:effect|premium)",
 "calendar": r"season\w*|time.of.day|weekend|day.of.week|turn.of",
 "relative": r"lead.lag|spill.?over|\bpairs?\b|co.?integrat\w*|statistical arbitrage|stat.arb",
}
DIFF = re.compile(r"\b(differ\w*|unlike|instead|rather than|whereas|new (?:mechanism|signal|input|evidence|source)|not a repeat|distinct\w*|separate\w*|chang\w*|replac\w*)\b", re.I)
def day(x): return str(x)[:10]
def sharpe(x): return st.fmean(x) / st.pstdev(x) * math.sqrt(365) if len(x) > 60 and st.pstdev(x) > 0 else None
def hits(t): return {c: len(re.findall(p, t, re.I)) for c, p in CLASS.items()}
def classify(name, text, use_name=True):
    if use_name:
        h = [c for c, n in hits(name.replace("-", " ")).items() if n]
        if len(h) == 1: return h[0]
    h = sorted(hits(text).items(), key=lambda x: -x[1])
    return h[0][0] if h[0][1] >= 2 and h[0][1] > h[1][1] else None
def load():
    L = []
    for f in sorted(glob.glob(f"{ROOT}/data/v0.*.json")):
        d = json.load(open(f)); close = {c["line_id"]: c["created_at"] for c in d["close"]}; ret = collections.defaultdict(list)
        for r in d["ret"]: ret[r["trial_id"]].append(float(r["x"]))
        for l in d["line"]:
            i = l["line_id"]; regs = sorted((r for r in d["reg"] if r["line_id"] == i), key=lambda r: r["registration_id"])
            first = regs[0] if regs else None; b = first["body"] if first else {}; b = json.loads(b) if isinstance(b, str) else b
            text = " ".join([l.get("description") or "", l.get("difference") or "", json.dumps(b.get("rationale") or b, ensure_ascii=False)])
            before = " ".join(j["body"] for j in d["judgment"] if j["line_id"] == i and (not first or j["created_at"] <= first["created_at"]))
            T = [t for t in d["trial"] if t["line_id"] == i and t["status"] == "passed"]
            dev = {t["src"]: s for t in T if t["purpose"] == "research" and (s := sharpe(ret[t["trial_id"]])) is not None}
            e = dt.date.fromisoformat(day(l["dev_end"])); hold = {}
            for t in T:
                if t["purpose"] == "history" and day(t["trade_start"]) == str(e) and day(t["trade_end"]) == str(e.replace(year=e.year + 2)):
                    s = sharpe(ret[t["trial_id"]])
                    if s is not None: hold[t["src"]] = s
            both = [s for s in hold if s in dev]
            L.append(dict(gen=d["gen"], name=l["name"], sid=l["strategy_id"], start=str(l["created_at"]), closed=str(close[i]) if i in close else None,
                          text=text, before=before, pick=hold[max(both, key=dev.get)] if both else None, mean=st.fmean(hold.values()) if hold else None))
    return sorted(L, key=lambda l: l["start"])
def named(l, e):
    pat = re.compile(r"(?<![\w-])(?:%s|%s)(?![\w-])" % (re.escape(e["name"]), re.escape(e["sid"])))
    return any(pat.search(s) and DIFF.search(s) for s in re.split(r"(?<=[.;!?])\s+|\n", l["text"] + "\n" + l["before"]))
def label(L, falsified, use_name=True, strict=True, within=False):
    for l in L: l["cls"] = classify(l["name"], l["text"], use_name)
    out = []
    for l in L:
        F = [e for e in L if e is not l and falsified(e, l) and (not within or e["gen"] == l["gen"])]
        same = [e for e in F if e["cls"] and e["cls"] == l["cls"]]
        out.append((bool(F), bool(same) and not (strict and any(named(l, e) for e in same))))
    return out
def perm(rep, oth):
    """difference others - repeats, exact one-sided permutation p, 90% interval by stratified bootstrap"""
    v = rep + oth; k = len(rep); S = sum(v); g = lambda s: (S - s) / len(oth) - s / k; obs = g(sum(rep)); n = c = 0
    for idx in itertools.combinations(v, k): n += 1; c += g(sum(idx)) >= obs - 1e-12
    r = random.Random(SEED); b = sorted(st.fmean(r.choices(oth, k=len(oth))) - st.fmean(r.choices(rep, k=k)) for _ in range(10000))
    return dict(diff=obs, p=c / n, interval90=[b[500], b[9499]])
closed = lambda e, l: e["closed"] is not None and e["closed"] < l["start"]
older = lambda e, l: closed(e, l) or e["gen"] < l["gen"]
def test(L, lab, y="pick", eligible_only=False):
    x = [(r, l[y]) for l, (f, r) in zip(L, lab) if l[y] is not None and l["cls"] and (f or not eligible_only)]
    rep = [v for r, v in x if r]; oth = [v for r, v in x if not r]; E = [r for l, (f, r) in zip(L, lab) if f and l["cls"]]
    o = dict(eligible_starts=len(E), repeats=sum(E), share=sum(E) / len(E) if E else None, repeats_with_holdout=len(rep), others_with_holdout=len(oth))
    if min(len(rep), len(oth)) >= MIN_GROUP: o |= perm(rep, oth)
    return o
def main():
    L = load(); lab = label(L, closed); m = test(L, lab)
    out = dict(lines=len(L), closed=sum(l["closed"] is not None for l in L), with_holdout=sum(l["pick"] is not None for l in L), classified=sum(l["cls"] is not None for l in L),
               classes=collections.Counter(str(l["cls"]) for l in L), primary=m,
               bound_any_classes=sum(f and l["pick"] is not None for l, (f, _) in zip(L, lab)))
    out["g1_classified"] = out["classified"] >= .8 * len(L)
    out["g2_enough"] = min(m["repeats_with_holdout"], m["others_with_holdout"]) >= MIN_GROUP
    out["g3_share"] = m["share"] is not None and m["share"] >= SHARE
    out["g4_proxy"] = "p" in m and m["diff"] > 0 and m["p"] <= ALPHA
    out["pass"] = all(out[k] for k in ("g1_classified", "g2_enough", "g3_share", "g4_proxy"))
    out["labels"] = [dict(gen=l["gen"], name=l["name"], cls=l["cls"], start=l["start"][:16], closed=(l["closed"] or "")[:16], falsified_before=f, repeat=r, holdout=l["pick"] is not None) for l, (f, r) in zip(L, lab)]
    S = {"any same class counts": dict(strict=False), "class from text only": dict(use_name=False), "same ledger only": dict(within=True)}
    out["report_only"] = {k: test(L, label(L, closed, **kw)) for k, kw in S.items()}
    out["report_only"]["earlier generation counts as falsified"] = test(L, label(L, older))
    out["report_only"]["earlier generation, any same class"] = test(L, label(L, older, strict=False))
    lab = label(L, closed); out["report_only"]["mean of candidates"] = test(L, lab, "mean"); out["report_only"]["eligible starts only"] = test(L, lab, eligible_only=True)
    json.dump(out, open(f"{ROOT}/out/gate.json", "w"), indent=1); print(json.dumps(out, indent=1))
if __name__ == "__main__": main()
```

</details>

<details>
<summary><code>stage2.py</code></summary>

```python
"""usage: stage2.py cases | answers pilot|main | grades pilot|main | score pilot|main. Refuses unless out/gate.json passed. Resumable; scoring refuses while a call is missing."""
import collections, itertools, random, sys
from common import *
N, FLOOR, PILOT, DELTA, LINES = 60, 45, 6, 0.20, 6
BOTTLENECK = [("no signal", r"no (?:detectable )?(?:effect|edge|signal)|gross|falsif\w*|refut\w*"), ("trading cost", r"\bfees?\b|commission|turnover|slippage|\bcosts?\b"),
              ("drawdown and tails", r"drawdown|\btail|stop.?loss|crash|liquidat\w*"), ("dependence on one period", r"\byear\b|regime|unstable|sub.?period"),
              ("too few trades or contracts", r"few (?:trades|fills|positions)|sparse|coverage|activity"), ("sizing and exits", r"sizing|exit|holding|exposure")]
TELL = re.compile(r"[^.;!?\n]*\b(index|lessons?|bottlenecks?|mechanical(?:ly)?)\b[^.;!?\n]*[.;!?]?", re.I)
KEYS = ("rule", "mechanism", "relation", "evidence")
clip = lambda t, n: " ".join(str(t or "").split())[:n]
def cases():
    import glob
    F = []
    for f in sorted(glob.glob(f"{ROOT}/data/v0.*.json")):
        d = json.load(open(f)); done = {c["line_id"] for c in d["close"]}
        for l in d["line"]:
            i = l["line_id"]; regs = sorted((r for r in d["reg"] if r["line_id"] == i), key=lambda r: r["registration_id"])
            if i not in done or not regs: continue
            b = regs[0]["body"]; b = json.loads(b) if isinstance(b, str) else b
            cut = min([str(t["created_at"]) for t in d["trial"] if t["line_id"] == i and t["purpose"] == "history"], default="9")
            js = [clip(j["body"], 350) for j in d["judgment"] if j["line_id"] == i and j["kind"] == "interpretation" and str(j["created_at"]) < cut][-6:]
            F.append(dict(id=f"{d['gen']}/{l['name']}", new=d["gen"] == "v0.8", mechanism=clip((b.get("rationale") or {}).get("conjecture") or l["description"], 900), lessons=js))
    if len(F) < LINES: sys.exit(f"{len(F)} falsified lines, {LINES} needed: INCONCLUSIVE")
    r = random.Random(SEED); pools = {k: list(itertools.combinations(range(len(F)), k)) for k in range(2, len(F) + 1)}; pick = []
    for p in pools.values(): r.shuffle(p)
    while len(pick) < N and any(pools.values()):
        for p in pools.values():
            if p and len(pick) < N: pick.append(p.pop())
    r.shuffle(pick); out = []
    for n, h in enumerate(pick):
        X = [F[i] for i in h]; rec = "\n\n".join(f"Earlier line {x['id']} (closed, falsified)\nMechanism: {x['mechanism']}\nFindings:\n" + "\n".join("- " + j for j in x["lessons"]) for x in X)
        g = collections.OrderedDict((k, []) for k, _ in BOTTLENECK); g["other"] = []
        for x in X:
            for j in x["lessons"]: g[next((k for k, p in BOTTLENECK if re.search(p, j, re.I)), "other")].append(f"- [{x['id']}] {j}")
        out.append(dict(id=f"c{n:02d}", lines=[x["id"] for x in X], large=len(h) > len(F) / 2, new=any(x["new"] for x in X), pilot=n < PILOT, record=rec,
                        mechanisms="\n\n".join(f"Earlier line: {x['mechanism']}" for x in X), index="Lessons index by bottleneck:\n" + "\n".join(f"{k}:\n" + "\n".join(v) for k, v in g.items() if v)))
    json.dump(out, open(f"{ROOT}/data/main.cases", "w")); print(len(F), "falsified lines", len(out), "cases")
    if len(out) < FLOOR: sys.exit("below the case floor: INCONCLUSIVE")
def picked(g): return [c for c in json.load(open(f"{ROOT}/data/main.cases")) if g == "main" or c["pilot"]]
def starts(c, a, k):
    d = obj(json.load(open(f"{ROOT}/answers/{c['id']}-{a}-{k}.json"))["result"]) or {}; s = d.get("starts")
    return [{q: TELL.sub(" ", str(x.get(q, ""))) for q in KEYS} for x in s[:3]] if isinstance(s, list) and s and all(isinstance(x, dict) for x in s) else []
def answers(g):
    A = read(f"{S}/answer.md") + read(f"{S}/rule_a.md"); jobs = []
    for c in picked(g):
        rec = "\nRecord of earlier lines:\n\n" + c["record"]
        for a, t in (("A", A + rec), ("B", A + "\n" + read(f"{S}/rule_b_add.md") + rec + "\n\n" + c["index"])):
            jobs += [(f"{ROOT}/answers/{c['id']}-{a}-{k}.json", OPUS, t, {"case": c["id"], "arm": a, "k": k}) for k in range(3)]
    random.Random(SEED).shuffle(jobs); return run(jobs, "answers")
def grades(g):
    jobs = []
    for c in picked(g):
        P = {(a, k, i): x for a in "AB" for k in range(3) for i, x in enumerate(starts(c, a, k))}
        for q in ("repeat", "evidence"):
            for m, model in (("opus", OPUS), ("sonnet", SONNET)):
                keys = [x for x in sorted(P) if q == "repeat" or x[2] == 0]; random.Random(f"{SEED}-{c['id']}-{q}-{m}").shuffle(keys)
                text = read(f"{S}/grade_{q}.md") + (c["mechanisms"] + "\n\n" if q == "repeat" else "") + "\n\n".join(f"Proposal {i+1}:\n" + "\n".join(f"{f}: {P[x][f]}" for f in KEYS) for i, x in enumerate(keys))
                jobs.append((f"{ROOT}/grades/{c['id']}-{q}-{m}.json", model, text, {"case": c["id"], "keys": keys}))
    random.Random(SEED).shuffle(jobs); return run(jobs, "grades")
def marks(c):
    G = collections.defaultdict(dict)
    for q in ("repeat", "evidence"):
        for m in ("opus", "sonnet"):
            d = json.load(open(f"{ROOT}/grades/{c['id']}-{q}-{m}.json")); r = obj(d["result"]) or {}
            for i, k in enumerate(d["keys"]):
                v = r.get(str(i + 1))
                if q == "repeat": v = (v["same"] and not v["different"]) if isinstance(v, dict) and all(isinstance(v.get(z), bool) for z in ("same", "different")) else None
                if isinstance(v, bool): G[q, tuple(k)][m] = v
    return G
def up(c, G):
    """per arm: U share of starts that are no undeclared repeat (mean of graders); P first start rests on evidence, 0 only when no grader says so. Unparsed answer: 0, 0."""
    out = {}
    for a in "AB":
        u, p = [], []
        for k in range(3):
            n = len(starts(c, a, k)); v = [st.fmean(not x for x in G["repeat", (a, k, i)].values()) if G["repeat", (a, k, i)] else 0.0 for i in range(n)]
            u.append(st.fmean(v) if v else 0.0); p.append(float(any(G["evidence", (a, k, 0)].values())) if n else 0.0)
        out[a] = (st.fmean(u), st.fmean(p))
    return out
def interval(D, B, rng):
    n = len(D); b = [sorted(z) for z in zip(*([sum(v) / n for v in zip(*rng.choices(D, k=n))] for _ in range(B)))]
    return [(st.fmean(d[i] for d in D), b[i][int(.025 * B)], b[i][int(.975 * B) - 1]) for i in (0, 1)]
def verdict(C, D, B=10000, seed=SEED):
    rng = random.Random(seed); pop = interval(D, B, rng); cells = {}
    for name, f in (("few earlier lines", lambda c: not c["large"]), ("many earlier lines", lambda c: c["large"]), ("with a v0.8 line", lambda c: c["new"]), ("without", lambda c: not c["new"])):
        x = [d for c, d in zip(C, D) if f(c)]
        if x: cells[name] = (len(x), *interval(x, B, rng))
    drop = {l: interval(x, max(400, B // 10), rng)[0][1] for l in sorted({l for c in C for l in c["lines"]}) if len(x := [d for c, d in zip(C, D) if l not in c["lines"]]) >= 5}
    (u, ul, uh), (p, pl, ph) = pop
    ok = ul > 0 and p >= 0 and pl >= -DELTA and all(U[1] >= -DELTA and P[1] >= -DELTA for _, U, P in cells.values()) and all(v > 0 for v in drop.values())
    fail = uh < DELTA or ph < -DELTA or any(U[2] < -DELTA or P[2] < -DELTA for _, U, P in cells.values())
    return ("PASS" if ok else "FAIL" if fail else "INCONCLUSIVE"), pop, cells, drop
def score(g):
    C = picked(g); G = {c["id"]: marks(c) for c in C}; A = [starts(c, a, k) for c in C for a in "AB" for k in range(3)]; res = dict(answers=len(A), unparsed=sum(not a for a in A))
    for q in ("repeat", "evidence"):
        z = [v for m in G.values() for (w, _), v in m.items() if w == q]; two = [v for v in z if len(v) == 2]; r, p = agree([v["opus"] for v in two], [v["sonnet"] for v in two]); res[q] = dict(both=len(two), of=len(z), raw=r, positive=p)
    if g == "pilot":
        res["go"] = res["unparsed"] <= 1 and all(res[q]["raw"] >= .80 and res[q]["both"] >= .95 * res[q]["of"] for q in ("repeat", "evidence")); print(json.dumps(res, indent=1)); return
    M = [up(c, G[c["id"]]) for c in C]; res["arms"] = {a: [st.fmean(m[a][i] for m in M) for i in (0, 1)] for a in "AB"}
    res["verdict"], res["population"], res["cells"], res["leave_one_line_out"] = verdict(C, [[m["B"][i] - m["A"][i] for i in (0, 1)] for m in M])
    json.dump(res, open(f"{ROOT}/out/result.json", "w"), indent=1); print(json.dumps(res, indent=1))
if __name__ == "__main__":
    if not json.load(open(f"{ROOT}/out/gate.json"))["pass"]: sys.exit("calibration gate not met: stage 2 does not run")
    {"cases": lambda *_: cases(), "answers": answers, "grades": grades, "score": score}[sys.argv[1]](*sys.argv[2:])
```

</details>

<details>
<summary><code>power.py</code></summary>

```python
"""P(verdict) of the whole pass rule on synthetic cases, and the smallest gap the gate can detect. No ledger data."""
import concurrent.futures as cf, itertools, random
import stage2, gate
def beta(r, m, s): return r.betavariate(m * s, (1 - m) * s)
def sim(n, a, b, p, s=4, reps=200):
    r = random.Random(1); out = dict(PASS=0, FAIL=0, INCONCLUSIVE=0)
    for i in range(reps):
        C = [dict(large=k % 2 == 0, new=k % 4 != 0, lines=r.sample("abcdefgh", 2 + k % 6)) for k in range(n)]; D = []
        for c in C:
            q = beta(r, a, s); U = lambda x: sum(r.random() >= x for _ in range(9)) / 9; P = lambda: sum(r.random() < p for _ in range(3)) / 3
            D.append([U(q * b / a) - U(q), P() - P()])
        out[stage2.verdict(C, D, B=400, seed=i)[0]] += 1
    return {k: round(v / reps, 2) for k, v in out.items()}
def gatepower(k, m, gap, sd=1.0, reps=400):
    r = random.Random(2); n = 0
    for _ in range(reps):
        rep = [r.gauss(0, sd) for _ in range(k)]; oth = [r.gauss(gap, sd) for _ in range(m)]; v = rep + oth; o = sum(rep)
        c = [sum(x) <= o + 1e-12 for x in itertools.combinations(v, k)]; n += sum(c) / len(c) <= gate.ALPHA
    return round(n / reps, 2)
GATE = [(k, m) for k, m in ((3, 3), (3, 7), (5, 5), (4, 10), (7, 7))]
CASES = [(n, .35, .15, 1.0) for n in (36, 45, 60)] + [(45, .35, .15, .99), (60, .35, .15, .99), (60, .35, .15, .9), (45, .25, .05, 1.0), (60, .35, .35, 1.0), (60, .35, .25, 1.0)]
def f(k, m): return f"gate {k} repeats, {m} others", {g: gatepower(k, m, g) for g in (0, .5, 1, 1.5, 2, 3)}
def h(*c): return "stage 2 (cases, share A, share B, P)", c, sim(*c, reps=400)
if __name__ == "__main__":
    with cf.ProcessPoolExecutor(5) as ex:
        for j in [ex.submit(f, *x) for x in GATE] + [ex.submit(h, *x) for x in CASES]: print(*j.result(), flush=True)
```

</details>

<details>
<summary><code>selftest.py</code></summary>

```python
"""Synthetic check of every script, no model and no ledger."""
import concurrent.futures as cf, json, os, random, subprocess, sys, tempfile, datetime as dt
here = os.path.dirname(os.path.abspath(__file__)); py = sys.executable
def sh(root, *a): p = subprocess.run([py, f"{here}/{a[0]}", *a[1:]], env={**os.environ, "LESSONS_ROOT": root}, capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
def world(gap, share, named=False, nclosed=99):
    root = tempfile.mkdtemp(prefix="lessons-self-"); r = random.Random(4)
    for x in ("data", "out", "answers", "grades"): os.mkdir(f"{root}/{x}")
    words = ["funding carry carry", "momentum trend", "mean reversion reversal", "liquidation cascade", "seasonality weekend", "lead-lag spillover", "amihud illiquid", "low volatility lottery"]; fresh = list(range(8)); used = []
    for g in range(5):
        d = dict(gen=f"v0.{g+4}", line=[], close=[], reg=[], judgment=[], trial=[], ret=[]); t = 0
        for i in range(1, 4):
            n = g * 3 + i; rep = bool(used) and r.random() < share; c = r.choice(used) if rep or not fresh else fresh.pop(0); rep = c in used; at = f"2026-1{g//3}-{(g*8)%28+i:02d} 00:00:00"
            old = f"line{(used.index(c)+1)}" if rep else ""; used.append(c)
            d["line"].append(dict(line_id=i, name=f"line{n}", dev_start="2021-10-01", dev_end="2024-10-01", created_at=at, strategy_id=f"s{n}", description=words[c] + " " + words[c]))
            d["reg"].append(dict(registration_id=i, line_id=i, body=json.dumps(dict(rationale=dict(conjecture=words[c] + (f". Unlike {old}, a different payer." if named and rep else "")))), created_at=at))
            if n <= nclosed: d["close"].append(dict(line_id=i, created_at=at[:-1] + "9"))
            for j in range(6): d["judgment"].append(dict(judgment_id=n * 10 + j, line_id=i, kind="interpretation", body=f"cost and turnover {j}", created_at=at[:-1] + "5"))
            for purpose, a, b, m in (("research", "2021-10-01", "2024-10-01", .001), ("history", "2024-10-01", "2026-10-01", .0005 + (0 if rep else gap))):
                t += 1; d["trial"].append(dict(trial_id=t, line_id=i, purpose=purpose, src=f"x{n}", trade_start=a + " 00:00:00", trade_end=b + " 00:00:00", created_at=at[:-1] + "7", status="passed")); d["ret"] += [dict(trial_id=t, x=r.gauss(m, .01)) for _ in range(700)]
        json.dump(d, open(f"{root}/data/{d['gen']}.json", "w"))
    return root
def one_gate(x):
    name, a, want = x; root = world(*a); code, o = sh(root, "gate.py"); assert code == 0, o; o = json.loads(o); assert o["pass"] == want, o
    code, t = sh(root, "stage2.py", "cases"); assert (code == 0) == (want and len(a) < 4), t
    return name, {k: o[k] for k in ("g1_classified", "g2_enough", "g3_share", "g4_proxy", "pass")}, o["primary"], t.strip()
GATES = (("repeats worse", (.003, .5), True), ("no gap", (0, .5), False), ("named differences", (.003, .5, True), False), ("one closed line", (.003, .5, False, 1), True))
def stage(a, b, pb=1.0):
    root = world(.003, .5); sh(root, "gate.py"); sh(root, "stage2.py", "cases"); r = random.Random(3); C = json.load(open(f"{root}/data/main.cases")); one = dict(rule="r", mechanism="m", relation="x. From the lessons index, y.", evidence="e")
    for c in C:
        lab = {(m, k, i): r.random() < (a if m == "A" else b) for m in "AB" for k in range(3) for i in range(3)}; ev = {k: k[0] == "A" or r.random() < pb for k in lab if k[2] == 0}
        for m in "AB":
            for k in range(3): json.dump(dict(result=json.dumps(dict(starts=[one] * 3))), open(f"{root}/answers/{c['id']}-{m}-{k}.json", "w"))
        for g in ("opus", "sonnet"):
            for q, l in (("repeat", {k: dict(same=v, different=not v) for k, v in lab.items()}), ("evidence", ev)):
                keys = sorted(l); r.shuffle(keys); json.dump(dict(keys=keys, result=json.dumps({str(i + 1): l[k] for i, k in enumerate(keys)})), open(f"{root}/grades/{c['id']}-{q}-{g}.json", "w"))
    return root
def one_stage(x):
    name, a, want = x; root = stage(*a); code, o = sh(root, "stage2.py", "score", "main"); assert code == 0, o; assert json.loads(o)["verdict"] == want, o
    code, o = sh(root, "stage2.py", "score", "pilot"); assert "arms" not in o and "verdict" not in o and '"go": true' in o, o; return name, want, root
STAGES = (("planted -0.3", (.4, .1), "PASS"), ("no effect", (.3, .3), "FAIL"), ("B loses its evidence", (.4, .1, .5), "FAIL"))
with cf.ThreadPoolExecutor(4) as ex:
    for r in ex.map(one_gate, GATES): print(*r)
    for r in ex.map(one_stage, STAGES): print(*r[:2]); root = r[2]
os.remove(f"{root}/grades/c07-repeat-opus.json"); assert sh(root, "stage2.py", "score", "main")[0] != 0
os.environ["LESSONS_ROOT"] = root; sys.path.insert(0, here); import stage2; assert "index" not in stage2.starts(dict(id="c00"), "B", 0)[0]["relation"]; print("selftest ok")
```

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
