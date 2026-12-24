# 跨谱系取样与"大胆想法"指令：20 对回放的预备试验（#5160，2026-12-23）

状态：已跑完，结果见第 10 节：**不建议按现设计做全量**（R1 没过，其余四条过）。第 1–9 节是预注册原文（提交 `719ca75f0`），跑任何回放、调用任何模型之前已推送；之后只改了第 10 节末尾第 6 条说的排版。

**这是量成本和可行性的预备试验，不对这两条规则给 PASS、FAIL 或 INCONCLUSIVE。** 所有者在三项推迟的 #5352 实验里选了「D2′ 20 对试点」。全量实验不在本次运行，由所有者决定。

## 1. 已经看过什么

- 前三次尝试都不定：[代理门没过](cross-lineage-bold-idea-experiment-20261223.zh.md)、[模拟无法校准](cross-lineage-bold-idea-second-attempt-20261223.zh.md)、[带上限的模拟校准未达标](cross-lineage-bold-idea-ceiling-simulation-20261223.zh.md)。本文做的是第三次文档第 8 节的预备。
- 写本文前已知：历史案例里同一参数族留出期差值的离散度；账本里每条线回放用时；抽样框每条线有多少个时刻。
- 写本文前做过、不算回放的检查：7 个原版运行镜像各做一次配置探测（`--describe`，不跑策略），全部通过；配对已按下面的种子抽好。没有跑过任何回放，没有调用过任何模型。

## 2. 量什么

1. **能不能原样重放**：父策略在原版镜像里能否重现账本存的每日收益。
2. **写码失败率**：每个提议能否变成通过检查的源码，第几次成功，败在哪一步。
3. **每对成本**：回放时间、模型时间、模型费用，快线与慢线分开。
4. **离散度**：两组留出期夏普之差的标准差。它决定全量要多少对。
5. 只报告、不进判定：带规则的一组是否更常改到没碰过的职责。

**不看方向。** 脚本不计算、不打印两组之差的均值或正负，免得预备试验变成一次功效不足的检验。

## 3. 配对

- 抽样框与第一次尝试第二阶段相同：账本里每个提议登记的时刻；当时该线至少有 3 个有效试验、至少 3 个没碰过的职责，且同账本另一条线已有候选。共 205 个时刻、9 条线。每个账本的第一条线没有"别的线"可取样，不在框里。
- 父策略是当时开发期夏普最高的试验。两组都从它改起。
- 20 对，种子 51603：**快线 18 对**（v0.4、v0.5 共 4 条线轮流抽），**慢线 2 对**（v0.6–v0.8 的全市场池线，两个版本各抽一条）。
- 规则 A 要求一次只评一个部件，所以每对只比一个部件：10 对是"大胆想法"对照原规则，10 对是跨谱系取样对照原规则。

| 对 | 时刻 | 线 | 父试验 | 部件 | 类 |
|---|---|---|---|---|---|
| 0 | `v0.5-40` | v0.5/pa-sweep-reclaim | 294 | 大胆想法 | 快 |
| 1 | `v0.4-58` | v0.4/hf-15m-vwap-reversion | 158 | 取样 | 快 |
| 2 | `v0.4-76` | v0.4/hf-15m-vwap-broad-reversion | 493 | 大胆想法 | 快 |
| 3 | `v0.5-100` | v0.5/hf-short-exhaustion | 905 | 大胆想法 | 快 |
| 4 | `v0.5-59` | v0.5/pa-sweep-reclaim | 356 | 大胆想法 | 快 |
| 5 | `v0.4-54` | v0.4/hf-15m-vwap-reversion | 142 | 大胆想法 | 快 |
| 6 | `v0.4-80` | v0.4/hf-15m-vwap-broad-reversion | 501 | 取样 | 快 |
| 7 | `v0.5-97` | v0.5/hf-short-exhaustion | 890 | 取样 | 快 |
| 8 | `v0.5-37` | v0.5/pa-sweep-reclaim | 294 | 取样 | 快 |
| 9 | `v0.4-53` | v0.4/hf-15m-vwap-reversion | 138 | 大胆想法 | 快 |
| 10 | `v0.4-74` | v0.4/hf-15m-vwap-broad-reversion | 476 | 取样 | 快 |
| 11 | `v0.5-122` | v0.5/hf-short-exhaustion | 993 | 取样 | 快 |
| 12 | `v0.5-33` | v0.5/pa-sweep-reclaim | 286 | 取样 | 快 |
| 13 | `v0.4-56` | v0.4/hf-15m-vwap-reversion | 149 | 取样 | 快 |
| 14 | `v0.4-68` | v0.4/hf-15m-vwap-broad-reversion | 458 | 大胆想法 | 快 |
| 15 | `v0.5-113` | v0.5/hf-short-exhaustion | 953 | 取样 | 快 |
| 16 | `v0.5-86` | v0.5/pa-sweep-reclaim | 386 | 大胆想法 | 快 |
| 17 | `v0.4-51` | v0.4/hf-15m-vwap-reversion | 128 | 大胆想法 | 快 |
| 18 | `v0.8-115` | v0.8/cs-funding-carry-v08 | 1274 | 大胆想法 | 慢 |
| 19 | `v0.6-61` | v0.6/cs-liquidity-reversal-pool | 279 | 取样 | 慢 |

**预备的 20 对不计入全量样本**，全量的抽样框去掉这 20 个时刻，剩 185 个（快 106、慢 79）。理由：样本量由这批数据估出，提示词也可能因它修改，计入会让全量的误差率说不清。

## 4. 每个提议的流程

1. **提议**：证据包、工作规则与答题格式与第一次尝试冻结的相同；"大胆想法"组多一段指令，取样组多一段取样候选。提议者不知道有另一组、不知道在做实验。
2. **写码**：新的一次调用，只给改动、父策略源码、该版本的策略编写规范。不给组别、证据与假设。
3. **检查**：编辑能否套上、语法、30 天试跑（2024-06，开发期内）通过引擎与独立审计。
4. **复核**：新的一次调用，不知组别，只看改动与差异，判断是否忠实、是否偷看未来、保护是否完整。
5. 第 3、4 步没过就把问题退回写码，**最多修 2 次**；仍不过，记为失败。
6. 两组都就绪的对，各回放开发期与留出期（2024-10-01 至 2026-10-01）。有一个回放无效就算这一对没完成，不再修。

