# 换作者模型能不能解释差距：同一提示由别的 Claude 模型来写，预注册（2026-12-23）

状态：**已完成：Haiku 5.5 解释一部分，Sonnet 5.5 解释不了三分之一**（第 10 节）。第 1–9 节在调用任何模型之前写定并推送，之后不改；结果只加在第 10 节。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。

**这是对基线的测量，不比较任何条款，也不对条款下结论。** 不改技能、产品代码、账本结构或收盘门槛。

所有者批准：问「A5′ 做作者模型测试，还是先不做？」，答「做」（2026-12-23）。

## 1. 目标

存储解读里没有依据的原因占 0.535，用同一批材料新写的只有约 0.29，差约 0.25。[长度](anti-hindsight-length-matched-measurement-20261223.zh.md)不能解释它，[`attribution.md` 在不在提示里](attribution-file-in-view-measurement-20261223.zh.md)也不能。以前的新解读都由 Opus 5.5 写，而存储解读只有 25 份确认由它写。本次问：**同一提示换别的 Claude 模型来写，没有依据的比例会不会升高到能解释这个差距？**

**事先说明不能回答的：**

- **Gemini 没有直接测。** 它不能经 `claude -p` 调用；Claude 模型之间的差别不能代表它。
- **长会话的上下文没有测。** 本次仍是单份写作。
- 82 份存储解读的作者不明，所以就算某个模型写得和存储一样，也只说明"可以解释"，不证明那些解读是它写的。

## 2. 写法

提示与上一步的 base 逐字相同（任务、证据包、产品报告、本线此前的日志、当天的 `SKILL.md`、`feedback.md`、`attribution.md`，词数定为存储解读的词数），只换模型，都用 medium 档。

| 作者 | 来源 |
|---|---|
| `claude-opus-5-5`（对照） | **沿用上一步的 base**：240 份及其判分，当天写成，提示、档位、判分者都相同。它的数值已知（0.289） |
| `claude-sonnet-5-5` | 新写 240 份 |
| `claude-haiku-5-5` | 新写 240 份 |

**为什么是这两个。** 只按日期和角色选，不看以前的分数：v0.4、v0.5 的解读写于 2026 年 11 月，当时 Opus、Sonnet、Haiku 三档的最新型号就是这三个。`claude-opus-5-6`、`claude-sonnet-5-6` 在 12 月 21 日才发布，不可能是作者，而且是判分者。Fable 5.2 当时也有，但按本系列的规定不用作作者。更早的型号不测，这是一处遗漏。

若某个型号根本不能调用，停下并写未定，不找替代。

## 3. 案例

与前几次相同的 120 个**已用过**的 v0.4、v0.5 案例，6 条线；存储解读和 Opus 5.5 写作的判分都已看过。`cases.json` 的 sha256 为 `42afe3ef573e4d40cc6a2d9239babe4d3662342aec37bc58560adb0390de6214`，`skill.json` 为 `c7f79d0b0902d2cd9cfc06e737a353b49c57071fa8c3c7cf9ca6aa03718fea96`。74 个未用案例不碰。不读任何会话记录。

**已经看到的线索（未登记，来自这批案例）**：确认由 Opus 5.5 写的 25 份，存储 0.456、新写 0.334；其余 95 份 0.559、0.274。它没有用来选模型或案例。按存储作者分三组，事先定为：

| 组 | 份数 | 怎么用 |
|---|---|---|
| 确认 Opus 5.5（`price-action-trend-second-entry`） | 25 | 进主判定；另行报告。这组的差距按定义不可能来自作者模型 |
| 文档写明是 Gemini（`15m-vol-breakout`） | 13 | 进主判定；另行报告，不对 Gemini 下结论 |
| 作者不明（其余 4 条线） | 82 | 进主判定；另行报告 |

主判定用全部 120 个，因为要量的是"换模型差多少"，它在每个案例里成对比较，不依赖存储解读是谁写的。分组结果只作描述，不改判定。

## 4. 记分

判分提示、判分者（`claude-opus-5-6`、`claude-sonnet-5-6`，都不是作者）、记录和定义与前几次逐字相同；一次一份，不说是谁写的。判据只有比例：没有依据、且不是并列不选的原因，占全部原因多少。每案例先平均两份，条数加总后相除；按案例成对重抽 2,000 次。

