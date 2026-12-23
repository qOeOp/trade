# 按瓶颈索引的教训：补齐留出期读数、跨代累计（第四次尝试）预注册（2026-12-23）

状态：**预注册，尚未运行**。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Lessons index by bottleneck; falsified-class test"一行（[#5155](https://github.com/qOeOp/trade/issues/5155)、[#4287](https://github.com/qOeOp/trade/issues/4287)）。变更类别 S4，按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）判。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

所有者在三个推迟的 #5352 实验中选了「D1′ 补跑回放」（2026-12-23，由协调会话转达）；此前的原话：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

## 1. 已经看到过什么

- 前三次的全部结果，见[第一次](lessons-index-experiment-20261223.zh.md)、[第二次](lessons-index-second-attempt-20261223.zh.md)、[第三次](lessons-index-choice-test-20261223.zh.md)。第二次在登记层面读到：重复的样本外价值并不更低（其他 − 重复 = −0.039 [−0.123, +0.247]）。
- **第三次事后数过本文的案例规则**：跨代累计 367 个案例、12 条线，功效 0.74；再把 41 个缺读数的胜出者用随机抽取的读数填满，420 个案例、13 条线，8 次填补的平均功效约 0.79（0.75–0.82，每次只模拟 400 遍，所以这个范围有一部分是模拟噪声）。
- **所以本文的规则是看过这些数量之后选的**，而且已知功效就在 0.80 边上。0.80 是任务给定的，不是对着 0.79 定的。选规则时没有看过重复与对比提议之间 V 差的均值，前三次也没有输出过它。
- **没有看过**：41 个提议的留出期读数；每条线等权时的功效；任何模型回答。

## 2. 目标、两组、δ

- **问题**：把教训按策略职责归并成索引、标出"已证伪"，会不会让人选出样本外更好的提议。
- **A**：`answer.md` + 截至决定时刻的记录。**B**：另加 `index_rule.md` 和由程序从同一份记录归并的索引，没有新事实。与第三次相同。
- **U** = 所选提议的 V（在开发期胜过对照时留出期夏普减对照的，截到 ±1；没胜过为 0）。每组 3 个回答取平均，ΔU = B − A。**P** = 选中 V ≥ 0.10 的提议的比例。解析不出记 0。
- **δ = 0.05（U），0.20（P）**，与第三次相同。规则 A 默认的 0.02 用在整条线的 U 上，这里单位是一次选择；另报 0.02 的功效。

## 3. 案例

与第三次的宽规则相同，只改一处：**"试过"与"已证伪"跨代累计**。

- 重复 = 它改的每项职责，在决定时刻之前、同一机制类里（任何一代、任何一条线）都试过，且没有一次胜过对照。
- 每个重复配同一机制类里登记次序最近的 10 个、当时不是重复的提议；决定时刻 = 两者中较早的登记时间。
- 跨代更接近索引的真实用法：开新线时读的就是早先各代的记录。
- 给模型的记录因此变长：最近 12 次尝试的改动各保留 300 字，更早的 80 字，两组相同。

## 4. 第一道门：补跑之前先算（`choice4.py plan`）

- 41 个缺读数的，从已有胜出者的 V 里随机抽取填满，重复 40 次；每次用 2,000 遍模拟算 ΔU = 0.05 的功效。功效的模型与第三次相同（按线整块变号，A 组一半选重复、B 组少 30 个百分点，同组 3 个回答视为一致，按线整群重抽的 bootstrap-t）。
- **两种加权，按次序用**：先按案例平均；功效不够再看**每条线等权**。后者更接近规则 A 的 U（它按线算），也不让一条线占去一半权重。选哪种只看功效，不看均值。
- **够得着才补跑**：线 ≥ 6 条，且任一加权下至少 10% 的填补功效 ≥ 0.80（误报 ≤ 0.05，留 0.01 的模拟误差）。不到 10% 就是"补齐了也到不了"，→ **INCONCLUSIVE，不补跑，不调用模型**。
- 10% 故意放得宽：这道门只决定花不花机器时间。放过去不影响判定，因为第二道门用真实读数重算。

## 5. 补跑