- 模型：作者、复核、分类都是 `claude-opus-5-5`，沿用前几次实验的依据。**限制**：v0.6–v0.8 当时由 Gemini 研究，这里是替代。不用 Fable。
- 每次调用 `claude -p --setting-sources '' --tools ''`，从标准输入读。

## 5. 回放

- 用产品自己的入口 `replay.entry.replay_unrecorded`：摘要固定的原版镜像，参数取父试验自己的，跑引擎与审计；**不写任何账本**，结果只在 `/tmp`。因此本次不需要 `ledger temp`。
- v0.4、v0.5 的镜像不认得今天的宿主代码，用镜像自己的构建版本的代码（`git archive` 到 `/tmp`）。那时的代码不认得行情目录后来加的一列，所以给它一份 `/tmp` 里的行情副本，只去掉 `max_market_quantity` 这一列。现行行情只读。
- 慢线的留出期用该窗口自己的合约池，与账本历史回放的做法相同。
- 全部工作最多 2 个并行；行情导出限为 1 个进程；容器的 CPU 权重是默认的四分之一；1 分钟负载高于 32 时先等，最多等 10 分钟。
- 父策略：快线重放整个开发期，慢线只重放前 60 天，与账本存的每日收益逐日比较，相差不超过 1e-6 算重现。慢线截断窗口的最后两天不比。

## 6. 决定规则

全部满足才向所有者**建议全量**，否则写"不建议按现设计做全量"，并说明是哪一条。看到结果后不改。

| 条 | 条件 |
|---|---|
| R1 | 父策略重现率 ≥ 90% |
| R2 | 完成的对 ≥ 80%（16/20） |
| R3 | 要开始的对 ≤ 185（去掉预备后抽样框的全部） |
| R4 | 2 个并行时全量 ≤ 14 天 |
| R5 | 全量模型费用按标价 ≤ 1,500 美元 |

- 全量是**一个部件**：认出每个提议 0.20 的留出期夏普差，双侧 5%，功效 80%。
- 需要的对数 = ⌈(2.8016 × 离散度 ÷ 0.20)²⌉；要开始的对数再除以完成率。离散度是两组留出期夏普之差的标准差，先减去各部件自己的均值再合并。
- 时间与费用按 106:79 混合快线与慢线的每对成本，失败的对也计入。
- 14 天和 1,500 美元是判断，不是量出来的界限；所有者可以按报告里的数自己取舍。
- 一并报告、不进判定：离散度 95% 区间两端的投影；线内聚类使对数乘 1.5 的情形。

脚本若报错，只修到能按本文运行，逐条记在结果里；第 6 节不改。模型额度用尽就停下，之后接着跑，已完成的不重跑。

## 7. 预测

- 重现率 100%；完成 16–18 对；第一次就过的提议约 60%。
- 离散度约 0.9（0.6–1.3），即约 150 对，区间很宽。
- 快线每对约 0.4 工作小时，慢线每对约 7 小时；全量约 10–14 天。最可能卡住的是 R4 或 R3。

## 8. 限制

- 20 对的离散度估计很粗：标准差的 95% 区间约为 0.75–1.5 倍，对数约为 0.6–2.2 倍。
- 慢线只有 2 对，它们的失败率几乎没有量到。
- 作者、复核与分类是同一个模型，复核可能偏松。
- 抽样框只有 9 条线，全量即使做完，结论也主要适用于这些线。

## 9. 冻结的文件

工作目录 `/tmp/bold-pilot-5160-20261223/`。`evidence_5155.py`、`gate.py`、`answer.md`、`rules.md`、`bold.md`、`sample.md`、`duties.md`、`grade.md` 与第一次尝试相同。

| 文件 | sha256 |
|---|---|
| `scripts/frame.py` | `2bbd5777ed6926229c902a1659c1bf126fb61ab9eb4abc1a115b472e2cbf2d6e` |
| `scripts/rp.py` | `5a2df065f8beb250c457cfba6f14c64d5678e209200c172b1a3eff1e9dd8be73` |
| `scripts/pilot.py` | `ea7a6d6c6b2b4a38bd120b68c802fdafcabb73791dd8ec0d98d9c5cdc606b93c` |
| `scripts/evidence_5155.py` | `1344401e34d97bcc5778c6e3b4f99fb538ee50f8a29a1a703297394ef21b0e85` |
| `scripts/gate.py` | `6945efce10d000990a60cca516803e0579ba99930c8b5dfd5165fc0a521b5165` |
| `scripts/answer.md` | `f3c38d88603bd598ba82edd3f9467505bb11bd90fcb7eefee42b33fb14622b01` |
| `scripts/rules.md` | `79331b9f59893fd2522c43b93cfb0a0082d8767b443992cf719ad0cfe8776d43` |
| `scripts/bold.md` | `ebcdc60fdfeb391b5bf9f9327374981e68c540790f6841c28a0e754613c95ad0` |
| `scripts/sample.md` | `c4e12ca6643ab182ddaed31c24c4e3e354e471b1a5670da42b4d235e0e36ba37` |
| `scripts/duties.md` | `b1183ef54dea1f1d5d98bc0c1573ab47feedc7ff7da3a9097b2c882cd10402b7` |
| `scripts/grade.md` | `67b2d2da62949a53ba765bac5fca0e74de9c2abf221f7c8d0a7785db96685d2b` |
| `scripts/code.md` | `25bea1aac3bb2d4f29ca187d1ba9af735045f587ab1bd4415ae97ed8c39dcf66` |
| `scripts/review.md` | `8cccd6c932372a3fc83d35d6bad59305a223a21602e80f1cc09e3b8fc090664a` |
| `data/pairs.json` | `2cf942ad518fa8fc174a2c738c48041cd27099bd7e126bb5a697d66ea97de252` |

<details>
<summary>code.md</summary>

````text
Implement one rule change in a native Nautilus trading strategy that runs in a one-file replay. You receive the authoring contract the file must satisfy, the change, and the complete current source.

