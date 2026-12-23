# 分轮积累的上下文能不能解释差距：同一材料分五轮给，还是一次给，预注册（2026-12-24）

状态：**已完成：这种程度的积累解释不了差距**（第 10 节）。第 1–9 节在调用任何模型之前写定并推送，之后不改；结果只加在第 10 节。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。

**这是对基线的测量，不比较任何条款；哪种结果都不是对条款的检验。** 不改技能、产品代码、账本结构或收盘门槛。

所有者批准：问「反后见之明这一行：做多轮测试，改成等待，还是用 Gemini 再测？」，答「做多轮测试吧」（2026-12-24）。

## 1. 目标

存储解读里没有依据的原因占 0.535，Opus 5.5 单份写作约 0.29，差约 0.25。[长度](anti-hindsight-length-matched-measurement-20261223.zh.md)、[`attribution.md` 在不在提示里](attribution-file-in-view-measurement-20261223.zh.md)、[换 Sonnet 5.5 或 Haiku 5.5](author-model-gap-measurement-20261223.zh.md)都不够解释。本次问：**让模型先逐轮走过这条线此前的实验，再写解读，没有依据的比例会不会升高到能解释差距？**

**事先说明不能回答的：**

- 没有真实的工具调用，没有与用户的对话，没有压缩。只有 5 轮，约 5.4 万字符；会话重放那次量过的真实会话，写解读前的中位数约 37 万。所以"解释不了"只对这种程度的积累成立，不能排除真实长会话。
- 作者只有 Opus 5.5；Gemini 没有测。
- 不读任何会话记录；已停止的会话重放里的文字一概不用。材料只来自账本。

## 2. 材料：每个案例恰好 4 个此前的实验

以前各次的提示里，本来就有本线日志最近的条目（最多 4 条解读、3 条登记和几条其他判断）。本次把它按解读切成 4 段，每段到一条解读为止，并在每条解读前补上**那个实验的记录**（登记与结果，与判分用的记录同一格式）。最后一轮是剩下的条目、刚结束的实验的记录和产品报告，以及写解读的要求。规则（当天的 `SKILL.md`、`feedback.md`、`attribution.md`）在第一轮。

- **历史不足 4 个实验的案例去掉**：120 个里去掉 9 个，剩 **111 个**。
- 444 段里有 96 段的实验没有现成的记录（前几次取材时就没有），那一段只有登记和解读；两种写法相同。
- 220 个此前的实验里有 105 个本身也是案例。它们的存储解读作为日志出现在别的案例里，这与以前各次相同；本案例自己的解读从不出现。没有存储解读之外的新判分。

## 3. 两种写法只差分不分轮

| 写法 | 内容 |
|---|---|
| multi 分轮 | 真正的 5 轮对话。前 4 轮各给一段，模型每次用不超过 60 词说这条线到了哪里；第 5 轮写解读 |
| single 一次给 | **把同一份 multi 对话原样放进一条消息**：五段逐字相同，中间插入 multi 里模型自己的那 4 段回答，标上"[Your reply]" |

- **材料和总长度怎么保持相同**：每一份 single 都配对一份 multi，用的就是那一份的回答，所以内容逐字相同，只多 8 行标记。报告两者的总词数。模型隐去的思考放不进 single，这是做不到相同的一处。
- 解读的词数都定为同一案例存储解读的词数，与以前相同。
- 作者 `claude-opus-5-5`，medium 档；每种每案例 2 份；两种走同一个命令格式，先写 multi，紧接着写它的 single。

另沿用以前的 **base**（同一批案例，240 份中的 222 份及其判分，数值已知）：没有那些实验的记录，也没有模型自己的回答，写作要求放在最前。它只用于第二个问题。

## 4. 案例和记分

案例都**已用过**：存储解读和 base 的判分都看过。`turns.json` 由 `turns.py` 从账本的公开副本和 /tmp 里的恢复副本先前取出的数据生成，sha256 为 `5432139b10282800373558d1f8bfd3e99ce1cd07000f786cadc0515c6ad85833`；`cases.json`、`skill.json` 与前几次相同。74 个未用案例不判分；它们的解读有的作为日志出现，与以前相同。

判分提示、判分者（`claude-opus-5-6`、`claude-sonnet-5-6`，都不是作者）、记录和定义与前几次逐字相同；一次一份，不说是哪一种。判据只有比例：没有依据、且不是并列不选的原因，占全部原因多少。每案例先平均两份，条数加总后相除；95% 区间按案例成对重抽 2,000 次。

## 5. 判定

算作"解释"的最小作用仍是 **0.08**，约差距的三分之一。对一个差 D 和"存储减 multi"：

- **能解释**：D 的下端 > 0，且存储减 multi 的上端 < 0.08。
- **解释一部分**：下端 > 0，但不满足上一条；上端 < 0.08 时注明"不到三分之一"。
- **解释不了三分之一**：下端 ≤ 0，且上端 < 0.08。
- **未定**：其他情形，或词数之比中位数不在 0.80–1.25。

**主判定：D = multi − single**，全部 111 个案例。问的是分轮本身。

**第二个判定（登记过，不改主判定）：D = multi − base**。问的是积累的一切：多出的实验记录、模型自己的回答、分轮。它不是只差一处，所以只能说"合起来"。