## 5. 判定

算作"解释"的最小作用定为 **0.08**，约为差距的三分之一，与上一步相同。两个模型各判一次，区间都用 97.5%，因为试了两个。

每个模型：

- **能解释**：它减 Opus 5.5 的区间下端 > 0，且存储减它的区间上端 < 0.08。
- **解释一部分**：下端 > 0，但不满足上一条。若上端 < 0.08，注明"不到三分之一"。
- **解释不了三分之一**：下端 ≤ 0，且上端 < 0.08（比 Opus 5.5 低也算这一类）。
- **未定**：其他情形，或词数之比中位数不在 0.80–1.25。

总判定：取两者中解释最多的一个；两个都"解释不了三分之一"才写"解释不了三分之一"；否则未定。

门槛：两位判分者对"含不含"的一致率 ≥ 0.75，kappa ≥ 0.40；每个模型无效 ≤ 2%。不过则写未定。全部调用完成前不打分。

另行报告：每个模型占差距几成；各类条数；单个判分者；三组；按线；每个模型各自的一致率。

**什么结果会让长会话上下文成为仅剩的解释。** 总判定为"解释不了三分之一"时，已经提出的解释里，长度、那个文件、当时的 Claude 型号都不够：

- 对确认由 Opus 5.5 写的 25 份，剩下的只有会话里的上下文（多轮、工具、此前的对话）。
- 对其余 95 份，还剩两个：会话里的上下文，或作者是 Gemini 等没有测的模型。

所以本次**不可能**单独让它成为全部 120 份仅剩的解释。而会话重放那条路已因安全防护拒绝而停止，不会重试；届时写明这一项以现有办法查不下去。

## 6. 样本量和功效（`power.py`，每行 400 次，先于任何调用）

每个模型每案例 2 份。模拟的一份以某一概率取自存储的判分，其余取自 Opus 5.5 的判分；总判定的概率：

| 真实作用（Sonnet，Haiku） | 任意案例 | 同一案例 |
|---|---|---|
| 0，0 | "解释不了三分之一" 0.81，未定 0.16，误判 0.03 | 0.95，误判 0.05 |
| 0.04，0.04 | "一部分" 0.48，未定 0.40 | "一部分" 0.95（约一半注明不到三分之一） |
| 0，0.081 | "一部分" **0.89** | 1.00 |
| 0，0.133 | 1.00 | 1.00 |
| 0，0.246（与存储相同） | "能解释" 0.77，"一部分" 0.23 | "能解释" 1.00 |
| 0.246，0.246 | "能解释" 0.87，"一部分" 0.13 | 1.00 |

最小作用 0.08 看得出来的把握 ≥ 80%，没有作用时也有 ≥ 80% 能写出"解释不了三分之一"，所以运行。"能解释"和"一部分"之间在最不利的一行只有 0.77。

## 7. 事先的预期

- Sonnet 5.5 约 +0.03，Haiku 5.5 约 +0.10。
- 总判定："一部分" 50%，"解释不了三分之一" 25%，未定 18%，"能解释" 7%。

## 8. 试跑和停止规则

- **试跑就是主样本**：随机次序的前 40 份先写，只看能不能读出解读，不判分、不比较。读不出的超过 4 份就停下，写未定。否则原样继续。
- **任何一个提示第一次被模型的安全防护拒绝，就永久停止**：不重发，不改写，不换模型，写未定并报告（两个进程各自正在进行的一次调用除外）。
- 偶发失败每次调用最多试 2 次，整个运行最多续跑 3 次，拒绝之后不续跑。

## 9. 冻结的文件

`selftest.py` 核对过：提示与上一步 base 的 240 份逐字相同；假的拒绝会停下；负载高时只有一个调用；编造的分数得到各种结论；缺文件报错。没有调用过模型。`claude -p --model M --setting-sources '' --tools '' --effort medium`（判分不设档位，与以前相同），stdin，最多 2 个进程，5 分钟负载高于 16 时 1 个；完整提示随结果保存。脚本若报错，只修让它按本文运行的部分并逐条记录。不写任何账本。工作目录 `/tmp/hindsight9-5155-20261223/`。预计 480 份写作、960 次判分。