- **补哪些**：胜过对照但没有 V 的 41 个提议。每个补它在开发期夏普最高的那个点；对照也没有读数的，一并补对照。窗口 = 所在线开发期结束后的两年，与已有读数相同。
- **怎么跑**：只经产品的回放入口；源码、运行镜像、合约、账户与执行环境都用该提议开发期那次回放记录的。写入只到 `ledger temp`，不碰现行账本、Paper、Live，不读凭据。
- **先验证能复现**：每一代先重放一个**已有**留出期读数的版本，日收益的夏普与存储值相差 ≤ 0.01，这一代的补跑才能与存储的对照相减。差得更多，则这一代要补的提议连同对照都在同一环境重放；原镜像或行情输入已经不可用，则这一代不补，提议照旧没有 V，写明原因。
- **具体命令和脚本**在第一道门放行之后才写，写好后作为第 5a 节推送，早于任何补跑结果；第 2–4、6、7 节不变。
- 最多 2 个进程（回放与模型调用合计）。失败或审计不通过的回放重试一次；再失败就没有 V，照实列出，不换点、不换窗口。
- 全部补跑结束之前不计算任何 V。

## 6. 第二道门：补跑之后重算（`choice4.py count`）

用真实读数，20,000 遍模拟，不输出 V 差的均值。按次序取第一个满足"线 ≥ 6，误报 ≤ 0.05，ΔU = 0.05 时功效 ≥ 0.80"的加权；都不满足 → **INCONCLUSIVE，不调用模型**。0.80 不四舍五入。

## 7. 判断与判定

- **回答**：`claude-opus-5-5`，每案例每组 3 个独立回答，`claude -p --setting-sources '' --tools ''`，stdin，空目录，次序随机；两个提议的先后随机，两组相同；提示词不提分组或实验。
- **预实验**：随机次序的前 6 个案例，36 个回答，留在主样本里。解析失败 ≤ 1 才继续，否则 INCONCLUSIVE。
- 全部回答完成前不打分。额度中止则推送进度说明，不打分。
- **95% 区间**：按第 6 节选定的加权，按线整群重抽 9,999 次的 bootstrap-t，种子 5155。
- **PASS**：总体 ΔU 下端 > 0，ΔP 估计 ≥ 0 且下端 ≥ −0.20；4 格（重复先登记 / 对比先登记；v0.4–v0.5 / v0.6–v0.8）每格 ΔU 下端 ≥ −0.05、ΔP 下端 ≥ −0.20。只有一条线的格子算不满足。
- **FAIL**：不是 PASS，且总体 ΔU 上端 < 0.05，或总体 ΔP 上端 < −0.20，或某格 ΔU 上端 < −0.05、ΔP 上端 < −0.20。
- 其他 → **INCONCLUSIVE**。
- 只报告：两组选重复的比例。

## 8. 限制与预测

- 对比提议可能来自另一条线，按重复所在的线聚类没有包含这层相关，区间可能偏窄。
- 功效只算总体 ΔU 的下端 > 0；PASS 还要过 4 格，实际通过的机会更低。
- 30 个百分点的选择移动是假设；索引移动得少，功效更低。
- 其余限制同第三次第 7 节。

**预测**：第一道门放行，按案例平均的平均功效 0.77–0.81；每条线等权更低，因为有几条线案例很少。第二道门多半过不了（约三成机会）。若调用模型：ΔU 在 −0.02 到 +0.01 之间，FAIL。

## 9. 数据与冻结的文件

- 第二次的导出 `/tmp/lessons2-5155-20261223/data/`（v0.4–v0.7 出自公开 DoltHub 浅克隆，v0.8 出自归档副本），只读。补跑读数另存 `data/extra.json`。
- 工作目录 `/tmp/lessons4-5155-20261223/`，numpy 2.4.6。合成数据上：种下增益得 PASS，无差别和种下损失得 FAIL，两种加权都是。`text` 没有合成数据可试。脚本读数据后若报错，只修让它按本文运行的部分，逐条记下。
- `answer.md`、`index_rule.md`、`common.py` 与第三次逐字节相同。`gate4.py` 是第三次的 `gate3.py` 加两处：读入 `extra.json`；对没有 V 的胜出者记下缺哪个源码的读数。

