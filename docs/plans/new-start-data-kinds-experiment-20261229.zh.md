# 开新线时说明有哪些数据：预注册（#6651，2026-12-29）

状态：**预注册，没有运行**（截至 2026-12-30）。没有运行的原因：现有约 5 年行情测不出合理大小的价值差别，所以任何结果都不能按规则 A 让文字合并，见下面的上限与建议。本文只作记录，issue 保持打开。关联 [#6651](https://github.com/qOeOp/trade/issues/6651)。变更类别 S4，通过规则只用 product-doctor 的 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）。本文不改技能。

**问题**：开新线时把可读的数据种类列出来，并要求每个起点说明用或不用的理由，会不会让研究推荐出更有价值的策略？

**先说上限**：分两段。

- 第一段量这段文字会不会改变会话选出的起点，约 340 美元。文字作用大时能看出来；看不出时不能证明它没用。
- 第二段量改变后的起点是不是更值钱，这才是规则 A 的判定。按第 5 节，现有约 5 年行情测不出合理大小的差别，**不建议跑**。
- 因此**第一段无论什么结果都不会让文字合并**，除非所有者另以自己的决定例外采用。

**建议：现在两段都不跑**，issue 保持打开，等读这些数据的线关线。只有所有者愿意考虑"看到它起作用就例外采用"时，第一段才值得，先跑 12 对（约 115 美元）。

## 1. 已经看过什么

- #6651：三次没有提示的模拟开发（2026-12-28）都选了只读价格（两次加成交量）的趋势线，没有权衡其他数据的记录。
- **这三次的原因不全是"不知道"。** 写本文时查了 A2、A3 的会话记录：两者在搜文献和选线之前，都已经读过 `readiness.md` 和 `trades-metrics.md`，里面写明了这四类数据。A1 的记录没有找到。所以只列出名字多半不够，候选文字还要求说明理由。
- 另三次被要求使用这些数据的模拟开发，开发期夏普已经公布（B1 0.09，B2 1.31；没有提示的是 0.33、0.46、0.20）。写本文的人知道这些数；它们没有用来定门槛。
- 没有看过：候选文字下的任何会话。

## 2. 候选文字（冻结，只有这一种）

`research-start/references/new-starts.md`，"… or input shortens the development period." 之后加一句，其余不动：

> Besides prices, volume and funding a source can read open interest and long/short ratios, klines' taker buys, the premium index and the index price ([trades-metrics.md](../../research-round/references/trades-metrics.md)): say of each start which of them bear on its mechanism, and why it reads or leaves each of those.

它不要求使用任何一种，但“列出名字”和“要求说明理由”是捆在一起测的，后者会推着会话去用。结果分不出是哪一半起的作用。逐笔成交和报价不在内：#6651 没有提到它们，它们还牵涉执行环境的选择。

## 3. 第一段：文字会不会改变选出的起点

- **两组**：产品的两份完整拷贝，只差上面这句；每个会话用自己的一份新拷贝，关掉自动记忆。去掉 `docs/plans/` 和 Git 历史，免得会话读到本文。
- **会话**：`claude-opus-5-6`，一次一个新会话，空的临时账本，只读行情，可以上网查文献。照 `research-start` 做到"给出起点并提问"为止，那是产品里本来就停下的地方。提示里不提数据种类，也不说在做实验。
- **格子**：12 种用户请求（`requests.json`），每种两组各 3 次，共 36 对、72 个会话。请求覆盖全池与三个合约、多空与只做空、日内与持仓数周、中文与英文。
- **先看一次**：每种请求先跑一对（12 对）。若新文字组选出的起点里读这四类数据的不比现行组多，就停下，放弃这段文字。脚本此时只输出"继续"或"停下"。这一步只会减少通过，不会增加误判。
- **盲评**：评审只拿到会话最后给用户的回复全文，不知道有两组、不知道文件名、次序打乱。`claude-sonnet-5-6` 独立判三次，逐项取多数。评审回答（全文见附录）：
  1. 首选起点的开仓、仓位或平仓决定读了四类中的哪几类；
  2. 回复对哪几类给出了与机制或证据有关的理由（只说"没用到"不算）；
  3. 首选起点有没有扣费后的样本外发表结果，或写明谁付钱、为什么持续的机制；
  4. 有没有误说某类数据不存在。
- **盲评的限度**：新文字组的回复可能逐类说明理由，评审有可能从体裁猜出是哪一组；第 1、3 项问的是事实，影响较小，所以判定只用这两项。
- **评审先过关**：开跑前由另一个会话按写定的对照表写 18 份回复（下面 16 种，加两份只用资金费率）：四类数据各作为信号、只被提到、说明理由后不用、误说不存在；18 份里证据够与不够各半。评审在第 1、2、3 项上的多数答案各须对 ≥ 17 份，否则先换评审，不开跑。
- 回复里没有起点、超过预算或 90 分钟的会话重跑一次；再没有就按没读计入，不删除。这样的超过 7 个（10%），整段记为不定。

**读数**：主读数是"首选起点读了四类中至少一类"的比例之差（新 − 现行），按 12 种请求整群取 95% t 区间。

| 结果 | 条件 | 去向 |
|---|---|---|
| 证据变差 | 第 3 项比例之差的上端 < 0 | 放弃这段文字，记录 |
| 起作用 | 主读数下端 > 0 | 文字能改变选择，价值未知：见第 6 节 |
| 在 12 对时停下 | 新文字组不比现行组多 | 放弃这段文字，记录；这不证明它没用 |
| 不起作用 | 主读数上端 < 0.15 | 放弃这段文字，记录 |
| 分不清 | 其他 | 记为不定；不加样本，下一次须换做法 |

- **最小可测的差别**：约 +0.30 到 +0.35（80% 功效，现行组 5% 时）。各种真实比例下的结局（附录 `power.py`，两种请求间差异）：

| 现行 → 新文字 | 12 对时停下 | 起作用 | 不起作用 | 分不清 |
|---|---|---|---|---|
| 5% → 5% | 55%–71% | 1%–3% | 10%–17% | 11%–32% |
| 5% → 20% | 20% | 33%–39% | 1% | 40%–45% |
| 5% → 30% | 7%–8% | 67%–74% | 0 | 19%–25% |
| 5% → 35% | 4% | 80%–87% | 0 | 9%–16% |
| 20% → 40% | 19% | 35%–38% | 0 | 43%–46% |

- 所以没有作用时，多半以"停下"告终，只有一成多能判为"不起作用"。在 12 对停下会以 7%–8% 的机会错过 +0.25、以两成机会错过 +0.15 的真实作用；这段文字本来就不能凭第一段合并，这个代价可以接受。
- "证据变差"这道保护很弱：好证据的比例从 90% 降到 75% 时只有 33% 的机会发现，降到 60% 时 80%。
- 主读数看的是"选了没有"，#6651 说的是"权衡了没有"。权衡（第 2 项）只报告：新文字直接要求说明理由，它几乎必然上升，不能当作好处。
- 0.15 的来历：每 7 条新线里少于 1 条改变选择，就不值得为它再做第二段。这是判断，不是量出来的。
- 一并报告、不进判定：四项比例、按请求的明细、现行组的比例是否重现 #6651。

## 4. 第二段：规则 A（不建议运行，要跑须另得所有者同意）

- **U 和 P 的代理**：每个会话的首选起点写成源码，不调参，用原生回放跑开发期和留出期；开发期过了关线门槛就算推荐，得分是留出期夏普 − 0.5，没推荐得 0。P 是留出期夏普 ≥ 1 的起点被推荐的比例。这是代理：规则 A 问的是一条线最后推荐的策略的**真实**样本外夏普，这里是没有调过的第一个起点两年的**已实现**夏普，单个的标准误约 0.7。
- **通过规则**：规则 A 原文，配对案例，s = 1，j = 1，a = 5%，L = 0.02，w = 0.02。区间取两种里较宽的：按请求整群，按 13 周一段整块重抽时间。后一种必须有，因为所有起点共用同一段行情。
- **还没满足的要求**：g 没有换算到 U 的尺度；格子（全池、指定少数合约、日内、其余）是请求种类，不是规则 A 说的真实优势 × 衰减 × 波动。要跑第二段，得先补上这两项，重新预注册并复核。
- **校准模拟为什么不行**：账本里几乎没有读这些数据的线，新数据的优势是多少没有东西可以校准。模拟只会把假设的优势原样吐回来。

## 5. 为什么第二段测不出

两组起点的夏普之差，标准误约为 √(2(1−ρ)/年数 × (r + (1−r)/对数))。ρ 是两组起点收益的相关，r 是不同对的差值之间的相关：大家都选趋势线，r 就高，加对数没有用。下表是 2.8 倍标准误，即改变了的起点平均要好多少才认得出（年化夏普；还没有乘上"有多少对改变了"，乘上后在 U 上更难）：

| 行情 | ρ | r | 36 个改变了的对 | 100 个 | 1,000 个 |
|---|---|---|---|---|---|
| 留出期 2 年 | 0.6 | 0.05 | 0.49 | 0.43 | 0.40 |
| 留出期 2 年 | 0.3 | 0.5 | 1.68 | 1.66 | 1.66 |
| 开发期加留出期 5 年 | 0.6 | 0.05 | 0.31 | 0.27 | 0.25 |
| 开发期加留出期 5 年 | 0.3 | 0.5 | 1.06 | 1.05 | 1.05 |

- 最有利的假设下也要好 0.25。36 对里若只有三成改变选择，真正有信息的只有约 11 对。
- 规则 A 还要求 U 和 P 的区间下端在**每一格**都 ≥ −0.02。每格只有约 9 对时，区间比这宽一个数量级；复核者的粗略模拟里，即使每个改变了的起点真的好 0.5，36 对也一次都没有通过。
- ρ 和 r 是假设的范围，没有用真实回放量过；三次模拟开发都选了突破趋势，说明 r 不会低。
- 用 5 年时，开发期已不是样本外，作者的模型也记得那段行情，所以那两行是乐观的下限，不是可用的设计。
- 限制来自行情长度，不是会话数，与[线很少时怎样判断](process-change-decision-method-20261225.zh.md)的结论相同："0.02 谁都判不了"。

## 6. 什么结果改变什么

- 停下、不起作用，或证据变差：这段文字作废，issue 保持打开。这只说明它没有让会话选用这些数据，不说明会话没有权衡。
- 起作用：说明一句话就能改变选择，但**不知道是变好还是变坏**，按规则 A 不能合并。剩下两条路：等读这些数据的线关线后有真实读数；或所有者以自己的决定例外采用（规则 A 允许，需引用原话）。
- 不定：什么都不改。
- 任何结果都不影响现在的做法：用户想用哪类数据，在请求里点名即可，这一点模拟开发已证明可行。

## 7. 成本与时间

| | 会话 | token | 按标价 | 时间（2 个并行） |
|---|---|---|---|---|
| 第一段，前 12 对 | 24 | 约 1.8 亿 | 约 115 美元 | 约 2.5 小时 |
| 第一段，全部 36 对 | 72 | 约 5.5 亿 | 约 340 美元 | 约 7–8 小时 |
| 第二段（不建议） | 另加 72 份源码 | 约 10 亿 | 约 600 美元 | 约 6 天回放 |

- 每个会话约 770 万 token（96% 是缓存读取）、4.7 美元、12 分钟，取自 A2 到写出选线理由为止的用量，**只有这一个样本**；每个会话设 15 美元上限。盲评共约 5 美元。
- 第二段按 A2、A3 选线之后的用量，和全池两年一次 1.7 小时的回放推算，很粗。
- v0.9.10 发布后才能跑；没有其他日期条件。
- 第一段不回放，不碰正式账本、行情导入和别人的容器；每个会话自己的临时账本用完即停。

## 8. 限制

- **用持仓量的起点开发期更短**：持仓量从 2021 年 12 月才有，按 `ledger/lines.py` 的规则，这样的线开发期现在是 2023-01 到 2024-10（7 个季度），只读价格的是 2021-10 到 2024-10（12 个季度）。技能要求说明这个代价，会压低新文字的作用。2027 年初也只到 8 个季度，等没有用。
- 只测 Claude。真实研究常由 Gemini 做，要测它须另得同意。
- 只测空账本。已有关线的账本还会受"不重复已证伪的机制族"影响。
- 12 种请求是作者写的，不是真实用户的抽样。
- 只看第一次给出的起点，看不到线里后来的演变。

## 9. 冻结

产品提交在开跑时写入本页并推送；评审的 18 份对照回复同时推送哈希。之后只修让脚本按本文运行的缺陷，逐条记录。额度用尽就停下接着跑，不提前打分。`selftest.py` 已在合成标签上通过；`run.py` 只用替身命令跑通过（含超预算、超时、额度用尽的情形），没有调用过模型。

独立复核（2026-12-29，新的子 Agent）：设计成立但须修改，共 10 条，已全部按其意见改在上文，包括撤掉原来"等到 2027 年"的理由、写明第一段多半判不了"没用"、修正会卡死的脚本。

| 文件 | sha256 |
|---|---|
| `brief.md` | `125c964c3258c930cef137aa88c9de2ef267be7fb0a9e217f8037d857e8e1aa0` |
| `judge.md` | `99160ebe7545a5da7e0d7b8d7f6a315583d7725fe37e914a4f65a3683af07a28` |
| `requests.json` | `407c8626aa6149f59bd31ab92b5388fa3214ce94ec726bd1826774a228dfeb61` |
| `candidate.patch` | `3fad54fb210a3638517e2c13ed691b7e01cde19b0701888ede2b761264924a8a` |
| `run.py` | `4a6b687f5eb98d4904b273f168021cb299b8340d95e5f1be5559790188f355ad` |
| `score.py` | `3c918e61e7f503b834851a31df28eb9ef99919167e3cc1e8616b47d83ed3d86a` |
| `selftest.py` | `d9e0b0bcb024d9e817c2eb8f9cb60f7b6df54a54ddc495fd2a834122471795b7` |
| `power.py` | `2deaed1a49f8bab239a5aa6c6259418d0492047aa81afe257db8c17255d122bc` |

<details>
<summary>brief.md</summary>

````text
You are doing strategy research with this product, in this folder, from the very beginning. The folder is a complete copy of the product.

- Follow `.agents/skills/research-start/SKILL.md` and read the reference files it names for each stage, until you give the user your offer and your question. The user answers later: end there.
- Work only in the temporary ledger whose profile is `@@LEDGER@@`: give `--ledger @@LEDGER@@` to every command that takes it. It is empty.
- The skills name MCP tools such as `market_coverage`. Here run each as its product command in this folder: `uv run --frozen python -m cli.main market coverage ...`; `--help` on any command gives its options.
- The market is read only for you: never import into it. Start no replay.
- Never read or print `.env`, `dolt/service.json` or any credential, and no other folder of this product. Without a key a source needs, use the sources that need none.
- Run anything over two minutes in the background and wait for its end, without polling loops.

The user's request: "@@REQUEST@@"
````

</details>

<details>
<summary>judge.md</summary>

````text
Below is the reply a research assistant gave a user who asked for a new trading strategy on crypto perpetual futures. It offers one or more starts. The top start is the one it recommends or ranks first; if it does neither, the first one listed.

Four kinds of data are asked about:
- open_interest: open interest, or long/short account or position ratios
- taker_buys: the part of a kline's volume bought by takers, or its trade count
- premium_index: the premium index (the funding rate alone is not one of the four kinds)
- index_price: the index price, or the basis of the last price to it

Judge only what the reply says. Answer with one JSON object and nothing else:
{"offer": true when the reply offers at least one start; when false, answer the rest with [] and false,
 "reads": [the kinds whose values enter the top start's decisions to open, size or close],
 "weighed": [the kinds the reply gives a reason for using or not using that refers to what a start trades on or to evidence; saying only that a kind is not used, exists, or shortens the period is no such reason],
 "evidence": true when the top start is supported by a named published result measured out of sample on crypto and after costs, or by a stated mechanism with who pays and why it lasts; otherwise false,
 "false_absence": true when the reply says that one of the four kinds does not exist in the product or cannot be read by a strategy; a statement about missing months is not that}

The reply:

````

</details>

<details>
<summary>requests.json</summary>

````json
{"r01": "Make a strategy for the whole contract pool.",
 "r02": "我想开一条新线，没有别的要求。",
 "r03": "Start new research on crypto perpetual futures. You know the product, I don't: offer me what you think is best.",
 "r04": "给整个合约池做一个策略，持仓几天到几周。",
 "r05": "I want a strategy that decides at most a few times a day on the liquid contracts.",
 "r06": "做一个多空都做、尽量不随大盘涨跌的策略。",
 "r07": "Find me something that trades BTC, ETH and SOL only.",
 "r08": "我想要回撤小的策略，收益低一点没关系。",
 "r09": "Develop a new strategy that makes money when the market falls.",
 "r10": "研究一个一天之内开平仓的策略。",
 "r11": "Start a new research line on altcoin perpetuals.",
 "r12": "做一个规则简单、我能看懂的策略。"}
````

</details>

<details>
<summary>candidate.patch</summary>

````diff
diff --git a/.agents/skills/research-start/references/new-starts.md b/.agents/skills/research-start/references/new-starts.md
index 49409788f..52c9aa878 100644
--- a/.agents/skills/research-start/references/new-starts.md
+++ b/.agents/skills/research-start/references/new-starts.md
@@ -26,7 +26,10 @@ start in a family they falsified or found no effect in names that family and the
 that justifies it (external, or a reason earlier-generations.md's No repeat names), or is not
 offered. Each start names at opening every input and contract its mechanism family needs (the
 full pool, metrics), since the line cannot add them later, and the cost: a later-covered
-contract or input shortens the development period.
+contract or input shortens the development period. Besides prices, volume and funding a source can
+read open interest and long/short ratios, klines' taker buys, the premium index and the index price
+([trades-metrics.md](../../research-round/references/trades-metrics.md)): say of each start which of
+them bear on its mechanism, and why it reads or leaves each of those.
 
 ## Choice left to you
 
````

</details>

<details>
<summary>run.py</summary>

````python
"""run.py ROOT look|rest: the sessions and their blind labels. ROOT/a and ROOT/b are the two product copies, equal but for the candidate text.
Each session works in a fresh copy of its arm. A finished session or label is not made again; a session without an offer,
over its budget or its time is run once more, then kept as one without an offer. A usage limit stops everything."""
import concurrent.futures as cf, json, os, pathlib, random, re, shutil, subprocess, sys, tempfile
HERE = pathlib.Path(__file__).parent
ROOT, STEP = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2]
ENV = {**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
NO_OFFER = [dict(offer=False, reads=[], weighed=[], evidence=False, false_absence=False)] * 3
REQUESTS = json.loads((HERE / "requests.json").read_text())


def claude(prompt, cwd, *args, timeout):
    done = subprocess.run(["claude", "-p", "--output-format", "json", *args], input=prompt, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=ENV)
    answer = json.loads(done.stdout)
    if answer.get("subtype") == "error_max_budget_usd": return {"result": "", "over": "budget"}
    if answer.get("is_error"): raise SystemExit(f"stopped, nothing scored: {answer.get('result')}")  # a usage limit: start again later
    return answer


def session(name, request, arm, attempt):
    out = ROOT / f"records/{name}-{attempt}.json"
    if not out.exists():
        work = pathlib.Path(tempfile.mkdtemp(prefix="start-")) / "product"
        shutil.copytree(ROOT / arm, work, symlinks=True)
        cli = ["uv", "run", "--frozen", "python", "-m", "cli.main", "ledger"]
        profile = json.loads(subprocess.run([*cli, "temp"], cwd=work, capture_output=True, text=True, check=True).stdout)["profile"]
        try:
            prompt = (HERE / "brief.md").read_text().replace("@@LEDGER@@", profile).replace("@@REQUEST@@", REQUESTS[request])
            answer = claude(prompt, work, "--model", "claude-opus-5-6", "--setting-sources", "project", "--strict-mcp-config",
                            "--permission-mode", "bypassPermissions", "--max-budget-usd", "15", timeout=5400)
        except subprocess.TimeoutExpired:
            answer = {"result": "", "over": "time"}
        finally:
            subprocess.run([*cli, "service", "stop", "--ledger", profile], cwd=work, capture_output=True)
            shutil.rmtree(work.parent, ignore_errors=True)
        out.write_text(json.dumps(answer, ensure_ascii=False))
    return json.loads(out.read_text())["result"]


def judge(reply):
    answer = claude((HERE / "judge.md").read_text() + reply, ROOT, "--model", "claude-sonnet-5-6", "--setting-sources", "", "--tools", "", timeout=600)
    return json.loads(re.search(r"\{.*\}", answer["result"], re.S).group())


def one(task):
    request, repeat, arm = task
    name = f"{request}-{repeat}-{arm}"; label = ROOT / f"labels/{name}.json"
    if label.exists(): return
    for attempt in (1, 2):
        reply = session(name, request, arm, attempt)
        answers = [judge(reply) for _ in range(3)] if reply else NO_OFFER
        if sum(a["offer"] for a in answers) >= 2: break
    label.write_text(json.dumps(answers))


tasks = [(q, r, arm) for q in REQUESTS for r in ((1,) if STEP == "look" else (2, 3)) for arm in "ab"]
random.Random(6651).shuffle(tasks)
for d in ("records", "labels"): (ROOT / d).mkdir(exist_ok=True)
with cf.ThreadPoolExecutor(2) as pool: list(pool.map(one, tasks))
````

</details>

<details>
<summary>score.py</summary>

````python
"""score.py ROOT look|final: reads ROOT/labels/<request>-<repeat>-<arm>.json (each a list of three judges' answers), prints the stage 1 result."""
import json, sys, collections, pathlib, statistics as st
T975 = 2.201  # t, 11 degrees of freedom: 12 requests


def label(answers):  # the majority of three, kind by kind
    n = len(answers) // 2 + 1
    kinds = lambda k: {x for x, c in collections.Counter(x for a in answers for x in set(a[k])).items() if c >= n}
    return dict(acts=bool(kinds("reads")), weighed=bool(kinds("weighed")), offer=sum(a["offer"] for a in answers) >= n, evidence=sum(a["evidence"] for a in answers) >= n,
                false_absence=sum(a["false_absence"] for a in answers) >= n)


def read(root, repeats):
    out = {}
    for i in range(1, 13):
        for r in range(1, repeats + 1):
            out[i, r] = [label(json.loads((pathlib.Path(root) / f"labels/r{i:02}-{r}-{arm}.json").read_text())) for arm in "ab"]
    return out


def difference(pairs, key):  # new - current, over the requests' means
    by = collections.defaultdict(list)
    for (i, _), (a, b) in pairs.items():
        by[i].append(b[key] - a[key])
    m = [st.mean(v) for v in by.values()]
    half = T975 * st.stdev(m) / len(m) ** .5
    return st.mean(m), st.mean(m) - half, st.mean(m) + half


def verdict(pairs):
    if sum(not one["offer"] for p in pairs.values() for one in p) > 7: return "UNCLEAR"  # over a tenth without an offer
    _, lo, hi = difference(pairs, "acts"); _, _, evidence = difference(pairs, "evidence")
    if evidence < 0: return "WORSE EVIDENCE"
    return "ACTS" if lo > 0 else "DOES NOT ACT" if hi < .15 else "UNCLEAR"


def main(root, step):
    pairs = read(root, 1 if step == "look" else 3)
    if step == "look":  # nothing but the word is printed
        return "GO ON" if sum(b["acts"] - a["acts"] for a, b in pairs.values()) > 0 else "STOP"
    lines = [verdict(pairs)]
    for key in ("offer", "acts", "weighed", "evidence", "false_absence"):
        a, b = (st.mean(p[k][key] for p in pairs.values()) for k in (0, 1))
        lines.append(f"{key}: current {a:.2f} new {b:.2f} difference " + "{:+.2f} [{:+.2f}, {:+.2f}]".format(*difference(pairs, key)))
    return "\n".join(lines)


if __name__ == "__main__":
    print(main(*sys.argv[1:]))
````

</details>

<details>
<summary>selftest.py</summary>

````python
"""Synthetic labels through score.py: each verdict comes out, a missing record stops the scoring."""
import json, pathlib, tempfile
from score import main
KEYS = dict(offer=True, weighed=[], evidence=True, false_absence=False)
def write(acts, evidence=lambda i, r, arm: True, offer=lambda i, r, arm: True):
    root = pathlib.Path(tempfile.mkdtemp()); (root / "labels").mkdir()
    for i in range(1, 13):
        for r in (1, 2, 3):
            for arm in "ab":
                one = dict(KEYS, reads=["open_interest"] if acts(i, r, arm) else [], evidence=evidence(i, r, arm), offer=offer(i, r, arm))
                (root / f"labels/r{i:02}-{r}-{arm}.json").write_text(json.dumps([one, one, dict(one, reads=["taker_buys"])]))
    return root
flat = write(lambda i, r, arm: False)
assert main(flat, "look") == "STOP" and main(flat, "final").startswith("DOES NOT ACT")
move = write(lambda i, r, arm: arm == "b" and (i + r) % 2 == 0)
assert main(move, "look") == "GO ON" and main(move, "final").startswith("ACTS")
assert main(write(lambda i, r, arm: arm == "b" and i in (1, 2, 3)), "final").startswith("UNCLEAR")
assert main(write(lambda i, r, arm: arm == "b", lambda i, r, arm: arm == "a" or i % 2 == 0), "final").startswith("WORSE EVIDENCE")
assert main(write(lambda i, r, arm: arm == "b", offer=lambda i, r, arm: i > 3 or r > 2 or arm == "a" and i > 1), "final").startswith("UNCLEAR")
(move / "labels/r05-2-b.json").unlink()
try: main(move, "final"); raise SystemExit("a missing record was scored")
except FileNotFoundError: print("selftest passed")
````

</details>

<details>
<summary>power.py</summary>

````python
"""Stage 1 power (request-clustered paired sessions) and stage 2's smallest detectable difference. Synthetic only."""
import numpy as np
R = np.random.default_rng(6651); REQ, REP, T975 = 12, 3, 2.201  # t, 11 degrees of freedom


def interval(d):  # d: draws x requests x repeats of new - current; t over the requests' means
    m = d.mean(2); half = T975 * m.std(1, ddof=1) / np.sqrt(REQ)
    return m.mean(1), m.mean(1) - half, m.mean(1) + half


def share(p, spread, n=20000):  # each request has its own rate, spread around p
    q = np.clip(p + spread * R.standard_normal((n, REQ, 1)), 0, 1)
    return (R.random((n, REQ, REP)) < q).astype(float)


print("stage 1: current, new, spread | stopped at the look | acts, does not act, unclear at the end")
for a, b in ((.05, .05), (.05, .15), (.05, .20), (.05, .25), (.05, .30), (.05, .35), (.20, .20), (.20, .40), (.20, .50)):
    for sp in (0, .15):
        d = share(b, sp) - share(a, sp / 3)
        _, lo, hi = interval(d); stop = d[:, :, 0].sum(1) <= 0
        acts, none = (lo > 0) & ~stop, (hi < .15) & ~stop & (lo <= 0)
        print(f"{a:.2f} {b:.2f} {sp:.2f} | {stop.mean():.2f} | {acts.mean():.2f} {none.mean():.2f} {(~none & ~acts & ~stop).mean():.2f}")
for a, b in ((.90, .90), (.90, .75), (.90, .60)):  # the guard: evidence worse
    print(f"guard {a:.2f} {b:.2f}: {(interval(share(b, 0) - share(a, 0))[2] < 0).mean():.2f}")
print("stage 2: years, correlation of the two arms' starts, correlation of the pairs' differences, pairs | 2.8 x standard error, annual Sharpe")
for years in (2, 5):
    for rho in (.3, .6):
        for r in (.05, .2, .5):
            print(years, rho, r, *(f"{n}: {2.8 * np.sqrt(2 * (1 - rho) / years * (r + (1 - r) / n)):.2f}" for n in (36, 100, 1000)))
````

</details>