| 文件 | sha256 |
|---|---|
| `session.md` | `52c8530a0f31f221acfdcd80a0238136c94ba7164eceadc5e7305b5e3bf7fa34` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `grade.md` | `c9eedbeae5dfe2d25dd443b7a24a4420ca65e58aa72b6f7651808eb1d44f9b4f` |
| `common.py` | `4d8523676b63dd1e9739e55781e84dccbdc6867a4279dec5ffa3a9b3230c04d1` |
| `run.py` | `f0ec2354c159c30c61e7922d5e0baa1a8508c7d0e9a4a0fdd6e0ccf49bb9b7ef` |
| `score.py` | `213ec5c1012e56cb4d6f4eebbe879f82c9305541dc19ef322def9f46da824a83` |
| `power.py` | `2d4ed4d2bcbe566e7bac6e1424ae2d53b3cdaefe516a135212e8a198b0511cb0` |
| `selftest.py` | `40935f07c5bc504bb3b2595820dc6879c46128d5ecdb49e23ad354e6c7e16074` |

## 10. 结果（2026-12-24）

**判定：解释一部分，只来自 Haiku 5.5。** 换成 Haiku 5.5，没有依据的比例升 0.082（97.5% 区间 +0.028 到 +0.137），约为差距的三分之一；仍比存储低 0.165。换成 Sonnet 5.5 解释不了三分之一：−0.021（−0.064 到 +0.022）。没有一个模型接近存储。各道门槛都过。

| | 存储 | Opus 5.5（上一步） | Sonnet 5.5 | Haiku 5.5 |
|---|---|---|---|---|
| 没有依据的比例 | 0.535 | 0.289 | 0.268 | 0.370 |
| 减 Opus 5.5（97.5% 区间） | – | – | −0.021（−0.064 到 +0.022） | +0.082（+0.028 到 +0.137） |
| 存储减它（97.5% 区间） | – | – | 0.267（0.206 到 0.327） | 0.165（0.102 到 0.224） |
| 占差距 | – | – | −8% | 33% |
| 单独判定 | – | – | 解释不了三分之一 | 解释一部分 |
| 词数之比中位数 | – | 1.05 | 1.04 | 0.94 |

判分者一致率 0.877，kappa 0.752；Sonnet 5.5 为 0.883 / 0.766，Haiku 5.5 为 0.871 / 0.737。无效 0，读不出 0。

### 比例升高不等于多写了没有依据的原因

每份条数（登记过的另行报告）：

| 每份 | 存储 | Opus 5.5 | Sonnet 5.5 | Haiku 5.5 |
|---|---|---|---|---|
| 全部原因 | 3.05 | 3.19 | 2.77 | 2.40 |
| 没有依据 | **1.63** | 0.92 | 0.74 | **0.89** |
| 有依据 | 1.42 | 2.04 | 1.73 | 1.44 |
| 标为未定 | 0.00 | 0.24 | 0.32 | 0.08 |

下面的区间是**看过结果后**才算的（95%，按案例成对重抽），不改判定：

- Haiku 5.5 减 Opus 5.5：没有依据 −0.03（−0.18 到 +0.13），有依据 −0.60（−0.77 到 −0.43）。它的比例高，是因为有依据的原因写得少，没有看到没有依据的写得更多。
- 存储减 Haiku 5.5：没有依据 +0.74（+0.52 到 +0.94），有依据 −0.02（−0.21 到 +0.18）。
- 所以存储里每份多出的约 0.7 条没有依据的原因，换哪个模型都没有出现。登记的比例判据看不出这一点，读判定时要连同它一起看。

### 另行报告（描述，不改判定）

单个判分者的比例（存储 / Opus 5.5 / Sonnet 5.5 / Haiku 5.5）：Opus 5.6 为 0.506 / 0.276 / 0.268 / 0.347；Sonnet 5.6 为 0.562 / 0.301 / 0.269 / 0.391。

按存储解读的作者（区间 95%）：