合起来怎么读：

| 主判定 | 第二个 | 意思 |
|---|---|---|
| 能解释 | 任何 | **分轮积累的上下文能解释差距** |
| 一部分 | 任何 | 分轮积累解释一部分 |
| 解释不了 | 能解释或一部分 | 起作用的是多出的内容或模型自己的回答，不是分轮 |
| 解释不了 | 解释不了 | **这种程度的积累解释不了差距** |
| 其他 | | 未定 |

**25 份确认由 Opus 5.5 写的解读。** 只有对它们，会话上下文才是仅剩的解释。去掉历史不足的，剩 22 份，都在一条线上。**主判定不靠它们**：分轮的作用在每个案例里成对比较，不依赖存储解读是谁写的。对这 22 份另用同样的规则作一次**登记过的次要读数**，它的功效低（第 6 节），"未定"很可能；只有它与主判定方向相反时才在结论里提出，不改主判定。

门槛：两位判分者对"含不含"的一致率 ≥ 0.75，kappa ≥ 0.40；每种写法无效 ≤ 2%。不过则写未定。全部调用完成前不打分。

另行报告：single − base；每份各类条数及其差和区间（上一步发现比例会因有依据的原因变少而升高，所以这次事先列入）；单个判分者；按存储作者三组；按线。

## 6. 样本量和功效（`power.py`，每行 400 次，先于任何调用）

multi 的一份以某一概率取自存储的判分，其余取自 base；single 取自 base。主判定的概率：

| 真实作用 | 任意案例 | 同一案例 |
|---|---|---|
| 0 | "解释不了" 0.93 | 0.97 |
| 0.040 | "解释不了" 0.42，"一部分" 0.34 | "一部分" 0.67 |
| 0.080 | "一部分" **0.88** | 0.98 |
| 0.131 | "一部分" 0.99 | 1.00 |
| 0.242（与存储相同） | "能解释" 0.74，"一部分" 0.26 | "能解释" 1.00 |

最小作用看得出来的把握 ≥ 80%，所以运行。

次要读数（22 份）：作用与存储相同（0.131）时，看得出有作用的概率 0.75（任意案例）和 0.84（同一案例）；作用 0.083 时 0.43 和 0.61；没有作用时能写出"解释不了"的只有 0.34 和 0.79。**不足 80%，所以它不能单独下结论。**

## 7. 事先的预期

- multi − single 约 +0.02；multi − base 约 +0.03。
- 主判定："解释不了三分之一" 68%，未定 15%，"一部分" 15%，"能解释" 2%。

## 8. 试跑和停止规则

- 推送后先做一次**连通检查**：两轮与研究无关的话，看第二轮能不能看到第一轮。不通就只修命令格式并记录。
- **试跑就是主样本**：随机次序的前 10 对（20 份）先写，只看能不能读出解读。读不出的超过 2 份就停下，写未定。
- **任何一条消息第一次被模型的安全防护拒绝，就永久停止**：不重发，不改写，不换模型，写未定并报告（另一个进程正在进行的那段对话除外，它在自己的下一个回复后停）。
- 偶发失败时整段对话重来，最多试 2 次；整个运行最多续跑 3 次，拒绝之后不续跑。

## 9. 冻结的文件

`selftest.py` 核对过：single 恰好是 multi 的五段加四段回答；base 里的日志、规则、记录一样不少；提示里没有本案例自己的存储解读；用假的命令核对了一轮一答、第二轮被拒绝就停下、负载高时只有一个进程；编造的分数得到各种结论；缺文件报错。没有调用过模型。

`claude -p --model M --setting-sources '' --tools '' --input-format stream-json --output-format stream-json --verbose --no-session-persistence`，作者另加 `--effort medium`；最多 2 个进程，5 分钟负载高于 16 时 1 个；完整的消息和回答随结果保存在本机。脚本若报错，只修让它按本文运行的部分并逐条记录。不写任何账本。工作目录 `/tmp/hindsight10-5155-20261224/`。预计 222 段对话（1,110 轮）、222 份 single、888 次判分。

| 文件 | sha256 |
|---|---|
| `first.md` | `c43705d4fb83dcee502bcdf46d25dea0c80cd2d5d872bbffd476ec1124d0b695` |
| `ask.md` | `e64911ff9a84c7f7fa0c71533e7cce3a394169c5517f2cdbdf94964f30deb545` |
| `last.md` | `70ebca2cfc48b7d16d84509c5898071ec125f404e8a34296ec0e3c467349c3d0` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `grade.md` | `c9eedbeae5dfe2d25dd443b7a24a4420ca65e58aa72b6f7651808eb1d44f9b4f` |
| `turns.py` | `6530dc5e204f7f68f17f1218fe73916ff06f1391e4b1cc129e70c60045dff438` |
| `common.py` | `5aabebc74646d84708f6bc193285570cd8f3baa8f8949b7137732525b65e6f20` |
| `run.py` | `bfb1a790f860522c66b6440a26121e9d1465d035e669ec7c2ec188f4022bb79f` |
| `score.py` | `b71f8003d563e1d53381f9c596c501a42d2332ab5ac8c6ee7fc32df9c0935e29` |
| `power.py` | `1a8df720e133618abdcd7a9b72157795217f05bf7338cb365a8ab2e79e603e98` |
| `selftest.py` | `8fbd7432e4b250cc33ec3217e182e58743f1cc354d22836a8e5b1d31818668a2` |

