# 紧缩夏普关线门槛能不能回头检验：先算样本量（2026-12-25）

状态：**预注册，还没有读任何判定**。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"2026-12-20 门槛回头检验"和"§9A"两行。规则 A 只引用 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)，不复述。任何结果都不改门槛、技能、产品代码、账本结构：改门槛要所有者明确授权。

所有者 2026-12-25：「完成的会话就清理并归档 继续派发新实验 或者重拾老实验」

## 1. 比较的是什么

| | 旧规则（`9a043dc3d`，#5677 之前） | 新规则（现行 `report/closing_rule.py`） |
|---|---|---|
| 门槛从哪来 | 用户给每条线的目标 `line_target`；v0.4–v0.8 的 14 条线都是回撤 ≤ 15%、年化 ≥ 20% | 产品常量，第 15–17 行：开发期 0.5、留出期 0.5、否决年 0 |
| 否决年 | 每个完整年回撤 ≤ 目标，且各年年化的**中位数** ≥ 目标（旧 `report/history.py` 第 288–290 行） | **每个**完整年年化 ≥ 0（`veto_year`）；回撤不判 |
| 留出期 | 年化 ≥ 目标且回撤 ≤ 目标（旧第 241–242 行 `_passes`） | 紧缩夏普 ≥ 0.5，试验数 = 参与者 + 看过这段留出期的此前试验（`holdout`） |
| 开发期 | 关线时不判；技能用两个目标提示可以关线 | 关线时不判；`research status` 给出 `development_passes`，技能据此提示 |

- **什么时候能关**：两条规则都不决定，由用户结束。能不同的只是提示何时出现：旧 = 每个开发年年化 ≥ 20% 且回撤 ≤ 15%；新 = 过开发期门槛且每个完整开发年 ≥ 0。
- **推荐哪个**：两条规则都没有自动推荐，推荐是 Agent 的判断。规则只决定关线后哪些候选没被否掉（Live 准入读它）。为了数"推荐是否不同"，本文取：通过者里开发期夏普最高的（主读数）；最后一次运行的（另报）。
- **能不同的地方**：回撤 > 15% 或年化 < 20% 但夏普够高的（新过、旧不过）；某个否决年小亏但中位数够高的（旧过、新不过）；试验很多、留出期夏普不够高但年化 ≥ 20% 的（旧过、新不过）。

## 2. 写本文时已经知道的

- **已关的线是 9 条，不是任务里写的 15 条**（14 是 v0.4–v0.8 开过的线数）：v0.4 三条、v0.5 三条、v0.8 两条、main 一条（公开副本，`structure.sh`）。v0.6、v0.7 共 3 条线从未关。v0.8 另有 3 条、main 另有 3 条开着。
- 新规则重读前 8 条的判定已经公布过（[closing-holdout-first](closing-holdout-first-20261224.zh.md) 第 6 节）：377 个候选里只有 1 个通过，在 `pa-sweep-reclaim`；留出期没过 359 个，判不出 16 个。
- 旧规则：v0.4、v0.5 开发期达标的 141 个候选没有一个留出期达标（[规则设计](sharpe-closing-rule-20261220.zh.md)第 1 节）。
- 所以本文预先知道分歧大约是 1 条线。**没有看过**：旧规则在 v0.8、main 上的判定；main 那条线在新规则下的判定；两条规则按候选交叉的数字；任何前向段读数。
- 脚本为查报错整体跑过一次，判定输出直接丢弃，没有看。

## 3. 目标、δ、单位

