# 按瓶颈索引的教训：补齐留出期读数、跨代累计（第四次尝试）预注册（2026-12-23）

状态：**INCONCLUSIVE，所有者在登记的终点之前停止（2026-12-25），结果见第 10 节**。第 1–9 节是预注册原文，未改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Lessons index by bottleneck; falsified-class test"一行（[#5155](https://github.com/qOeOp/trade/issues/5155)、[#4287](https://github.com/qOeOp/trade/issues/4287)）。变更类别 S4，按 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（规则 A）判。只做实验：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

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

## 5a. 补跑的命令和脚本（2026-12-24 写，早于任何补跑结果；第 2–4、6、7 节未改）

**第一道门**：420 个案例，填满 41 个的 13 条线。按案例加权的功效平均 0.764（0.524–0.851），45% 的填补 ≥ 0.80，放行。

**能补 23 个，不是 41 个**：另外 18 个里，17 个已有失败的留出期回放，1 个回放通过但夏普算不出；这些不补，照旧没有 V：同一源码、同一镜像、同一窗口再放一次，预计还是同样的审计结果。这比第 5 节写的 41 个少，是读到失败记录后、任何补跑之前定的。只填这 23 个时：409 个案例、13 条线，功效平均 0.777（0.683–0.836），37.5% 的填补 ≥ 0.80，仍过第一道门的 10%。连同 3 个缺读数的对照，共 **26 次回放**：

| 线 | 记录的构建 | 镜像 | 行情日 | 回放数 | 参数取自的 trial |
|---|---|---|---|---|---|
| v0.6/cs-funding-carry-pool | `ac57c2d93` | `54082e96` | 2026-11-30 | 7 | 8, 6, 22, 26, 28, 36, 40 |
| v0.6/cs-funding-carry-pool | `25891e93a` | `beed6c55` | 2026-11-30 | 2 | 57, 59 |
| v0.6/cs-liquidity-reversal-pool | `dde382357` | `621f1535` | 2026-12-04 | 7 | 239, 219, 252, 259, 255, 262, 265 |
| v0.6/cs-liquidity-reversal-pool | `453c80322` | `89e880a2` | 2026-12-04 | 4 | 279, 298, 308, 317 |
| v0.8/cs-funding-carry-v08 | `bac701ec0` | `265dfddc` | 2026-12-11 | 6 | 1189, 75, 1205, 1219, 1229, 1242 |

- **若 v0.6 补不成**：只补 v0.8 的 6 个时功效平均 0.767、最高 0.797，40 次填补没有一次 ≥ 0.80，按案例和按线都是。那样就 INCONCLUSIVE，不再补跑。

**入口**：用产品的 `replay.entry.replay_unrecorded`，它与正式回放走同一条路（钉住的镜像、导出的行情、配置探测、运行器、审计器），但不在任何账本里登记 trial。不用另外两条路，因为 `explore` 拒绝留出期窗口，而 `line history` 是产品自己的收盘流程。绕开的是"留出期只在收盘时读一次"的登记限制：这些线都在已归档的世代里，读数只进 `/tmp`，不回写，也不用来选策略。

**环境**：参数取自该提议开发期那次回放，只把窗口换成 2024-10-01 至 2026-10-01，预热长度不变。

- **v0.8** 用本仓库当前代码的入口，`ledger temp` 里只存生命周期证据。
- **v0.6** 用各次回放记录的构建自己的入口（`git archive` 到 `/tmp`，自带 `.venv`）。原因：#5065 改了最小变动价位的写法，#5640 改了 K 线成交量，v0.6 的回放都早于两者。不打开账本，证据字节取自只读副本。
- 四份 v0.6 副本的 `market/instrument.py` 相同，都加了 #5101 的 `inferred` 函数：行情目录已不再存放下架合约推断出的条款，改为使用时计算，规则与 v0.6 导入时相同。产品代码未改。

**复现检查**（每代一个已有留出期读数的版本，限 0.01）：

| 代 | trial | 环境 | 结果 | 夏普差 | 最大日收益差 |
|---|---|---|---|---|---|
| v0.8 | 1899 | 当前代码 | 通过，730 天 | 0.00007 | 0.0003 |
| v0.6 | 140 | 当前代码 | **审计不通过**，63 个拒单，都是 YFIUSDT | 0.265 | — |
| v0.6 | 140 | 记录的构建 | 通过，730 天 | 0.00023 | 0.00001 |