- Implement the change as written, completely, and nothing else: every other rule, constant and order path stays as it is.
- Where the change leaves a detail open, take the simplest reading that keeps its stated mechanism, and write it down in the note.
- Every input a decision reads must be complete strictly before the order is submitted. Keep the source's own protection, exits, membership and termination handling working with the new rule; save and restore any new state wherever the source saves and restores its state; extend WARMUP when the rule needs a longer history.
- Update only the header lines of the duties the change alters.
- You cannot run anything: check names, types (Price, Quantity, Decimal, float) and every call site by reading.

Answer with edits only, no other text around them. Each edit replaces text that occurs exactly once in the current source; copy it exactly, with enough lines to be unique:

 <<<<<<< FIND
exact current text
 =======
new text
 >>>>>>> REPLACE

After the last edit, one line starting with `NOTE: ` that states any detail you had to settle (or `NOTE: none`).
````

</details>

<details>
<summary>review.md</summary>

````text
You review one change to a trading strategy's source before it is replayed. You receive the change as it was asked for, the author's note and the difference between the old and the new source. Judge the code only, not whether the change is a good idea.

`faithful` is YES when the new source carries out the asked change completely, alters no other trading rule, reads no input that is not complete before the order is submitted, and leaves positions protected. A reasonable reading of a detail the request left open is faithful. Otherwise NO, with the concrete defect and where it is.

Answer with one JSON object and nothing else:
{"faithful": "<YES|NO>", "problem": "<empty, or the defect in at most 80 words>"}
````

</details>

<details>
<summary>frame.py</summary>

````python
"""Sampling frame and the 20 pairs (no model, no replay). Same case rule and packet as the first attempt's stage2.build; adds the parent (leading trial).
usage: frame.py count | draw"""
import collections, glob, json, os, random, subprocess, sys
import evidence_5155 as ev, gate, re
P, OLD, SEED = "/tmp/bold-pilot-5160-20261223", "/tmp/bold-5160-20261223", 51603; HERE = os.path.dirname(os.path.abspath(__file__)); text = lambda p: open(p).read()
IDS = re.findall(r"^- ([A-I][1-5]) ", text(f"{HERE}/duties.md"), re.M)
REPO = {"v0.4": "v0.4/repo", "v0.5": "v0.5/repo", "v0.6": "v0.6/repo", "v0.7": "v0.7/repo", "v0.8": "restore/v08"}
FAST = ("v0.4", "v0.5"); FAST_LINES = ("v0.8/liq-funding-dislocation",)

def sql(gen, q):
    p = subprocess.run(["dolt", "sql", "-r", "json", "-q", q], cwd=f"{OLD}/src/{REPO[gen]}", capture_output=True, text=True); assert p.returncode == 0, p.stderr[-500:]
    return json.loads(p.stdout).get("rows", [])

def frame():
    pool = collections.defaultdict(list)
    for p in sorted(glob.glob(f"{OLD}/data/v*.json")):
        d = json.load(open(p)); cases, _, _ = gate.load(d); lines = {l["line_id"]: l for l in d["line"]}; trials = {t["trial_id"]: t for t in d["trial"]}; runs = {r["trial_id"]: r for r in d["run"]}
        rets, cyc, exits, marks = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list), {}
        for m in d["mark"]:
            x = ((gate.js(m.get("drawdown")) or {}).get("mark_max_drawdown") or {}).get("value")
            if x is not None: marks[m["trial_id"]] = abs(float(x))
        for r in d["ret"]: rets[r["trial_id"]].append((int(r["ts"]), float(r["x"])))
        for c in d["cycle"]: cyc[c["trial_id"]].append(c)
        for e in d["exit"]: exits[e["trial_id"]].append(e)
        read = {i: ev.reading(t["starting_balance"], rets[i], cyc[i], marks.get(i)) for i, t in trials.items() if runs.get(i, {}).get("status") == "passed" and rets[i]}
        read = {i: r for i, r in read.items() if r}; sr = {i: r["sharpe"] for i, r in read.items()}
        for c in cases:
            L, at = c["line_id"], c["at"]; done = sorted((i for i, t in trials.items() if t["line_id"] == L and i in runs and runs[i]["created_at"] < at), key=lambda i: (runs[i]["created_at"], i)); ok = [i for i in done if i in sr]
            touched = sorted(set().union(*(gate.js(g.get("duties")) or [] for g in d["registration"] if g["line_id"] == L and g["registration_id"] < c["reg"]), set())); left = [x for x in IDS if x not in touched]
            other = {o: [i for i in sr if trials[i]["line_id"] == o and runs[i]["created_at"] < at and trials[i].get("difference")] for o in lines if o != L}; other = {o: v for o, v in other.items() if v}
            if len(ok) < 3 or len(left) < 3 or not other: continue
            lead = max(ok, key=lambda i: (sr[i], -int(i)))          # the packet's LEADER, the parent of both proposals
            rng = random.Random(f"{SEED}-{c['gen']}-{c['reg']}"); take = rng.sample(sorted(other), min(2, len(other))); seen = [rng.choice(sorted(other[o])) for o in take]
            packet = ev.evidence(d, lines, L, at, done, ok, trials, runs, sr, read, exits); m = re.search(r"trial (\d+):", packet.split("More on the leader, ")[1]); assert True
            lead = m[1]
            packet += "\n# Strategy duties\n\n" + text(f"{HERE}/duties.md") + f"\nAlready changed by this line's registrations: {', '.join(touched) or 'none'}\nNot changed yet: {', '.join(left)}\n"
            sample = "\n" + text(f"{HERE}/sample.md") + "\n" + "\n".join(f"- From line {lines[trials[i]['line_id']]['name']}: {' '.join(trials[i]['difference'].split())[:500]} (development Sharpe {sr[i]:.2f})" for i in seen) + "\n"
            pool[c["line"]].append({"id": f"{c['gen']}-{c['reg']}", "gen": c["gen"], "line": c["line"], "parent": lead, "touched": touched, "packet": packet, "sample": sample})
    return pool