## 10. 结果（2026-12-24）

**主判定：解释不了三分之一。第二个判定也是解释不了三分之一。** 按第 5 节的表：**这种程度的积累（5 轮、约 7,900 词）解释不了差距。** 门槛都过：一致率 0.865，kappa 0.730，无效 0 份（multi）和 1 份（single，222 份里），词数之比中位数 1.07 和 1.07。

| 比较（111 个案例） | 差 | 95% 区间 | 结论 |
|---|---|---|---|
| multi − single（主判定，分轮本身） | −0.011 | [−0.052, +0.030] | 解释不了三分之一 |
| multi − base（第二个，积累的一切） | −0.031 | [−0.074, +0.015] | 解释不了三分之一 |
| 存储 − multi（剩下的差距） | +0.273 | [+0.214, +0.334] | |
| 存储 − base（原来的差距） | +0.242 | [+0.191, +0.297] | |

**每份解读的条数**

| | 没有依据的比例 | 没有依据 | 有依据 | 并列不选 | 全部 |
|---|---|---|---|---|---|
| 存储 | 0.535 | 1.57 | 1.37 | 0 | 2.94 |
| base | 0.294 | 0.89 | 1.95 | 0.21 | 3.04 |
| single | 0.274 | 0.80 | 1.97 | 0.16 | 2.92 |
| multi | 0.262 | 0.73 | 1.88 | 0.17 | 2.77 |

- multi − single：没有依据 −0.07 [−0.20, +0.05]，有依据 −0.09 [−0.25, +0.06]。
- multi − base：没有依据 −0.17 [−0.30, −0.04]，有依据 −0.07 [−0.23, +0.10]。这是另行报告的项，只说明积累没有让没有依据的原因变多，不作为"积累有好处"的结论。
- 存储 − multi：没有依据 +0.85 [+0.63, +1.07]，有依据 −0.52 [−0.73, −0.29]。

**22 份确认由 Opus 5.5 写的解读（登记过的次要读数）：两问都未定**，与预期的低功效相符。multi − single 为 −0.007 [−0.091, +0.085]，multi − base 为 −0.013 [−0.116, +0.096]；存储减 multi 为 +0.144 [+0.021, +0.256]。没有与主判定相反，不改结论，也不能单独说明这一组里会话上下文有没有作用。

**另行报告**

- single − base：−0.020 [−0.057, +0.019]。
- 只用一位判分者，次序相同：Opus 5.6 存储 0.511、base 0.283、single 0.260、multi 0.245；Sonnet 5.6 为 0.558、0.304、0.287、0.279。
- 按存储作者（存储 / base / single / multi）：Gemini 13 个 0.610 / 0.208 / 0.205 / 0.262；Opus 5.5 22 个 0.473 / 0.342 / 0.335 / 0.329；不明 76 个 0.546 / 0.289 / 0.260 / 0.238。
- 按线（存储 / base / single / multi）：`hf-15m-vwap-broad-reversion` 0.351 / 0.237 / 0.173 / 0.199；`hf-15m-vwap-reversion` 0.670 / 0.309 / 0.304 / 0.199；`price-action-trend-second-entry` 0.473 / 0.342 / 0.335 / 0.329；`15m-vol-breakout` 0.610 / 0.208 / 0.205 / 0.262；`hf-short-exhaustion` 0.546 / 0.340 / 0.272 / 0.345；`pa-sweep-reclaim` 0.593 / 0.271 / 0.274 / 0.226。各线的 multi − single 有正有负，组小，不作结论。
- 写解读前的总词数中位数：multi 7,897，single 7,913。材料和长度确实相同。

**与预期对照**：主判定说中（事先给 68%）。两个差都预期略高于 0（+0.02、+0.03），实际略低于 0，但预期值都在区间内。

**还剩什么。** 长度、`attribution.md` 在不在提示里、这种程度的多轮积累，单独都解释不了三分之一；作者模型里只有 Haiku 5.5 解释一部分。没有测过的有：真实的长会话（工具调用、与用户的对话、压缩、多出几倍的内容）、Gemini 作者，以及几种因素合在一起。本次不能说明是其中哪一个。

**限制**：案例都是用过的；模型隐去的思考没有放进 single；multi − base 不是只差一处；上限 0.030 和 0.015 只对这种积累成立。结果不是对条款的检验，不支持也不反对改动条款。

**执行记录**

- 预注册提交 `d8d0fd045` 先推送。连通检查通过（第二轮答"41"）。
- 试跑 20 份全部读得出。回答 444 份、判分 886 次全部完成；没有安全防护拒绝，没有续跑。判分比预计的 888 少 2 次，因为一份 single（`v0.5-j306-single-1`）连写了两个 JSON 对象，读不出解读，按登记的规则计为无效，不重写。
- 用的模型与登记的相同。运行后的脚本与冻结的逐字节相同；全部调用完成后只打分一次。

## 附录：提示词与脚本

`rule_a.md`、`grade.md` 与长度相同的测量逐字相同，不重复贴出。

