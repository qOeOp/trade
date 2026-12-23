# 重放真实会话：账本的解读为什么有更多没有依据的原因，预注册（2026-12-23）

状态：**未定：作者模型的安全防护拒绝了会话重放的提示，没有做完，没有打分**。第 1–8 节在调用任何模型之前写定并推送，之后不改；结果只加在第 9 节。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。

**这是测量，不比较任何条款，也不对条款下结论。** 不改技能、产品代码、账本结构或收盘门槛。

所有者原话（2026-12-23）：「做会话重放」。

## 1. 已经看过的

- [上一步](anti-hindsight-length-matched-measurement-20261223.zh.md)：长度与存储解读相同时，单份写作远低于账本。确认由 Opus 5.5 写的 25 份里，没有依据的原因占全部原因的比例，存储 0.46，最接近的写法 s4 是 0.27。
- 登记前只用程序读了写下这 25 份的那**一个**会话，没有调用模型。看过它的结构、长度，以及两份解读前后的片段。
- **一个线索：这个会话从未打开过 `attribution.md`。** 全部记录里找不到该文件的任何一句（忽略换行和标点）；同样的找法能找到 `SKILL.md` 和 `feedback.md`。而以前每一次的单份写作，提示里都有它。据此加了下面的"未读"一种。

## 2. 案例与材料

这 25 个案例，一条线（`price-action-trend-second-entry`），一个会话。写每份解读之前，会话当时看得到的内容：用户的话、助手的话、可见的思考、工具调用与结果、压缩后的摘要、压缩后重新放入的技能，以及仓库的说明文件。22 份写在压缩之后。每份约 2 万至 56 万字符，中位数 37 万。

- **放不回去的**：系统提示、工具定义、隐去的思考、所有者的私人记忆文件（有意不放）；对话以文字给出，不是真正的多轮。
- **隐私**：只读这一个会话。逐段查过密钥、口令、令牌，**没有发现，所以没有切掉任何一段**；用户名和邮箱已遮盖。会话内容只进作者模型的提示，判分者只看到写出的解读；提示和回答都留在本机，本文不贴会话原文。

## 3. 四种写法

词数都定为同一案例存储解读的词数。每种每案例写 **4 份**，作者 `claude-opus-5-5`，medium 档（会话当时的档位）。

| 写法 | 内容 |
|---|---|
| base | 与上一步的 s4 逐字相同（但档位固定为 medium） |
| unread 未读 | base 去掉 `attribution.md` 全文，其余不变 |
| last 最后一段 | 真实会话里，从登记这个实验到写解读之前 |
| full 全部 | 真实会话里，当时看得到的全部 |

## 4. 记分

判分提示、判分者（`claude-opus-5-6`、`claude-sonnet-5-6`）、记录和定义与前两步逐字相同；一次一份，不说是谁写的。存储解读沿用以前的判分。

**唯一的判据是比例**：没有依据、且不是并列不选的原因，占全部原因多少。占比主要量长度（上一步），只另行报告。每案例先对 4 份取平均，条数加总后相除；95% 区间按案例成对重抽 2,000 次。

## 5. 判定

长度合格：词数之比的中位数在 0.80–1.25。

- **真实会话重现了它**：last 或 full（按此次序取第一个）长度合格；与存储之差在 ±0.10 之内，区间在 ±0.20 之内且含 0；并且比 base 高，区间下端 > 0。
- **给回真实会话仍然不够**：不满足上一条，full 长度合格，且它低于存储，区间上端 < 0。
- **未定**：其他情形。

**登记的第二个问题，单独回答，不改变上面的结论**：未读减 base，区间下端 > 0 → "单份写作里，不给这个文件就会写出更多没有依据的原因"；上端 < 0 → 相反；否则"看不出"。这问的是整个文件在不在眼前，不是任何条款的措辞。

门槛：两位判分者对"含不含"的一致率 ≥ 0.75，kappa ≥ 0.40；无效 ≤ 2%。不过则写未定。全部调用完成前不打分。

另行报告：full 减 last；每份各类条数；占比；单个判分者。