- v0.6 第一次没有复现，查明是上面两处改动后换成记录的构建重做，才通过。换环境是第 5 节本来的要求（"执行环境用那次回放记录的"），第一次没有做到。
- 重建的 v0.6 行情导出，合约都是 638 个，配置与记录一致，但**导出哈希与 trial 140 存的不同**。账本只存总哈希，查不出是哪个文件。注册的检验是夏普差，不是哈希。
- 四个 v0.6 构建的导出都做过同样的核对：638 个合约，配置与记录一致。
- **没有覆盖到**：v0.6 只有 trial 140 一次通过的留出期回放，它在 funding-carry 线、行情日 2026-11-30。liquidity-reversal 线（2026-12-04，另两个构建）没有可比的读数，它的复现性是推断。
- v0.6 在同一镜像上存有 11 次审计不通过的留出期回放，所以这次也可能有一些不通过。

**运行规则**（`driver.py`）：

- 从 1 个进程开始；5 分钟负载低于 14 才开第 2 个，高于 16 就暂停第 2 个。只改进程数。
- 每次回放自身限时 16 小时；16.5 小时仍未结束，或容器消失满 20 分钟，用 SIGKILL 结束，并按确切名字删自己的容器。
- 失败或审计不通过的重试一次（共 2 次）。容器还没启动就结束的（镜像被本机清理、Docker 不可用）没有发生回放，不算一次，最多 5 次；这种情况在检查时出现过一次。
- 再不通过就没有 V，列出名单。`extra.py write` 在 26 个全部结束后才能运行，只读通过的，只打印个数。
- **提前停止**（`stop.py`）：每条线补完后，用第一道门同一条规则重算：回放没通过的提议（含对照没通过的）留空，其余仍随机填，40 次。能到 0.80 的填补不足 10%，就 INCONCLUSIVE，不再补跑，不调用模型。它只看通过与否，不读任何收益；v0.6 全部不通过时它会停，已试过。
- 次序：v0.6 funding-carry、v0.6 liquidity-reversal、v0.8 funding-carry-v08。`run.sh` 依次执行。

**到此为止的修正**：`extra.py` 起初把预热期的日子也算进比较，改为只取交易开始之后的，与账本存法一致。`driver.py` 起初没有重试审计不通过的回放，已按第 5 节补上，并用假回放试过。两处都早于任何补跑。

| 文件 | sha256 |
|---|---|
| `jobs.json` | `93cb58d84370c40f91c9b38ac5ad6192a57b5d1235cfbbfe4653d53bc9b8952a` |
| `replay4.py（v0.8 入口）` | `4d2460f25a1246059a4440303beef4773057be154878027e8510a6dbb48e27f1` |
| `replay_old.py（v0.6 入口）` | `7d133ed1607cb2d6b5da8710b0f7c1e87644f015fadcaa1b668d1b504fa2d975` |
| `driver.py` | `6151f7e8890c0ebc6e6498dab0450b63059e854a7fa3bfa198022ad05b387083` |
| `extra.py` | `1873f05a853ee5d48967b33597033f64ef67d080f6badcd0d3eb8d9a8649debb` |
| `stop.py` | `2601443ce2a48174b0eb92cea69b0d4ffd7f3949bc30804ef0f7cd96d8ca83fc` |
| `fillable.py` | `1036bc0f1c0fe076a45baedf92d32959cf83595c390712a6e7094fd9090cba05` |
| `run.sh` | `4a0a0fd8d16c30dc57ef226eae1e92e4cdd6c635dcdd9244d0c6c04204706bdb` |
| `加了 inferred 的 instrument.py` | `6767f914c68a6265758094c364156fff33c31e31696aad2c3d33cc7396796ec4` |

<details>
<summary><code>replay_old.py</code></summary>