if __name__ == "__main__":
    pool = frame(); fast = [k for k in sorted(pool) if k[:4] in FAST or k in FAST_LINES]; slow = [k for k in sorted(pool) if k not in fast]
    for k in sorted(pool): print(k, "fast" if k in fast else "slow", "points", len(pool[k]), "distinct parents", len({c["parent"] for c in pool[k]}))
    if sys.argv[1] == "draw":
        rng = random.Random(SEED); N_FAST, N_SLOW = 18, 2; order = fast[:]; rng.shuffle(order); picks = []; left = {k: rng.sample(pool[k], len(pool[k])) for k in pool}
        while len(picks) < N_FAST:
            for k in order:
                if len(picks) < N_FAST and left[k]: picks.append(left[k].pop())
        gens = rng.sample(sorted({k[:4] for k in slow}), N_SLOW); picks += [left[rng.choice([k for k in slow if k[:4] == g])].pop() for g in gens]
        comp = ["D", "S"] * 9; rng.shuffle(comp); sl = ["D", "S"]; rng.shuffle(sl)
        for n, (c, a) in enumerate(zip(picks, comp + sl)):
            t = sql(c["gen"], f"select t.source_sha256,t.image_ref,t.build_revision,t.market_day,t.runner_argv,t.starting_balance,hex(c.source) src,c.entry_class,l.dev_start,l.dev_end from trial t join candidate c using(source_sha256) join research_line l on l.line_id=t.line_id where t.trial_id={c['parent']}")[0]
            src = bytes.fromhex(t.pop("src")); open(f"{P}/src/{c['id']}.parent.py", "wb").write(src)
            c |= t | {"n": n, "rule": a, "slow": n >= N_FAST, "blind": {"A": 0, a: 1} if rng.random() < .5 else {"A": 1, a: 0}}
        json.dump(picks, open(f"{P}/data/pairs.json", "w"), indent=1, default=str)
        for c in picks: print(c["id"], c["line"], "parent", c["parent"], c["rule"], "slow" if c["slow"] else "fast", str(c["image_ref"])[-10:], c["market_day"])
````

</details>

<details>
<summary>rp.py</summary>

````python
"""One replay through the product's own entry (replay.entry.replay_unrecorded): pinned original image, read-only market, no ledger; output under /tmp only.
usage: rp.py probe PAIR | rp.py SRC PAIR WINDOW OUT      (WINDOW: dev | holdout | smoke | first)"""
import hashlib, json, os, pathlib, subprocess, sys, threading, time
from datetime import datetime, timedelta
sys.path.insert(0, os.getcwd())
import concurrent.futures as cf
class One(cf.ProcessPoolExecutor):
    """The export's own pool, held to one process: the pilot may use two workers in all."""
    def __init__(self, *a, **k): super().__init__(1, mp_context=k.get("mp_context"))
cf.ProcessPoolExecutor = One
P = "/tmp/bold-pilot-5160-20261223"; iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ"); at = lambda s: datetime.strptime(s[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
LOAD, SMOKE_DAYS, FIRST_DAYS = 32.0, 30, 60

def base(c):
    """The parent trial's own runner arguments without what the entry writes itself."""
    v = c["runner_argv"]; v = json.loads(v) if isinstance(v, str) else v; out = []; skip = False
    drop = {"--market-root", "--market-day", "--universe", "--strategy-file", "--strategy-class", "--strategy-sha256", "--execution-binding", "--output"}
    for x in v:
        if x.startswith("--"): skip = x in drop
        if not skip: out.append(x)
    if c['slow']: out = out[:out.index('--symbols')] + ['--universe', 'pool']      # a pool line takes the contracts of the window replayed, as the ledger's history tests did
    return out
def argv(c, window):
    a = base(c); i = {k: a.index(k) + 1 for k in ("--start", "--trade-start", "--end")}; warm = at(a[i["--trade-start"]]) - at(a[i["--start"]]); t0, t1 = at(a[i["--trade-start"]]), at(a[i["--end"]])
    if window == "holdout": t0, t1 = datetime(2024, 10, 1), datetime(2026, 10, 1)
    if window == "smoke": t0 = datetime(2024, 6, 1); t1 = t0 + timedelta(SMOKE_DAYS)
    if window == "first": t1 = t0 + timedelta(FIRST_DAYS)
    a[i["--start"]], a[i["--trade-start"]], a[i["--end"]] = iso(t0 - warm), iso(t0), iso(t1); return a
def yield_cpu(prefix, stop):
    """Give our containers a quarter of the default CPU weight, so the owner's replays go first."""
    done = set()
    while not stop.wait(5):
        for n in subprocess.run(["docker", "ps", "--filter", f"name=^{prefix}", "--format", "{{.Names}}"], capture_output=True, text=True).stdout.split():
            if n not in done: subprocess.run(["docker", "update", "--cpu-shares", "256", n], capture_output=True); done.add(n)
def market(profiles): return profiles.market(None if not os.environ.get('PILOT_MARKET') else os.environ['PILOT_MARKET'])
def main():
    from replay import entry
    from registration import seams, inputs as ri
    from shared import profiles
    if sys.argv[1] == "probe":
        c = json.load(open(f"{P}/data/pairs.json"))[int(sys.argv[2])] if sys.argv[2].isdigit() else json.loads(sys.argv[2]); a = argv(c, "smoke"); ident = seams.current.resolve_runtime(c["image_ref"]); exported = None
        try:
            exported = entry._export(market(profiles), str(c["market_day"])[:10], a, True, *([None] if "research" in entry._export.__code__.co_varnames else []))[1]; r = seams.current.inspect_runtime(ident, a, exported); print("probe ok", c["id"], sorted(r)[:6])
        finally: ri.cleanup(exported)
        return
    src, n, window, out = sys.argv[1:]; c = json.load(open(f"{P}/data/pairs.json"))[int(n)]; name = "boldpilot-" + pathlib.Path(out).name.replace("_", "-"); waited = time.time()
    os.nice(10)
    while os.getloadavg()[0] > LOAD and time.time() - waited < 600: time.sleep(20)
    waited = time.time() - waited; stop = threading.Event(); threading.Thread(target=yield_cpu, args=(name, stop), daemon=True).start(); t = time.time(); body = open(src, "rb").read()
    try: r = entry.replay_unrecorded(market(profiles), str(c["market_day"])[:10], body, c["entry_class"], c["image_ref"], argv(c, window), pathlib.Path(out), name, timeout=3600 * (6 if c["slow"] else 1))
    except Exception as e: r = {"status": "refused", "problems": [{"code": getattr(e, "code", type(e).__name__), "message": str(getattr(e, "message", e))[:3000]}]}
    stop.set(); r |= {"window": window, "seconds": round(time.time() - t, 1), "waited": round(waited, 1), "load": os.getloadavg()[0], "sha256": hashlib.sha256(body).hexdigest()}
    json.dump(r, open(out + ".json", "w"), indent=1, default=str); print(r["status"], out, r["seconds"], [p.get("code") for p in r["problems"]][:4])