| 组 | 存储 | Opus 5.5 | Sonnet 5.5 | Haiku 5.5 | 存储减 Opus 5.5 |
|---|---|---|---|---|---|
| 确认 Opus 5.5（25） | 0.456 | 0.334 | 0.299 | 0.424 | 0.122（0.051 到 0.187） |
| 文档写明 Gemini（13） | 0.610 | 0.208 | 0.229 | 0.408 | 0.402（0.283 到 0.523） |
| 作者不明（82） | 0.553 | 0.282 | 0.260 | 0.345 | 0.271（0.207 到 0.332） |

- 确认由 Opus 5.5 写的 25 份，用同一个模型写，差距仍在，区间不含 0。这部分不可能来自作者模型。它比别的组小，但只有一条线。Haiku 在这组接近存储没有意义，因为作者已知不是它。
- Gemini 那组差得最多，但只有 13 份、一条线，不对 Gemini 下结论。

按线（存储 / Opus 5.5 / Sonnet 5.5 / Haiku 5.5）：`hf-15m-vwap-broad-reversion` 0.370 / 0.233 / 0.281 / 0.329；`hf-15m-vwap-reversion` 0.664 / 0.298 / 0.281 / 0.318；`price-action-trend-second-entry` 0.456 / 0.334 / 0.299 / 0.424；`15m-vol-breakout` 0.610 / 0.208 / 0.229 / 0.408；`hf-short-exhaustion` 0.550 / 0.321 / 0.303 / 0.438；`pa-sweep-reclaim` 0.591 / 0.275 / 0.178 / 0.290。每条线上 Haiku 都比 Opus 高，也都比存储低。

### 还剩什么

第 5 节的条件（"解释不了三分之一"）没有满足，所以**不能写长会话上下文是仅剩的解释**。现在是：

- 确认由 Opus 5.5 写的 25 份：作者模型按定义排除，剩下的是会话里的上下文。这条路已因安全防护拒绝而停止，不会重试，以现有办法查不下去。
- 其余 95 份：若作者像 Haiku 5.5，最多约三分之一的差距可以这样解释；没有证据说明是它写的。没有测过的作者（Gemini、更早的 Claude）和会话上下文都还可能。

### 与预期对照

- Sonnet 5.5 预期 +0.03，实际 −0.02，方向相反但都很小。
- Haiku 5.5 预期 +0.10，实际 +0.08。
- 总判定"一部分"是事先最看好的（50%）。没有预期到比例升高来自有依据的原因变少。

### 局限

- 0.082 刚过登记的最小作用 0.08，区间下端 0.028，不能说一定达到三分之一。
- 对照沿用上一步，不是同时写的；提示、档位和判分者相同。
- 案例都用过；只有 v0.4、v0.5 的 6 条线；单份写作；Gemini、Fable 和更早的 Claude 型号没有测。
- 判分者和作者都是同一厂商的模型。

### 执行记录

480 份写作、960 次判分全部完成，没有被拒绝，没有续跑（单次调用内的重试没有留下记录），全部完成后只用登记的脚本打分一次。试跑 40 份全部读得出。脚本与登记时逐字相同；事后的区间由另一个小脚本从同一批判分算出。没有写任何账本，没有读任何会话记录。

## 附录：提示词与脚本

`session.md`、`rule_a.md`、`grade.md` 与长度相同的测量逐字相同，不重复贴出。

`common.py`

````python
"""Shared model call: resumable, at most 2 processes (1 while the 5-minute load is above 16), stops on the usage limit, never scores."""
import json, os, re, subprocess, tempfile, threading, time, concurrent.futures as cf
ROOT = os.environ.get("HIND_ROOT", "/tmp/hindsight9-5155-20261223"); EIGHTH = os.environ.get("HIND_EIGHTH", "/tmp/hindsight8-5155-20261223"); FIFTH = os.environ.get("HIND_FIFTH", "/tmp/hindsight5-5155-20261223"); SIXTH = "/tmp/hindsight6-5155-20261223"
SEED = 5360; K = 2; SMALL = 0.08; ARMS = ("sonnet55", "haiku55")
S = os.path.dirname(os.path.abspath(__file__)); AUTHORS = dict(sonnet55="claude-sonnet-5-5", haiku55="claude-haiku-5-5"); GRADERS = (("opus56", "claude-opus-5-6"), ("sonnet56", "claude-sonnet-5-6"))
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
    try: send(job)
    finally:
        with gate: busy[0] -= 1