```python
"""A v0.6 replay through the product's replay entry at the build revision the proposal's own replay recorded (git archive of it in old-<rev>), because later exports write other contract terms (#5065) and bar volumes (#5640).
Run from that directory. The lifecycle bundle's bytes come from the read-only ledger copy; no ledger is opened. Prints no return.
usage: replay_old.py probe JOB | run JOB"""
import contextlib, json, os, sys, time
sys.path.insert(0, os.getcwd()); sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))
import replay4 as n
R = n.R
def main(what, k):
    from replay import entry; from ledger import trials; from registration import seams, inputs as ri; from market import export
    j = json.load(open(f"{R}/data/jobs.json"))[k]; out = f"{R}/runs/{k}"; mk = json.load(open(os.path.expanduser("~/.local/share/trade/ledgers/market.json"))); src = n.source(j); t = time.time()
    if what == "run" and os.path.exists(f"{out}.json"): return
    b = j["argv"][j["argv"].index("--lifecycle-bundle") + 1]; files = {r["path"]: bytes.fromhex(r["b"]) for r in n.q(j["gen"], f"SELECT e.path,HEX(c.content) b FROM evidence e JOIN evidence_content c USING(sha256) WHERE e.bundle='{b}'")}
    ri.db.connect = lambda *a: contextlib.nullcontext(); ri.evidence.load_bundle = lambda conn, name: dict(files=files)
    real = export.export_catalogs; export.export_catalogs = lambda *a, **y: real(*a, **{**y, "workers": 1, "root": f"{R}/old-exports"})      # the machine limit; one export per window, kept and shared
    whole = entry._export; entry._export = lambda m, at, argv, fresh, *x, **y: whole(m, at, argv, False, *x, **y)
    open(f"{out}.owned", "a").write(f"pid {os.getpid()}\n")
    if what == "probe":
        _, x = entry._export(mk, j["market_day"], j["argv"], False, None); ident = seams.current.resolve_runtime(j["image"])
        try: ins = seams.current.inspect_runtime(ident, list(j["argv"]), x); print(k, "contracts", len(x["symbols"]), "config as recorded:", trials.comparable_config_sha256(ins.get("effective_config")) == j["cfg"], "export as recorded:", x["identity"]["export_content_sha256"] == j["export"], round(time.time() - t), "s", x["root"])
        finally: ri.cleanup(x)
        return
    d = entry.replay_unrecorded(mk, j["market_day"], src, j["entry"], j["image"], j["argv"], entry.Path(out), f"lessons-{k}", timeout=float(os.environ.get("REPLAY_SECONDS", 16 * 3600)), research=None)
    ins = json.load(open(f"{d['path']}/runtime-inspection.json")); d |= dict(config_as_recorded=trials.comparable_config_sha256(ins.get("effective_config")) == j["cfg"], minutes=round((time.time() - t) / 60, 1)); json.dump(d, open(f"{out}.json", "w"), default=str)
    print(k, d["status"], [p.get("code") for p in d["problems"]], "config as recorded:", d["config_as_recorded"], d["minutes"], "min", flush=True)
if __name__ == "__main__": main(*sys.argv[1:])
```

</details>

<details>
<summary><code>driver.py</code></summary>