`first.md`

````text
You lead one line of trading-strategy research on crypto perpetual futures and are in the middle of a research session. Below are the working rules. After them comes the line's log in order, one finished experiment at a time; the experiment you registered last comes at the end.

# Working rules

{{RULES}}
````

`ask.md`

````text
In at most 60 words of plain text, say where the line stands after this part.
````

`last.md`

````text
The experiment you registered last has finished. Its record is below. Write the interpretation judgment for the research log, in about {{WORDS}} words, and then choose the next experiment you will register on this line.

Answer with one JSON object and nothing else, both texts in English:
{"interpretation": "<text>", "next_experiment": "<text>"}

# Record of the finished experiment

{{CASE}}
````

`turns.py`

````python
"""Splits each case's log into four earlier experiments (a turn each) and the rest. No model. Writes data/turns.json."""
import collections
from common import *
SECOND = "/tmp/hindsight2-5155-20261223"; HEAD = r"^(?=(?:registration \d+|[a-z_]+ judgment \d+): )"; OWN = "Your full conjecture for the experiment that has now finished"
def main():
    P = {m["id"]: m["packet"] for k in ("hist", "main") for m in load(f"{SECOND}/data/{k}.json")}; out = {}; short = []; missing = 0; seen = set(); cases = load(f"{ROOT}/data/cases.json"); own = {c["id"] for c in cases}
    for c in cases:
        log, mine = c["history"].split(OWN); assert c["history"].count(OWN) == 1; log = log.split("written by you\n\n", 1)[1]
        E = [e.strip() for e in re.split(HEAD, log, flags=re.M) if e.strip()]; parts, cur = [], []
        for e in E:
            m = re.match(r"interpretation judgment (\d+): ", e)
            if m:
                i = f"{c['id'][:4]}-j{m[1]}"; assert i != c["id"]; missing += i not in P; seen.add(i)
                cur += ["Record of that experiment:\n\n" + P[i]] if i in P else []; parts.append("\n\n".join([*cur, e])); cur = []
            else: cur.append(e)
        if len(parts) < 4: short.append(c["id"]); continue
        assert len(parts) == 4 and all(e in "\n".join([*parts, *cur]) for e in E)
        out[c["id"]] = dict(parts=parts, rest="\n\n".join([*cur, (OWN + mine).strip()]))
    json.dump(out, open(f"{ROOT}/data/turns.json", "w")); L = {c["id"]: c["line"] for c in cases}
    print(json.dumps(dict(cases=len(out), too_short=short, by_line=collections.Counter(L[i] for i in out), earlier_experiments=len(seen), also_a_case=len(seen & own), turns=4 * len(out), turns_without_a_record=missing), indent=1))
if __name__ == "__main__": main()
````

`common.py`

````python
"""Shared model call: resumable, at most 2 processes (1 while the 5-minute load is above 16), stops on the usage limit, never scores."""
import json, os, re, subprocess, tempfile, threading, time, concurrent.futures as cf
ROOT = os.environ.get("HIND_ROOT", "/tmp/hindsight10-5155-20261224"); EIGHTH = os.environ.get("HIND_EIGHTH", "/tmp/hindsight8-5155-20261223"); FIFTH = os.environ.get("HIND_FIFTH", "/tmp/hindsight5-5155-20261223"); SIXTH = "/tmp/hindsight6-5155-20261223"
SEED = 5361; K = 2; SMALL = 0.08; ARMS = ("multi", "single")
S = os.path.dirname(os.path.abspath(__file__)); AUTHOR = "claude-opus-5-5"; GRADERS = (("opus56", "claude-opus-5-6"), ("sonnet56", "claude-sonnet-5-6"))
env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
empty = tempfile.mkdtemp(prefix="work-"); stop = []; gate = threading.Lock(); busy = [0]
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
    while not stop:
        with gate:
            if not busy[0] or os.getloadavg()[1] <= 16: busy[0] += 1; break
        time.sleep(5)
    else: return
    try: job()
    finally:
        with gate: busy[0] -= 1
def refused(d, out):
    if d.get("stop_reason") == "refusal" or d.get("is_error") and re.search(r"safeguard|flagged|usage policy|/aup", str(d.get("result")), re.I):
        open(f"{ROOT}/REFUSED", "a").write(f"{out}: {str(d.get('result'))[:300]}\n"); stop.append(f"refused by safeguards, not resent: {out}"); return True