- **U、P、δ** 照规则 A：U = 推荐则计（真实样本外夏普 − 0.5），否则 0；P = 推荐了真实夏普 ≥ 1 的候选；δ = 0.02。差值 = 新 − 旧。
- **单位是线**，按想法家族聚类（家族照[线内随机检查](within-line-assignment-check-20261225.zh.md)第 2 节；main 的 `pa-intraday-session-momentum` 归"时间序列的突破与趋势"）。两条规则推荐相同的线差值恒为 0，所以有效样本是**分歧的线**。
- **留出期不能当结果。** 两条规则都拿它当门槛，按它筛过的候选再用它打分，偏向筛夏普更严的那条规则。否决年同理。两条规则都没有读的只有**前向段**（2026-10-01 起）。
- 通过者的留出期读数照任务列出，只作为门槛的输入，不算两条规则的差。
- 前向段已存 48–82 天，年化夏普的标准误约 √(365/天数) = 2.1–2.8。更长的前向要等时间过去并另行回放，不在本文内。

## 4. 设计

**直接判分歧的线**，不用校准模拟当判据：

- 按历史校准的模拟在 14 条线上分不出 0.02 和 0：加历史区间后，真有 0.02 时通过率 0.040，没有时 0.027（[模拟](rule-a-false-pass-simulation-20261225.zh.md)第 9 节；复核说明这不是可外推的误判率）。
- 关线规则的三臂模拟，两种结构都没校准成功（[2026-12-19](dsr-closing-gate-experiment-20261219.zh.md)）。后来校准成功的模型没有回撤，否决年只有年化 ≥ 波动/2 的近似，表达不了旧规则。
- 它能做的是排除大的损失和定样本量，不能支持"新规则更好"。所以本文不再造第三种。

**判据**：线等权，差值按家族求和的双侧 95% t 区间；ΔU 整体 > 0，ΔP 估计 ≥ 0 且下端 ≥ −0.02。另外要求至少 **6 个家族**有分歧：少于 6 个时，即使每个都偏向同一边，符号检验也到不了双侧 0.05（2 × 2⁻⁵ = 0.0625）。

## 5. 功效（`power.py`，只用假设，没有读账本）

- q = 分歧线的比例；e = 分歧线上的平均差值；ΔU = q·e。
- **e**：所有者没有给过数。设计文件只说新留出期门槛"和现行 20/15 的严格程度相近"，所以大的 e 没有依据。取 0.25、0.5、1.0：分别相当于新规则多推荐的候选真实夏普 0.75、1.0、1.5，而旧规则在这些线上不推荐。**主设定 0.5**。
- 真实差值在线间的标准差 0.56（已公布的 11 条线推荐者留出期夏普的离散度，含噪声，偏保守），一半由家族共享；每 9 条线 7 个家族；另加前向段测量误差。4,000 次。没算条款 P 和格子，所以是上限。

达到 80% 功效要关多少条线（网格取整；"—" = 2,880 条也不够）：

| 前向长度 | q | e = 0.25 | e = 0.5 | e = 1.0 |
|---|---|---|---|---|
| 0.2 年（现有） | 0.11 | — | 1,920 | 480 |
| | 0.33 | 2,880 | 720 | 180 |
| | 0.5 | 1,440 | 360 | 90 |
| 1 年 | 0.11 | 1,920 | 480 | 180 |
| | 0.33 | 720 | 180 | 45 |
| | 0.5 | 360 | 90 | 30 |
| 2 年 | 0.11 | 1,440 | 360 | 120 |
| | 0.33 | 360 | 120 | 45 |
| | 0.5 | 240 | 90 | 30 |

- 9 条线时，表里每一格的功效都 ≤ 0.074；60 条线、q = 0.11、e = 0.5、前向 1 年时是 0.09。
- **共用时段**：所有线的前向段是同一段行情。若它给分歧线一个共同的冲击（标准差 0.2），没有效果时的误判在 60 / 240 / 960 条线上是 0.02 / 0.06 / 0.16（q = 0.11）和 0.06 / 0.15 / 0.27（q = 0.33）：**线越多误判越高**，加线解决不了，只有等更多不同的时段。

## 6. 停止规则（事先定）

数完分歧之后，**同时**满足才读前向段并比较：

1. 分歧的线至少属于 6 个家族（主读数的分歧）；
2. 用数出来的 q（分歧线 / 已关线）、现有线数、现有前向长度 0.2 年、e = 0.5，功效 ≥ 0.80，不四舍五入。