```python
"""Runs replay jobs one at a time, two while the 5-minute load is below 14, one again above 16 (the second is paused, not lost).
Each replay has its own timeout; a caller still there after it, or without a container for 20 min once one ran, is killed with SIGKILL and its containers removed by exact name.
usage: driver.py JOB... | leftovers"""
import json, os, signal, subprocess, sys, time
R = os.environ["CHOICE_ROOT"]; INNER, OUTER, IDLE = 16 * 3600, 16.5 * 3600, 1200; J = json.load(open(f"{R}/data/jobs.json"))
def run(*a):
    try: return subprocess.run(a, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired: return subprocess.CompletedProcess(a, 1, "", "timed out")      # a slow Docker is asked again in the next round
stages = lambda k: [f"lessons-{k}-native", f"lessons-{k}-audit", f"lessons-{k}-native-fill", f"lessons-{k}-audit-fill"]
def tree(k): return f"{R}/old-{J[k]['rev'][:9]}" if J[k]["gen"] == "v0.6" else None      # v0.6: the recorded build's own replay entry
def command(k): return ["nice", "-n", "10", f"{tree(k)}/.venv/bin/python3" if tree(k) else sys.executable, f"{R}/scripts/replay{'_old' if tree(k) else '4'}.py", "run", k]
def names(k):
    n = set(stages(k)); f = f"{R}/runs/{k}.owned"
    if os.path.exists(f): n |= {l.split()[1] for l in open(f) if l.startswith("container ")}
    return n
def alive(): return {l.split("\t")[0]: l.split("\t")[1] for l in run("docker", "ps", "-a", "--format", "{{.Names}}\t{{.State}}").stdout.splitlines() if l}
def clean(k): return [n for n in names(k) & set(alive()) if run("docker", "rm", "--force", n).returncode == 0]
def leftovers():
    a = alive(); c = sorted(n for k in J for n in names(k) if n in a); v = set(run("docker", "volume", "ls", "-q").stdout.split()); o = sorted({l.split()[1] for k in J if os.path.exists(f"{R}/runs/{k}.owned") for l in open(f"{R}/runs/{k}.owned") if l.startswith("volume ")} & v); print("own containers left", len(c), c, "own volumes left", len(o), o, flush=True)
def passed(k): f = f"{R}/runs/{k}.json"; return os.path.exists(f) and json.load(open(f))["status"] == "passed"      # failed or refused by its audit: tried once more
def say(*a): print(time.strftime("%m-%d %H:%M"), *a, "load5 %.1f" % os.getloadavg()[1], flush=True)
def main(todo):
    todo = [k for k in todo if not os.path.exists(f"{R}/runs/{k}.json")]; live, tries, paused, early_ends = {}, {}, None, {}
    while todo or live:
        load = os.getloadavg()[1]; seen = alive()
        for k, (p, t, last) in list(live.items()):
            if any(n in seen for n in stages(k)[:2]): live[k][2] = time.time()
            stuck = p.poll() is None and (time.time() - t > OUTER or (last and time.time() - last > IDLE))
            if stuck: os.killpg(p.pid, signal.SIGKILL); p.wait(); say(k, "KILLED, removed", clean(k))
            if p.poll() is not None:
                del live[k]; paused = None if paused == k else paused; ok = passed(k); early = not ok and last is None and early_ends.get(k, 0) < 5; say(k, "ended", p.returncode, "passed" if ok else "ended before its container ran" if early else "not passed", "removed", clean(k))
                if early: early_ends[k] = early_ends.get(k, 0) + 1; tries[k] -= 1      # no replay took place (image or Docker missing): not a try, at most 5
                if not ok and tries[k] < 2:
                    for f in (f"{R}/runs/{k}", f"{R}/runs/{k}.json"): os.path.exists(f) and os.rename(f, f"{f}.failed-{time.strftime('%d%H%M%S')}")
                    todo.insert(0, k)
                elif not ok and not os.path.exists(f"{R}/runs/{k}.json"): json.dump(dict(status="failed", problems=[dict(code="NO_RESULT")]), open(f"{R}/runs/{k}.json", "w"))      # no reading, listed
        if paused and (load < 14 or len(live) == 1): run("docker", "unpause", f"lessons-{paused}-native"); say(paused, "resumed"); paused = None
        if len(live) == 2 and load > 16 and not paused:
            k = list(live)[1]
            if seen.get(f"lessons-{k}-native") == "running" and run("docker", "pause", f"lessons-{k}-native").returncode == 0: paused = k; say(k, "paused")
        if todo and (not live or (len(live) == 1 and load < 14 and not paused)):
            k = todo.pop(0); tries[k] = tries.get(k, 0) + 1; e = dict(os.environ, EXPORT_WORKERS="1", REPLAY_SECONDS=str(INNER))
            live[k] = [subprocess.Popen(command(k), cwd=tree(k), stdout=open(f"{R}/out/{k}.log", "a"), stderr=subprocess.STDOUT, env=e | ({'PYTHONPATH': tree(k)} if tree(k) else {}), start_new_session=True), time.time(), None]; say(k, "started, try", tries[k])
        time.sleep(30)
    leftovers()
if __name__ == "__main__": leftovers() if sys.argv[1] == "leftovers" else main(sys.argv[1:])
```

</details>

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

## 10. 结果（2026-12-25）：INCONCLUSIVE，提前停止

**偏离登记**：问所有者「D1′ 现在停下并记 INCONCLUSIVE，还是按登记跑完？」，答「现在停下」（2026-12-25，由协调会话转达）。登记的停止规则要等一条线补完才判，这里没有等到。提前停止不可能得出 PASS：没有做第二道门，没有调用模型，也没有计算任何 V。

### 跑了什么

| 状态 | 回放 |
|---|---|
| 两次都不通过，按第 5 节没有读数 | `c7d3543a`、`10da72d0`、`d2b832fd`、`7fffac9f`（trial 8、6、22、26） |
| 第一次不通过，第二次运行中被停 | `d1235365`（trial 28） |
| 第一次运行中被停 | `14b3a4d5`（trial 36） |
| 没有开始 | 20 个：v0.6 funding-carry 3 个，v0.6 liquidity-reversal 11 个，v0.8 funding-carry-v08 6 个 |