if __name__ == "__main__": main()
````

</details>

<details>
<summary>pilot.py</summary>

````python
"""The 20-pair replay pilot. usage: pilot.py selftest | parents | author | replays | grade | score      Everything it writes lies under P; finished steps are kept and skipped."""
import ast, collections, concurrent.futures as cf, csv, difflib, glob, json, math, os, random, re, statistics as st, subprocess, sys, tempfile, time
P = "/tmp/bold-pilot-5160-20261223"; HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.environ.get("PILOT_REPO", ""); SEED = 51603; WORKERS = 2
AUTHOR = "claude-opus-5-5"; SYSTEM = "You are a careful quantitative researcher."; REPAIRS = 2; HOURS = {False: 1, True: 6}
text = lambda p: open(p).read(); PAIRS = json.load(open(f"{P}/data/pairs.json")) if os.path.exists(f"{P}/data/pairs.json") else []
IDS = re.findall(r"^- ([A-I][1-5]) ", text(f"{HERE}/duties.md"), re.M); key = lambda c, b: f"p{c['n']:02d}-{b}"
arm = lambda c, b: next(a for a, x in c["blind"].items() if x == b)

def call(body, path):
    """One model call, kept with its cost; returns the text, or None after two failures."""
    if os.path.exists(path): return json.load(open(path))["result"]
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    for _ in range(2):
        t = time.time()
        try:
            p = subprocess.run(["claude", "-p", "--model", AUTHOR, "--setting-sources", "", "--tools", "", "--system-prompt", SYSTEM, "--output-format", "json"], input=body, capture_output=True, text=True, cwd=tempfile.mkdtemp(prefix="work-"), env=env, timeout=1800)
            d = json.loads(p.stdout); d = d[-1] if isinstance(d, list) else d
        except (subprocess.TimeoutExpired, ValueError): continue
        if d.get("is_error") or not d.get("result"):
            if re.search(r"limit|quota|usage", str(d.get("result")), re.I): raise SystemExit(f"model limit: {d.get('result')}")
            continue
        json.dump({"result": d["result"], "usage": d.get("modelUsage"), "usd": d.get("total_cost_usd"), "seconds": round(time.time() - t, 1), "chars": len(body)}, open(path, "w")); return d["result"]
    return None
def parse(s):
    m = re.search(r"\{.*\}", s or "", re.S)
    try: return json.loads(m[0]) if m else None
    except ValueError: return None
def apply(src, answer):
    """(new source, problem) of an edit answer."""
    blocks = re.findall(r"^<{7} FIND\n(.*?)\n={7}\n(.*?)\n?>{7} REPLACE", answer or "", re.S | re.M)
    if not blocks: return None, "no edit block was found in the answer"
    for a, b in blocks:
        n = src.count(a)
        if n != 1: return None, f"the FIND text occurs {n} times, not once:\n{a[:400]}"
        src = src.replace(a, b)
    try: ast.parse(src)
    except SyntaxError as e: return None, f"the new source does not parse: {e}"
    return src, None
def replay(src, c, window, out):
    """One replay through rp.py with the host code of the parent's own version; the stored result."""
    if not os.path.exists(out + ".json"):
        old = c["gen"] in ("v0.4", "v0.5"); cwd = f"{P}/hosts/{c['build_revision'][:9]}" if old else REPO; env = dict(os.environ) | ({"PILOT_MARKET": f"{P}/market/pilot-market.json"} if old else {})
        subprocess.run(["rm", "-rf", out])
        with open(f"{P}/logs/{os.path.basename(out)}.txt", "w") as log:
            try: subprocess.run(["uv", "run", "--frozen", "python", f"{HERE}/rp.py", src, str(c["n"]), window, out], cwd=cwd, env=env, stdout=log, stderr=log, timeout=3600 * HOURS[c["slow"]] + 7200)
            except subprocess.TimeoutExpired: pass
        if not os.path.exists(out + ".json"): json.dump({"status": "refused", "problems": [{"code": "NO_RESULT", "message": text(log.name)[-2000:]}], "seconds": None, "window": window}, open(out + ".json", "w"))
    return json.load(open(out + ".json"))
def why(out, r):
    tail = "".join(text(f)[-1800:] for f in (f"{out}/native.stderr.txt", f"{out}/reports/runtime_failures.jsonl") if os.path.exists(f)); return json.dumps(r["problems"], default=str)[:2500] + ("\nLast lines of the replay's log:\n" + tail if tail else "")
def proposal(c, b):
    a = arm(c, b); body = text(f"{HERE}/answer.md") + "\n# Working rules\n\n" + text(f"{HERE}/rules.md") + ("\n" + text(f"{HERE}/bold.md") if a == "D" else "") + "\n# Evidence\n\n" + c["packet"] + (c["sample"] if a == "S" else "")
    for k in range(2):
        x = parse(call(body, f"{P}/calls/{key(c, b)}-propose-{k}.json"))
        if x and all(x.get(f) for f in ("change", "mechanism", "refuted_by")): return x