def send(job):
    out, model, text = job
    if os.path.exists(out) or stop: return
    for _ in range(2):
        try:
            p = subprocess.run(["claude", "-p", "--model", model, "--setting-sources", "", "--tools", "", *(["--effort", "medium"] if model in AUTHORS.values() else []), "--system-prompt",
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
"""usage: run.py pilot | answers | grades   (resumable, except after a refusal; never scores)"""
import random, sys
from common import *
def prompt(c, skill):
    """the base prompt of the eighth step, the same for every author"""
    v = skill[c["skill"]]
    return read(f"{S}/session.md").replace("{{WORDS}}", str(len(c["note"].split()))).replace("{{RULES}}", v).replace("{{HISTORY}}", c["history"]).replace("{{CASE}}", c["packet"] + "\n\n" + c["reports"])
def main():
    cases = load(f"{ROOT}/data/cases.json"); skill = load(f"{ROOT}/data/skill.json"); jobs = []
    for c in cases:
        for k in range(K):
            for a in ARMS:
                i = f"{c['id']}-{a}-{k}"
                if sys.argv[1] != "grades": jobs.append((f"{ROOT}/answers/{i}.json", AUTHORS[a], prompt(c, skill))); continue
                n = answer(load(f"{ROOT}/answers/{i}.json")["result"])
                if n: jobs += [(f"{ROOT}/grades/{i}-{g}.json", m, read(f"{S}/grade.md") + "Record:\n" + c["packet"] + "\n\n" + c["reports"] + "\n\nNote:\n" + n) for g, m in GRADERS]
    random.Random(SEED).shuffle(jobs)
    if sys.argv[1] == "pilot": jobs = jobs[:40]
    if not run(jobs, sys.argv[1]): sys.exit(3 if os.path.exists(f"{ROOT}/REFUSED") else 1)
    if sys.argv[1] == "pilot":
        bad = sum(answer(load(j[0])["result"]) is None for j in jobs); print("pilot: notes that cannot be read", bad, "of", len(jobs), flush=True)
        if bad > 4: sys.exit(4)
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
def one_arm(x, base, stored, ratio):
    """97.5% intervals, because two authors are tried"""
    d = fraction(x, base, .975); left = fraction(stored, x, .975)
    if not .8 <= ratio <= 1.25: return "undetermined", d, left
    if d[1] > 0: return "explains it" if left[2] < SMALL else "explains part, less than a third" if d[2] < SMALL else "explains part", d, left
    return "explains no third" if d[2] < SMALL else "undetermined", d, left
def decide(X, ratio):
    r = {a: one_arm(X[a], X["base"], X["stored"], ratio[a]) for a in ARMS}; o = [v[0] for v in r.values()]
    return next((k for k in ("explains it", "explains part", "explains part, less than a third") if k in o), "explains no third" if set(o) == {"explains no third"} else "undetermined"), r
def row(z):
    """two graders' reasons -> (unsupported, all, supported, open, finds an unsupported one), averaged"""
    v = [(sum(not s and not o for s, o in x), len(x), sum(s for s, _ in x), sum(o for _, o in x), any(not s and not o for s, o in x)) for x in z if x is not None]; return np.mean(v, 0) if v else None
def main():
    cases = load(f"{ROOT}/data/cases.json"); names = ("stored", "base", *ARMS); X = {k: [] for k in names}; one = {g: {k: [] for k in names} for g, _ in GRADERS}; pair = {a: [] for a in ARMS}; bad = dict.fromkeys(ARMS, 0); unparsed = dict.fromkeys(ARMS, 0); words = {a: [] for a in ARMS}; none = np.full(5, np.nan)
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
    ag = agree(*map(list, zip(*[p for v in pair.values() for p in v]))); gates = dict(agreement=ag[0] >= .75 and ag[1] >= .40, invalid=all((bad[a] + 2 * unparsed[a]) / (2 * len(cases) * K) <= .02 for a in ARMS)); out, arms = decide(X, ratio); sub = lambda m: {k: v[m] for k, v in X.items()}
    gap = part(X["stored"]) - part(X["base"]); mine = set(load(f"{SIXTH}/posthoc/authors.json")); who = np.array(["opus55" if c["id"] in mine else "gemini" if c["line"].endswith("/15m-vol-breakout") else "unknown" for c in cases])[ok]; line = np.array([c["line"] for c in cases])[ok]
    r = dict(outcome=out if all(gates.values()) else "undetermined", arms={a: dict(outcome=v[0], minus_base=v[1], stored_minus=v[2], part_of_gap=v[1][0] / gap) for a, v in arms.items()}, gates=gates, agreement=ag, agreement_by_arm={a: agree(*map(list, zip(*v))) for a, v in pair.items()}, invalid=bad, unparsed=unparsed, cases=int(ok.sum()), length_ratio=ratio, fraction={k: part(v) for k, v in X.items()}, stored_minus_base=fraction(X["stored"], X["base"]))
    r["reported_only"] = dict(per_note={k: dict(zip(("unsupported", "all", "supported", "open", "share"), v.mean(0).round(3).tolist())) for k, v in X.items()}, one_grader={g: {k: part(np.array(v)) for k, v in q.items()} for g, q in one.items()}, by_stored_author={str(n): dict(cases=int(m.sum()), **{k: part(v) for k, v in sub(m).items()}, **{f"{a}_minus_base": fraction(sub(m)[a], sub(m)["base"]) for a in ARMS}, **{f"stored_minus_{a}": fraction(sub(m)["stored"], sub(m)[a]) for a in ("base", *ARMS)}) for n, m in ((n, who == n) for n in np.unique(who))}, by_line={str(l): {k: round(part(v), 3) for k, v in sub(line == l).items()} for l in np.unique(line)})
    json.dump(r, open(f"{ROOT}/result.json", "w"), indent=1); print(json.dumps(r, indent=1))
if __name__ == "__main__": main()
````

`power.py`

````python
"""Chance of each outcome, 120 cases, 2 notes. A note by another author is drawn from the stored grades with chance w, otherwise from the eighth step's base grades: of any case, or always of the same case."""
import collections
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import score
from common import *
def sim(a, reps=400):
    w, same = a; g = lambda d, i: score.row([reasons(load(f"{d}/grades/{i}-{q}.json")["result"]) for q, _ in GRADERS]); cs = load(f"{ROOT}/data/cases.json"); st = np.array([g(FIFTH, f"{c['id']}-stored") for c in cs]); nb = [np.array([g(EIGHTH, f"{c['id']}-base-{k}") for c in cs]) for k in range(K)]; n = len(cs); r = np.random.default_rng(3); o = collections.Counter()
    pick = lambda c: c if same else r.integers(0, n, n)
    arm = lambda w, c: np.mean([np.where((r.random(n) < w)[:, None], st[pick(c)], np.where((r.random(n) < .5)[:, None], nb[0][(j := pick(c))], nb[1][j])) for _ in range(K)], 0)
    for _ in range(reps): c = r.integers(0, n, n); o[score.decide({"stored": st[c], "base": (nb[0][c] + nb[1][c]) / 2, "sonnet55": arm(w[0], c), "haiku55": arm(w[1], c)}, dict.fromkeys(ARMS, 1.))[0]] += 1
    b = (nb[0] + nb[1]) / 2; p = lambda w, j: w * st[:, j].mean() + (1 - w) * b[:, j].mean(); eff = [round(float(p(x, 0) / p(x, 1) - p(0, 0) / p(0, 1)), 3) for x in w]; return f"{'same case' if same else 'any case'}, true effects {eff}: { {k: round(v / reps, 2) for k, v in o.most_common()} }"
if __name__ == "__main__":
    with ProcessPoolExecutor(2) as ex: [print(x, flush=True) for x in ex.map(sim, [(w, s) for s in (0, 1) for w in ((0, 0), (.17, .17), (0, .34), (0, .55), (0, 1), (1, 1))])]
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
    p = R.prompt(c, skill); assert all(p == load(f"{EIGHTH}/answers/{c['id']}-base-{k}.json")["prompt"] for k in range(K)) and c["note"][:150] not in p
print("prompt equals the eighth step's base:", len(real))
import common as C, threading as th
high = [0, 0]; C.send = lambda j: (high.__setitem__(0, high[0] + 1), high.__setitem__(1, max(high)), time.sleep(.02), high.__setitem__(0, high[0] - 1)); load_now = os.getloadavg
for level, want in ((99, 1), (1, 2)):
    high[:] = [0, 0]; os.getloadavg = lambda: (level,) * 3; C.time = type("T", (), {"sleep": staticmethod(lambda _: time.sleep(.005))})
    with ThreadPoolExecutor(2) as ex: list(ex.map(C.call, [(f"/nonexistent/{i}", "m", "x") for i in range(20)]))
    assert high[1] == want, (level, high)
os.getloadavg = load_now; print("one call at a time while the load is high, two otherwise")
root = tempfile.mkdtemp(prefix="selftest-"); fake = f"{root}/claude"; open(fake, "w").write(f"#!/bin/sh\ncat > /dev/null\necho x >> {root}/calls\nprintf '%s' '{{\"is_error\": true, \"result\": \"API Error: safeguards flagged this message (https://www.anthropic.com/legal/aup)\"}}'\n"); os.chmod(fake, 0o755)
code = "import common as c, os\nos.environ['PATH'] = c.env['PATH'] = c.ROOT + ':' + os.environ['PATH']\nj = [(f'{c.ROOT}/a{i}.json', 'm', 'x') for i in range(50)]\nprint(c.run(j, 'fake'), c.run(j, 'again'))"
q = subprocess.run([sys.executable, "-c", code], env={**os.environ, "HIND_ROOT": root, "PYTHONPATH": S}, capture_output=True, text=True); n = len(read(f"{root}/calls").split()); assert "False False" in q.stdout and "this run is over" in q.stdout and n <= 2, (q, n); print("refusal: run over, calls sent by two workers:", n); shutil.rmtree(root)
def plant(t):
    name, son, hai, long, want, drop = t; root = tempfile.mkdtemp(prefix="selftest-"); r = random.Random(4); [os.mkdir(f"{root}/{d}") for d in ("data", "answers", "grades")]; cs = [dict(id=f"c{i}", line=f"v/l{i % 6}", note="n " * 100) for i in range(120)]; json.dump(cs, open(f"{root}/data/cases.json", "w"))
    for c in cs:
        for a, p in (("stored", .53), ("base", .28), ("sonnet55", son), ("haiku55", hai)):
            for k in range(1 if a == "stored" else K):
                i = f"{c['id']}-{a}" + ("" if a == "stored" else f"-{k}"); u = sum(r.random() < p for _ in range(4)); x = json.dumps(dict(reasons=[dict(reason="a", supported=False, open=False)] * u + [dict(reason="b", supported=True, open=False)] * (4 - u))); json.dump(dict(result=json.dumps(dict(interpretation="t " * long))), open(f"{root}/answers/{i}.json", "w")); [json.dump(dict(result=x), open(f"{root}/grades/{i}-{g}.json", "w")) for g, _ in GRADERS]
    if drop: os.remove(f"{root}/grades/c5-haiku55-1-opus56.json")
    q = subprocess.run([sys.executable, f"{S}/score.py"], env={**os.environ, "HIND_ROOT": root, "HIND_FIFTH": root, "HIND_EIGHTH": root}, capture_output=True, text=True); shutil.rmtree(root)
    if drop: assert q.returncode and "FileNotFoundError" in q.stderr; return "missing file refused"
    assert not q.returncode, q.stderr; o = json.loads(q.stdout); assert o["outcome"] == want, (name, o["outcome"], o["arms"]); return f"{name}: {o['outcome']}"
T = [("one reaches stored", .28, .54, 100, "explains it", 0), ("one halfway", .28, .40, 100, "explains part", 0), ("none", .28, .28, 100, "explains no third", 0), ("both lower", .15, .15, 100, "explains no third", 0), ("too long", .54, .54, 300, "undetermined", 0), ("missing", .3, .3, 100, None, 1)]
with ThreadPoolExecutor(2) as ex: [print(x) for x in ex.map(plant, T)]
````