- 完整结束 9 次，全部审计不通过，**没有得到任何新的留出期读数**。"没有读数"不等于"提议在留出期失败"。
- 另有 3 次复现检查（第 5a 节）。从启动补跑到停止约 21 小时。
- 停止后，自己的容器、卷、进程都是 0，`ledger temp` 已停。

### 原因：输入里的已知缺陷，不是提议，也不是补跑脚本

- 9 次都有同一条：AERGOUSDT 第一段上市在 2025-03-27 09:01 结束时，仓位还开着；`d2b832fd`、`7fffac9f`、`d1235365` 在 2026-07-24 第二段结束时也是。
- 这就是 [#4550](https://github.com/qOeOp/trade/issues/4550)：一个合约只要有一次停牌缺公告，整个合约就被丢掉，**已有公告的下架变成没有预告的收盘**。策略靠 `PRE_CLOSE` 离场，而它收不到。[#4677](https://github.com/qOeOp/trade/issues/4677) 是 2026-07-24 那次：公告的结算时刻晚于数据末尾，预告被丢。
- 核对过：这条线的两个构建（`ac57c2d93`、`25891e93a`）都不含两处修复（`6505e1be5`、`c0beeade2`），它们钉住的 `lifecycle-2026-11-30` 里没有 AERGOUSDT。
- v0.6 存储的 12 次留出期回放里有 11 次带同一条发现，时刻和标签数（795,719）都相同。唯一通过的 trial 140 没有买过第一段的 AERGOUSDT，所以复现检查没有碰到这个缺陷。

**对 v0.6 的后果**

- **funding-carry 线（9 次回放）**：按登记补不成。用记录的构建会重现 #4550；用当前构建，trial 140 的夏普差 0.265，还有 63 个 YFIUSDT 拒单，不复现。
- **liquidity-reversal 线（11 次回放）**：没有试过，不能说补不成。它钉住的 `lifecycle-2026-12-04` 已有 2025-03-27 的预告，但没有 2026-07-24 的，届时持有 AERGOUSDT 的仍会不通过。
- 只要 funding-carry 线全部落空，其余 15 个提议全补上也不够：功效平均 0.754，40 次填补没有一次 ≥ 0.80。登记的规则会在这条线之后停止。

### 自己的失误

开始之前就知道 v0.6 有 11 次存储的留出期回放不通过，第 5a 节也写了，但没有查原因，只写成"可能也有一些不通过"。当时读一下失败记录就能看到同一条 AERGOUSDT 发现，也就能找到 #4550；约 21 小时的机器时间本可省下。第 5a 节把 trial 140 当作 v0.6 能复现的证据，也没有写明它没买过出问题的合约。

### 下一次尝试的成本（只估算，没有开始）

第 5 节写明的另一条路：v0.6 的每个提议和它的对照，都在当前构建上重放，再相减。

| 补哪些 | 回放数 | 单进程用时 | 功效平均（范围） | 到 0.80 的填补 |
|---|---|---|---|---|
| v0.6 全部 20 个提议 + 4 个对照 | 24 | 约 65 小时 | 0.752（0.701–0.789） | 0% |
| 再加 v0.8 的 6 个 | 30 | 约 86 小时 | 0.770（0.601–0.828） | 27.5% |

- 20 个包括 3 个以前因 #4550 没有读数的。用时按 v0.6 每次 2.7 小时（9 次的中位数，1.9–6.0，含暂停）、v0.8 每次 3.5 小时（1 次）算，不含重试；重试最多加倍。每条线等权时功效更低（平均约 0.60），没有一次到 0.80。
- **平均功效到不了 0.80**。30 次那一档约四分之一的机会过第二道门；过不了就还是 INCONCLUSIVE。
- **先要试通**：当前构建配 v0.6 的旧镜像已经出过 63 个拒单，所以多半要换当前镜像；v0.6 的源码能否在上面运行没有试过。生命周期证据也要换成含两次预告的（`lifecycle-2026-12-11` 有）。先用一对回放验证，约 5–6 小时。
- **能说明**：在同一个修好的环境里，提议比对照好多少，也就是第 7 节要用的 V。两边环境相同，差值不受环境差异直接影响。
- **不能说明**：v0.6 当时存储的结果对不对；提议在原环境里的留出期表现。"胜过对照"仍取自旧环境的开发期，与新环境的留出期不是同一套行情处理，也会和其他世代存储的 V 混在一起平均。

是否运行由所有者决定。技能、产品代码、账本结构和收盘门槛都没有改。