def author(job):
    """Propose, write, check, smoke-replay and review one proposal, with at most REPAIRS repairs."""
    c, b = job; k0 = key(c, b); state = f"{P}/src/{k0}.state.json"
    if os.path.exists(state): return
    x = proposal(c, b); s = {"pair": c["n"], "blind": b, "ok": False, "log": []}
    if not x: s["log"].append("no parsable proposal"); json.dump(s, open(state, "w"), indent=1); return
    parent = text(f"{P}/src/{c['id']}.parent.py"); asked = f"change: {x['change']}\nmechanism: {x['mechanism']}\n"
    head = text(f"{HERE}/code.md") + "\n# Authoring contract\n\n" + text(f"{P}/data/authoring-{c['build_revision'][:9]}.md") + "\n# Change\n\n" + asked + "\n# Current source\n\n" + parent; back = ""
    for k in range(1 + REPAIRS):
        ans = call(head + back, f"{P}/calls/{k0}-code-{k}.json"); new, bad = apply(parent, ans); stage = "edit"
        if new:
            f = f"{P}/src/{k0}.{k}.py"; open(f, "w").write(new); stage = "smoke"; r = replay(f, c, "smoke", f"{P}/runs/{k0}-smoke{k}"); bad = None if r["status"] == "passed" else why(f"{P}/runs/{k0}-smoke{k}", r)
        if new and not bad:
            stage = "review"; diff = "".join(difflib.unified_diff(parent.splitlines(True), new.splitlines(True), "old", "new", n=12)); note = (re.findall(r"^NOTE: .*", ans, re.M) or ["NOTE: none"])[-1]
            v = parse(call(text(f"{HERE}/review.md") + "\n# Change\n\n" + asked + "\n" + note + "\n\n# Difference\n\n" + diff, f"{P}/calls/{k0}-review-{k}.json")) or {}
            bad = None if v.get("faithful") == "YES" else "the reviewer found: " + str(v.get("problem") or "no readable verdict")
        s["log"].append({"try": k, "stage": stage, "problem": bad and bad[:600]})
        if not bad: s |= {"ok": True, "file": f}; break
        back = f"\n\n# Your previous answer\n\n{ans}\n\n# What went wrong with it ({stage})\n\n{bad}\n\nAnswer again with the complete set of edits against the current source above.\n"
    json.dump(s, open(state, "w"), indent=1); print(k0, s["ok"], [(l["try"], l["stage"], bool(l["problem"])) for l in s["log"]], flush=True)
def pool(f, jobs):
    with cf.ThreadPoolExecutor(WORKERS) as ex: list(ex.map(f, jobs))
jobs = lambda: [(c, b) for c in PAIRS for b in random.Random(f"{SEED}-{c['n']}").sample([0, 1], 2)]
def states(): return {(c["n"], b): json.load(open(f"{P}/src/{key(c, b)}.state.json")) for c in PAIRS for b in (0, 1)}
def parents():
    one = list({(c["gen"], c["parent"]): c for c in PAIRS}.values()); pool(lambda c: replay(f"{P}/src/{c['id']}.parent.py", c, "first" if c["slow"] else "dev", f"{P}/runs/parent-{c['gen']}-{c['parent']}"), one); same()
def returns(out): return [(int(r["ts_event_ns"]), float(r["native_return"])) for r in csv.DictReader(open(f"{out}/reports/returns_series.csv"))]
def same():
    """How many parents repeat the ledger's stored daily returns (the last two days of a cut window left out)."""
    good = 0; seen = set()
    for c in PAIRS:
        if (c["gen"], c["parent"]) in seen: continue
        seen.add((c["gen"], c["parent"])); out = f"{P}/runs/parent-{c['gen']}-{c['parent']}"; r = json.load(open(out + ".json"))
        if r["status"] != "passed": print(out[-20:], r["status"], str(r["problems"])[:300]); continue
        want = {int(x["ts"]): float(x["x"]) for x in json.load(open(f"/tmp/bold-5160-20261223/data/{c['gen']}.json"))["ret"] if x["trial_id"] == c["parent"]}; got = returns(out); got = got[:-2] if c["slow"] else got
        gap = max(abs(v - want.get(t, 9)) for t, v in got); ok = gap <= 1e-6 and (c["slow"] or len(got) == len(want)); good += ok; print(c["gen"], c["parent"], "same" if ok else "DIFFERENT", f"largest daily gap {gap:.2e}", len(got), "days", sum(v != 0 for _, v in got), "non-zero", r["seconds"], "s")
    print("REPRODUCED", good, "of", len(seen)); return good / len(seen)
def replays():
    s = states(); todo = [(c, b, w) for c in PAIRS if s[c["n"], 0]["ok"] and s[c["n"], 1]["ok"] for b in (0, 1) for w in ("dev", "holdout")]; random.Random(SEED).shuffle(todo); todo.sort(key=lambda j: j[0]["slow"])
    pool(lambda j: replay(s[j[0]["n"], j[1]]["file"], j[0], j[2], f"{P}/runs/{key(*j[:2])}-{j[2]}"), todo); print("replays", len(todo))
def grade():
    def one(j):
        x = proposal(*j)
        if x: call(text(f"{HERE}/grade.md") + "\n# Duties\n\n" + text(f"{HERE}/duties.md") + "\n# Proposal\n\n" + "\n".join(f"{f}: {x[f]}" for f in ("change", "mechanism", "refuted_by")), f"{P}/calls/{key(*j)}-grade-0.json")
    pool(one, jobs())
def sharpe(xs): s = st.pstdev(xs); return st.fmean(xs) / s * math.sqrt(365) if s > 0 else 0.0
def project(cost, sd, done, fast_left=106, slow_left=79):
    """Fixed projection of a full run of one component. cost: {slow: (work hours, usd) per pair begun}."""
    n = math.ceil((2.8016 * sd / 0.20) ** 2); begun = math.ceil(n / done) if done else 10**9; f = fast_left / (fast_left + slow_left); mix = [f * cost[False][i] + (1 - f) * cost[True][i] for i in (0, 1)]
    return {"pairs needed": n, "pairs begun": begun, "with design effect 1.5": math.ceil(1.5 * begun), "days at 2 workers": round(begun * mix[0] / 2 / 24, 1), "usd": round(begun * mix[1])}