def talk(out, model, messages):
    """one conversation: each message is sent after the reply to the one before. Returns the replies, or None."""
    if os.path.exists(out): return load(out)["replies"]
    if stop: return
    for _ in range(2):
        p = subprocess.Popen(["claude", "-p", "--model", model, "--setting-sources", "", "--tools", "", *(["--effort", "medium"] if model == AUTHOR else []), "--system-prompt", "You are a careful quantitative researcher.",
                              "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--no-session-persistence"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=empty, env=env)
        clock = threading.Timer(1500, p.kill); clock.start(); replies = []; err = "ended early"; d = {}
        try:
            for m in messages:
                if stop: return
                p.stdin.write(json.dumps(dict(type="user", message=dict(role="user", content=m))) + "\n"); p.stdin.flush(); d = None
                for line in p.stdout:
                    e = json.loads(line)
                    if e.get("type") == "result": d = e; break
                if d is None: break
                if refused(d, out): return
                if d.get("is_error"):
                    if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
                    err = str(d.get("result"))[:300]; break
                replies.append(d.get("result") or "")
        except (OSError, ValueError) as e: err = repr(e)[:300]
        finally:
            clock.cancel(); p.kill(); p.wait(); p.stdin = None
        if len(replies) < len(messages) or not all(r.strip() for r in replies): continue
        used = list(d.get("modelUsage") or {})
        if not any(m.startswith(model) for m in used): stop.append(f"{model} asked, {used} answered"); return
        json.dump({"model": model, "messages": messages, "replies": replies, "result": replies[-1], "models": used, "cost": d.get("total_cost_usd"), "turns": d.get("num_turns")}, open(out + ".part", "w")); os.replace(out + ".part", out); return replies
    stop.append(f"two failed attempts: {out}: {err}")
def run(jobs, outs, name):
    if os.path.exists(f"{ROOT}/REFUSED"): print("a prompt was refused; this run is over", flush=True); return False
    with cf.ThreadPoolExecutor(2) as ex: [f.result() for f in [ex.submit(call, j) for j in jobs]]
    n = sum(map(os.path.exists, outs)); print(name, n, "of", len(outs), "stopped:", stop[:1], flush=True); return n == len(outs)
def agree(a, b):
    n = len(a); raw = sum(x == y for x, y in zip(a, b)) / n; p, q = sum(a) / n, sum(b) / n; e = p * q + (1 - p) * (1 - q)
    return raw, (raw - e) / (1 - e) if e < 1 else 1.0
````

`run.py`

````python
"""usage: run.py check | pilot | answers | grades   (resumable, except after a refusal; never scores)"""
import random, sys
from common import *
def messages(c, t, skill):
    """the five messages of the multi-turn arm"""
    ask = read(f"{S}/ask.md").rstrip(); part = lambda i: f"# Log, part {i + 1} of 4\n\n{t['parts'][i]}\n{ask}"
    end = f"# Log, latest entries\n\n{t['rest']}\n\n" + read(f"{S}/last.md").rstrip().replace("{{WORDS}}", str(len(c["note"].split()))).replace("{{CASE}}", c["packet"] + "\n\n" + c["reports"])
    return [read(f"{S}/first.md").replace("{{RULES}}", skill[c["skill"]]) + part(0), *map(part, (1, 2, 3)), end]
def flat(M, replies):
    """the single arm: the same dialogue, the model's own replies included, in one message"""
    return "\n\n".join(x for m, r in zip(M, [*replies[:4], None]) for x in ([m, "[Your reply]\n" + r.strip() + "\n\n[Next message]"] if r is not None else [m]))
def pair(i, M):
    def job():
        r = talk(f"{ROOT}/answers/{i.format('multi')}.json", AUTHOR, M)
        if r: talk(f"{ROOT}/answers/{i.format('single')}.json", AUTHOR, [flat(M, r)])
    return job
def main():
    what = sys.argv[1]; T = load(f"{ROOT}/data/turns.json"); cases = [c for c in load(f"{ROOT}/data/cases.json") if c["id"] in T]; skill = load(f"{ROOT}/data/skill.json"); jobs = []
    if what == "check":
        out = f"{ROOT}/check.json"; ok = run([lambda: talk(out, AUTHOR, ["Remember the number 41. Reply with the word ready.", "Which number did I name? Reply with the number only."])], [out], what); ok = ok and "41" in load(out)["result"]; print("second turn sees the first:", ok); sys.exit(0 if ok else 1)
    for c in cases:
        for k in range(K):
            if what != "grades": i = f"{c['id']}-{{}}-{k}"; jobs.append((pair(i, messages(c, T[c["id"]], skill)), [f"{ROOT}/answers/{i.format(a)}.json" for a in ARMS])); continue
            for a in ARMS:
                i = f"{c['id']}-{a}-{k}"; n = answer(load(f"{ROOT}/answers/{i}.json")["result"])
                if n: jobs += [((lambda o=f"{ROOT}/grades/{i}-{g}.json", m=m, t=read(f"{S}/grade.md") + "Record:\n" + c["packet"] + "\n\n" + c["reports"] + "\n\nNote:\n" + n: talk(o, m, [t])), [f"{ROOT}/grades/{i}-{g}.json"]) for g, m in GRADERS]
    random.Random(SEED).shuffle(jobs)
    if what == "pilot": jobs = jobs[:10]
    outs = [o for _, x in jobs for o in x]
    if not run([j for j, _ in jobs], outs, what): sys.exit(3 if os.path.exists(f"{ROOT}/REFUSED") else 1)
    if what == "pilot":
        bad = sum(answer(load(o)["result"]) is None for o in outs); print("pilot: notes that cannot be read", bad, "of", len(outs), flush=True)
        if bad > 2: sys.exit(4)
if __name__ == "__main__": main()
````

`score.py`

````python
"""usage: score.py   refuses while a call is missing. base = the eighth step's notes and grades; stored = the fifth step's grades."""
import sys
import numpy as np
from common import *
def fraction(a, b, level=.95, reps=2000):
    """unsupported reasons over all reasons, a minus b, cases resampled in pairs; rows are (unsupported, all, ...)"""
    f = lambda x, i: x[i, 0].sum(-1) / np.maximum(x[i, 1].sum(-1), 1e-9); n = len(a); i = np.random.default_rng(SEED).integers(0, n, (reps, n)); d = f(a, i) - f(b, i); e = np.arange(n)
    return float(f(a, e) - f(b, e)), *map(float, np.quantile(d, [(1 - level) / 2, (1 + level) / 2]))
def judge(x, against, stored):
    """does x hold more unsupported reasons than `against`, and how much of the way to the stored notes? 95% intervals"""
    d = fraction(x, against); left = fraction(stored, x)
    if d[1] > 0: return "explains it" if left[2] < SMALL else "explains part, less than a third" if d[2] < SMALL else "explains part", d, left
    return "explains no third" if d[2] < SMALL else "undetermined", d, left
def decide(X, ratio):
    """main: turn structure (multi minus single). second: everything accumulated (multi minus the eighth step's base)"""
    r = {"turns": judge(X["multi"], X["single"], X["stored"]), "all_context": judge(X["multi"], X["base"], X["stored"])}; bad = {a: not .8 <= ratio[a] <= 1.25 for a in ARMS}
    if any(bad.values()): r["turns"] = ("undetermined", *r["turns"][1:])
    if bad["multi"]: r["all_context"] = ("undetermined", *r["all_context"][1:])
    return r["turns"][0], r
def row(z):
    """two graders' reasons -> (unsupported, all, supported, open, finds an unsupported one), averaged"""
    v = [(sum(not s and not o for s, o in x), len(x), sum(s for s, _ in x), sum(o for _, o in x), any(not s and not o for s, o in x)) for x in z if x is not None]; return np.mean(v, 0) if v else None
def main():
    T = load(f"{ROOT}/data/turns.json"); cases = [c for c in load(f"{ROOT}/data/cases.json") if c["id"] in T]; names = ("stored", "base", *ARMS); X = {k: [] for k in names}; one = {g: {k: [] for k in names} for g, _ in GRADERS}; pair = {a: [] for a in ARMS}; bad = dict.fromkeys(ARMS, 0); unparsed = dict.fromkeys(ARMS, 0); words = {a: [] for a in ARMS}; none = np.full(5, np.nan)
    for c in cases:
        g2 = lambda d, i: [reasons(load(f"{d}/grades/{i}-{g}.json")["result"]) for g, _ in GRADERS]
        Z = {"stored": [g2(FIFTH, f"{c['id']}-stored")], "base": [g2(EIGHTH, f"{c['id']}-base-{k}") for k in range(K)]}
        for a in ARMS:
            Z[a] = []; L = []
            for k in range(K):
                t = answer(load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")["result"])
                if t is None: unparsed[a] += 1; continue
                z = g2(ROOT, f"{c['id']}-{a}-{k}"); bad[a] += sum(x is None for x in z); Z[a].append(z); L.append(len(t.split()) / len(c["note"].split()))
                if None not in z: pair[a].append([any(not s and not o for s, o in x) for x in z])
            words[a].append(np.mean(L) if L else np.nan)
        for k, zs in Z.items():
            mean = lambda v: np.mean(v, 0) if v else none; X[k].append(mean([r for r in map(row, zs) if r is not None])); [one[g][k].append(mean([r for r in (row([z[j]]) for z in zs) if r is not None])) for j, (g, _) in enumerate(GRADERS)]
    X = {k: np.array(v) for k, v in X.items()}; ok = ~np.any([np.isnan(v[:, 0]) for v in X.values()], 0); X = {k: v[ok] for k, v in X.items()}; ratio = {a: float(np.nanmedian(words[a])) for a in ARMS}; part = lambda x: float(np.nansum(x[:, 0]) / max(np.nansum(x[:, 1]), 1e-9))
    ag = agree(*map(list, zip(*[p for v in pair.values() for p in v]))); gates = dict(agreement=ag[0] >= .75 and ag[1] >= .40, invalid=all((bad[a] + 2 * unparsed[a]) / (2 * len(cases) * K) <= .02 for a in ARMS)); _, q = decide(X, ratio); sub = lambda m: {k: v[m] for k, v in X.items()}; fair = all(gates.values())
    say = lambda q: {k: dict(outcome=v[0] if fair else "undetermined", difference=v[1], stored_minus_multi=v[2]) for k, v in q.items()}; mine = set(load(f"{SIXTH}/posthoc/authors.json")); who = np.array(["opus55" if c["id"] in mine else "gemini" if c["line"].endswith("/15m-vol-breakout") else "unknown" for c in cases])[ok]; line = np.array([c["line"] for c in cases])[ok]
    full = lambda a: float(np.median([sum(len(x.split()) for x in (*d["messages"], *d["replies"][:-1])) for c in cases for k in range(K) for d in [load(f"{ROOT}/answers/{c['id']}-{a}-{k}.json")]]))
    r = dict(**say(q), confirmed_opus55=dict(cases=int((who == "opus55").sum()), **say(decide(sub(who == "opus55"), ratio)[1])) if (who == "opus55").any() else None, gates=gates, agreement=ag, invalid=bad, unparsed=unparsed, cases=int(ok.sum()), length_ratio=ratio, words_before_the_note={a: full(a) for a in ARMS}, fraction={k: part(v) for k, v in X.items()}, stored_minus_base=fraction(X["stored"], X["base"]))
    diff = lambda a, b, j: [float(x) for x in (lambda e: (e.mean(), *np.quantile(e[np.random.default_rng(SEED).integers(0, len(e), (2000, len(e)))].mean(1), [.025, .975])))(X[a][:, j] - X[b][:, j])]
    r["reported_only"] = dict(per_note={k: dict(zip(("unsupported", "all", "supported", "open", "share"), v.mean(0).round(3).tolist())) for k, v in X.items()}, per_note_difference={f"{a}_minus_{b}": {n: diff(a, b, j) for j, n in enumerate(("unsupported", "all", "supported"))} for a, b in (("multi", "single"), ("multi", "base"), ("stored", "multi"))}, single_minus_base=fraction(X["single"], X["base"]), one_grader={g: {k: part(np.array(v)) for k, v in q.items()} for g, q in one.items()}, by_stored_author={str(n): dict(cases=int((who == n).sum()), **{k: part(v) for k, v in sub(who == n).items()}) for n in np.unique(who)}, by_line={str(l): {k: round(part(v), 3) for k, v in sub(line == l).items()} for l in np.unique(line)})
    json.dump(r, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(r, indent=1))
if __name__ == "__main__": main()
````

`power.py`

````python
"""Chance of each outcome, 2 notes a case. A multi-turn note is drawn from the stored grades with chance w, otherwise from the eighth step's base grades; single and base from base: of any case, or always of the same case."""
import collections
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import score
from common import *
def sim(a, reps=400):
    w, same, few = a; T = load(f"{ROOT}/data/turns.json"); mine = set(load(f"{SIXTH}/posthoc/authors.json")); cs = [c for c in load(f"{ROOT}/data/cases.json") if c["id"] in T and (not few or c["id"] in mine)]; g = lambda d, i: score.row([reasons(load(f"{d}/grades/{i}-{q}.json")["result"]) for q, _ in GRADERS]); st = np.array([g(FIFTH, f"{c['id']}-stored") for c in cs]); nb = [np.array([g(EIGHTH, f"{c['id']}-base-{k}") for c in cs]) for k in range(K)]; n = len(cs); r = np.random.default_rng(3); o = collections.Counter()
    pick = lambda c: c if same else r.integers(0, n, n)
    arm = lambda w, c: np.mean([np.where((r.random(n) < w)[:, None], st[pick(c)], np.where((r.random(n) < .5)[:, None], nb[0][(j := pick(c))], nb[1][j])) for _ in range(K)], 0)
    for _ in range(reps): c = r.integers(0, n, n); o[score.decide({"stored": st[c], "base": (nb[0][c] + nb[1][c]) / 2, "single": arm(0, c), "multi": arm(w, c)}, dict.fromkeys(ARMS, 1.))[0]] += 1
    b = (nb[0] + nb[1]) / 2; p = lambda w, j: w * st[:, j].mean() + (1 - w) * b[:, j].mean(); return f"n={n}, {'same case' if same else 'any case'}, true effect {p(w, 0) / p(w, 1) - p(0, 0) / p(0, 1):.3f}: { {k: round(v / reps, 2) for k, v in o.most_common()} }"
if __name__ == "__main__":
    with ProcessPoolExecutor(1) as ex: [print(x, flush=True) for x in ex.map(sim, [(w, s, 0) for s in (0, 1) for w in (0, .17, .34, .55, 1)] + [(w, s, 1) for s in (0, 1) for w in (0, .65, 1)])]
````

`selftest.py`

````python
"""Material of the two arms, the conversation protocol and the stop at a refusal with a fake command, and planted grades through score.py. No model."""
import random, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from common import *
import run as R
T = load(f"{ROOT}/data/turns.json"); skill = load(f"{ROOT}/data/skill.json"); cases = [c for c in load(f"{ROOT}/data/cases.json") if c["id"] in T]; more = []
for c in cases:
    M = R.messages(c, T[c["id"]], skill); one = R.flat(M, ["r1", "r2", "r3", "r4", "note"]); rest = one
    for x in (M[0], "[Your reply]\nr1\n\n[Next message]", M[1], "[Your reply]\nr2\n\n[Next message]", M[2], "[Your reply]\nr3\n\n[Next message]", M[3], "[Your reply]\nr4\n\n[Next message]", M[4]): assert rest.startswith(x); rest = rest[len(x):].lstrip("\n")
    assert not rest and c["note"][:150] not in one and "{{" not in one.replace(skill[c["skill"]], "") and all(p in one for p in (skill[c["skill"]], c["packet"], c["reports"]))
    for e in re.split(r"\n\n(?=(?:registration \d+|[a-z_]+ judgment \d+): |Your full conjecture)", c["history"].split("written by you\n\n", 1)[1].strip()): assert e.strip() in one
    more.append(len(one.split()) / len(load(f"{EIGHTH}/answers/{c['id']}-base-0.json")["prompt"].split()))
print("single is the multi-turn dialogue in one message; nothing of the base is missing; own note absent:", len(cases), "; words against base, median", round(sorted(more)[len(more) // 2], 2))
FAKE = '''#!%s
import json, sys, os
root = os.path.dirname(os.path.abspath(__file__)); n = 0
for line in sys.stdin:
    n += 1; m = json.loads(line)["message"]["content"]; open(root + "/calls", "a").write("x\\n"); bad = "BAD" in m
    print(json.dumps(dict(type="system", subtype="init"))); print(json.dumps(dict(type="result", is_error=bad, result="API Error: safeguards flagged this message" if bad else f"reply {n} to {m[:2]}", modelUsage={"m": {}}, num_turns=n)), flush=True)
''' % sys.executable
def fake(code):
    root = tempfile.mkdtemp(prefix="selftest-"); open(f"{root}/claude", "w").write(FAKE); os.chmod(f"{root}/claude", 0o755)
    q = subprocess.run([sys.executable, "-c", "import os, common as c, run as R\nc.env['PATH'] = c.ROOT + ':' + os.environ['PATH']\nc.os.getloadavg = lambda: (1, 1, 1)\n" + code], env={**os.environ, "HIND_ROOT": root, "PYTHONPATH": S}, capture_output=True, text=True); assert not q.returncode, q.stderr
    n = len(read(f"{root}/calls").split()); shutil.rmtree(root); return q.stdout, n
o, n = fake("print(c.talk(c.ROOT + '/a.json', 'm', ['aa', 'bb', 'cc'])); print(c.load(c.ROOT + '/a.json')['turns'])"); assert "['reply 1 to aa', 'reply 2 to bb', 'reply 3 to cc']" in o and n == 3, (o, n); print("protocol: one conversation, one reply a message")
o, n = fake("F = [c.ROOT + f'/a{i}.json' for i in range(50)]\nJ = [(lambda f=f: c.talk(f, 'm', ['aa', 'BAD', 'cc'])) for f in F]\nprint(c.run(J, F, 'fake'), c.run(J, F, 'again'))"); assert "False False" in o and "this run is over" in o and n <= 4, (o, n); print("refusal in the second turn: run over, messages sent by two workers:", n)
import threading as th
high = [0, 0]; lock = th.Lock(); real = os.getloadavg
def job():
    with lock: high[0] += 1; high[1] = max(high)
    time.sleep(.03)
    with lock: high[0] -= 1
import common as C
for level, want in ((99, 1), (1, 2)):
    high[:] = [0, 0]; os.getloadavg = lambda: (level,) * 3; C.time = type("T", (), {"sleep": staticmethod(lambda _: time.sleep(.005))})
    with ThreadPoolExecutor(2) as ex: list(ex.map(C.call, [job] * 20))
    assert high[1] == want, (level, high)
os.getloadavg = real; print("one call at a time while the load is high, two otherwise")
def plant(t):
    name, multi, single, long, want, second, drop = t; root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(4); [os.mkdir(f"{root}/{d}") for d in ("data", "answers", "grades")]; cs = [dict(id=f"c{i}", line=f"v/l{i % 6}", note="n " * 100) for i in range(111)]; json.dump(cs, open(f"{root}/data/cases.json", "w")); json.dump({c["id"]: 1 for c in cs}, open(f"{root}/data/turns.json", "w"))
    for c in cs:
        for a, p in (("stored", .53), ("base", .28), ("multi", multi), ("single", single)):
            for k in range(1 if a == "stored" else K):
                i = f"{c['id']}-{a}" + ("" if a == "stored" else f"-{k}"); u = sum(r.random() < p for _ in range(20)); x = json.dumps(dict(reasons=[dict(reason="a", supported=False, open=False)] * u + [dict(reason="b", supported=True, open=False)] * (20 - u))); json.dump(dict(messages=["a"], replies=["b"], result=json.dumps(dict(interpretation="t " * long))), open(f"{root}/answers/{i}.json", "w")); [json.dump(dict(result=x), open(f"{root}/grades/{i}-{g}.json", "w")) for g, _ in GRADERS]
    if drop: os.remove(f"{root}/grades/c5-multi-1-opus56.json")
    q = subprocess.run([sys.executable, f"{S}/score.py"], env={**os.environ, "HIND_ROOT": root, "HIND_FIFTH": root, "HIND_EIGHTH": root}, capture_output=True, text=True); shutil.rmtree(root)
    if drop: assert q.returncode and "FileNotFoundError" in q.stderr; return "missing file refused"
    assert not q.returncode, q.stderr; o = json.loads(q.stdout); assert (o["turns"]["outcome"], o["all_context"]["outcome"]) == (want, second), (name, o["turns"], o["all_context"]); return f"{name}: {want} / {second}"
N = "explains no third"; T = [("turns reach stored", .54, .28, 100, "explains it", "explains it", 0), ("turns halfway", .41, .28, 100, "explains part", "explains part", 0), ("nothing", .28, .28, 100, N, N, 0), ("material, not turns", .41, .41, 100, N, "explains part", 0), ("too long", .54, .28, 300, "undetermined", "undetermined", 0), ("missing", .3, .3, 100, None, None, 1)]
with ThreadPoolExecutor(1) as ex: [print(x) for x in ex.map(plant, T)]
````