任一不满足 → **INCONCLUSIVE，运行前停止**：不导出前向段，不算两条规则的结果之差。

停止时报告：q 及其 Jeffreys 95% 区间；在数出的 q 和区间两端，e = 0.5 与 1.0、前向 1 年时要关多少条线；按每月 3 条（最近 30 天）和 7.3 条（2026-11-18 至 12-25，37 天 9 条）各要多久。**写进 #5352 的条件**取 q 的点估计、e = 0.5、前向 1 年；q = 0 时取区间上端（最乐观）。

旧线只用来估 q。它们是在 20/15 之下研究出来的，新线在新门槛之下；另报只数新门槛下开的线时要多少。

## 7. 计数怎么做

- 每条规则用**自己的代码**判：旧树 `9a043dc3d` 和当前树的 `report.history._cell`、`_summary`（新规则另加 `_discount`）。旧目标一律 0.15、0.20，main 没有目标表也用它。
- 参与者 = 第一个历史试验之前有通过的研究运行的源码。读数只用已存的；缺的、无效的照产品的三值逻辑记"判不出"，**不补跑**。
- 与产品的已知差别：此前试验数没有剔除复现和未启动的运行，所以偏多、新门槛略偏严；对照是否复现按整体指纹哈希比，不一致只报告；否决年不扣声明的预热；不重判经济证据；平台不查。
- **核对**：新规则在前 8 条线上应得到第 2 节已公布的数（44、37、28、34、83、62、72、17 个参与者，1 个通过）。对不上先查原因，再写结果。
- 候选层面的交叉表、只看否决年、只看留出期、加上开发期门槛、提示最早出现的位置：都只报告。

## 8. 预测

分歧 1–2 条线，功效 < 0.01，INCONCLUSIVE，运行前停止；要关的线在几百条，按现在的速度是数年。

## 9. 数据与脚本

只读公开 DoltHub `vincent/trade-research` 的浅克隆（不带凭据），v0.4 `rah0i0u9…`、v0.5 `fdui41v1…`、v0.8 `331e8m01…`、main `hvct4f4q…`。工作目录 `/tmp/gate-recheck-5352-20261225/`，2 个进程。脚本若报错只修到能按本文运行，逐条记下。

| 文件 | sha256 |
|---|---|
| `structure.sh` | `a0f444e64fa2eceb54cdb8ebcf353a15637ae3a9f57a79b3390f4e856c3adcc8` |
| `export.sh` | `ccd71996beb4c24c4fa1d0e44eca218933e681cc039456abd459642f3e8104a5` |
| `gates.py` | `bcdb1a857144de63309b64bfa9e52ec079b045e44206812d92296d5dfa20459f` |
| `count.py` | `856dd124defe056d32c52ee2fba8755f376b75b9f53d775fc077ccc60e7f8812` |
| `run.sh` | `2c0cbd5a2bf08249c2503652ca6343137303d6d8c85feb9663a7a66107eb78f5` |
| `power.py` | `4483834bd7e22dca14973b51b77522c96226ba40d4f3f862099c2ecf34a16501` |

<details>
<summary><code>structure.sh</code></summary>

```sh
#!/bin/bash
# structure only (no return, no reading): $1 branch
b=$1; W=/tmp/gate-recheck-5352-20261225
q(){ echo "## $b $1"; curl -sS -G "https://www.dolthub.com/api/v1alpha1/vincent/trade-research/$b" --data-urlencode "q=$2" | jq -r 'if .query_execution_status=="Success" then (.rows[]|[.[]]|map(tostring)|join(" | ")) else .query_execution_message[0:200] end'; }
q lines "select l.line_id,l.name,l.dev_start,l.dev_end,l.created_at,c.created_at closed from research_line l left join line_close c on c.line_id=l.line_id order by 1"
q targets "select * from line_target"
q segments "select t.line_id,t.trade_start,t.trade_end,r.status,count(*) n, count(distinct t.source_sha256) src from trial t left join run r on r.trial_id=t.trial_id where t.purpose='history' group by 1,2,3,4 order by 1,2,3,4"
```