def score():
    s = states(); rate = same(); res = {}; cost = {False: [], True: []}; runs = collections.Counter(); secs = 0.0; usd = calls = csec = 0; stop = collections.Counter(); firsts = 0; noop = 0; act = 0
    for (n, b), x in s.items(): firsts += x["ok"] and x["log"][-1]["try"] == 0; stop.update(l["stage"] for l in x["log"] if isinstance(l, dict) and l["problem"])
    for c in PAIRS:
        work = 0.0; money = 0.0; h = {}; dv = {}
        for b in (0, 1):
            for p in glob.glob(f"{P}/calls/{key(c, b)}-*.json"):
                if "-grade-" in p: continue
                d = json.load(open(p)); work += d["seconds"]; money += d["usd"] or 0; calls += 1
            for p in glob.glob(f"{P}/runs/{key(c, b)}-*.json"):
                r = json.load(open(p)); work += r["seconds"] or 0; secs += r["seconds"] or 0; runs[r["window"], r["status"]] += 1
                if r["status"] == "passed" and r["window"] in ("dev", "holdout"): (h if r["window"] == "holdout" else dv)[b] = [v for _, v in returns(p[:-5])]
        cost[c["slow"]].append((work / 3600, money)); usd += money
        if len(h) == 2 and len(dv) == 2:
            res[c["n"]] = (c["rule"], *(sharpe(q[1 - c["blind"]["A"]]) - sharpe(q[c["blind"]["A"]]) for q in (h, dv))); act += h[0] != h[1]
    done = len(res) / len(PAIRS); print("pairs complete", len(res), "of", len(PAIRS), "fast", sum(not PAIRS[n]["slow"] for n in res), "slow", sum(PAIRS[n]["slow"] for n in res), "| the two arms differ over the holdout in", act)
    print("proposals ready", sum(x["ok"] for x in s.values()), "of", len(s), "at the first try", firsts, "failed tries by stage", dict(stop)); print("replays", dict(runs), "hours", round(secs / 3600, 1), "model calls", calls, "usd", round(usd, 2))
    def sd(i): g = {r: [v[i] for v in res.values() if v[0] == r] for r in "DS"}; ss = sum((x - st.fmean(q)) ** 2 for q in g.values() if q for x in q); return math.sqrt(ss / (len(res) - sum(bool(q) for q in g.values())))
    H, V = sd(1), sd(2); df = len(res) - 2; lo, hi = (H * math.sqrt(df / q) for q in chi(df)); print("spread of the paired difference: holdout Sharpe sd %.3f, 95%% interval [%.3f, %.3f]; development sd %.3f (means are not computed)" % (H, lo, hi, V))
    m = {k: tuple(st.fmean(x[i] for x in v) for i in (0, 1)) for k, v in cost.items()}; print("cost per pair begun: fast %.2f work-hours, %.2f usd; slow %.2f work-hours, %.2f usd" % (*m[False], *m[True])); full = project(m, H, done); print("FULL RUN, one component:", full); print("  at the ends of the sd interval:", project(m, lo, done), project(m, hi, done))
    new = collections.defaultdict(lambda: [0, 0, 0])
    for c in PAIRS:
        for b in (0, 1):
            p = f"{P}/calls/{key(c, b)}-grade-0.json"; x = parse(json.load(open(p))["result"]) if os.path.exists(p) else None
            if x: a = arm(c, b); e = new[c["rule"], "control" if a == "A" else "with rule"]; e[0] += any(d in IDS and d not in c["touched"] for d in x["duties"]); e[1] += x["testable"] == "YES"; e[2] += 1
    print("changes an untouched duty / testable / graded:", {" ".join(k): v for k, v in sorted(new.items())})
    g = {"R1 parents reproduced >= 0.90": rate >= .9, "R2 pairs complete >= 0.80": done >= .8, "R3 pairs begun <= 185": full["pairs begun"] <= 185, "R4 days at 2 workers <= 14": full["days at 2 workers"] <= 14, "R5 usd <= 1500": full["usd"] <= 1500}; print(g, "PROPOSE THE FULL RUN" if all(g.values()) else "DO NOT PROPOSE THE FULL RUN AS DESIGNED")
def chi(df, reps=400000):
    import numpy as np; q = np.quantile(np.random.default_rng(SEED).chisquare(df, reps), [.975, .025]); return float(q[0]), float(q[1])
def selftest():
    a = "x = 1\ny = 2\n"; assert apply(a, "<<<<<<< FIND\ny = 2\n=======\ny = 3\n>>>>>>> REPLACE\nNOTE: none")[0] == "x = 1\ny = 3\n"; assert apply(a, "<<<<<<< FIND\nz\n=======\ny\n>>>>>>> REPLACE")[0] is None; assert apply(a, "nothing")[1]; assert apply(a, "<<<<<<< FIND\ny = 2\n=======\ny = (\n>>>>>>> REPLACE")[0] is None
    assert apply(a, "<<<<<<< FIND\ny = 2\n=======\n>>>>>>> REPLACE")[0] == "x = 1\n\n"; assert parse('a {"b": 1}') == {"b": 1}; r = project({False: (1, 1), True: (1, 1)}, 0.886, 1.0); assert 153 <= r["pairs needed"] <= 155, r; print("selftest ok", r)
    sys.path.insert(0, HERE); import rp
    for c in PAIRS: print(key(c, 0)[:3], c["line"], [[rp.argv(c, w)[rp.argv(c, w).index(k) + 1][:10] for k in ("--trade-start", "--end")] for w in ("dev", "holdout", "smoke")], "pool" if "pool" in rp.base(c) else "contracts")
if __name__ == "__main__":
    f = {"selftest": selftest, "parents": parents, "replays": replays, "grade": grade, "score": score, "author": lambda: pool(author, jobs())}; f[sys.argv[1]]()
````

</details>

## 10. 结果（2026-12-25）

**不建议按现设计做全量。** 本次只量成本与可行性，对两条规则不下结论；两组之差的均值和方向没有计算。

| 条 | 条件 | 结果 | |
|---|---|---|---|
| R1 | 父策略重现 ≥ 90% | 12/19（63%） | 没过 |
| R2 | 完成的对 ≥ 80% | 16/20（80%），刚好在线上 | 过 |
| R3 | 要开始的对 ≤ 185 | 68 | 过 |
| R4 | 2 个并行 ≤ 14 天 | 9.3 天 | 过 |
| R5 | 模型费用 ≤ 1,500 美元 | 94 美元 | 过 |