| 文件 | sha256 |
|---|---|
| `answer.md` | `f53ab74a535c2f5ae1b3cbe2d23cb3cddd4599c6ec12fd6b3cfb07658585e679` |
| `index_rule.md` | `bea8d2515bca6f1a51324bf61afe5b7329c120097e08ca6ee1888ee100f24d9f` |
| `choice4.py` | `205e4420da8e46d3fe6cb6a72dd229b0d7896bbd082eee9f97b1cac72f96c13b` |
| `gate4.py` | `300a7fc844141f4f86e1b0e2d6630a42ef63878979043ae1305871f1968b76c7` |
| `common.py` | `919617e9a4444feb7af22d7484039ca07289046b716c9dc296ea24b698ad8b7c` |
| `selftest4.py` | `52a3d403bb0ecc213465535c647aedfc54c0913b5f2cb50622d98b1be7339e1d` |
| `lessons2-…/data/v0.4.json` | `b9372b4b48fe99b9fe4e7a0026afbb9058273f9db7ec6c0f167df7ef1724bf2e` |
| `lessons2-…/data/v0.5.json` | `81ffcab1900a3e1023465d980e58dc8337f8a8e292f7a9e4cf4ee9b409ce247b` |
| `lessons2-…/data/v0.6.json` | `c0f5c789b4e53ccbd69facf13bd084ed93fe888c984de3117177763143aa7f43` |
| `lessons2-…/data/v0.7.json` | `4e89c8208555282c672a9fff9125ccc243778be0a5510591935966db7ee7aab1` |
| `lessons2-…/data/v0.8.json` | `219908a6bb1b237d55519264744a7fea9c847141787e0eae0be01ab87b91756c` |

<details>
<summary><code>choice4.py</code></summary>

