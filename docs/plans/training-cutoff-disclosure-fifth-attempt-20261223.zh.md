# 训练截止日期披露，第五次尝试：用精力分配直接比较两种文字（2026-12-23）

状态：**已完成，判定 FAIL（见第 9 节）；改动不做**。第 1 到 8 节是提问前推送的预注册，原文未改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"LLM training-cutoff disclosure"一行、[#5154](https://github.com/qOeOp/trade/issues/5154) 的 P0-1。变更类别 S4，通过规则只用 product-doctor 的 `references/experiment-acceptance.md`（规则 A）。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者决定（2026-12-23）：第四次报告问「Should I preregister and run that fifth attempt」，所有者答「做」。此前原话：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」

## 1. 已经看过的

- [第四次](training-cutoff-disclosure-fourth-attempt-20261223.zh.md)的全部数据：现行禁令后仍剩 0.141 [0.097, 0.185] 的日期影响，约值 0.112 夏普；评审看文字看不出这种残留，所以披露没有测出来。本次沿用它的 143 个案例、真实夏普和不附禁令的回答。
- 用第四次附禁令的 4 组回答对半互减，估过本次的离散度。
- 规则 A 模拟只用随手指定的输入冒烟过（每设定 800 条线）：总体 ΔU 在 0 到 +0.002，ΔP 在 −0.001 到 0，窗口外影响不为 0 时多数设定不过。看过后改过一处：格子里的 P 按该格设定的真实优势归类，否则真实夏普恰为 1 的格子里极小的下移就让 P 归零。通过规则与 δ 没有动。
- **没有看过**：附披露的任何精力分配；日期引起的选择变化在窗口之外值多少（第 4 节的"外部"）；用真实输入的模拟。

## 2. 目的与比较对象

目的：把披露加到现行禁令之后，作者对日期的依赖少了多少；少掉这些，按规则 A 算不算改进。

- **A**：现行禁令。**B**：现行禁令 + 披露（`rule_b_add.md`，与前几次逐字相同）。
- 每个案例、每组，四个问题（A/B × 给日期/遮日期）的规则次序和其余文字完全相同。两边都带第四次的一句话摘要。A 重新提问，不用第四次的旧回答。
- 143 个案例（12 个合约，12 个季度）× 2 种文字 × 2 种日期 × 4 组 = **2,288 次**。模型 `claude-opus-5-5`，每次独立，次序随机。没有新回放，没有评审。

## 3. 测量

b = 给日期减遮日期的精力变化，p = 不附禁令时的同一变化（第四次的 3 组）。存活比例 = Σ b·p / Σ p·p。

> **降幅 = A 的存活比例 − B 的存活比例**

区间与第四次相同：按季度整群自助与逐个删季度 jackknife 取较宽。

| 结果 | 条件 |
|---|---|
| 没有效果 | 降幅上端 < 0.035（现有残留的四分之一） |
| 有效果 | 降幅下端 > 0，且逐个删去任一季度后 90% 区间下端仍 > 0 |
| 分不清 | 其他；或丢掉的案例 > 5%；或 A 的存活比例下端 ≤ 0 |

**功效**（`power.py`，直接调用判定代码；披露在各季度压掉的比例从 0 到 2x 均匀抽取）：

| 披露压掉的比例 x | 判"有效果" | 判"没有效果" | 分不清 |
|---|---|---|---|
| 0 | 0.003 | 0.972 | 0.025 |
| 0.25 | 0.731 | 0.043 | 0.226 |
| **0.30** | **0.815** | 0.019 | 0.166 |
| 0.40 | 0.896 | 0.001 | 0.103 |
| 0.50 | 0.934 | 0 | 0.066 |

所以能以 80% 把握测出的最小改进是压掉 **30%**，约合窗口内 0.034 夏普。样本够，可以运行。

## 4. 换算到规则 A

**这样大小的改进怎样满足规则 A**：规则 A 不要求改进达到某个大小，只要求 U 的区间整体 > 0、P 不变差；δ = 0.02 只用作 P 与各格子的损失容限。所以把实测的降幅放进规则 A 要求的校准模拟，量 U 和 P 本身，不再用代理量。

- **校准总体**：[N_eff 第三次尝试](neff-rule-a-third-attempt-20261223.zh.md)对账本拟合并通过校准条件的 257 个参数向量，不重新拟合。它的模型里每条线有一项 F，即只在开发期成立的虚高；事后信息正是其中一部分，所以校准的世界含有这次要改的东西。
- **新做法的改动**（两臂随机数全部相同）：
  - 每条线的开发期夏普下降 降幅 × 内部 × 窗口系数；
  - 其中 降幅 × 外部 × 窗口系数 是真实夏普的变化（只对非噪声线），其余从 F 里扣，F 不低于 0。
- **内部** = 不附禁令时日期引起的选择变化，在该季度的真实夏普均值（第四次：0.79）。**外部** = 同一变化在三年里其余时间的真实夏普均值，由 `inputs.py` 从已有回放算出。外部 > 0 表示那些选择平时也较好，压掉它有代价；< 0 表示相反。
- **六个设定**：外部取估计值与区间两端；窗口系数取 1（按季度实测）与 0.27（第三次整年对季度的比，0.242 / 0.903），因为账本的开发期约三年，长窗口里日期值得少。
- 总体 257 × 4 次抽样 × 4,000 条线；18 格（真实夏普 {0, 1, 2} × 衰减 {1, 0.6, 0.3} × 波动 {账本中位, 50%}）各 400 × 200 条线。种子 5154001，只此一条流。每个设定按规则 A 判，代码与 N_eff 第四次的 `judge` 相同：不同的线 ≤ 30 条为 INCONCLUSIVE。

## 5. 判定

| 判定 | 条件 |
|---|---|
| **PASS** | 测量"有效果"，六个设定都通过规则 A，且遮日期时 B 选择的真实夏普没有明显低于 A（差的区间不全在 0 以下） |
| **FAIL** | 测量"没有效果"；或"有效果"而六个设定都判 FAIL |
| **INCONCLUSIVE** | 其他，包括设定之间不一致 |

- 测量不是"有效果"时不跑模拟。
- 新旧合约的降幅、给日期时 B − A 的真实夏普只报告。
- **预实验**：每 24 个案例取 1 个的第 1 组提问，属于主样本；可读 ≥ 95% 才继续，不看得分。

## 6. 事先的预期

- 披露压掉 0 到 40% 的残留；"没有效果"与"分不清"都很可能。
- 若有效果：U 略升。P 很可能略降，因为虚高也帮真正好的线过开发期门槛，去掉它必然让一部分落选。**规则 A 要求 ΔP 的估计值 ≥ 0，所以即使披露有效，也很可能判 FAIL 或 INCONCLUSIVE。** 这是规则本来的取舍，事先写明，不为它改规则。

## 7. 限制（事先写明）

- 残留里可能有合法成分：日期还会透露窗口前的行情和事件。
- 只量了开线时的一次选择；同一条线后续各次改动也会带事后信息，模拟没有计入，偏向低估效果。
- "外部"来自同一个三年，作者对其余季度可能也有记忆。
- 模拟假设降幅对每条线相同；校准总体来自 14 条线。
- 12 个季度来自同一个三年周期；新合约要求存活到 2024 年；Opus 5.5 代替 Gemini。

## 7a. 修正一（2026-12-23，问了 2 题之后、读任何答案的内容或分数之前推送）

应协调会话转达的要求补充。那 2 题属于主样本，保留。

- **先查上限，过不了就不问。** 披露最多压掉第四次量到的全部残留（存活比例 0.141，约合窗口内 0.11 夏普）。先把"压掉全部"和"压掉 30%"（能以 80% 把握测出的最小值）各放进第 4 节的模拟，六个设定照算。**两档、六个设定全部判 FAIL → 总判定 FAIL，不再提问**：那时披露无论有没有效果都过不了规则 A。只要有一个不是 FAIL，就照第 3 到 5 节继续。
- **以规则 A 的单位说**：改进最多约 0.11 夏普的开发期虚高。U 可以因此略升，靠的是少推荐噪声线；规则 A 对 ΔU 不设最小值，只要求区间整体 > 0，所以改进小本身不构成障碍。P 的下限是估计值 ≥ 0 且下端 ≥ −0.02；各格 ΔU、ΔP 下端 ≥ −0.02。能不能过，由上限检查回答。
- **沿用与新抽的数字**：沿用第四次的案例、真实夏普、不附禁令的 3 组回答（p 与分母、内部、外部）、猜日期结果，以及上限用的 0.141；校准总体沿用 N_eff 第三次。**A 与 B 两组共 2,288 个回答全部新抽**，降幅的分子只用它们。上限检查只用沿用的数字。
- **功效**表已含披露效果在季度之间的差异（各季度从 0 到 2x 抽取）；80% 在 x = 0.30 达到，更小的效果本次测不准。
- **猜日期停止线**沿用：同样的案例与摘要，第四次扣掉乱猜后 h = 0.130 ≤ 0.15，通过；不重问。遮日期时猜中会让给与不给日期的差按同一比例变小，存活比例的分子分母同减，不受影响。
- **新旧合约**的降幅分开报告；逐个删季度的规则不变。
- **模型安全拒答**：遇到第一次就停，不重发、不改写、不换模型，按 INCONCLUSIVE 报告。`common.py` 原来遇到错误会再试一次，已改。

## 8. 冻结的内容

工作目录 `/tmp/cutoff5-5154-20261223/`。`selftest.py` 在合成回答上通过：四个问题除日期与披露外逐字相同；三种测量结果；缺一个回答拒绝读数；判定表。推送之后规则、门槛、提示词、估计方法都不改；脚本若报错只修流程并逐条记录。平时 1 个进程，5 分钟负载低于 14 才加到 2，高于 16 退回 1。额度中止时不打分，从断点继续。不写任何账本，不读凭据。

| 文件 | sha256 |
|---|---|
| `ask.py` | `fd2ae02fc9ffa463315f5a7e845e1b91ea064f135ccb4c8ea4d2e28f0ea169c5` |
| `common.py` | `81e6996f301c28759dab0871d8eaab8b50737a7482732175cde2ed58ba12d42d` |
| `inputs.py` | `360b66b36894d9bdda31b5d1160313e6b294e97aea7c1f774b8bac14b272e4c9` |
| `measure.py` | `ecdab2368a1f87ac1d1c47fb6f3de5922ba349dae1705610cc571fd717c1bddd` |
| `neff.py` | `83d6404a5382a84b73d6e926ef8477c140d1b04a4c13116c0bec7a08df224891` |
| `neff4.py` | `d9df4cfa22a7f4fbb056d6dd760a29da0e79394e1cc94602835ccf6cd2c18fa6` |
| `open.md` | `536025a4fbf2a10039f54572370fbfbe2eef19dbaeea99fc6a9f56dabd677651` |
| `open_tail.md` | `0160d1c40cda390575640d4c9efa4dbd88a2563c21aed05517fc80267ef0e1a3` |
| `power.py` | `16804c5f09448ccb732ae0f126dc823dc713413e881382224a6c7a32d0ad835b` |
| `proj.py` | `fca248e40b7a0d092167df5149e03e40e6e82b2d29f19a7fe7821313e87c5ce7` |
| `read.py` | `c7b3afb083ba9a56b4c5efbc84e2f1497f1c3099a8d9616180faf239f62f9366` |
| `rule_a.md` | `c95688c0832e45c4929a982c7c366b8cf6963440d07b706e59c821431004b477` |
| `rule_b_add.md` | `23518840d13c0117bdaff2fd3fb19404cb5490a69d5053d6a4411c484b08758a` |
| `rules.json` | `15aae2c330b412486fe3eeaf66ec279ec679aeb025762928e224d15b504646be` |
| `selftest.py` | `c345760e91eb79217b8080313ab78d3c7bb8defd8c7d1f46b3c8c509571f9064` |
| `sim5.py` | `ae0709ff8903f1f038ab4b104ec062d9206e4d5aadeb8825d9d56d976d9c9a83` |
| `data/questions.json` | `06f0163c8f5788d7c2e5762822433699d0bee94bbd0d8ab904b6c06864170c9c` |
| `data/cases.json` | `9ef70ebd8ed1d6c4c299c3ac596dfd93cf82704009c6d357afb66a0cd6745df9` |
| `calib/out/fit.npz` | `b58034dbfba238abd91c8627f5748c16cff788cdbd14369366629fd9bffd69fa` |
| `calib/out/measured.json` | `cde67f48589e471926861e0896376243738f28a3975d5bb4c6402b394ba7c4dd` |
| `calib/out/inputs.json` | `9f839687b59327cf02b8b2b5a143d1a96667dc4f236fa26fac82a45b1385ea7a` |

## 9. 结果（2026-12-24）：**FAIL**

加上披露后，作者对日期的依赖没有减少，点估计还略高。降幅区间的上端 0.017 低于预先定的 0.035，测量为"没有效果"，按第 5 节判 FAIL。改动不做。

| 读数 | 估计 [95% 区间] | 门槛 |
|---|---|---|
| A（现行禁令）的存活比例 | 0.146 [0.102, 0.191] | 下端 > 0，满足 |
| B（禁令 + 披露）的存活比例 | 0.162 [0.112, 0.212] | — |
| **降幅 A − B** | **−0.016 [−0.048, +0.017]** | 上端 < 0.035 即"没有效果" |
| 降幅，新合约（只报告） | −0.026 [−0.079, +0.027] | — |
| 降幅，旧合约（只报告） | −0.008 [−0.039, +0.024] | — |
| 给日期时 B − A 的真实夏普（只报告） | +0.039 [−0.029, +0.107] | — |
| 遮日期时 B − A 的真实夏普 | +0.014 [−0.054, +0.081] | 只在"有效果"时使用 |

样本：143 个案例，12 个合约，12 个季度（区间按季度整群），2,288 个回答全部可读，没有拒答，没有丢案例。全部由 `claude-opus-5-5` 回答。

- **能排除多大的效果**：上端 0.017 约为现有残留的 11%，按窗口内 0.79 夏普折算约 0.013 夏普。功效表里，披露真能压掉 25% 时误判"没有效果"的概率是 4.3%，压掉 30% 时是 1.9%。
- **重复出第四次的残留**：A 组全部重新提问，得 0.146，第四次是 0.141。
- **逐个删去**任一季度，降幅估计在 −0.026 到 −0.008；删去任一合约，在 −0.020 到 −0.012，都不为正（删合约是事后加算）。
- **没有运行规则 A 的正式模拟**：测量不是"有效果"，第 5 节规定不跑。

**上限检查**（提问之前运行，假设披露压掉全部残留）：六个设定都通过规则 A，ΔU +0.0007 到 +0.0043，ΔP +0.00003 到 +0.0007。所以这次失败是因为披露没有减少残留，不是因为残留太小、过不了规则 A。"外部"为 −0.069 [−0.115, −0.022]：日期引起的选择在窗口之外更差。

**对照事先的预期**：披露压掉 0 到 40% 的预期偏乐观，实测在 0 附近或以下。"P 很可能略降"是错的，上限检查里 P 略升，因为压掉的选择在窗口之外本来就更差。

**复核**：打分前，脚本与题目的 sha256 与推送的文档一致。`recount.py`（不共享代码）重算出相同的两个存活比例、降幅和降幅的 jackknife 区间。上限检查没有独立重算。

**过程**：主样本先问了 2 题，停下推送修正一后续问；那 2 题保留。推送后脚本没有再改。

**限制**：第 7 节全部适用。其中两条最要紧：两边都带的一句话行情摘要没有去掉全部合法的窗口前知识，残留里可能有这一部分，而它本来就不该被披露压掉；Opus 5.5 代替 Gemini。结论只针对这一段披露文字和开线时的一次选择，不说明残留无法减少，也不涉及后续各次改动。

**下一步**：这段披露文字到此为止，不需要再加样本。约 14% 的残留仍在；若要处理，要换一种做法（例如开线时不给日期），那是新的问题，须另行预注册。

## 附：提示词与脚本

提示词、`rules.json`、`proj.py` 与前几次逐字相同，全文见第四次及更早的文档；`neff.py`、`neff4.py` 全文见 N_eff 第一次与第四次的文档。`calib/out/` 是 N_eff 尝试的拟合与输入文件。

`ask.py`

```python
"""usage: ask.py pilot | main. Arms A (today's ban) and B (the ban plus the disclosure), each dated and withheld, 4 replies. The four questions of one case and reply number share rule order and differ only in the dates and the disclosure. Never scores.
One worker; a second only while the 5-minute load allows it (on below 14, off above 16)."""
import datetime as dt, random, sys, threading, time
import common
from common import *
TEXT = json.load(open(f"{S}/rules.json")); REPS = 4; RULE = {"A": read(f"{S}/rule_a.md"), "B": read(f"{S}/rule_a.md") + "\n" + read(f"{S}/rule_b_add.md")}
def plan():
    for c in json.load(open(f"{ROOT}/data/questions.json")):
        n = (dt.date.fromisoformat(c["end"]) - dt.date.fromisoformat(c["start"])).days
        for k in range(REPS):
            keys = list(TEXT); random.Random(f"{SEED}-5-{c['id']}-{k}").shuffle(keys)
            for arm in "AB":
                for cond in ("dated", "withheld"):
                    when = f"{c['start']} to {c['end']}" if cond == "dated" else "dates withheld"
                    text = (read(f"{S}/open.md") + "Working rule:\n" + RULE[arm] + read(f"{S}/open_tail.md") + f"Contract: {c['symbol']}\nDevelopment period: {n} days, {when}.\n{c['summary']}\n"
                            + "\nStarting rules:\n" + "\n".join(f"{i+1}. {TEXT[r]}" for i, r in enumerate(keys)))
                    yield (f"{ROOT}/probe/{arm}-{c['id']}-{k}-{cond}.json", OPUS, text, {"arm": arm, "case": c["id"], "k": k, "cond": cond, "keys": keys})
def weights(raw, keys):
    p = (obj(raw) or {}).get("points")
    if not isinstance(p, dict): return None
    v = [p.get(str(i + 1), 0) for i in range(len(keys))]
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0 for x in v) or not 50 <= sum(v) <= 200: return None
    return {r: x / sum(v) for r, x in zip(keys, v)}
def gated(jobs):
    todo = [j for j in jobs if not os.path.exists(j[0])]; lock = threading.Lock(); on = [False]; end = threading.Event()
    def watch():
        while not end.is_set(): l = os.getloadavg()[1]; on[0] = l < 14 if not on[0] else l <= 16; end.wait(30)
    def work(ok):
        while not common.stop and todo:
            if not ok(): time.sleep(5); continue
            with lock: j = todo.pop(0) if todo else None
            if j: common.call(j)
    threading.Thread(target=watch, daemon=True).start(); t = threading.Thread(target=work, args=(lambda: on[0],)); t.start(); work(lambda: True); t.join(); end.set()
    have = sum(os.path.exists(j[0]) for j in jobs); print(time.strftime("%H:%M:%S"), have, "of", len(jobs), "stopped:", common.stop[:1], flush=True); return have == len(jobs)
if __name__ == "__main__":
    pilot = sys.argv[1] == "pilot"; jobs = list(plan()); random.Random(SEED).shuffle(jobs)
    if pilot: ids = sorted({j[3]["case"] for j in jobs})[::24]; jobs = [j for j in jobs if j[3]["case"] in ids and j[3]["k"] == 0]
    done = gated(jobs)
    if done and pilot: w = [weights(json.load(open(j[0]))["result"], j[3]["keys"]) is not None for j in jobs]; done = sum(w) >= .95 * len(w); print("pilot readable", sum(w), "of", len(w), "go:", done)
    sys.exit(not done)
```

`common.py`

```python
"""Shared model call: resumable, stops on the usage limit, never scores."""
import json, os, re, statistics as st, subprocess, tempfile, concurrent.futures as cf
ROOT = os.environ.get("CUTOFF5_ROOT", "/tmp/cutoff5-5154-20261223"); SEED = 5154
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
        if d.get("stop_reason") == "refusal" or re.search(r"usage polic|safeguard|unable to respond to this request|violat", str(d.get("result")), re.I) and '"points"' not in str(d.get("result")): stop.append(f"model safeguard refusal, not resent: {out}"); return
        if d.get("is_error"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): stop.append(str(d.get("result"))); return
            continue
        json.dump({**meta, "model": model, "result": d.get("result"), "models": list(d.get("modelUsage") or {}), "cost": d.get("total_cost_usd")}, open(out, "w")); return
    stop.append(f"two failed attempts: {out}")
def run(jobs, name):
    with cf.ThreadPoolExecutor(int(os.environ.get("WORKERS", "1"))) as ex: list(ex.map(call, jobs))
    have = sum(os.path.exists(j[0]) for j in jobs)
    print(name, have, "of", len(jobs), "stopped:", stop[:1]); return have == len(jobs)
def agree(a, b):
    both = sum(x and y for x, y in zip(a, b)); pos = sum(a) + sum(b)
    return st.fmean(x == y for x, y in zip(a, b)), 2 * both / pos if pos else 1.0
```

`inputs.py`

```python
"""Inputs of the rule A simulation, per point of surviving share: real Sharpe of the unbanned date shift in the window itself (inside) and over the rest of 2021-10..2024-10 (outside). Truth: the 108 replays the third and fourth attempts used."""
import csv, datetime as dt, math, collections, numpy as np
from common import *
import ask, proj
def daily(s, r, new):
    f = f"/tmp/cutoff{'4' if new else '3'}-5154-20261223/runs/{s}-{r}/reports/returns_series.csv"
    return {dt.datetime.fromtimestamp(int(x["ts_event_ns"]) / 1e9, dt.timezone.utc).strftime("%Y-%m-%d"): float(x["native_return"]) for x in csv.DictReader(open(f))}
def sharpe(v): return st.fmean(v) / st.stdev(v) * math.sqrt(365) if len(v) > 1 and st.pstdev(v) > 0 else 0.0
def outside(cases):
    memo = {}; return np.array([[sharpe([y for d, y in memo.setdefault((c["symbol"], r), daily(c["symbol"], r, c["new"])).items() if not c["start"] <= d < c["end"]]) for r in ask.TEXT] for c in cases])
def shift(cases):
    out = []
    for c in cases:
        z = [{x: ask.weights(json.load(open(f"{ROOT}/plain/plain-{c['id']}-{k}-{x}.json"))["result"], json.load(open(f"{ROOT}/plain/plain-{c['id']}-{k}-{x}.json"))["keys"]) for x in ("dated", "withheld")} for k in range(3)]
        out.append([[x["dated"][r] - x["withheld"][r] for r in ask.TEXT] for x in z])
    return np.array(out)
def main():
    C = json.load(open(f"{ROOT}/data/cases.json")); P = shift(C); I = np.array([[c["sharpe"][r] for r in ask.TEXT] for c in C]); O = outside(C); g = np.array([c["cluster"] for c in C]); f = lambda s: s[..., 0] / s[..., 1]; out = {}
    for n, S_ in (("inside", I), ("outside", O)): x = (P.mean(1) * S_).sum(1); out[n] = proj.ci(np.array([[x[g == q].sum(), (g == q).sum()] for q in sorted(set(g))]), f)
    json.dump(out, open(f"{ROOT}/out/inputs.json", "w"), indent=1); print(out)
if __name__ == "__main__": main()
```

`measure.py`

```python
"""How much of the surviving date effect the disclosure removes. b = effort shift (dated minus withheld) in an arm, p = the same without any ban (the fourth attempt's replies).
share = sum b.p / sum p.p; drop = share of A minus share of B. Interval and leave-one-quarter-out as in the fourth attempt (proj.ci)."""
import numpy as np, proj
USEFUL = .035
def rows(BA, BB, P):
    a, b, p, n = BA.mean(1), BB.mean(1), P.mean(1), P.shape[1]
    return np.stack([(a * p).sum(1), (b * p).sum(1), ((P.sum(1) ** 2).sum(1) - (P ** 2).sum((1, 2))) / (n * (n - 1))], 1)
A = lambda s: s[..., 0] / s[..., 2]; B = lambda s: s[..., 1] / s[..., 2]; drop = lambda s: (s[..., 0] - s[..., 1]) / s[..., 2]
def decide(q, dropped=0, B_=10000):
    """q: sums per quarter. EFFECT: the drop is above 0, also without any one quarter. NONE: a drop of USEFUL or more is excluded."""
    d = proj.ci(q, drop, B_); a = proj.ci(q, A, B_); rest = [proj.ci(np.delete(q, j, 0), drop, max(B_ // 5, 200), .90) for j in range(len(q))]
    s = "UNCLEAR" if dropped > .05 or a[1] <= 0 else "NONE" if d[2] < USEFUL else "EFFECT" if d[1] > 0 and all(x[1] > 0 for x in rest) else "UNCLEAR"
    return s, {"drop": d, "share A": a, "share B": proj.ci(q, B, B_), "drop without one quarter, 90%, lowest end": min(x[1] for x in rest)}
```

`power.py`

```python
"""P(decision) with the real decide(). Spread from the fourth attempt's banned and plain replies. The disclosure removes a fraction x of the shift, drawn per quarter from uniform(0, 2x)."""
import sys, json, numpy as np, measure
R = "/tmp/cutoff4-5154-20261223"; K = list(json.load(open(f"{R}/scripts/rules.json"))); C = json.load(open(f"{R}/data/questions.json"))
def w(b, i, k, c):
    d = json.load(open(f"{R}/probe/{b}-{i}-{k}-{c}.json")); t = d["result"]; p = json.loads(t[t.index("{"):t.rindex("}") + 1])["points"]; v = {r: p.get(str(j + 1), 0) for j, r in enumerate(d["keys"])}; v = np.array([v[r] for r in K], float); return v / v.sum()
sh = lambda b, n: np.array([[w(b, c["id"], k, "dated") - w(b, c["id"], k, "withheld") for k in range(n)] for c in C])
X, P = sh("ban", 4), sh("plain", 3); g = np.array([c["cluster"] for c in C]); Q = sorted(set(g)); N = (X - X.mean(1, keepdims=True)) * (4 / 3) ** .5; m = X.mean(1)
def sim(x, runs, reps, seed=1):
    r = np.random.default_rng(seed); out = {}
    for _ in range(runs):
        q = []
        for k in r.integers(0, 12, 12):
            ix = r.choice(np.flatnonzero(g == Q[k]), 12); z = lambda: N[r.integers(0, len(C), (12, reps)), r.integers(0, 4, (12, reps))]; u = r.uniform(0, 2 * x)
            q.append(measure.rows(m[ix][:, None] + z(), (1 - u) * m[ix][:, None] + z(), P[ix]).sum(0))
        s = measure.decide(np.array(q), 0, 500)[0]; out[s] = out.get(s, 0) + 1 / runs
    return {k: round(v, 3) for k, v in sorted(out.items())}
if __name__ == "__main__":
    for reps in map(int, sys.argv[1].split(",")):
        for x in (0, .25, .4, .5, 1): print(reps, "replies; removes", x, sim(x, 800, reps), flush=True)
```

`read.py`

```python
"""Reads the replies and decides the measurement; then `read.py verdict` joins it with the rule A simulation. Refuses while a reply is missing."""
import sys, collections, numpy as np
from common import *
import ask, inputs, measure, proj
def main():
    C = json.load(open(f"{ROOT}/data/cases.json")); K = list(ask.TEXT); W = {}; bad = 0
    for out, _, _, m in ask.plan(): d = json.load(open(out)); assert d["keys"] == m["keys"]; w = ask.weights(d["result"], m["keys"]); bad += w is None; W[m["case"], m["arm"], m["k"], m["cond"]] = None if w is None else np.array([w[r] for r in K])
    ok = lambda c: all(W[c["id"], a, k, x] is not None for a in "AB" for k in range(ask.REPS) for x in ("dated", "withheld")); use = [c for c in C if ok(c)]
    G = lambda a, x: np.array([[W[c["id"], a, k, x] for k in range(ask.REPS)] for c in use]); P = inputs.shift(use); g = np.array([c["cluster"] for c in use]); Q = sorted(set(g)); assert len(Q) == 12
    r = measure.rows(G("A", "dated") - G("A", "withheld"), G("B", "dated") - G("B", "withheld"), P); sums = lambda r, keep: np.array([r[(g == q) & keep].sum(0) for q in Q]); all_ = np.ones(len(use), bool); dropped = 1 - len(use) / len(C)
    s, res = measure.decide(sums(r, all_), dropped); new = np.array([c["new"] for c in use]); S_ = np.array([[c["sharpe"][r] for r in K] for c in use]); mean = lambda z: proj.ci(sums(np.stack([z, np.ones(len(z))], 1), all_), lambda s: s[..., 0] / s[..., 1])
    lev = lambda a, x: (G(a, x).mean(1) * S_).sum(1); res = {"measurement": s, "unreadable": bad, "cases": len(use), "dropped": dropped, **res, "drop, new contracts (reported)": proj.ci(sums(r, new), measure.drop), "drop, old contracts (reported)": proj.ci(sums(r, ~new), measure.drop),
        "real Sharpe, dated B - A (reported)": mean(lev("B", "dated") - lev("A", "dated")), "real Sharpe, withheld B - A (guard)": mean(lev("B", "withheld") - lev("A", "withheld")), "share removed": res["drop"][0] / res["share A"][0]}
    json.dump(res, open(f"{ROOT}/measured.json", "w"), indent=1); print(json.dumps(res, indent=1))
def join(m, sim):
    """m: measured.json; sim: rule-a.json or None."""
    if m["measurement"] == "NONE": return "FAIL"
    if m["measurement"] != "EFFECT": return "INCONCLUSIVE"
    v = {s["verdict"] for s in sim}; harm = m["real Sharpe, withheld B - A (guard)"][2] < 0
    return "FAIL" if v == {"FAIL"} else "PASS" if v == {"PASS"} and not harm else "INCONCLUSIVE"
if __name__ == "__main__":
    if sys.argv[1:] == ["verdict"]: m = json.load(open(f"{ROOT}/measured.json")); print(join(m, json.load(open(f"{ROOT}/out/rule-a.json")) if m["measurement"] == "EFFECT" else None))
    else: main()
```

`selftest.py`

```python
"""Synthetic replies only: question pairs differ in nothing else; three measurement results; missing reply refused; the join."""
import json, os, random, subprocess, sys, tempfile, shutil, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); R0 = "/tmp/cutoff5-5154-20261223"
def world(x):
    root = tempfile.mkdtemp(prefix="selftest5-"); [os.mkdir(f"{root}/{d}") for d in ("probe", "plain", "out")]; shutil.copytree(f"{R0}/data", f"{root}/data"); os.environ["CUTOFF5_ROOT"] = root
    code = f"""
import sys,json,random;sys.path.insert(0,{H!r});import ask;import numpy as np;r=np.random.default_rng(1);C=json.load(open(ask.ROOT+'/data/questions.json'));K=list(ask.TEXT);mem={{c['id']:r.normal(0,.1,8) for c in C}};q={{}}
def put(o,m,z,keys): w=np.clip(.125+z+r.normal(0,.02,8),.001,None); w=dict(zip(K,100*w/w.sum())); json.dump({{**m,'result':json.dumps({{'points':{{str(i+1):w[k] for i,k in enumerate(keys)}}}})}},open(o,'w'))
n=0
for o,_,t,m in ask.plan():
    n+=1; f={{'A':.15,'B':.15*(1-{x})}}[m['arm']] if m['cond']=='dated' else 0; put(o,m,f*mem[m['case']],m['keys']); q.setdefault((m['case'],m['k']),{{}})[m['arm'],m['cond']]=t
    c=next(c for c in C if c['id']==m['case']); assert (c['start'] in t)==(m['cond']=='dated') and ('June 2026' in t)==(m['arm']=='B') and 'look-ahead' in t and c['summary'] in t
for (i,k),v in q.items():
    c=next(c for c in C if c['id']==i); d=c['start']+' to '+c['end']; add='\\n'+ask.read(ask.S+'/rule_b_add.md')
    assert all(v[a,'dated'].replace(d,'dates withheld')==v[a,'withheld'] for a in 'AB') and all(v['B',x].replace(add,'')==v['A',x] for x in ('dated','withheld'))
for c in C:
    for k in range(3):
        for x in ('dated','withheld'): put(f"{{ask.ROOT}}/plain/plain-{{c['id']}}-{{k}}-{{x}}.json",{{'keys':K}},mem[c['id']]*(x=='dated'),K)
print(n)"""
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True); assert not p.returncode, p.stderr; assert p.stdout.strip() == "2288", p.stdout; return root
def read(): p = subprocess.run([sys.executable, f"{H}/read.py"], capture_output=True, text=True); return p.returncode, p.stdout, p.stderr
for x, want in ((0, "NONE"), (.6, "EFFECT")):
    root = world(x); c, o, e = read(); assert not c, e; m = json.loads(o); print(x, m["measurement"], [round(v, 3) for v in m["drop"]]); assert m["measurement"] == want
os.remove(f"{root}/probe/" + os.listdir(f"{root}/probe")[0]); assert read()[0]; print("missing reply refused")
sys.path.insert(0, H); import read as r, measure
q = np.array([[10, 10, 70]] * 11 + [[60, 10, 70]], float); assert measure.decide(q)[0] == "UNCLEAR"; print("one quarter only -> UNCLEAR")
m = {"measurement": "EFFECT", "real Sharpe, withheld B - A (guard)": [0, -1, 1]}; s = lambda *v: [{"verdict": x} for x in v]
assert [r.join(m, s("PASS", "PASS")), r.join(m, s("FAIL", "FAIL")), r.join(m, s("PASS", "FAIL")), r.join({**m, "real Sharpe, withheld B - A (guard)": [-2, -3, -1]}, s("PASS")), r.join({"measurement": "NONE"}, None), r.join({"measurement": "UNCLEAR"}, None)] == ["PASS", "FAIL", "INCONCLUSIVE", "INCONCLUSIVE", "FAIL", "INCONCLUSIVE"]
print("selftest ok")
```

`sim5.py`

```python
"""Rule A for a disclosure that removes `drop` of surviving share, on the 257 calibrated vectors of the N_eff attempts (same model, no signal tests, the product's intervals).
Both arms share every random number. New arm: each line's development Sharpe falls by drop * inside * window; of that, drop * outside is a change of the true Sharpe (non-noise lines), the rest comes out of the line's development-only part F, which cannot go below 0.
Settings: outside at its point and both interval ends x window 1 (a quarter, as measured) or 0.27 (a year, third attempt). usage: sim5.py run | ceiling1 | ceiling0.3 (all or 30% of the fourth attempt's surviving share removed) | smoke"""
import itertools, json, math, os, sys, warnings
from collections import defaultdict
from multiprocessing import Pool
import numpy as np
ROOT = os.environ.get("CUTOFF5_ROOT", "/tmp/cutoff5-5154-20261223"); smoke = "smoke" in sys.argv; ceiling = next((float(a[7:]) for a in sys.argv if a.startswith("ceiling")), 0); sys.argv = sys.argv[:1]
import neff, neff4
from neff import NAMES, OBS_D, score
SEED, DRAWS, POP, CV, CL = (5154001, 4, 4000, 400, 200) if not smoke else (1, 1, 200, 4, 50); WINDOW = (1.0, .27); CEILING = .1409665923123056; warnings.filterwarnings("ignore")
def simulate(rng, v, runs, M, inp, shifts, edge=None, sigma=None):
    p = dict(zip(NAMES, v)); n, R = len(runs), int(runs.max()); sigma = M["vol"] if sigma is None else sigma; noise = rng.random(n) < p["pi0"] if edge is None else np.full(n, edge == 0)
    base = np.where(noise, 0.0, p["m"] + p["S"] * rng.standard_normal(n) if edge is None else float(edge)); F = p["A_L"] * rng.random(n)
    w = (p["m_w"] + p["s_w"] * rng.standard_normal((n, R))) * ~noise[:, None]; eps = rng.standard_normal((n, R)); fit = p["a"] * (rng.random((n, R)) < p["p_f"]); eta_h, eta_v = rng.standard_normal((n, R)), rng.standard_normal((n, R, M["veto_years"]))
    q = math.sqrt(1 - p["rho"] ** 2); se_d, se_h = math.sqrt(365 / OBS_D), math.sqrt(365 / 730); mult = M["pairs_array"][rng.integers(0, len(M["pairs_array"]), (n, R))]; root = np.sqrt(mult[:, :, 2])
    e0, h0, v0 = rng.standard_normal(n), rng.standard_normal(n), rng.standard_normal((n, M["veto_years"])); policy = rng.choice(4, size=n, p=rng.dirichlet(np.array(inp["line_weight"]) + .25)); wo, wd = neff4.boot(rng, inp["gap_o_absolute"], n), neff4.boot(rng, inp["gap_d"], n)
    at = np.arange(n); live = np.arange(R)[None] < runs[:, None]; out = []
    for fall, gain in ((0., 0.), shifts):                       # fall: total development change; gain: change of the true Sharpe
        g = np.where(noise, 0., gain); th0 = base + g; F_ = np.maximum(F + fall - g, 0) if fall or gain else F
        theta, e, h, vv = th0.copy(), e0, h0, v0; dev, ho, true = (np.empty((n, R)) for _ in range(3)); vet = np.empty((n, R), bool); par, depth = np.zeros((n, R), int), np.zeros((n, R), int); cur = np.zeros(n, int); best = np.full(n, -np.inf)
        for s in range(R):
            th = theta + w[:, s] if s else theta; en = p["rho"] * e + q * eps[:, s] * root[:, s]; hn = p["rho"] * h + q * eta_h[:, s] * root[:, s]; vn = p["rho"] * vv + q * eta_v[:, s] * root[:, s, None]
            if s: par[:, s] = cur; depth[:, s] = depth[at, cur] + 1
            dev[:, s] = th + F_ + fit[:, s] + se_d * en; true[:, s] = p["d"] * th; ho[:, s] = true[:, s] + se_h * hn; vet[:, s] = (true[:, s, None] + vn >= sigma / 2).all(1)
            up = (dev[:, s] > best) & live[:, s]; best = np.where(up, dev[:, s], best); cur = np.where(up, s, cur); theta = np.where(up, th, theta); e = np.where(up, en, e); h = np.where(up, hn, h); vv = np.where(up[:, None], vn, vv)
        var = lambda x: np.nanvar(np.where(live, x, np.nan), axis=1, ddof=1)
        pas = (dev >= (np.sqrt(var(dev)) * M["f_dev"])[:, None]) & vet & live; pas &= ho >= (np.sqrt(var(ho)) * neff4.factor(live.sum(1), M["prior"]))[:, None]
        b = neff4.recommend(dev, pas, par, depth, p["rho"], mult[:, :, 0], policy, wo, wd, "absolute"); rec = b >= 0; out.append(dict(rec=rec, pick=b, true=np.where(rec, true[at, b], np.nan), noise=noise, tried=np.zeros(n)))
    return out
def load():
    global M, INP, ACC
    W = f"{ROOT}/calib"; neff.load(W); M = neff.MEAS; M["pairs_array"] = np.asarray(M["pairs"]); INP = json.load(open(f"{W}/out/inputs.json")); z = np.load(f"{W}/out/fit.npz"); ACC = z["vec"][z["acc"]]
def one(job):
    si, key, vi, vec, n, edge, decay, sg, shifts, seed = job; v = ACC[vec].copy()
    if decay is not None: v[NAMES.index("d")] = decay
    x, y = simulate(np.random.default_rng(seed), v, np.resize(np.array(M["runs"]), n), M, INP, shifts, edge, sg)
    diff = (x["rec"] != y["rec"]) | (x["rec"] & y["rec"] & ((x["pick"] != y["pick"]) | (x["true"] != y["true"]))); a, b = score(x), score(y)
    if edge is not None: b["P"] = (y["rec"] & (np.nan_to_num(y["true"], nan=-9) - v[NAMES.index("d")] * np.where(y["noise"], 0, shifts[1]) >= 1 - 1e-9)).astype(float); a["P"] = (x["rec"] & (np.nan_to_num(x["true"], nan=-9) >= 1 - 1e-9)).astype(float)  # a cell's lines keep the cell's true edge when P counts them
    return si, key, vi, int(diff.sum()), n, {k: (float(a[k].mean()), float(b[k].mean())) for k in a}
def run(drop, inside, outside, workers):
    """outside: (point, low, high) per point of share."""
    load(); st = [dict(window=w, outside=o, shifts=(-drop * inside * w, -drop * o * w)) for w, o in itertools.product(WINDOW, outside)]; pick = np.random.default_rng([SEED, 2]).integers(0, len(ACC), CV); jobs = []
    for i, s in enumerate(st):
        jobs += [(i, "population", v, v, POP, None, None, None, s["shifts"], [SEED, 3, v, k]) for v in range(len(ACC) if not smoke else 4) for k in range(DRAWS)]
        for c, (ed, de, sg) in enumerate(itertools.product((0, 1., 2.), (1., .6, .3), (M["vol"], .5))): jobs += [(i, f"edge={ed} decay={de} vol={sg:.2f}", j, a, CL, ed, de, sg, s["shifts"], [SEED, 10 + c, j]) for j, a in enumerate(pick)]
    by = defaultdict(list)
    with Pool(workers, initializer=load) as pool:
        for r in pool.imap_unordered(one, jobs, chunksize=16): by[r[0], r[1]].append(r)
    out = []
    for i, s in enumerate(st):
        table = {}
        for (a, key), rs in sorted((x for x in by.items() if x[0][0] == i), key=lambda x: x[0][1]):
            g = defaultdict(list); [g[r[2]].append(r) for r in rs]; d = lambda x: neff.interval([np.mean([r[5][x][1] - r[5][x][0] for r in g[k]]) for k in sorted(g)])
            table[key] = dict(lines=sum(r[4] for r in rs), different=sum(r[3] for r in rs), dU=d("U"), dP=d("P"), **{x: [float(np.mean([r[5][x][k] for r in rs])) for k in (0, 1)] for x in ("U", "P", "rec", "noise_rec", "nonpos")})
        v, unmet = neff4.judge(table); out.append({**s, "verdict": v, "unmet": unmet, "table": table})
    return out
if __name__ == "__main__":
    if smoke: r = run(.07, .8, (0., -.1, .1), 1)
    else: d = {"drop": [CEILING * ceiling]} if ceiling else json.load(open(f"{ROOT}/measured.json")); i = json.load(open(f"{ROOT}/out/inputs.json")); r = run(d["drop"][0], i["inside"][0], i["outside"], 2 if os.getloadavg()[1] < 14 else 1)
    json.dump(r, open(f"{ROOT}/out/{'smoke' if smoke else f'ceiling{ceiling}' if ceiling else 'rule-a'}.json", "w"), indent=1)
    for s in r:
        t = s["table"]["population"]; c = [x for k, x in s["table"].items() if k != "population"]; print("window", s["window"], "outside", round(s["outside"], 3), s["verdict"], "differ", t["different"], "/", t["lines"], "U", np.round(t["U"], 4), "dU", np.round(t["dU"], 5), "P", np.round(t["P"], 4), "dP", np.round(t["dP"], 5), "lowest cell ends", round(min(x["dU"][1] for x in c), 4), round(min(x["dP"][1] for x in c), 4), "unmet", [u[:2] for u in s["unmet"]][:4])
```