### 成本与离散度

| | 快线（18 对） | 慢线（2 对） |
|---|---|---|
| 每对工作小时（回放加模型） | 0.62 | 14.46 |
| 每对模型费用（标价，美元） | 1.37 | 1.41 |
| 完成的对 | 16 | 0 |

- 提议 39/40 就绪，29 个第一次就过。失败的尝试：试跑 12 次、复核 4 次、改动格式 1 次。
- 配对回放 131 次（55 次试跑、76 次开发期与留出期），38.7 小时；父策略 19 次，1.9 小时。模型调用 139 次，27.42 美元；分类另 40 次，1.01 美元。
- 留出期夏普差的标准差 0.523，95% 区间 [0.383, 0.826]；开发期 0.749。16 对里有 15 对两组的留出期收益不同。
- 全量投影（一个部件）：需要 54 对，开始 68 对。区间两端是 37 对、5.0 天和 169 对、23.0 天；线内聚类乘 1.5 时是 102 对。
- 改到没碰过的职责（不进判定）：大胆指令 10/10，对照 8/10；取样 9/10，对照 8/10。

### 没完成的 4 对

| 对 | 线 | 原因 |
|---|---|---|
| 9 | 快 | 一个提议修了 2 次，试跑仍不过 |
| 6 | 快 | 一组有 17 个只挂单的限价单因会立即成交被拒，完整性检查不过 |
| 18 | 慢，`cs-funding-carry-v08` | 一组的留出期回放超过 6 小时上限 |
| 19 | 慢，`cs-liquidity-reversal-pool` | 两组同样失败，出在共用的部分：开发期 YFII 行情在 2022-04-12 终止时仍有持仓；留出期 YFI 有 4 个订单价格不在价格步长上 |

### 没重现的 7 个父策略

各行都与账本存的每日收益比较，容差 1e-6。夏普之差是本次减账本，同一批日子。

| 试验 | 线 | 第一个不同的日子 | 不同的天数 | 最大单日差 | 夏普之差 |
|---|---|---|---|---|---|
| `v0.5` 286 | `pa-sweep-reclaim` | 2023-11-12 | 3/1004 | 5.56e-05 | −0.0001 |
| `v0.5` 294 | `pa-sweep-reclaim` | 2023-11-12 | 2/1004 | 3.51e-05 | −0.0001 |
| `v0.5` 890 | `hf-short-exhaustion` | 2024-03-20 | 59/1004 | 2.71e-02 | −0.0726 |
| `v0.5` 905 | `hf-short-exhaustion` | 2024-03-20 | 64/1004 | 1.73e-02 | −0.0599 |
| `v0.5` 953 | `hf-short-exhaustion` | 2024-03-20 | 56/1004 | 2.77e-02 | −0.0288 |
| `v0.5` 993 | `hf-short-exhaustion` | 2024-03-20 | 57/1004 | 3.66e-02 | +0.0115 |
| `v0.6` 279 | `cs-liquidity-reversal-pool` | 2021-10-17 | 42/58 | 7.36e-03 | +0.3447（只有 58 天） |

- **`v0.5` 很可能是行情数据变了，没有证实。** 用的是原版镜像和原版主机代码，第一个不同的日子之前逐日相同。查过的 6 个 `v0.5` 父策略（286、294、356、386、953、993）输入指纹都与账本不同，其中 356 和 386 的收益仍完全一致。
- 286 与 294 的日子落在 0.7.0 更正过的 2023-11 分钟线里。另外四个都从 2024-03-20 分开；以 953 为例，那天多出一笔 BTC 交易。是哪份数据变了没有找到。这条线用的 DOGE、XRP、BNB 持仓指标是本次重新下载的。
- **`v0.6` 279 的原因未定。** 它按预注册只重放 60 天，短窗口本身会改合约名（`TLMUSDT` 而不是账本的 `TLMUSDT-E1`），审计也因清单里有 2021 年尚未上市的合约而拒绝。没有重放整段来区分。
- 同一对的两组用同一份数据，所以数据变动不会偏向某一组；但基线不再是账本里的那一个。

### 与预测比

重现率预测 100%，实际 63%。完成 16 对，在预测的 16–18 内。第一次就过 73%，预测 60%。离散度 0.52，低于预测的 0.6–1.3。慢线每对 14.5 小时，约为预测 7 小时的两倍。

### 读这些数要注意

- **投影对慢线偏乐观。** 完成率 80% 几乎全由快线得来，慢线两对都没完成，离散度也只来自快线。若按快线 16/18、慢线 0/2 和抽样框的 106:79 混合，要开始约 106 对、约 14.4 天，R4 也会不过。这是看到结果后算的，不改判定。
- 慢线只有 2 对，失败率仍几乎没有量到。
- 若只做快线，一个部件约需开始 61 对（抽样框剩 106 对），约 0.8 天、84 美元。这也是事后算的；要做须另行预注册，结论也只适用于快线，由所有者决定。

### 与预注册不同的地方

1. 协调会话要求降低负载：先 1 个并行，5 分钟负载低于 14 才用 2 个，高于 16 回到 1 个；慢线的长回放单独跑。每次回放另有进程组强制终止作后备。样本、种子、窗口都没变。
2. 比较脚本修了两处：试验号按文本比较；去掉交易开始前的预热日，账本不存这些天。
3. 模型时间取调用自己报告的时长，不含排队。
4. 市场副本缺 DOGE、XRP、BNB 的持仓指标（2021-12 至 2026-10）。用户同意后下载（"Download them"），只写进 `/tmp` 副本，校验和全部通过；父策略 890 和 905 因此重跑。
5. 父策略 279 先误用了窗口内的合约池，改用它自己的合约清单后重跑，同样的 42 天不同。
6. 上文引用的 `answer.md` 里有三行编辑标记，各在行首加了一个空格，否则仓库的合并冲突检查会误报。实际使用的文件和它的 sha256 没变。

所有回放只写 `/tmp`，没有用 `ledger temp`，没有碰活动账本、Paper 或 Live。结束时本试验的容器和卷都是 0 个。