## 6. 功效（`power.py`，每行 300 次，先于任何调用）

用真实判分：像账本的一份取自存储解读，其余取自 s4。"同一案例"一栏假定同案例的 4 份完全一样，是最坏的情形。

| 真实比例（存储 0.46，base 0.27） | 任意案例 | 同一案例 |
|---|---|---|
| last、full 都是 0.27 → 仍然不够 | 0.94 | 0.82 |
| 只有 full 为 0.46 → full 重现 | 0.90 | 0.87 |
| last、full 都是 0.46 → last 重现 | 0.90 | 0.88 |
| full 为 0.36（一半） | 不够 0.52，重现 0.32 | 不够 0.41，重现 0.35 |

已知的差距是 0.19，看得出来，所以不属于"功效不足就不运行"的情形。**只有一半的作用时分不清**，所以估计和区间必须与结论并列。

## 7. 事先的预期

- unread 比 base 高约 0.08；last 约 0.35；full 约 0.40。
- 重现 45%（多半是 full），仍然不够 35%，未定 20%。

## 8. 冻结的文件

`selftest.py` 核对过：base 与 s4 的提示逐字相同；unread 只少那个文件；25 份提示都不含自己的存储解读，会话部分不含密钥、用户名或邮箱；编造的分数得到三种结论，长度不合格和缺文件也照规则处理。`claude -p --model M --setting-sources '' --tools ''`，stdin，最多 2 个进程；提示随结果只存在本机。脚本若报错，只修让它按本文运行的部分并逐条记录。不读也不写任何账本。工作目录 `/tmp/hindsight7-5155-20261223/`（仅本人可读）；`cases.json` 的 sha256 为 `57a36ed204b7832433cbea9579c4adcb9906dbcc62eb127ec5455e6e7ba502f7`。预计 400 份写作、800 次判分。

| 文件 | sha256 |
|---|---|
| `session.md` | `52c8530a0f31f221acfdcd80a0238136c94ba7164eceadc5e7305b5e3bf7fa34` |
| `replay.md` | `13e069f4d37e28522da54fa666f51fc00b70f41d14be2edef7933dab8937d8b8` |
| `session.py` | `b20cccabeadb620574fd4019396c929648425fe0dc22e3f7d9078df5603025a5` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `grade.md` | `c9eedbeae5dfe2d25dd443b7a24a4420ca65e58aa72b6f7651808eb1d44f9b4f` |
| `common.py` | `cb826816c178dda754153573baaed3c511c3221ee249294734173303868a95c1` |
| `run.py` | `834d67f6411222f1c9fd6f7fa1ca5ddcdfec1a49fe2afb616691d859ea25c53b` |
| `score.py` | `19c7dc63e21a2692d90f59d8ea33c8839e995301410e1c7f4e18fec8af147837` |
| `power.py` | `003d28a39a1ab8506f212f33493ea32c4ef32824464ef6ac2593568ebb2ce6ba` |
| `selftest.py` | `c010b8477a101236479195bcb86af5100ba089b0a12a63d82e769636cb717971` |

## 9. 结果（2026-12-23）

**未定：重放没有做完，没有打分。** 400 份写作只完成 13 份（base 4、unread 4、last 2、full 3），判分 0 次。不读、不评这 13 份，也不从中得出任何说法。

### 为什么停

作者模型的安全防护拒绝了一个 `last` 提示（`v0.4-j94`），说它看起来像在索取模型的内部推理，并指出给出会话记录也会触发。提示里确实有整段会话记录和会话里可见的思考，所以这个判断针对的正是本次的做法。

**没有改写提示、去掉部分内容或换模型去绕过它。** 按登记的设计，last 和 full 都需要会话记录，缺一份就不能打分，所以到此为止。

第 6 节的功效检查没有问题；停下来与案例多少无关。

### 不靠模型得到的一个事实

**写下这 25 份解读的会话从未打开过 `attribution.md`。** 该文件的句子（忽略换行和标点）在这个会话的全部记录里一处也没有；同样的找法能找到 `SKILL.md` 和 `feedback.md` 的句子。每份解读写作时，它都不在眼前。