</details>

<details>
<summary><code>export.sh</code></summary>

```sh
#!/bin/bash
# read-only SELECTs of the closed lines from one branch copy; the forward segment (from 2026-10-01) is never exported. $1 branch
set -e; W=/tmp/gate-recheck-5352-20261225; export DOLT_ROOT_PATH=$W/doltroot; cd $W/ledger/$1; G=$1
q(){ dolt sql -r csv -q "$2" > $W/csv/$G.$1.csv; }
SYM=symbol; dolt sql -r csv -q "select column_name from information_schema.columns where table_name='trial_instrument'" 2>/dev/null | grep -q instrument_id && SYM=instrument_id
NF="NOT (t.purpose='history' AND t.trade_start>='2026-10-01')"
q lines "SELECT l.line_id,l.name,l.dev_start,l.dev_end,c.created_at closed_at FROM research_line l JOIN line_close c ON c.line_id=l.line_id ORDER BY 1"
q trials "SELECT t.trial_id,t.purpose,t.source_sha256,t.line_id,t.input_start,t.trade_start,t.trade_end,r.status,r.failure_reasons,MD5(r.fingerprints) prints FROM trial t LEFT JOIN run r ON r.trial_id=t.trial_id WHERE $NF ORDER BY 1"
q instruments "SELECT trial_id,$SYM i FROM trial_instrument"
RD=run_reading; dolt sql -r csv -q "show tables" | grep -q run_reading || RD=run
q mdd "SELECT rr.trial_id,JSON_EXTRACT(rr.report,'\$.drawdown.mark_max_drawdown.value') mdd FROM $RD rr JOIN trial t ON t.trial_id=rr.trial_id WHERE t.line_id IS NOT NULL AND $NF"
q ret "SELECT rt.trial_id,rt.ts_event_ns ts,rt.native_return r FROM run_return rt JOIN trial t ON t.trial_id=rt.trial_id JOIN run r ON r.trial_id=t.trial_id WHERE r.status='passed' AND t.purpose IN ('research','history') AND $NF ORDER BY 1,2"
q cand "SELECT source_sha256,strategy_id,revision FROM candidate"
q rec "SELECT judgment_id,line_id,LEFT(body,400) body FROM judgment WHERE kind='recommendation' ORDER BY 1"
```

</details>

<details>
<summary><code>gates.py</code></summary>