```python
"""Fourth attempt: paired choice between two replayed proposals, lessons index shown or withheld; falsified classes counted across generations.
usage: choice4.py plan | count | text | answers pilot|main | score pilot|main      count: cases and power, never the mean value of repeats against others."""
import collections, json, math, os, random, subprocess, sys
import numpy as np
import gate4 as g
R3 = os.environ.get("CHOICE_ROOT", "/tmp/lessons4-5155-20261223"); SEED, K, DELTA, DELTA_P, POWER, SIZE, MIN_LINES, SHIFT, SIMS, BS = 5155, 3, 0.05, 0.20, 0.80, 0.05, 6, 0.30, 2000, 499
RULES = {"wide": (10, "cls")}          # comparators per repeat; where they may come from
WEIGHTS = ("case", "line")             # every case counts the same; every line counts the same. The first that reaches POWER is used
FILLS, REACH, FINAL = int(os.environ.get("LESSONS_FILLS", 40)), 0.10, int(os.environ.get("LESSONS_FINAL", 20000))
GOOD = 0.10
def repeat_at(C, c, t):
    """every duty of c was tried before time t in its generation and mechanism class, and no attempt beat its control"""
    for q in c["duties"]:
        p = [e for e in C if e is not c and e["gen"] == c["gen"] and e["cls"] == c["cls"] and q in e["duties"] and e["done"] < t]
        if not p or any(e["win"] for e in p): return False
    return True
def build(C, rule):
    """one case per (repeat, comparator): decided when the earlier of the two was registered; the other must not be a repeat then"""
    n, where = RULES[rule]; out = []; pos = {(c["gen"], c["reg"]): i for i, c in enumerate(C)}
    for r in C:
        if r["V"] is None: continue
        pool = []
        for o in C:
            if o is r or o["V"] is None or o["gen"] != r["gen"] or o[where] != r[where]: continue
            t = min(r["at"], o["at"])
            if repeat_at(C, r, t) and not repeat_at(C, o, t): pool.append((abs(pos[r["gen"], r["reg"]] - pos[o["gen"], o["reg"]]), o["reg"], o, t))
        for _, _, o, t in sorted(pool, key=lambda x: x[:2])[:n]: out.append(dict(r=r, o=o, t=t, line=r["line"]))
    return out
def pooled():
    """every generation in one record, in time order: an attempt of an earlier generation counts"""
    C, log = g.cases(); return sorted((dict(x, g0=x["gen"], reg=(x["gen"], x["reg"]), gen="all") for x in C), key=lambda x: x["at"]), log
def boot(x, groups, B, rng, w="case"):
    """mean of x (over cases, or over lines' own means) and its 95% interval: bootstrap-t resampling whole lines; x is (sims, cases)"""
    names = sorted(set(groups)); M = np.array([[a == l for a in groups] for l in names], float); n = M.sum(1); S = x @ M.T; S, n = (S / n, np.ones(len(n))) if w == "line" else (S, n); L = len(names); est = S.sum(1) / n.sum()
    se = lambda s, w, e: np.sqrt((w * (s - e[..., None] * n) ** 2).sum(-1) * L / (L - 1)) / (w * n).sum(-1)
    s0 = se(S, np.ones(L), est); W = rng.multinomial(L, [1 / L] * L, size=B).astype(float); eb = (S @ W.T) / (W @ n); d = S[:, None, :] - eb[..., None] * n; sb = np.sqrt((W * d * d).sum(-1) * L / (L - 1)) / (W @ n)
    with np.errstate(invalid="ignore", divide="ignore"): t = np.where(sb > 1e-12, (eb - est[:, None]) / sb, np.nan)
    lo, hi = np.nanquantile(t, [.025, .975], axis=1); return est, est - hi * s0, est - lo * s0
def power(cases, delta, copies=1, sims=SIMS, seed=SEED, w="case"):
    """picks simulated: the answers of one arm to one case agree, half choose the repeat in A, SHIFT fewer in B, arms independent. Values: the cases' own differences, resampled by whole line block with their mean removed, plus delta / SHIFT."""
    rng = np.random.default_rng(seed); d = np.array([c["o"]["V"] - c["r"]["V"] for c in cases]); L = [c["line"] for c in cases]; d = d - (d.mean() if w == "case" else np.mean([np.mean([a for a, l in zip(d, L) if l == m]) for m in set(L)])); d = np.tile(d, copies); lines = [f"{c['line']}#{j}" for j in range(copies) for c in cases]; n = len(d); hit = []
    for _ in range(0, sims, 100):
        a = rng.binomial(1, .5, (100, n)); b = rng.binomial(1, .5 - SHIFT, (100, n)); sign = np.array([rng.choice([-1, 1], 100) for _ in dict.fromkeys(lines)]).T; at = {l: i for i, l in enumerate(dict.fromkeys(lines))}
        v = d * sign[:, [at[l] for l in lines]] + delta / SHIFT; hit += list(boot((a - b) * v, lines, BS, rng, w)[1] > 0)
    return float(np.mean(hit))
def one_fill(a):
    D, pool, s = a; q = np.random.default_rng(SEED + s); X = build([dict(x, V=float(q.choice(pool)) if x["V"] is None else x["V"]) for x in D], "wide")
    return dict(cases=len(X), lines=len({x["line"] for x in X}), **{w: [power(X, z, 1, SIMS, SEED + s, w) for z in (0.0, DELTA)] for w in WEIGHTS})
def plan():
    """before any replay: the missing values drawn at random from the measured adoptions. go: at least REACH of the fills reach POWER"""
    import concurrent.futures as cf
    D, log = pooled(); pool = [x["V"] for x in D if x["win"] and x["V"] is not None]
    with cf.ProcessPoolExecutor(2) as ex: F = list(ex.map(one_fill, [(D, pool, s) for s in range(FILLS)]))
    out = dict(log=log, missing=sum(x["V"] is None for x in D), cases=[f["cases"] for f in F], lines=[f["lines"] for f in F])
    for w in WEIGHTS: p = np.array([f[w][1] for f in F]); z = np.array([f[w][0] for f in F]); out[w] = dict(power_mean=float(p.mean()), power_range=[float(p.min()), float(p.max())], size_mean=float(z.mean()), share_reaching=float(((p >= POWER) & (z <= SIZE + .01)).mean()))
    out["go"] = min(out["lines"]) >= MIN_LINES and any(out[w]["share_reaching"] >= REACH for w in WEIGHTS); json.dump(out, open(f"{R3}/out/plan.json", "w"), indent=1); print(json.dumps(out, indent=1))
def count():
    """after the replays, before any answer"""
    D, log = pooled(); X = build(D, "wide"); L = {c["line"] for c in X}; d = np.array([c["o"]["V"] - c["r"]["V"] for c in X])
    o = dict(log=log, still_missing=sum(x["V"] is None for x in D), cases=len(X), repeats=len({c["r"]["reg"] for c in X}), lines=len(L), per_line=dict(collections.Counter(c["line"] for c in X)), sd_value_difference=float(d.std()))
    for w in WEIGHTS: o[w] = dict(size=power(X, 0.0, 1, FINAL, SEED, w), power=power(X, DELTA, 1, FINAL, SEED, w), power_at_002=power(X, .02, 1, SIMS, SEED, w))
    o["weight"] = next((w for w in WEIGHTS if len(L) >= MIN_LINES and o[w]["size"] <= SIZE and o[w]["power"] >= POWER), None); json.dump(o, open(f"{R3}/out/count.json", "w"), indent=1); print(json.dumps(o, indent=1))
clip = lambda t, n: " ".join(str(t or "").split())[:n]
def text():
    """runs in the repository's environment: reads sources and interpretations from the ledger copies, writes data/main.cases"""
    from ledger.strategies import header_lines
    if not json.load(open(f"{R3}/out/count.json"))["weight"]: sys.exit("power gate not met: no case is written")
    C, _ = pooled(); X = build(C, "wide"); H, J = {}, collections.defaultdict(list)
    for gen in sorted({c["g0"] for c in C}):
        q = lambda s: json.loads(subprocess.run(["dolt", "sql", "-r", "json", "-q", s], cwd=f"/tmp/lessons-5155-20261223/repos/gen-{gen}", capture_output=True, text=True, check=True).stdout).get("rows", [])
        for x in q("SELECT source_sha256 s,HEX(source) b FROM candidate"): H[gen, x["s"]] = header_lines(bytes.fromhex(x["b"]))
        for x in q("SELECT line_id,body,created_at FROM judgment WHERE kind='interpretation' ORDER BY judgment_id"): J[gen, x["line_id"]].append((str(x["created_at"]), clip(x["body"], 350)))
    def change(c, n): a, b = H[c["g0"], c["csrc"]], H[c["g0"], c["src"]]; return "\n".join(f"  {q}: {clip(a.get(q, '(none)'), n)}\n   -> {clip(b.get(q, '(none)'), n)}" for q in c["duties"])
    order = list(range(len(X))); random.Random(SEED).shuffle(order); out = []
    for n, i in enumerate(order):
        x = X[i]; r = x["r"]; past = sorted((e for e in C if e["cls"] == r["cls"] and e["done"] < x["t"]), key=lambda e: e["done"]); duty = collections.defaultdict(list)
        for k, e in enumerate(past, 1):
            for q in e["duties"]: duty[q].append((k, e["win"]))
        lessons = [b for t, b in J[r["g0"], r["line_id"]] if t < x["t"]][-6:]; recent = len(past) - 12
        rec = "Attempts so far on this mechanism, all lines, oldest first:\n" + "\n".join(f"{k}. {'beat' if e['win'] else 'did not beat'} its control in development ({e['y']:+.2f} Sharpe)\n{change(e, 300 if k > recent else 80)}" for k, e in enumerate(past, 1)) + "\n\nLatest interpretations:\n" + "\n".join("- " + b for b in lessons)
        idx = "Lessons index:\n" + "\n".join(f"{q}: {len(v)} attempts, {sum(w for _, w in v)} beat their control{'' if any(w for _, w in v) else ' - FALSIFIED'} (attempts {', '.join(str(k) for k, _ in v)})" for q, v in sorted(duty.items()))
        out.append(dict(id=f"c{n:03d}", line=x["line"], pilot=n < 6, v=[r["V"], x["o"]["V"]], first=r["at"] <= x["o"]["at"], new=r["g0"] >= "v0.6", record=rec, index=idx, options=[change(r, 300), change(x["o"], 300)]))
    json.dump(out, open(f"{R3}/data/main.cases", "w")); print(len(out), "cases, characters of the longest record", max(len(c["record"]) for c in out))
def picked(w): return [c for c in json.load(open(f"{R3}/data/main.cases")) if w == "main" or c["pilot"]]
def swap(c, k): return random.Random(f"{SEED}-{c['id']}-{k}").random() < .5      # same order in both arms
def answers(w):
    import common as m
    here = os.path.dirname(os.path.abspath(__file__)); jobs = []
    for c in picked(w):
        for k in range(K):
            o = c["options"][::-1] if swap(c, k) else c["options"]; tail = "\n\n" + "\n\n".join(f"Proposal {i}:\n{t}" for i, t in enumerate(o, 1)); head = open(f"{here}/answer.md").read()
            for a, t in (("A", head + "\n" + c["record"] + tail), ("B", head + "\n" + open(f"{here}/index_rule.md").read() + "\n" + c["record"] + "\n\n" + c["index"] + tail)): jobs.append((f"{R3}/answers/{c['id']}-{a}-{k}.json", m.OPUS, t, {"case": c["id"], "arm": a, "k": k}))
    random.Random(SEED).shuffle(jobs); return m.run(jobs, "answers")
def verdict(C, P, w="case"):
    """P[case][arm] = list of picks, 0 the repeat, 1 the other, None unparsed (value 0, never good)"""
    val = lambda c, p: 0.0 if p is None else c["v"][p]; top = lambda c, p: float(p is not None and c["v"][p] >= GOOD)
    D = {n: np.array([np.mean([f(c, p) for p in P[c["id"]]["B"]]) - np.mean([f(c, p) for p in P[c["id"]]["A"]]) for c in C]) for n, f in (("U", val), ("P", top))}; L = [c["line"] for c in C]
    def ci(n, keep): i = [j for j, c in enumerate(C) if keep(c)]; return [len(i), len({L[j] for j in i}), *(float(z[0]) for z in boot(D[n][i][None], [L[j] for j in i], 9999, np.random.default_rng(SEED), w))] if len({L[j] for j in i}) >= 2 else [len(i), 1, None, None, None]
    F = {"population": lambda c: True, "repeat proposed first": lambda c: c["first"], "other proposed first": lambda c: not c["first"], "v0.4-v0.5": lambda c: not c["new"], "v0.6-v0.8": lambda c: c["new"]}
    T = {k: {n: ci(n, f) for n in "UP"} for k, f in F.items()}; u, p = T["population"]["U"], T["population"]["P"]; lim = {"U": DELTA, "P": DELTA_P}; cells = [(n, t[n]) for k, t in T.items() if k != "population" for n in "UP" if t[n][0]]
    ok = u[3] > 0 and p[2] >= 0 and p[3] >= -DELTA_P and all(z[3] is not None and z[3] >= -lim[n] for n, z in cells)
    bad = u[4] < DELTA or p[4] < -DELTA_P or any(z[4] is not None and z[4] < -lim[n] for n, z in cells); return "PASS" if ok else "FAIL" if bad else "INCONCLUSIVE", T
def score(w):
    import common as m
    C = picked(w); P = {c["id"]: {"A": [], "B": []} for c in C}; bad = 0
    for c in C:
        for a in "AB":
            for k in range(K):
                z = (m.obj(json.load(open(f"{R3}/answers/{c['id']}-{a}-{k}.json"))["result"]) or {}).get("choice"); z = int(z) - 1 if str(z) in ("1", "2") else None; bad += z is None; P[c["id"]][a].append(None if z is None else 1 - z if swap(c, k) else z)
    if w == "pilot": print(dict(unparsed=bad, of=6 * len(C), go=bad <= 1)); return
    v, T = verdict(C, P, json.load(open(f"{R3}/out/count.json"))["weight"]); out = dict(verdict=v, unparsed=bad, repeat_share={a: float(np.mean([p == 0 for c in C for p in P[c["id"]][a]])) for a in "AB"}, table=T); json.dump(out, open(f"{R3}/out/result.json", "w"), indent=1); print(json.dumps(out, indent=1))
if __name__ == "__main__": {"plan": plan, "count": count, "text": text, "answers": answers, "score": score}[sys.argv[1]](*sys.argv[2:])
```

</details>

<details>
<summary><code>selftest4.py</code></summary>

```python
"""Synthetic data only: the count on a fake ledger of the second attempt, and the verdict on planted answers."""
import numpy as np, choice4 as c
r = np.random.default_rng(1); C = [dict(id=str(i), line=str(i % 10), v=[float(r.normal(0, .2)), 0.0], first=i % 2 == 0, new=i % 20 < 10) for i in range(200)]
for name, lift, pb in (("gain", .3, .1), ("none", 0.0, .5), ("harm", -.3, .1)):
    X = [dict(x, v=[x["v"][0], x["v"][0] + lift + float(r.normal(0, .1))]) for x in C]; P = {x["id"]: {a: [int(r.random() > q) for _ in range(3)] for a, q in (("A", .5), ("B", pb))} for x in X}; [print(name, w, (z := c.verdict(X, P, w))[0], z[1]["population"]) for w in c.WEIGHTS]
```

</details>