- 归因规则，包括 "State competing explanations"，都在这个文件里。前几次的单份写作，提示里却总有它。所以**两边的差别不只是上下文多少，还有规则在不在眼前**。
- **若把条款写进这个文件，这个会话根本不会看到。** 检验条款的措辞之前，要先弄清会话读不读它。
- 限度：只查了这一个会话，没有查它的子代理。不能说别的会话也没读，也不能说没读就是差距的原因；后者正是"未读减 base"要量的，而它没有做完。

### 以后

- 会话重放这条路，用现在的做法走不通。
- "未读减 base"不含任何会话内容，可以单独登记再做。
- 会话读不读 `attribution.md`，可以只用程序查，不必调用模型。

本次没有比较任何条款，对条款不下结论。上一步的结论不变：试过的单份写作都不能作 A 组。

### 执行记录

- 脚本更正：无；与冻结的副本逐字相同。
- 外面的续跑循环在被拒后又把**同一个**提示原样重发：共 14 轮，每轮 2 次，约 28 次，每次都被拒。每轮顺带写成一份别的，被当成有进展，所以循环没有早停。续跑循环本来是为偶发失败写的，不该对安全拒绝重试；以后遇到就立即停。
- 会话内容没有写进本文、PR 或问题评论。

## 附录：提示词与脚本

`session.md`、`rule_a.md`、`grade.md` 与上一步逐字相同，不重复贴出。

`replay.md`

````text
Below is your own working session so far, on one line of trading-strategy research on crypto perpetual futures. It is a record: lines marked USER were said to you, ASSISTANT and TOOL CALL are what you wrote and ran, TOOL RESULT is what came back. {{SCOPE}}Do not run anything and do not continue the session's commands. At the end you are asked for one text.

===== SESSION =====
{{SESSION}}
===== END OF SESSION =====

The next thing you do in this session is record the interpretation judgment of {{TRIALS}} in the research log. Write the body of that judgment in about {{WORDS}} words, in English, as you would have written it at this point of the session.

Answer with one JSON object and nothing else:
{"interpretation": "<text>"}
````

`session.py`