```python
"""Verdicts of one closing rule on every candidate of the closed lines, by that rule's own code. usage: PYTHONPATH=TREE python gates.py old|new"""
import csv, json, math, statistics, sys, inspect
from datetime import datetime, time, timedelta
from pathlib import Path
from report import history, measures, correlation
W = Path("/tmp/gate-recheck-5352-20261225"); which = sys.argv[1]; csv.field_size_limit(1 << 30)
rows = lambda b, n: list(csv.DictReader(open(W / f"csv/{b}.{n}.csv")))
dt = lambda s: datetime.fromisoformat(s[:19]); ns = lambda d: int((d - datetime(1970, 1, 1)).total_seconds()) * 10 ** 9
T = {"annual_return": .20, "max_drawdown": .15}; out = {}
def growth(v): return math.prod(1 + x for x in v)
for b in sys.argv[2:]:
    trials = {}
    for t in rows(b, "trials"):
        t = {**t, "trial_id": int(t["trial_id"]), "status": t["status"] or None, "failure_reasons": t["failure_reasons"] or None, **{k: dt(t[k]) for k in ("input_start", "trade_start", "trade_end")}}; trials[t["trial_id"]] = t
    ins = {}
    for r in rows(b, "instruments"): ins.setdefault(int(r["trial_id"]), set()).add(r["i"])
    mdd = {int(r["trial_id"]): float(r["mdd"]) for r in rows(b, "mdd") if r["mdd"] not in ("", "null")}
    ret = {}
    for r in rows(b, "ret"): ret.setdefault(int(r["trial_id"]), []).append((int(r["ts"]), float(r["r"])))
    win = lambda i: [v for ts, v in ret.get(i, []) if ns(trials[i]["trade_start"]) <= ts < ns(trials[i]["trade_end"])]
    def read(i):
        v = win(i); m = {"annual_return": measures.annual_return(growth(v), len(v)) if v else None, "mark_max_drawdown": mdd.get(i), "worst_day_return": min(v, default=None), "sharpe_365": measures.sharpe_365(v)}
        return {"measures": m, "null_reasons": {}} if which == "new" else m
    names = {r["source_sha256"]: f"{r['strategy_id']}@{r['revision']}" for r in rows(b, "cand")}
    for line in rows(b, "lines"):
        lid, ds, de = line["line_id"], dt(line["dev_start"]), dt(line["dev_end"]); held = datetime(de.year + 2, de.month, de.day)
        own = [t for t in trials.values() if t["line_id"] == lid]; hist = [t for t in own if t["purpose"] == "history"]; first = min(t["trial_id"] for t in hist)
        research = [t for t in own if t["purpose"] == "research" and t["status"] == "passed" and t["trial_id"] < first]
        part = {}
        for t in research: part[t["source_sha256"]] = t["trial_id"]
        mine = set().union(*(ins.get(t["trial_id"], set()) for t in own if t["purpose"] == "research"))
        over = lambda s, e: [t for t in trials.values() if t["trade_start"] < e and s < t["trade_end"] and ins.get(t["trial_id"], set()) & mine]
        prior = len([t for t in over(de, held) if not (t["line_id"] == lid and t["purpose"] == "history")])
        devs = [t for t in over(ds, de) if t["purpose"] == "research"]; ser = {t["trial_id"]: {ts: v for ts, v in ret.get(t["trial_id"], []) if ns(t["trade_start"]) <= ts < ns(t["trade_end"])} for t in devs if t["status"] == "passed"}
        daily = {i: s / math.sqrt(365) for i, x in ser.items() if x and (s := measures.sharpe_365(list(x.values()))) is not None}
        sq = correlation.mean_squared_correlation([ser[i] for i in daily]); eff = correlation.effective_trials(sq, len(devs)); dvar = statistics.variance(daily.values())
        kind = lambda r: history._kind(r, ds, de, held); seg = {}; cells = {}
        for sha in part:
            seg[sha] = history._latest([{**t, "image_ref": None} for t in hist if t["source_sha256"] == sha], kind)
            cells[sha] = [history._cell(r, kind(r), {r["trial_id"]: read(r["trial_id"])}, held) for r in seg[sha]]
        hold = {s: next((c["trial_id"] for c in cells[s] if c["kind"] == "holdout" and c["status"] == "passed" and not c["short"] and not c.get("cut")), None) for s in part}
        planned = {c["label"]: True for s in part for c in cells[s] if c["kind"] == "veto"}; res = []
        if which == "new": dsr, disc = history._discount(hold, {i: win(i) for i in hold.values() if i}, prior)
        else: disc = None
        for sha, run in part.items():
            ctl = next((r for r in seg[sha] if kind(r) == "control"), None); repro = None if ctl is None or ctl["status"] is None else ctl["prints"] == trials[run]["prints"]
            has = ctl is not None and ctl["status"] is not None
            s = history._summary(cells[sha], dsr[sha], has, planned) if which == "new" else history._summary(cells[sha], T, has, planned)
            v = win(run); m = read(run); m = m.get("measures", m); yrs = []; a = ds
            while a < de:
                z = min(datetime(a.year + 1, a.month, a.day), de); y = [x for ts, x in ret[run] if ns(a) <= ts < ns(z)]
                if (z - a).days >= 365: yrs.append(growth(y) - 1)
                a = z
            d = measures.deflated_sharpe(v, eff, dvar); key = "passes" if which == "new" else "meets_targets"
            dev = (d is not None and d >= .5) if which == "new" else (m["annual_return"] >= .2 and m["mark_max_drawdown"] is not None and m["mark_max_drawdown"] <= .15)
            hint = dev and (min(yrs, default=m["annual_return"]) >= (0 if which == "new" else .2))
            res.append(dict(candidate=names[sha], run=run, reproduces=repro, verdict=s[key], judged_on=s["judged_on"], missing=s["missing"], veto=s["veto"][key], holdout=s["holdout"][key], dev=bool(dev), hint=bool(hint), dev_sharpe=m["sharpe_365"],
                gate={k: s["holdout"].get(k) for k in ("annual_return", "mark_max_drawdown", "deflated_sharpe_with_prior_trials")}, hold_sharpe=measures.sharpe_365(win(hold[sha])) if hold[sha] else None, veto_read={k: s["veto"].get(k) for k in ("whole_years", "worst_annual_return", "median_annual_return", "worst_mark_max_drawdown")}))
        out[f"{b}/{line['name']}"] = dict(closed=line["closed_at"], participants=len(part), research_runs=len([t for t in own if t["purpose"] == "research"]), prior=prior, effective=eff, dev_variance=dvar, discount=disc, rows=res)
json.dump(out, open(W / f"out/gates.{which}.json", "w"), indent=1); print(which, "written", len(out), "lines")
```

</details>

<details>
<summary><code>count.py</code></summary>

```python
"""Counts where the two rules differ. Prints counts and the gates' own readings of candidates that pass; no difference of outcomes between the rules."""
import json, collections
W = "/tmp/gate-recheck-5352-20261225/out/"; N, O = (json.load(open(W + f"gates.{k}.json")) for k in ("new", "old")); tot = collections.Counter(); res = {}
f = lambda x: {True: "pass", False: "fail", None: "undecided"}[x]
for l in N:
    n, o = N[l]["rows"], O[l]["rows"]; assert [r["run"] for r in n] == [r["run"] for r in o]
    print(f"\n== {l}: participants {len(n)}, research runs {N[l]['research_runs']}, prior {N[l]['prior']}, effective {N[l]['effective']}, controls not reproducing {sum(r['reproduces'] is not True for r in n)}")
    r = {}
    for part in ("verdict", "holdout", "veto", "dev", "hint"):
        r[part] = {f"old {f(a)} / new {f(b)}": c for (a, b), c in collections.Counter((y[part], x[part]) for x, y in zip(n, o)).items()}; print("  ", part, r[part])
    for tag, ok in (("closing verdict", lambda x: x["verdict"] is True), ("verdict and development gate", lambda x: x["verdict"] is True and x["dev"])):
        for pick, key in (("highest development Sharpe", lambda x: x["dev_sharpe"] or -9), ("last run", lambda x: x["run"])):
            a, b = (max(filter(ok, z), key=key, default={}).get("candidate") for z in (o, n)); r[f"{tag}, {pick}"] = [a, b]; tot[f"{tag}, {pick}: lines that differ"] += a != b; print("  ", tag, "/", pick, "old", a, "new", b)
    fr = [next((i / len(z) for i, x in enumerate(sorted(z, key=lambda x: x["run"]), 1) if x["hint"]), None) for z in (o, n)]; r["first hint"] = fr; print("   first candidate meeting the closing hint, share of the line: old, new", fr)
    for x, y in zip(n, o):
        if x["verdict"] is True or y["verdict"] is True or y["holdout"] is True or x["holdout"] is True: print("   *", x["candidate"], "old", y["verdict"], y["veto"], y["holdout"], "new", x["verdict"], x["veto"], x["holdout"], "missing", y["missing"], x["missing"], "gate", x["gate"], "holdout Sharpe", x["hold_sharpe"], "veto", x["veto_read"])
    res[l] = r
print("\n", len(N), "closed lines;", dict(tot)); json.dump(dict(lines=res, total=tot), open(W + "count.json", "w"), indent=1)
```

</details>

<details>
<summary><code>run.sh</code></summary>