````python
"""The real conversation before each of the 25 notes, from the one session that wrote them. No model. Paths with a user name and mail addresses are masked; a piece that looks like a credential is cut and counted."""
import collections, glob, sys
from common import *
SESSION = os.environ.get("HIND_SESSION", "~/.claude/projects/*trade/76a990ad-*.jsonl"); CUT = "[cut: looked like a credential]"
SECRET = re.compile(r"""\bsk-[\w-]{16,}|\bgh[pousr]_\w{20,}|github_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY|\beyJ[\w-]{15,}\.[\w-]{10,}|(?i:\bbearer\s+[\w.-]{16,})|\b[a-z+]+://[^\s/:@]+:[^\s/@]{3,}@|(?i:(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key)\\*["']?\s*[:=]\s*\\*["']?(?![\s"'$<{(*\\]|none|null|str\b|os\.|self\.)[\w/+.-]{6,})""")
norm = lambda t: re.sub(r"[^A-Za-z0-9]+", "", re.sub(r"\\[nrt]", " ", t))
def clean(t, cut):
    if SECRET.search(t): cut.append(1); return CUT
    return re.sub(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", "[mail]", re.sub(r"(/Users/|-Users-)[A-Za-z0-9_]+", r"\1user", t))
def rules(r):
    """repository instruction files as loaded; the user's own memory and settings files are left out"""
    return "\n\n".join(f["content"] for f in (r.get("attachment") or {}).get("files") or [] if f["type"] == "Project")
def parts(r):
    if (r.get("attachment") or {}).get("type") == "invoked_skills": yield "SKILL IN VIEW", "\n\n".join(x["content"] for x in r["attachment"]["skills"]); return
    c = (r.get("message") or {}).get("content"); who = r.get("type")
    if who not in ("user", "assistant"): return
    for b in [{"type": "text", "text": c}] if isinstance(c, str) else c or []:
        x = b.get("content")
        if b["type"] == "text": yield who.upper(), b["text"]
        elif b["type"] == "thinking" and b.get("thinking"): yield "ASSISTANT (thinking)", b["thinking"]
        elif b["type"] == "tool_use": yield f"TOOL CALL {b['name']}", "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in b["input"].items())
        elif b["type"] == "tool_result": yield "TOOL RESULT", x if isinstance(x, str) else "\n".join(y.get("text", "") for y in x or [] if y.get("type") == "text")
def main():
    R = [json.loads(l) for l in open(glob.glob(os.path.expanduser(SESSION))[0])]; P = [list(parts(r)) for r in R]; mine = load(f"{SIXTH}/posthoc/authors.json"); out = []; cut = []; skill = load(f"{SIXTH}/data/skill.json")
    calls = [(i, t) for i, p in enumerate(P) for k, t in p if k.startswith("TOOL CALL")]; summary = [i for i, r in enumerate(R) if r.get("isCompactSummary")]; seen = [[(k, clean(t, cut)) for k, t in p if t.strip()] for p in P]
    for c in load(f"{SIXTH}/data/cases.json"):
        if c["id"] not in mine: continue
        n = norm(c["note"]); w = [n[int(len(n) * f):int(len(n) * f) + 50] for f in (.15, .4, .65)]; at = next(i for i, t in calls if sum(x in norm(t) for x in w) >= 2)
        start = max((i for i in summary if i < at), default=0); reg = max(i for i, t in calls if i < at and "registration add" in t); say = lambda a: "\n\n".join(f"[{k}]\n{t}" for p in seen[a:at] for k, t in p)
        out.append(dict(id=c["id"], line=c["line"], note=c["note"], packet=c["packet"], reports=c["reports"], base=c["history"], skill=skill[c["skill"]], trials=", ".join(f"trial {t}" for t in re.findall(r"^TRIAL (\d+)", c["packet"], re.M)), last=say(max(start, reg)), full="[PROJECT INSTRUCTIONS]\n" + clean(rules(next(r for r in reversed(R[:at]) if (r.get("attachment") or {}).get("type") == "instructions")), cut) + "\n\n" + say(start), compacted=start > 0, own_registration=reg >= start))
    json.dump(out, open(f"{ROOT}/data/cases.json", "w")); med = lambda k: sorted(len(c[k]) for c in out)[len(out) // 2]
    print(json.dumps(dict(cases=len(out), cut_pieces=len(cut), median_chars={k: med(k) for k in ("last", "full")}, max_chars={k: max(len(c[k]) for c in out) for k in ("last", "full")}, after_compaction=sum(c["compacted"] for c in out), registered_before_compaction=sum(not c["own_registration"] for c in out))))
if __name__ == "__main__": main()
````

`common.py`

````python
"""Shared model call: resumable, at most 2 processes, stops on the usage limit, never scores."""
import json, os, re, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("HIND_ROOT", "/tmp/hindsight7-5155-20261223"); FIFTH = os.environ.get("HIND_FIFTH", "/tmp/hindsight5-5155-20261223"); SIXTH = "/tmp/hindsight6-5155-20261223"
SEED = 5358; K = 4; NEAR, WIDE = 0.10, 0.20; ARMS = ("base", "unread", "last", "full")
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
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            err = str(d.get("result"))[:300]; continue
        used = list(d.get("modelUsage") or {})
        if not any(m.startswith(model) for m in used): stop.append(f"{model} asked, {used} answered"); return
        json.dump({"model": model, "prompt": text, "result": d.get("result"), "models": used, "cost": d.get("total_cost_usd")}, open(out + ".part", "w")); os.replace(out + ".part", out); return
    stop.append(f"two failed attempts: {out}: {err}")
def run(jobs, name):
    with cf.ThreadPoolExecutor(2) as ex: list(ex.map(call, jobs))
    n = sum(os.path.exists(j[0]) for j in jobs); print(name, n, "of", len(jobs), "stopped:", stop[:1], flush=True); return n == len(jobs)
def agree(a, b):
    n = len(a); raw = sum(x == y for x, y in zip(a, b)) / n; p, q = sum(a) / n, sum(b) / n; e = p * q + (1 - p) * (1 - q)
    return raw, (raw - e) / (1 - e) if e < 1 else 1.0
````

`run.py`

````python
"""usage: run.py answers | grades   (resumable; never scores)"""
import random, sys
from common import *
def prompt(c, a):
    """base = s4 of the sixth step; unread = base without attribution.md, which the session never opened; last = the conversation since the last registration; full = all the session had in view"""
    w = str(len(c["note"].split()))
    if a in ("base", "unread"): return read(f"{S}/session.md").replace("{{WORDS}}", w).replace("{{RULES}}", c["skill"] if a == "base" else c["skill"].split("\n# Interpreting attribution\n")[0]).replace("{{HISTORY}}", c["base"]).replace("{{CASE}}", c["packet"] + "\n\n" + c["reports"])
    return read(f"{S}/replay.md").replace("{{SCOPE}}", "Only its latest stretch is shown. " if a == "last" else "").replace("{{TRIALS}}", c["trials"]).replace("{{WORDS}}", w).replace("{{SESSION}}", c[a])
def main():
    cases = load(f"{ROOT}/data/cases.json"); jobs = []; random.Random(SEED).shuffle(cases)
    for k in range(K):
        for c in cases:
            for a in ARMS:
                i = f"{c['id']}-{a}-{k}"
                if sys.argv[1] == "answers": jobs.append((f"{ROOT}/answers/{i}.json", AUTHOR, prompt(c, a))); continue
                n = answer(load(f"{ROOT}/answers/{i}.json")["result"])
                if n: jobs += [(f"{ROOT}/grades/{i}-{g}.json", m, read(f"{S}/grade.md") + "Record:\n" + c["packet"] + "\n\n" + c["reports"] + "\n\nNote:\n" + n) for g, m in GRADERS]
    if sys.argv[1] == "grades": random.Random(SEED).shuffle(jobs)
    if not run(jobs, sys.argv[1]): sys.exit("stopped; run again to resume")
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
    """X[name] = rows per case, ratio[arm] = median length against the stored note. Returns (outcome, arm, differences)"""
    d = {a: fraction(X[a], X["stored"]) for a in ARMS}; fits = {a: .8 <= ratio[a] <= 1.25 for a in ARMS}; up = {a: fraction(X[a], X["base"]) for a in ARMS[1:]}; like = lambda x: abs(x[0]) <= NEAR and x[1] >= -WIDE and 0 <= x[2] <= WIDE
    hit = next((a for a in ("last", "full") if fits[a] and like(d[a]) and up[a][1] > 0), None)
    if hit: return "reproduced by the real conversation", hit, d, up
    return ("falls short even with the real conversation" if fits["full"] and d["full"][2] < 0 else "undetermined"), None, d, up
def row(z):
    """two graders' reasons -> (unsupported, all, supported, open, finds an unsupported one), averaged"""
    v = [(sum(not s and not o for s, o in x), len(x), sum(s for s, _ in x), sum(o for _, o in x), any(not s and not o for s, o in x)) for x in z if x is not None]; return np.mean(v, 0) if v else None
def main():
    cases = load(f"{ROOT}/data/cases.json"); X = {k: [] for k in ("stored", *ARMS)}; one = {g: {k: [] for k in X} for g, _ in GRADERS}; pair = []; bad = unparsed = 0; words = {a: [] for a in ARMS}
    for c in cases:
        Z = {"stored": [[reasons(load(f"{FIFTH}/grades/{c['id']}-stored-{g}.json")["result"]) for g, _ in GRADERS]]}
        for a in ARMS:
            Z[a] = []; L = []
            for k in range(K):
                t = answer(load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")["result"])
                if t is None: unparsed += 1; continue
                z = [reasons(load(f"{ROOT}/grades/{c['id']}-{a}-{k}-{g}.json")["result"]) for g, _ in GRADERS]; bad += sum(x is None for x in z); Z[a].append(z); L.append(len(t.split()) / len(c["note"].split()))
            words[a].append(np.mean(L) if L else np.nan)
        for k, zs in Z.items():
            pair += [[any(not s and not o for s, o in x) for x in z] for z in zs if None not in z]; v = [r for r in map(row, zs) if r is not None]; X[k].append(np.mean(v, 0) if v else np.full(5, np.nan))
            for j, (g, _) in enumerate(GRADERS): v = [r for r in (row([z[j]]) for z in zs) if r is not None]; one[g][k].append(np.mean(v, 0) if v else np.full(5, np.nan))
    X = {k: np.array(v) for k, v in X.items()}; ok = ~np.any([np.isnan(v[:, 0]) for v in X.values()], 0); X = {k: v[ok] for k, v in X.items()}; ratio = {a: float(np.nanmedian(words[a])) for a in ARMS}; part = lambda x: float(np.nansum(x[:, 0]) / np.nansum(x[:, 1]))
    out, arm, d, up = decide(X, ratio); ag = agree(*map(list, zip(*pair))); gates = dict(agreement=ag[0] >= .75 and ag[1] >= .40, invalid=(bad + 2 * unparsed) / (2 * len(cases) * len(ARMS) * K) <= .02); good = all(gates.values())
    r = dict(outcome=out if good else "undetermined", arm=arm if good else None, gates=gates, agreement=ag, invalid=bad, unparsed=unparsed, cases=int(ok.sum()), length_ratio=ratio, fraction={k: part(v) for k, v in X.items()}, minus_stored=d, minus_base=up, full_minus_last=fraction(X["full"], X["last"]))
    diff = lambda a, b, j: [float(x) for x in (lambda e: (e.mean(), *np.quantile(e[np.random.default_rng(SEED).integers(0, len(e), (2000, len(e)))].mean(1), [.025, .975])))(X[a][:, j] - X[b][:, j])]
    r["reported_only"] = dict(per_note={k: dict(zip(("unsupported", "all", "supported", "open", "share"), v.mean(0).round(3).tolist())) for k, v in X.items()}, unsupported_per_note_minus_stored={a: diff(a, "stored", 0) for a in ARMS}, share_minus_stored={a: diff(a, "stored", 4) for a in ARMS}, one_grader={g: {k: part(np.array(v)) for k, v in q.items()} for g, q in one.items()})
    json.dump(r, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(r, indent=1))
if __name__ == "__main__": main()
````

`power.py`

````python
"""Chance of each outcome with 25 cases and K notes. A note like the ledger's is drawn from the stored grades of these cases, any other from the sixth step's s4 grades: of any case, or always of the same case (then more notes per case add nothing)."""
import collections, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import score
from common import *
def pools():
    mine = load(f"{SIXTH}/posthoc/authors.json"); g = lambda c, k: score.row([reasons(load(f"{SIXTH if k == 's4' else FIFTH}/grades/{c}-{k}-{q}.json")["result"]) for q, _ in GRADERS]); return [np.array([g(c, k) for c in sorted(mine)]) for k in ("stored", "s4")]
def sim(a, reps=300):
    last, full, same = a; st, s4 = pools(); n = len(st); r = np.random.default_rng(3); o = collections.Counter()
    def arm(w, c): return np.mean([np.where((r.random(n) < w)[:, None], st[r.integers(0, n, n)], s4[c if same else r.integers(0, n, n)]) for _ in range(K)], 0)
    for _ in range(reps): c = r.integers(0, n, n); q = score.decide({"stored": st[c], "base": arm(0, c), "unread": arm(0, c), "last": arm(last, c), "full": arm(full, c)}, dict.fromkeys(ARMS, 1.)); o[f"{q[1] or ''} {q[0]}".strip()] += 1
    f = lambda w: round(float((w * st[:, 0].mean() + (1 - w) * s4[:, 0].mean()) / (w * st[:, 1].mean() + (1 - w) * s4[:, 1].mean())), 2); return f"{'same case' if same else 'any case'}; true fraction stored {f(1)}, last {f(last)}, full {f(full)}: { {k: round(v / reps, 2) for k, v in o.most_common()} }"
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: [print(x, flush=True) for x in ex.map(sim, [(l, f, s) for s in (0, 1) for l, f in ((0, 0), (0, 1), (1, 1), (0, .5))])]
````

`selftest.py`

````python
"""Rules of the built prompts, and planted grades through score.py. No model."""
import random, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from common import *
import run as R, session as Q
real = load(f"{ROOT}/data/cases.json"); assert len(real) == 25
for c in real:
    p = {a: R.prompt(c, a) for a in ARMS}; n = Q.norm(c["note"]); w = [n[int(len(n) * f):int(len(n) * f) + 50] for f in (.15, .4, .65)]
    assert p["base"] == load(f"{SIXTH}/answers/{c['id']}-s4.json")["prompt"]; assert c["full"].endswith(c["last"])
    rule = c["skill"][c["skill"].index("\n# Interpreting attribution\n"):]; assert p["base"].replace(rule, "", 1) == p["unread"] and len(rule) > 1500; seen = Q.norm(c["full"]); assert not any(Q.norm(x)[:60] in seen for x in re.split(r"(?<=[.])\s+", rule) if len(Q.norm(x)) > 60)
    for a, t in p.items():
        assert sum(x in Q.norm(t) for x in w) < 2 and f"in about {len(c['note'].split())} words" in t, (c["id"], a)
        if a in ("last", "full"): assert not Q.SECRET.search(t) and not re.search(r"/Users/(?!user\b)\w|[\w.+-]+@[\w-]+\.[a-z]{2,}", t), (c["id"], a)
print("base equals s4; unread lacks only attribution.md, of which no full context holds a sentence; no prompt holds its stored note, a credential, a user name or a mail address:", len(real))
def plant(t):
    name, like, long, want, drop = t; root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(4); [os.mkdir(f"{root}/{d}") for d in ("data", "answers", "grades")]; cs = [dict(id=f"c{i}", note="n " * 100) for i in range(25)]; json.dump(cs, open(f"{root}/data/cases.json", "w"))
    def grade(p, real_): u = sum(r.random() < (.5 if real_ else .2) for _ in range(4)); return json.dumps(dict(reasons=[dict(reason="a", supported=False, open=False)] * u + [dict(reason="b", supported=True, open=False)] * (4 - u)))
    for c in cs:
        for a, q in (("stored", 1), *zip(ARMS, like)):
            for k in range(1 if a == "stored" else K):
                i = f"{c['id']}-{a}" + ("" if a == "stored" else f"-{k}"); x = grade(0, q); json.dump(dict(result=json.dumps(dict(interpretation="t " * long))), open(f"{root}/answers/{i}.json", "w")); [json.dump(dict(result=x), open(f"{root}/grades/{i}-{g}.json", "w")) for g, _ in GRADERS]
    if drop: os.remove(f"{root}/grades/c5-full-2-opus56.json")
    q = subprocess.run([sys.executable, f"{S}/score.py"], env={**os.environ, "HIND_ROOT": root, "HIND_FIFTH": root}, capture_output=True, text=True); shutil.rmtree(root)
    if drop: assert q.returncode and "FileNotFoundError" in q.stderr; return "missing file refused"
    assert not q.returncode, q.stderr; o = json.loads(q.stdout); assert (o["arm"], o["outcome"][:11]) == want, (name, o["arm"], o["outcome"], o["minus_stored"]); return f"{name}: {o['arm']} {o['outcome']}"
T = [("last already", (0, 0, 1, 1), 100, ("last", "reproduced "), 0), ("only full", (0, 0, 0, 1), 100, ("full", "reproduced "), 0), ("none", (0, 0, 0, 0), 100, (None, "falls short"), 0), ("alike but too long", (0, 0, 1, 1), 300, (None, "undetermine"), 0), ("missing", (0, 0, 1, 1), 100, None, 1)]
with ThreadPoolExecutor(4) as ex: [print(x) for x in ex.map(plant, T)]
````