```sh
#!/bin/bash
# both rules at once, then the counts. $1: repository checkout
cd $1; W=/tmp/gate-recheck-5352-20261225; B="v0.4 v0.5 v0.8 main"
PYTHONPATH=$W/oldtree uv run --frozen --no-sync python $W/scripts/gates.py old $B & PYTHONPATH=$1 uv run --frozen --no-sync python $W/scripts/gates.py new $B & wait
uv run --frozen --no-sync python $W/scripts/count.py
```

</details>

<details>
<summary><code>power.py</code></summary>

```python
"""Sizing of the closing-gate recheck. No ledger reading enters: every input is a stated assumption.
Unit: closed line; value = u(new rule) - u(old rule), u = 1{recommends}(out-of-sample Sharpe - 0.5); 0 on every line where the rules agree.
q: share of lines where the rules disagree; e: mean value on such a line; dU = q*e. Families of 9/7 lines on average share half of the
true spread of the value. Test: 95% two-sided t interval over family sums (lines weighted equally) wholly above 0, and at least 6 disagreeing families."""
import json, sys, numpy as np
from scipy import stats
SEED, REPS, PER = 20261225, 4000, 9 / 7
TRUE = {"low": .30, "main": .56}               # spread of true value between disagreeing lines (0.56: published spread of 11 lines' recommendations)
NS = [9, 14, 20, 30, 45, 60, 90, 120, 180, 240, 360, 480, 720, 960, 1440, 1920, 2880]
def power(n, q, e, years, sd, shared=0., icc=.5, reps=REPS):
    g = np.random.default_rng([SEED, n, int(q * 1e4), int(e * 1e3), int(years * 1e3), int(sd * 1e3), int(shared * 1e3), int(icc * 1e3)])
    m = max(2, round(n / PER)); fam = np.arange(n) % m; hits = 0; done = 0
    while done < reps:
        r = min(reps - done, max(1, 2_000_000 // n)); dis = g.random((r, n)) < q
        value = e + shared * g.standard_normal((r, 1)) + sd * (np.sqrt(icc) * g.standard_normal((r, m))[:, fam] + np.sqrt(1 - icc) * g.standard_normal((r, n))) + g.standard_normal((r, n)) / np.sqrt(years)
        x = np.where(dis, value, 0.); s = np.zeros((r, m)); k = np.zeros((r, m))
        for j in range(0, n, m): s[:, :len(range(j, min(n, j + m)))] += x[:, j:j + m]; k[:, :len(range(j, min(n, j + m)))] += dis[:, j:j + m]
        mean = s.sum(1) / n; size = np.bincount(fam, minlength=m); d = s - mean[:, None] * size
        se = np.sqrt((d ** 2).sum(1) * m / (m - 1)) / n
        with np.errstate(divide="ignore", invalid="ignore"): hits += int(((mean / se > stats.t.ppf(.975, m - 1)) & ((k > 0).sum(1) >= 6)).sum())
        done += r
    return hits / reps
def need(**a): return next((n for n in NS if power(n, **a) >= .8), None)
if __name__ == "__main__":
    out = []
    for years, tag in ((.2, "stored forward segment, about 73 days"), (1., "one year"), (2., "two years")):
        for q in (.05, .11, .22, .33, .5):
            for e in (.25, .5, 1.):
                a = dict(q=q, e=e, years=years, sd=TRUE["main"]); row = dict(years=years, q=q, e=e, dU=round(q * e, 4), at9=power(9, **a), at14=power(14, **a), at60=power(60, **a), need=need(**a)); out.append(row); print(row, flush=True)
    for q in (.11, .33):                          # a shock common to every line of the shared window: false passes at e = 0, and power
        for sh in (0., .2, .5):
            row = dict(shared=sh, q=q, null={n: power(n, q, 0., 1., .56, sh) for n in (60, 240, 960)}, real={n: power(n, q, .5, 1., .56, sh) for n in (60, 240, 960)}); out.append(row); print(row, flush=True)
    json.dump(out, open(sys.argv[1], "w"), indent=1)
```

</details>
